import {renderScriptText} from './script-reader.js';
import {openImageViewer} from './image-viewer.js';
// Read the same text files that the user can download. Media stays with the project.
import {briefText, isProjectId, sections, skillPage, techniques} from './skill-hub.js';
const fileInfo = {
  'SKILL.md': '使用说明',
  'references/example.json': '自有角色与场景',
  'references/source.md': '本地分析',
  'references/performance.md': '保留原表演',
  'references/performance.json': '原表演规格',
  'references/production.md': '执行和恢复',
  'scripts/prepare.py': '本地备稿',
  'scripts/finish.py': '原表演对照',
  'scripts/reference.py': '研究参考片',
  'scripts/gr.py': '提交与续查',
  'scripts/archive.py': '归档',
  'scripts/labels.swift': '对照标签',
  'scripts/compose.py': '离线改写脚本',
  'scripts/check.py': '分段时间检查',
  'config.json': '写作配置',
  'references/adaptation.md': '原创写法与示例',
  'references/generation.md': '生成与查单',
  'references/post.md': '后期与验收',
  'references/story.md': '打戏剧本写法',
  'references/boards.md': '分镜与调度',
  'references/example.md': '原创剧本与分镜示例',
  'assets/prompt.md': '原始提示词',
  'assets/settings.json': '生成参数',
  'assets/shots.json': '十二镜设计',
  'assets/edit.json': '剪辑时间线',
  'assets/expected.json': '校验基准',
  'agents/openai.yaml': '调用配置',
  'scripts/generate.py': '生成请求',
  'scripts/render.py': '剪辑与混音',
  'scripts/rebuild.py': '重建图层',
  'scripts/common.py': '媒体工具',
  'scripts/review.py': '成片质检',
  'scripts/make.cjs': '电子配乐',
  'scripts/wancai-foley.py': '音效合成',
  'scripts/wancai-fx.cpp': '画面特效',
  'scripts/plume.cpp': '双鸟绘制'
};
const visuals = {
  master: ['V2 混音版', 'V2.mp4'],
  source: ['V1 原片', 'V1.mp4'],
  birds: ['双鸟动画', 'birds.mp4'],
  board: ['十二镜', '十二镜预览.jpg']
};
const audioTracks = {
  music: ['电子配乐', '124 BPM', 'wancai-124.wav'],
  foley: ['冲击音效', '三次落点', 'wancai-foley.wav']
};
const size = n => n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.ceil(n / 1024) + ' KB';
const group = path => path === 'assets/prompt.md' || path.startsWith('prompts/') ? '提示词' : path.endsWith('.md') ? '说明'
  : path.startsWith('scripts/') ? '脚本' : '配置';

function copyButton(label, text, {button, create}) {
  let timer;
  const copy = button(label, 'sk-copy', async () => {
    clearTimeout(timer);
    const content = typeof text === 'function' ? text() : text;
    try {
      await navigator.clipboard.writeText(content);
      copy.textContent = '已复制';
    } catch {
      const fallback = create('textarea', 'sk-fallback');
      fallback.readOnly = true;
      fallback.setAttribute('aria-label', '手动复制原文');
      fallback.value = content;
      copy.parentNode.after(fallback);
      fallback.select();
      fallback.onblur = () => fallback.remove();
      copy.textContent = '请手动复制';
    }
    timer = setTimeout(() => { copy.textContent = label; }, 1700);
  });
  copy.setAttribute('aria-live', 'polite');
  return copy;
}

function download(item, filename, ui) {
  const a = ui.link('下载 · ' + size(item.bytes), item.url, 'sk-link');
  a.download = filename;
  a.setAttribute('aria-label', '下载 ' + filename);
  return a;
}

function gallery(skill, signal, ui) {
  const {create, link, button, route, notice} = ui;
  const section = create('section', 'sk-gallery');
  section.setAttribute('aria-label', '独立预览的项目素材');
  const choices = create('div', 'sk-choices');
  const display = create('div', 'sk-display');
  const details = create('div', 'sk-details');
  const points = create('div', 'sk-points');
  const items = new Map(skill.media.map(m => [m.id, m]));
  const pages = Object.keys(visuals).filter(id => items.has(id));
  section.append(choices, display, details, points);

  // Keep only one soundtrack audible, including when a video is replaced mid-play.
  function stop(except) {
    for (const p of section.querySelectorAll('video,audio')) if (p !== except) p.pause();
  }
  section.addEventListener('play', event => {
    // A delayed event from a just-paused track must not stop its replacement.
    if (!event.target.paused) stop(event.target);
  }, {capture: true, signal});
  signal.addEventListener('abort', () => {
    stop();
    for (const p of section.querySelectorAll('video,audio')) {
      p.removeAttribute('src');
      p.load();
    }
  }, {once: true});

  function markers(player, list, parent, play = false) {
    for (const [at, label] of list) {
      const seek = button('', 'sk-point', () => {
        stop(player);
        if (!play) player.pause();
        player.currentTime = play ? Math.max(0, at - 0.4) : at;
        if (play) player.play().catch(() => {});
      });
      seek.append(create('span', '', at.toFixed(2) + 's'), document.createTextNode(label));
      seek.title = play ? '从落点前 0.4 秒开始试听' : '暂停到这一帧';
      parent.append(seek);
    }
  }

  function select(id) {
    const item = items.get(id);
    const [title, filename] = visuals[id];
    stop();
    Array.from(choices.children).forEach((b, i) => b.setAttribute('aria-pressed', String(pages[i] === id)));
    points.replaceChildren();
    const info = create('span');
    details.replaceChildren(info, download(item, filename, ui));
    if (id === 'board') {
      const view = button('', 'sk-board', () => openImageViewer([{title, src:item.url}], 0));
      const image = create('img');
      image.alt = '查看十二镜大图';
      image.src = item.url;
      view.append(image);
      display.replaceChildren(view);
      info.textContent = 'V2 成片抽帧 · 点击查看大图';
      return;
    }
    const video = create('video');
    video.controls = true;
    video.playsInline = true;
    video.preload = 'metadata';
    video.loop = id === 'birds';
    video.setAttribute('aria-label', title);
    if (item.posterUrl) video.poster = item.posterUrl;
    video.onloadedmetadata = () => {
      info.textContent = [video.videoWidth + ' × ' + video.videoHeight, video.duration.toFixed(2) + ' 秒',
        id === 'birds' ? '循环播放' : ''].filter(Boolean).join('  ·  ');
    };
    video.onerror = () => { if (video.hasAttribute('src')) info.textContent = '暂时无法播放，可下载查看'; };
    video.src = item.url;
    display.replaceChildren(video);
    if (id === 'master' && skill.id === 'wancai-film') {
      markers(video, [[220/30,'爆墨'],[462/30,'腾翻'],[595/30,'双瞳'],[615/30,'开天'],[641/30,'双鸟']], points);
    }
    if (id === 'source') {
      points.append(link('查看原片生成记录 ›', '#prompts/' + skill.projectId + '/' + item.url.split('/').pop(), 'sk-link'));
    }
  }
  pages.forEach(id => choices.append(button(visuals[id][0], '', () => select(id))));
  if (pages.length) select(pages[0]);
  else display.append(notice('项目里暂无视频或分镜图。'));

  const soundBar = create('div', 'sk-sound-title');
  soundBar.append(create('h2', '', '声音分轨'), create('span', '', '单独试听'));
  const tracks = Object.keys(audioTracks).filter(id => items.has(id));
  if (tracks.length) section.append(soundBar);
  for (const id of tracks) {
    const item = items.get(id);
    const [title, note, filename] = audioTracks[id];
    const track = create('div', 'sk-track');
    const audio = create('audio');
    audio.controls = true;
    audio.preload = 'metadata';
    audio.src = item.url;
    audio.setAttribute('aria-label', title);
    const name = create('div');
    name.append(create('strong', '', title), create('small', '', note));
    track.append(name, audio, download(item, filename, ui));
    section.append(track);
    if (id === 'foley' && skill.id === 'wancai-film') {
      const cues = create('div', 'sk-points sk-cues');
      markers(audio, [[220/30,'湿笔'],[462/30,'碎裂'],[615/30,'展纸']], cues, true);
      section.append(cues);
    }
  }
  const foot = create('div', 'sk-foot');
  foot.append(create('span', '', '项目素材单独保存，不包含在 ZIP 中。'),
    link('项目视频 ›', route(skill.projectId, 'videos'), 'sk-link'));
  section.append(foot);
  return section;
}

function reader(skill, ui, profile) {
  const {create, button, notice} = ui;
  const section = create('section', 'sk-reader');
  section.setAttribute('aria-label', 'Skill 文件');
  if (!skill.files.length) {
    section.append(notice('Skill 文件暂不可用，仍可预览项目素材。'));
    return section;
  }
  const choices = create('div', 'sk-choices');
  const toolbar = create('div', 'sk-toolbar');
  const article = create('article', 'sk-article');
  article.tabIndex = 0;
  const files = new Map(skill.files.map(f => [f.path, f.text]));
  const labels = {...fileInfo};
  const promptPath = profile ? 'prompts/' + profile.id + '.md' : '';
  if (profile) {
    const duration = profile.seconds ?? profile.ends.at(-1);
    labels[promptPath] = '原创示例《' + profile.title + '》 · ' + duration + ' 秒';
  }
  const groups = new Map();
  for (const path of files.keys()) {
    if (profile && path.startsWith('prompts/') && path !== promptPath) continue;
    const label = group(path);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(path);
  }
  const buttons = new Map();
  function openFile(path, hash = '') {
    if (profile && path.startsWith('prompts/') && path !== promptPath) {
      location.hash = (skill.id === 'manju-authors' ? 'experience/authors/' : 'skills/' + skill.id + '/') + path.slice(8, -3);
      return;
    }
    const kind = group(path);
    const text = files.get(path);
    buttons.forEach((b, key) => b.setAttribute('aria-pressed', String(key === kind)));
    const paths = groups.get(kind);
    let title;
    if (paths.length > 1) {
      title = create('select');
      title.setAttribute('aria-label', '选择' + kind + '文件');
      for (const p of paths) title.add(new Option((fileInfo[p] || kind) + ' · ' + p.split('/').pop(), p));
      title.value = path;
      title.onchange = () => {
        openFile(title.value);
        toolbar.querySelector('select').focus({preventScroll:true});
      };
    } else title = create('span', '', (labels[path] || path) + ' · ' + Array.from(text).length.toLocaleString('zh-CN') + ' 字符');
    toolbar.replaceChildren(title, copyButton(kind === '提示词' ? '复制提示词' : '复制原文', text, ui));
    article.setAttribute('aria-label', path);
    const base = new URL('/skill-files/' + path, location.origin);
    if (path.endsWith('.md')) {
      renderScriptText(article, text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, ''), labels[path], false, base.href);
      if (profile && path === promptPath) article.querySelector('.pv-reader-prose > h2:first-child')?.remove();
      if (path === 'SKILL.md') {
        const installation = create('p', 'sk-install');
        installation.append('解压后，将 ', create('code', '', skill.id), ' 文件夹放入 ',
          create('code', '', '~/.codex/skills/'), '，在新会话中输入 ', create('code', '', '$' + skill.id), ' 即可调用。');
        article.querySelector('.pv-reader-prose h2')?.after(installation);
      }
      // Links in the manuscript navigate the in-memory archive, never the host filesystem.
      for (const a of article.querySelectorAll('a[href]')) {
        const dst = new URL(a.href);
        if (dst.origin !== base.origin || !dst.pathname.startsWith('/skill-files/')) continue;
        const target = dst.pathname.slice('/skill-files/'.length);
        a.removeAttribute('target');
        if (!files.has(target)) { a.removeAttribute('href'); continue; }
        a.onclick = event => {
          event.preventDefault();
          openFile(target, decodeURIComponent(dst.hash.slice(1)));
          article.focus({preventScroll:true});
        };
      }
    } else article.replaceChildren(create('pre', 'sk-source', text));
    article.scrollTop = article.scrollLeft = 0;
    if (hash) {
      const h = Array.from(article.querySelectorAll('h2,h3,h4,h5,h6')).find(el => el.textContent.trim() === hash);
      if (h) article.scrollTop = h.getBoundingClientRect().top - article.getBoundingClientRect().top - 56;
    }
  }
  for (const kind of profile ? ['提示词', '说明', '脚本', '配置'] : ['说明', '提示词', '脚本', '配置']) {
    const paths = groups.get(kind);
    if (!paths) continue;
    const tab = button(kind, '', () => openFile(paths[0]));
    if (paths.length > 1) tab.append(create('small', '', paths.length));
    buttons.set(kind, tab);
    choices.append(tab);
  }
  section.append(choices, toolbar, article);
  openFile(promptPath || 'SKILL.md');
  return section;
}

function authorDesk(skill, current, main, ui) {
  const {create, link, button, notice} = ui;
  const profiles = JSON.parse(skill.files.find(f => f.path === 'config.json').text);
  const menu = create('nav', 'sk-authors');
  menu.setAttribute('aria-label', '按作者查看镜头写法');
  const key = Object.hasOwn(profiles, current) ? current : 'lingling';
  const p = {...profiles[key], id: key};
  for (const [id, item] of Object.entries(profiles)) {
    const tab = link('', '#experience/authors/' + id);
    tab.append(create('strong', '', item.name), create('span', '', item.method));
    if (id === key) tab.setAttribute('aria-current','page');
    menu.append(tab);
  }
  document.title = p.name + ' · 作者蒸馏 · 漫剧创作台';
  const left = create('section', 'sk-study');
  const tabs = create('div', 'sk-choices');
  const panel = create('div', 'sk-study-content');
  const guide = button('镜头写法', '', () => show(false));
  const evidence = button('原帖与拆解', '', () => show(true));
  const note = skill.studies?.[key];
  if (note) evidence.append(create('small', '', (note.match(/douyin\.com\/(?:video|note)\/\d+/g) || []).length));
  tabs.append(guide, evidence, link('槐序参考图 ›', '#assets/huaixu', 'sk-link'));
  const sub = create('div', 'sk-details');
  const grid = create('div', 'sk-method');
  const use = create('div', 'sk-use', p.use);
  const plan = create('ol', 'sk-timeline');
  p.beats.forEach((beat,i) => {
    const row = create('li');
    row.append(create('span', '', (p.ends[i-1] || 0) + '–' + p.ends[i] + 's'), create('p', '', beat));
    plan.append(row);
  });
  const instruction = [p.method, ...p.beats, p.check].join('\n');
  sub.append(create('strong', '', '《' + p.title + '》的五段安排'), copyButton('复制写法', instruction, ui));
  grid.append(use, create('h2','',p.method), create('p', 'sk-take', p.takeaway), sub, plan,
    create('p','sk-check',p.check), create('p','sk-limit',p.avoid));
  const details = create('div', 'sk-evidence');
  if (note) {
    const head = create('div','sk-details');
    head.append(create('span', '', key === 'ro' ? '5 帖 · 4 组独立样本' : '5 帖 · 5 组样本'),
      copyButton('复制分析', note, ui));
    const text = create('article');
    renderScriptText(text, note, p.name);
    details.append(head, text);
  } else details.append(notice('这份本地分析暂时不可用，仍可查看写法与提示词。'));
  function show(detailed) {
    guide.setAttribute('aria-pressed', String(!detailed));
    evidence.setAttribute('aria-pressed', String(detailed));
    panel.replaceChildren(detailed ? details : grid);
    panel.scrollTop = 0;
  }
  show(false);
  panel.tabIndex = 0;
  left.append(tabs, panel);
  main.append(left, reader(skill, ui, p));
  return menu;
}

function clashDesk(skill, current, main, ui) {
  const {create, link, button} = ui;
  const {examples} = JSON.parse(skill.files.find(f => f.path === 'config.json').text);
  const key = Object.hasOwn(examples, current) ? current : 'rift';
  const p = {...examples[key], id:key};
  const nav = create('nav', 'sk-authors sk-clash');
  nav.setAttribute('aria-label', '交锋示例');
  for (const [id, sample] of Object.entries(examples)) {
    const a = link('', '#skills/wancai-clash/' + id);
    a.append(create('strong', '', sample.title),
      create('span', '', [sample.mode, sample.seconds + ' 秒', sample.ratio].join(' · ')));
    if (key === id) a.setAttribute('aria-current', 'page');
    nav.append(a);
  }
  const left = create('section','sk-gallery sk-clash-guide');
  const bar = create('div','sk-details');
  const label = create('label','','一句话写新片');
  const idea = create('textarea', 'sk-idea');
  label.htmlFor = idea.id = 'clashIdea';
  idea.rows = 3;
  idea.placeholder = '写下自己的场景、人物和要求';
  idea.value = p.idea;
  const copy = copyButton('复制创作指令', () => '$wancai-clash ' + idea.value.trim(), ui);
  idea.oninput = () => { copy.disabled = !idea.value.trim(); };
  bar.append(label, copy);
  const guide = create('p','sk-limit','改写上面这句话，将指令粘贴到已安装 Skill 的 Codex 新会话。下方拆解和示例原文保持不变。');
  const title = create('h2', '', '《' + p.title + '》动作拆解');
  const timeline = create('ol','sk-timeline');
  const panel = reader(skill,ui,p);
  for (const [i, [start, name, beat]] of p.beats.entries()) {
    const row = create('li');
    const range = start + '–' + (p.beats[i+1]?.[0] ?? p.seconds) + 's';
    const time = button(range,'sk-time', () => {
      panel.querySelector('.sk-choices button').click();
      const article = panel.querySelector('.sk-article');
      const para = Array.from(article.querySelectorAll('p')).find(el => el.textContent.startsWith(start + '–'));
      if (!para) return;
      para.classList.add('sk-selected-beat');
      para.tabIndex = -1;
      para.focus({preventScroll:true});
      para.scrollIntoView({block:'nearest'});
    });
    time.title = '定位到提示词的 ' + start + ' 秒';
    const detail = create('div');
    detail.append(create('strong','',name), create('p','',beat));
    row.append(time,detail);
    timeline.append(row);
  }
  const foot = create('div','sk-foot');
  foot.append(link('作者蒸馏 ›','#experience/authors','sk-link'),
    link('实片复盘 ›','#experience/impact','sk-link'),
    link('万彩原创 ›','#skills/wancai-film','sk-link'));
  left.append(bar,idea,guide);
  const tip = skill.files.find(f => f.path === 'SKILL.md')?.text.match(/^\*\*画质建议\*\*\s+(.+)$/m)?.[1];
  if (tip) {
    const advice = create('p','sk-limit');
    advice.append(create('strong','','画质建议　'), tip);
    left.append(advice);
  }
  left.append(title,timeline,foot);
  main.append(left,panel);
  return nav;
}

// Drafts live only for this page session. Exercises never overwrite the user's own text.
const drafts = new Map();
const briefLabels = {
  original:['创意或剧本','写下人物、处境和想拍的画面。','雨停了，守桥人发现河面上还站着一把撑开的伞。'],
  director:['题材或剧本','输入故事想法，或粘贴要改写、拆镜的剧本。','大雪封山前，最后一班云车只剩一个座位。姐弟俩都想把对方先塞上车。'],
  remix:['参考作品','粘贴参考链接、作者和片名，或说明要分析的项目视频。','坏坏AI《鬼墨》第七集'],
};

async function relatedExample(key, skill, {create, link}) {
  let title, caption, href, poster;
  if (key === 'original') {
    title = '雾林·万彩开天';
    caption = '查看成片、十二镜与配乐';
    href = '#skills/wancai-film';
    poster = skill.media?.find(m => m.id === 'master')?.posterUrl;
  } else if (key === 'director') {
    const {pictures} = await import('./fight-cases.js');
    title = '雾山五行';
    caption = '看分镜手稿，学追逐调度';
    href = '#experience/fights/wushan';
    poster = '/api/projects/main/media/' + pictures.w20.id + '/thumb';
  } else {
    const {lessons} = await import('./experience-notes.js');
    const clip = lessons.find(l => l.id === 'authorship')?.clips[1];
    title = '月蚀·焚书台';
    caption = '对照原创与复刻，回看这次取舍';
    href = '#experience/authorship';
    if (clip) poster = '/api/projects/' + clip.project + '/media/' + clip.video + '/poster';
  }
  const card = link('',href,'sk-example');
  if (poster) {
    const img = create('img');
    img.alt = '';
    img.onerror = () => img.remove();
    img.src = poster;
    card.append(img);
  }
  card.append(create('strong','',title), create('span','',caption + ' ›'));
  return card;
}

async function briefDesk(main, page, skill, current, signal, ui) {
  const {create, link, button, notice} = ui;
  const {key} = page;
  const remix = key === 'remix', director = key === 'director';
  const edit = create('section','sk-brief');
  const right = create('section','sk-brief-side');
  main.classList.add('sk-compose');
  main.append(edit,right);
  let example;
  if (director && current && !isProjectId(current)) {
    const {studies} = await import('./fight-cases.js');
    if (signal.aborted) return;
    example = studies.find(item => item.id === current)?.example;
    if (!example) edit.append(notice('这段练习暂不可用，请重选或粘贴剧本。'));
  }
  const draftKey = key + (example ? '/' + current : '');
  const draft = drafts.get(draftKey) || {
    idea:example?.script || '', format:example ? 'boards' : 'both',
    seconds:example ? String(+example.shots.reduce((sum,[n])=>sum+n,0).toFixed(3)) : '',
    assets:'', ratio:'', action:!!example, borrow:[...techniques],
  };
  const [heading, hint, sample] = briefLabels[key];
  function field(title, node) {
    const label = create('label','sk-field',title);
    node.setAttribute('aria-label',title);
    label.append(node);
    return label;
  }
  function choice(title, values, value) {
    const select = create('select');
    for (const [name,label] of values) select.add(new Option(label,name));
    select.value = value;
    return field(title,select);
  }
  const title = example ? '原创练习 · ' + example.title : heading;
  const idea = create('textarea','sk-idea');
  idea.id = director ? 'guomanIdea' : key + 'Idea';
  idea.rows = remix ? 3 : 7;
  idea.placeholder = hint;
  idea.value = draft.idea;
  const top = create('div','sk-details');
  const titleLabel = create('label','',title);
  titleLabel.htmlFor = idea.id;
  const fill = button('填入示例','sk-link',()=>{
    if (idea.value.trim()) return;
    idea.value = sample;
    update();
    idea.focus();
  });
  top.append(titleLabel, example ? link('‹ 返回本例', '#experience/fights/' + encodeURIComponent(current),'sk-link') : fill);
  edit.append(top,idea);
  const assets = create('textarea','sk-idea');
  const options = create('div','sk-options');
  const boxes = new Map();
  function check(name, selected) {
    const label = create('label');
    const box = create('input');
    box.type = 'checkbox';
    box.checked = selected;
    boxes.set(name,box);
    label.append(box,name);
    options.append(label);
  }
  if (remix) {
    assets.rows = 3;
    assets.placeholder = '写下项目、角色与场景名。留空则优先用已确认的自有素材。';
    assets.value = draft.assets;
    edit.append(field('我的模特和场景',assets));
    options.append(create('span','','只借鉴'));
    for (const name of techniques) check(name,draft.borrow.includes(name));
  } else {
    check(director ? '国漫打戏' : '加强打斗与特效',draft.action);
  }
  const fields = create('div','sk-fields');
  const seconds = create('input');
  seconds.type = 'number';
  seconds.min = '0';
  seconds.step = 'any';
  seconds.placeholder = '自动';
  seconds.value = draft.seconds;
  const ratio = choice('画幅', [['','自动'],...['16:9','9:16','21:9','4:3','3:4','1:1'].map(v=>[v,v])], draft.ratio);
  const format = choice('创作内容',[['both','剧本与分镜'],['story','只写剧本'],['boards','只拆分镜']],draft.format);
  if (director) fields.append(format);
  fields.append(field('时长（秒）',seconds),ratio);
  edit.append(fields,options);

  const preview = create('div','sk-preview');
  const output = create('pre','sk-output');
  const copy = copyButton('复制创作指令',()=>output.textContent,ui);
  preview.append(output,create('p','sk-limit','复制到漫剧创作区的 Codex 对话中使用。本页只准备文字。'));
  const tabs = create('div','sk-choices');
  const view = create('div','sk-brief-view');
  let docs;
  function switchPanel(showDocs) {
    copy.hidden = showDocs;
    instruction.setAttribute('aria-pressed',String(!showDocs));
    guide.setAttribute('aria-pressed',String(showDocs));
    if (showDocs && !docs) docs = reader(skill,ui);
    view.replaceChildren(showDocs ? docs : preview);
  }
  const instruction = button('指令预览','',()=>switchPanel(false));
  const guide = button('Skill 与参考','',()=>switchPanel(true));
  tabs.append(instruction,guide,copy);
  right.append(tabs,view);
  switchPanel(false);

  const tip = skill.files.find(f => f.path === 'SKILL.md')?.text.match(/^\*\*画质建议\*\*\s+(.+)$/m)?.[1];
  if (tip) edit.append(create('p','sk-note','画质建议　'+tip));
  if (remix) {
    edit.append(create('p','sk-note','只使用自己的角色图和场景图。参考片用于分析，不上传原片、抽帧或原声。'));
    const links = create('div','sk-foot');
    links.append(link('历史记录与同屏对照 ›','#remix','sk-link'),link('Skill 草稿 ›','#remix/lessons/skill','sk-link'));
    edit.append(links);
  }
  if (director) edit.append(create('p','sk-note','已有项目剧本可用「按项目拆镜」选取版本，逐镜安排机位、动作和首尾帧。'));
  function update() {
    draft.idea = idea.value;
    draft.assets = assets.value;
    draft.action = !remix && boxes.values().next().value.checked;
    draft.borrow = techniques.filter(name=>boxes.get(name)?.checked);
    draft.seconds = seconds.value;
    draft.ratio = ratio.querySelector('select').value;
    draft.format = format.querySelector('select').value;
    drafts.set(draftKey,draft);
    fill.hidden = !!idea.value.trim();
    const validSeconds = seconds.validity.valid && (!seconds.value || seconds.valueAsNumber > 0);
    const problem = !validSeconds ? '请填写大于零的秒数，或留空。'
      : remix && !draft.borrow.length ? '请至少选择一项要借鉴的手法。' : '';
    const content = problem ? '' : briefText(key,draft);
    output.textContent = content || problem || '填写' + heading + '后，在这里核对完整指令。';
    copy.disabled = !content;
    preview.classList.toggle('sk-empty', !content);
  }
  edit.addEventListener('input',update);
  edit.addEventListener('change',update);
  update();
  const card = await relatedExample(key,skill,ui);
  if (!signal.aborted) preview.append(card);
}

export async function showSkills(body, skills, id, signal, ui, subject, manuscript) {
  const {create, link, heading, notice} = ui;
  const page = skillPage(id);
  const skill = skills.find(s => s.id === page?.id);
  body.replaceChildren();
  body.classList.add('sk-page');
  if (!page) {
    document.title = '创作入口 · 漫剧创作台';
    body.append(heading('创作入口'),notice('未找到这个入口。'),link('返回原创','#skills/original','sk-link'));
    return;
  }
  document.title = page.label + ' · ' + page.title + ' · 漫剧创作台';
  const top = create('header', 'sk-top');
  top.append(create('h1', '', page.title));
  const available = new Set(skills.map(item=>item.id));
  const nav = create('nav','sk-subnav');
  nav.setAttribute('aria-label',page.title+'工具');
  for (const [label, href, current] of sections(page,available)) {
    const a = link(label,href);
    if (current) a.setAttribute('aria-current','page');
    nav.append(a);
  }
  if (nav.childElementCount) top.append(nav);
  body.append(top);
  ui.scopeProject?.();
  if (!skill) {
    body.append(notice('本机暂时未加载这项能力，请检查安装目录和正式包。'));
    return;
  }
  const tools = create('div','sk-tools');
  const command = create('div', 'sk-command');
  command.append(create('code', '', '$' + skill.id), copyButton('复制调用', '$' + skill.id, ui));
  tools.append(command);
  if (skill.packageUrl) {
    const zip = link('下载 Skill', skill.packageUrl, 'sk-zip');
    zip.download = skill.id === 'short-drama-storyboard' ? 'storyboard-skills.zip' : skill.id + '.zip';
    zip.title = skill.title + ' · ZIP · ' + size(skill.packageBytes);
    zip.setAttribute('aria-label','下载 Skill · ' + skill.title);
    tools.append(zip);
  }
  top.append(tools);
  if (['short-drama-storyboard','rea-video','manju-video-toolbox'].includes(skill.id)) {
    const {productionDesk} = await import('./production-desk.js');
    if (!signal.aborted) return productionDesk(body, skill, subject, manuscript, signal, {...ui, copyButton}, command);
    return;
  }
  const main = create('div', 'sk-layout');
  if (['original','director','remix'].includes(page.key)) {
    body.append(main);
    return briefDesk(main,page,skill,subject,signal,ui);
  }
  if (skill.id === 'manju-authors' || skill.id === 'wancai-clash') {
    try {
      const desk = skill.id === 'wancai-clash' ? clashDesk : authorDesk;
      body.append(desk(skill, subject, main, ui));
    } catch {
      main.replaceChildren(notice('示例配置暂时无法读取。'), reader(skill, ui));
    }
  } else main.append(gallery(skill, signal, ui), reader(skill, ui));
  body.append(main);
}
