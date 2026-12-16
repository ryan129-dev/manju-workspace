import {openImageViewer} from './image-viewer.js';
import {modelKey} from './model-catalog.js';

const key = v => v.projectId + '/' + v.id;
const href = v => '#prompts/' + key(v);
const sourceKey = (video, src) => (src.projectId || video.projectId) + '/' + src.videoId;
const modes = {text: '文生视频', first_frame: '首帧生视频', reference: '多图参考'};
const modelName = r => ({
  'doubao-seedance-2.5': 'Seedance 2.5', 'doubao-seedance-2.0': 'Seedance 2.0',
  video_seedance_2_5: 'Seedance 2.5', video_happywan: 'HappyWan',
})[r.model] || r.model || '';
const kindName = {generated: '原片', edited: '后期', local: '本机制片', missing: '待补录', draft: '未核实'};
const isEdit = v => v.record.kind === 'edited';
const isVideoRef = ref => !ref.assetId && ref.resourceId?.startsWith('video-');

function inputInfo({mode, refs = []}) {
  const videos = refs.filter(isVideoRef).length, images = refs.length - videos;
  const count = [images && images + ' 张参考图', videos && videos + ' 段参考视频'].filter(Boolean).join(' · ');
  if (mode === 'reference' && videos) {
    return {name: images ? '图片与视频参考' : '视频参考', count, heading: count + ' · 按提交顺序'};
  }
  return {name: modes[mode], count, heading: mode === 'first_frame' ? '输入首帧' : '参考图 · 按提交顺序'};
}

// An edit may share its picture and sound sources or contain another compilation.
export function trace(video, byId) {
  const seen = new Set();
  const all = [], originals = [];
  const stack = [video];
  let incomplete = false;
  while (stack.length) {
    const item = stack.pop();
    if (!item) { incomplete = true; continue; }
    if (seen.has(item)) continue;
    seen.add(item);
    all.push(item);
    if (isEdit(item)) {
      for (const src of item.record.sources.slice().reverse()) stack.push(byId.get(sourceKey(item, src)));
    } else if (item.record.prompt) originals.push(item);
    else if (item.record.kind !== 'local') incomplete = true;
  }
  return {all, originals, incomplete};
}

function exportFavorites(videos, paths) {
  const favorites = videos.filter(v => v.favorite);
  const items = new Set(favorites.flatMap(v => paths.get(v).all));
  const records = Array.from(items, v => {
    const {id, projectName, projectId, title, record} = v;
    const data = {projectId, projectName, videoId: id, title, ...record};
    if (record.refs) data.refs = record.refs.map(({url, thumbUrl, ...ref}) => ref);
    return data;
  });
  const file = {version: 1, favorites: favorites.map(v => ({projectId: v.projectId, videoId: v.id})), records};
  const a = document.createElement('a');
  a.download = '视频Prompt-收藏.json';
  a.href = URL.createObjectURL(new Blob([JSON.stringify(file, null, 2)], {type: 'application/json'}));
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}

function shortTitle(video) {
  const title = video.title.startsWith(video.projectName) ? video.title.slice(video.projectName.length) : video.title;
  return title.replace(/^[\-｜·\s]+/, '').replace(/(-待审|（待审）)$/, '') || video.title;
}

function section(line) {
  const title = line.replace(/^#{1,3}\s+/, '');
  const match = title.match(/^【?(?:(\d{1,2}):)?(\d{1,3}(?:\.\d+)?)\s*[–—至~-]\s*(?:\d{1,2}:)?\d+(?:\.\d+)?\s*秒?/);
  if (match) return {text: match[0], start: Number(match[1] || 0) * 60 + Number(match[2]), title};
  if (title !== line) return {title};
}

export function showPrompts(root, data, signal, ui) {
  const {create, link, button, route, notice, picture, videoSpecs} = ui;
  const {videos, unavailable} = data;
  const order = ['generated', 'edited', 'local', 'draft', 'missing'];
  videos.sort((a, b) => order.indexOf(a.record.kind) - order.indexOf(b.record.kind));
  const byId = new Map(videos.map(v => [key(v), v]));
  const paths = new Map(videos.map(v => [v, trace(v, byId)]));
  const indexed = new Map(videos.map(v => [v, [
    v.title, v.projectName, v.record.note, ...(v.reviewPoints || []).map(p=>p.text),
    ...paths.get(v).originals.flatMap(({record: r}) => {
      const {name, count} = inputInfo(r);
      return [r.prompt, modelName(r), r.model, r.provider, name, count,
        ...(r.refs || []).flatMap(ref => [ref.title, ref.resourceId])];
    }),
  ].join('\n').toLowerCase()]));
  const pending = new Set();
  let filter = 'all', selected, player, matches = [];
  root.classList.add('vp');
  root.replaceChildren();
  document.title = '视频 Prompt · 漫剧创作台';
  const bar = create('header', 'vp-top');
  const originalCount = videos.filter(v => v.record.kind === 'generated').length;
  bar.append(create('h1', '', '视频 Prompt'), create('span', 'pl-total', videos.length + ' 个视频 · ' + originalCount + ' 份原文'));
  const search = create('input', 'vp-search');
  search.type = 'search';
  search.placeholder = '搜索片名、模型或 Prompt 原文';
  search.setAttribute('aria-label', search.placeholder);
  function selectBox(label, values) {
    const el = create('select');
    el.setAttribute('aria-label', label);
    el.add(new Option(label, ''));
    for (const [value, title] of values) el.add(new Option(title, value));
    el.addEventListener('change', applyFilters);
    return el;
  }
  const project = selectBox('全部项目', new Map(videos.map(v => [v.projectId, v.projectName])));
  const model = selectBox('全部模型', new Map(videos.flatMap(v => {
    const name = modelName(v.record);
    return name ? [[name, name]] : [];
  })));
  const download = button('导出收藏', 'pv-button vp-export', () => exportFavorites(videos, paths));
  download.title = '导出收藏视频及其原片的 Prompt、参考顺序和参数（JSON）';
  const tools = create('div', 'pl-filter vp-tools');
  tools.append(search, project, model, download);
  search.addEventListener('input', applyFilters);
  bar.append(tools);
  root.append(bar);
  if (unavailable.length) root.append(notice('暂时无法读取项目「' + unavailable.join('、') + '」。'));
  const layout = create('div', 'vp-layout');
  const library = create('aside', 'vp-library');
  const filters = create('div', 'vp-filters');
  const list = create('nav', 'vp-list');
  list.setAttribute('aria-label', '按视频查看生成记录');
  library.append(filters, list);
  const main = create('section', 'vp-main');
  layout.append(library, main);
  root.append(layout);
  const tests = {
    all: () => true, generated: v => v.record.kind === 'generated', edited: isEdit, favorite: v => v.favorite,
  };
  const groups = [['all', '全部'], ['generated', '原片'], ['edited', '后期'], ['favorite', '收藏']];
  if (videos.some(v => v.record.kind === 'local')) {
    groups.splice(3, 0, ['local', '本机']);
    tests.local = v => v.record.kind === 'local';
  }
  if (videos.some(v => ['missing', 'draft'].includes(v.record.kind))) {
    groups.splice(3, 0, ['missing', '待核对']);
    tests.missing = v => ['missing', 'draft'].includes(v.record.kind);
  }
  for (const [id, label] of groups) {
    const tab = button(label, '', () => { filter = id; applyFilters(); });
    tab.dataset.filter = id;
    filters.append(tab);
  }

  function card(v) {
    const node = link('', href(v), 'vp-entry');
    node.title = v.title;
    node.setAttribute('aria-label', v.title);
    const cover = create('span', 'vp-cover');
    if (v.posterUrl) cover.append(picture(v.posterUrl, v.thumbUrl));
    if (v.duration) cover.append(create('small', '', Math.round(v.duration) + 's'));
    const info = create('span', 'vp-label');
    const row = create('span', 'vp-category');
    const kind = v.record.kind;
    row.append(create('span', 'vp-kind vp-' + kind, kindName[kind]), create('span', '', v.projectName));
    if (v.favorite) row.append(create('b', '', '★'));
    info.append(row, create('strong', '', shortTitle(v)));
    node.append(cover, info);
    return node;
  }

  function refreshList() {
    const word = search.value.trim().toLowerCase();
    const results = videos.filter(v => (!word || indexed.get(v).includes(word)) &&
      (!project.value || v.projectId === project.value) &&
      (!model.value || paths.get(v).originals.some(o => modelName(o.record) === model.value)));
    matches = results.filter(tests[filter]);
    for (const tab of filters.children) {
      const id = tab.dataset.filter;
      const label = groups.find(g => g[0] === id)[1];
      const n = results.filter(tests[id]).length;
      tab.setAttribute('aria-pressed', String(id === filter));
      tab.textContent = label + (id === filter || id === 'favorite' ? ' ' + n : '');
    }
    const count = videos.filter(v => v.favorite).length;
    download.disabled = !count;
    download.textContent = '导出收藏' + (count ? ' (' + count + ')' : '');
    list.replaceChildren(...matches.map(card));
    if (!matches.length) {
      const message = !videos.length ? '还没有已入库的视频。'
        : filter === 'favorite' && !count ? '点击视频旁的「收藏」，留作日后提炼。' : '没有匹配的视频。';
      list.append(notice(message));
      if (videos.length) list.append(button('查看全部视频', 'pv-button pl-empty-action', () => { reset(); applyFilters(); }));
    }
  }
  function reset() {
    search.value = model.value = project.value = '';
    filter = 'all';
  }
  function applyFilters() {
    refreshList();
    const next = matches.includes(selected) ? selected : matches[0];
    const detail = root.classList.contains('vp-picked') && next;
    history.replaceState(null, '', detail ? href(next) : '#prompts');
    display(next, Boolean(detail));
  }

  function stop() {
    if (!player) return;
    player.pause();
    player.removeAttribute('src');
    player.load();
    player = null;
  }
  signal.addEventListener('abort', stop, {once: true});

  function favoriteButton(v) {
    const star = button('', 'pv-button vp-star', async () => {
      if (pending.has(v)) return;
      pending.add(v);
      star.disabled = true;
      const url = '/api/projects/' + v.projectId + '/videos/' + v.id + '/prompt-favorite';
      try {
        const response = await fetch(url, {method: 'PUT', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({favorite: !v.favorite})});
        if (!response.ok) throw new Error();
        v.favorite = (await response.json()).favorite;
        if (signal.aborted) return;
        if (filter === 'favorite' && !v.favorite && selected === v) return applyFilters();
        refreshList();
        mark();
      } catch {
        if (selected === v) star.textContent = '保存失败，重试';
      } finally {
        pending.delete(v);
        if (selected === v && !signal.aborted) {
          const current = main.querySelector('.vp-star');
          if (current) {
            current.disabled = false;
            if (current.textContent !== '保存失败，重试') paint(current);
          }
        }
      }
    });
    function paint(el) {
      el.textContent = v.favorite ? '★ 已收藏' : '☆ 收藏';
      el.setAttribute('aria-pressed', String(v.favorite));
    }
    paint(star);
    star.disabled = pending.has(v);
    return star;
  }

  function evidence(r) {
    const area = create('details', 'vp-evidence');
    area.append(create('summary', '', '查看记录来源'));
    if (r.model) area.append(create('p', '', '模型 ID　' + r.model));
    if (r.taskId) area.append(create('p', '', '任务 ID　' + r.taskId));
    for (const item of r.evidence || []) area.append(create('p', '', item));
    return area;
  }

  function parameters(r) {
    const block = create('div', 'vp-parameters');
    const {name, heading} = inputInfo(r);
    const fields = [
      ['模型', modelName(r)], ['输入方式', name], ['提交时长', r.duration && r.duration + ' 秒'],
      ['画幅', r.ratio === 'adaptive' ? '自适应' : r.ratio], ['分辨率', r.resolution],
      ['同步声音', r.audio === undefined ? null : r.audio ? '开启' : '关闭'],
    ];
    const caption = create('h3', 'vp-subhead', '生成参数');
    if (r.provider) caption.append(create('span', '', r.provider));
    const modelId = modelKey(r);
    if (modelId) caption.append(link('模型能力 ›', '#models/' + modelId, 'vp-link'));
    const specs = create('dl', 'vp-params');
    for (const [title, value] of fields) {
      const pair = create('div');
      pair.append(create('dt', '', title), create('dd', '', value || '未记录'));
      specs.append(pair);
    }
    block.append(caption, specs);
    if (r.refs?.length) {
      const title = create('h3', 'vp-subhead', heading);
      const refs = create('div', 'vp-refs');
      const originals = r.refs.filter(ref => ref.url && !isVideoRef(ref)).map(ref => ({title: ref.title, src: ref.url}));
      let index = 0;
      r.refs.forEach((ref, i) => {
        if (isVideoRef(ref)) {
          const id = /^video-douyin-([0-9]{19})$/.exec(ref.resourceId)?.[1];
          const row = create('div', 'vp-video-ref', (i + 1) + ' · ' + (ref.title || '参考视频'));
          if (id) {
            const anchor = link('查看抖音原作 ↗', 'https://www.douyin.com/video/' + id, 'vp-link');
            anchor.target = '_blank';
            anchor.rel = 'noopener noreferrer';
            row.append('　', anchor);
          }
          refs.append(row);
          return;
        }
        const label = (i + 1) + ' · ' + (ref.title || '参考图');
        if (!ref.url) {
          refs.append(create('span', 'vp-unavailable', label + '（无预览）'));
          return;
        }
        const position = index++;
        const open = button('', 'vp-ref', () => openImageViewer(originals, position));
        open.title = label;
        open.setAttribute('aria-label', label);
        open.append(picture(ref.url, ref.thumbUrl), create('small', '', i + 1));
        refs.append(open);
      });
      block.append(title, refs);
    }
    if (r.evidence?.length || r.taskId || r.model) block.append(evidence(r));
    return block;
  }

  function editSources(v) {
    const block = create('div', 'vp-sources');
    block.append(create('h3', 'vp-subhead', '剪辑来源'));
    for (const src of v.record.sources) {
      const original = byId.get(sourceKey(v, src));
      if (!original) {
        block.append(create('p', 'vp-unavailable', (src.label || '原片') + ' · 暂不可用'));
        continue;
      }
      const anchor = link('', href(original), 'vp-source');
      anchor.title = original.title;
      if (original.posterUrl) anchor.append(picture(original.posterUrl, original.thumbUrl));
      const text = create('div');
      text.append(create('strong', '', src.label || original.projectName), create('span', '', original.title));
      anchor.append(text, create('span', '', '›'));
      block.append(anchor);
    }
    if (v.record.evidence?.length) block.append(evidence(v.record));
    return block;
  }

  function manuscript(original, edited) {
    const r = original.record;
    const block = create('section', 'vp-copybook');
    const toolbar = create('div', 'vp-actions');
    const draft = r.kind === 'draft';
    const name = draft ? '创作稿 · 未核实' : edited ? '原片 Prompt' : '提交原文';
    const count = [...r.prompt].length.toLocaleString('zh-CN') + ' 字符';
    const copy = button(draft ? '复制草稿' : '复制原文', 'pv-button vp-copy', async () => {
      const initial = draft ? '复制草稿' : '复制原文';
      try {
        await navigator.clipboard.writeText(r.prompt);
        copy.textContent = '已复制';
      } catch {
        const range = document.createRange();
        range.selectNodeContents(prose);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        copy.textContent = '请手动复制';
      }
      setTimeout(() => { copy.textContent = initial; }, 1800);
    });
    copy.setAttribute('aria-live', 'polite');
    toolbar.append(create('h3', '', name), create('span', 'pl-total', count), copy);
    block.append(toolbar);
    if (draft) block.append(notice('仅存创作稿，无法确认模型最终收到的文字。'));
    const prose = create('div', 'vp-prose');
    prose.tabIndex = 0;
    prose.setAttribute('aria-label', name);
    const jump = create('select', 'vp-jump');
    jump.setAttribute('aria-label', '跳转到 Prompt 段落');
    jump.add(new Option('跳转到段落', ''));
    const sections = [];
    const keyword = search.value.trim().toLowerCase();
    function appendText(node, value) {
      const lower = value.toLowerCase();
      let start = 0, at;
      while (keyword && (at = lower.indexOf(keyword, start)) !== -1) {
        node.append(value.slice(start, at), create('mark', '', value.slice(at, at + keyword.length)));
        start = at + keyword.length;
      }
      node.append(value.slice(start));
    }
    function seek(time) {
      if (edited || draft || !Number.isFinite(time)) return;
      player.pause();
      player.currentTime = time;
    }
    for (const line of r.prompt.split(/(?<=\n)/)) {
      const entry = section(line);
      const row = create('span', /^#{1,3}\s/.test(line) ? 'vp-heading' : '');
      if (entry) {
        const title = entry.title.trim();
        jump.add(new Option(title.length > 23 ? title.slice(0, 22) + '…' : title, sections.length));
        sections.push({row, start: entry.start});
      }
      if (entry?.text && !edited && !draft) {
        const pos = line.indexOf(entry.text);
        const time = button('', 'vp-seek', () => seek(entry.start));
        time.title = '在原片中定位到 ' + entry.start + ' 秒';
        appendText(time, entry.text);
        row.append(line.slice(0, pos), time);
        appendText(row, line.slice(pos + entry.text.length));
      } else appendText(row, line);
      prose.append(row);
    }
    function reveal(row) {
      const y = row.getBoundingClientRect().top - prose.getBoundingClientRect().top;
      prose.scrollTop += y - 12;
    }
    if (sections.length) {
      const guide = create('div', 'vp-guide');
      guide.append(jump);
      if (!edited && !draft && sections.some(s => s.start !== undefined)) {
        guide.append(create('span', '', '点击时间定位原片'));
      }
      block.append(guide);
      jump.addEventListener('change', () => {
        if (!jump.value) { prose.scrollTop = 0; return; }
        const item = sections[Number(jump.value)];
        reveal(item.row);
        seek(item.start);
      });
    }
    block.append(prose);
    const highlight = prose.querySelector('mark');
    if (highlight) requestAnimationFrame(() => { if (prose.isConnected) reveal(highlight); });
    return block;
  }

  function reader(v) {
    const side = create('div', 'vp-reader');
    const {originals, incomplete} = paths.get(v);
    if (v.record.kind === 'local') {
      const local = create('div', 'vp-local-info');
      local.append(create('h3', '', '本机制作记录'), create('p', 'vp-note', '这条视频未调用视频模型，没有提交 Prompt。'),
        create('p', 'vp-note', v.record.note), link('查看剧本 ↗', route(v.projectId, 'script'), 'vp-link'),
        link('查看分镜 ↗', route(v.projectId, 'shots'), 'vp-link'));
      for (const item of v.record.evidence || []) local.append(create('p', 'vp-file', item));
      side.append(local);
    } else if (!originals.length) {
      side.append(notice(isEdit(v) ? '这版没有独立提交词，暂时无法读取其原片记录。' :
        '没有可核对的提交原文。外部视频归档时，请一并登记模型输入。'));
    } else if (!isEdit(v)) {
      side.append(manuscript(v, false));
    } else {
      const control = create('div', 'vp-picker');
      const pick = create('select');
      pick.setAttribute('aria-label', '选择原片 Prompt');
      originals.forEach((o, i) => pick.add(new Option((i + 1) + ' · ' + o.title, i)));
      const word = search.value.trim().toLowerCase();
      const first = originals.findIndex(o => (!word || indexed.get(o).includes(word)) &&
        (!model.value || modelName(o.record) === model.value));
      pick.selectedIndex = Math.max(0, first);
      const open = link('看原片 ↗', '', 'vp-link');
      control.append(create('strong', '', '来自 ' + originals.length + ' 条原片'), open);
      if (originals.length > 1) control.append(pick);
      else control.append(create('span', 'vp-single', originals[0].title));
      const params = create('details', 'vp-inputs');
      const slot = create('div', 'vp-slot');
      side.append(control, params);
      if (incomplete) side.append(notice('部分来源尚未登记，当前仅显示可读取的原片。'));
      side.append(slot);
      function show() {
        const o = originals[pick.selectedIndex], r = o.record;
        open.href = href(o);
        const {name, count} = inputInfo(r);
        const summary = [modelName(r), name, r.duration && r.duration + ' 秒', count];
        params.replaceChildren(create('summary', '', summary.filter(Boolean).join(' · ') || '原片参数'), parameters(r));
        params.open = false;
        slot.replaceChildren(manuscript(o, true));
      }
      pick.addEventListener('change', show);
      show();
    }
    return side;
  }

  function mark() {
    list.querySelector('[aria-current]')?.removeAttribute('aria-current');
    const item = list.children[matches.indexOf(selected)];
    if (!item) return;
    item.setAttribute('aria-current', 'page');
    const top = item.offsetTop - list.scrollTop;
    if (top < 0 || top + item.offsetHeight > list.clientHeight) list.scrollTop = item.offsetTop - 4;
  }

  function display(v, picked) {
    root.classList.toggle('vp-picked', picked);
    if (v && v === selected && player) {
      mark();
      main.querySelector('.vp-reader').replaceWith(reader(v));
      if (!picked && getComputedStyle(main).display === 'none') player.pause();
      return;
    }
    stop();
    selected = v;
    mark();
    main.replaceChildren();
    main.scrollTop = 0;
    const back = link('‹ 视频列表', '#prompts', 'vp-back vp-link');
    if (!v) {
      main.append(back, notice(picked ? '找不到这个视频，可能已移出项目。' : '选择一个视频查看生成记录。'));
      return;
    }
    document.title = v.title + ' · 视频 Prompt';
    const info = create('div', 'vp-info');
    const title = create('div', 'vp-title');
    const meta = create('div', 'vp-meta');
    const status = /(?:-|（)待审）?$/.test(v.title) ? ' · 待审' : '';
    meta.append(link(v.projectName + ' ↗', route(v.projectId, 'videos'), 'vp-link'),
      create('span', '', kindName[v.record.kind] + status));
    title.append(meta, create('h2', '', shortTitle(v)), favoriteButton(v));
    title.querySelector('h2').title = v.title;
    player = create('video', 'vp-video');
    player.controls = true;
    player.playsInline = true;
    player.preload = 'auto';
    player.src = v.url;
    if (v.posterUrl) player.poster = v.posterUrl;
    player.setAttribute('aria-label', v.title);
    const warning = notice('无法播放这个视频，仍可查阅生成记录。');
    warning.hidden = true;
    player.addEventListener('error', () => { warning.hidden = false; });
    const specs = create('p', 'vp-output', videoSpecs(v));
    specs.append('　', link('作品评估 ›', '#experience/review/video-' + encodeURIComponent(key(v)), 'vp-link'));
    info.append(back, title, player, warning, specs);
    if (v.reviewPoints?.length) {
      const list = create('section', 'vp-checkpoints');
      list.append(create('h3', 'vp-subhead', '成片复核'), create('span', '', '点击回看'));
      for (const point of v.reviewPoints) {
        const jump = button('', 'vp-point', () => {
          player.currentTime = point.start;
          player.play().catch(() => {});
        });
        jump.append(create('b', '', point.start + 's'), create('span', '', point.text));
        list.append(jump);
      }
      info.append(list);
    }
    if (v.record.note && v.record.kind !== 'local') info.append(create('p', 'vp-note', v.record.note));
    if (isEdit(v)) info.append(editSources(v));
    else if (v.record.prompt) info.append(parameters(v.record));
    main.append(info, reader(v));
  }

  refreshList();
  return {
    select({project: id, video}) {
      const picked = Boolean(id && video);
      const target = picked ? byId.get(id + '/' + video) : (matches.includes(selected) ? selected : matches[0]);
      if (target && !matches.includes(target)) { reset(); refreshList(); }
      display(target, picked);
    },
  };
}
