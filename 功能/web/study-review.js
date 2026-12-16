import {readJSON} from './workbench-api.js';
import {studies} from './fight-cases.js';
import {lessons} from './experience-notes.js';
import {trace} from './video-prompts.js';

const videoKey = v => v.projectId + '/' + v.id;
const kinds = {generated:'生成原片', edited:'后期版', local:'本机制作', draft:'仅有创作稿', missing:'生成记录缺失'};
const topics = ['剧本与叙事', '分镜与运镜', '动作与打斗', '光影与美术', '情绪与节奏', '音效与配乐'];
const seconds = n => Number(n.toFixed(3));

// Keep locators, never embed generation prompts, receipts or media in a review request.
export function reviewCatalog(videos = []) {
  const items = new Map();
  const byId = new Map(videos.map(v => [videoKey(v), v]));
  const chains = new Map();
  function provenance(id) {
    if (!chains.has(id)) {
      const {all, incomplete} = trace(byId.get(id), byId);
      const ids = new Set([id, ...all.map(videoKey)]);
      for (const v of all) {
        for (const source of v.record.sources || []) ids.add((source.projectId || v.projectId) + '/' + source.videoId);
      }
      chains.set(id, {ids, uncertain: incomplete || all.some(v => ['draft','missing'].includes(v.record.kind))});
    }
    return chains.get(id);
  }
  for (const c of studies) {
    const duration = seconds(c.example.shots.reduce((s,[n]) => s+n,0));
    items.set('case-' + c.id, {
      group:'国漫研习册', title:c.film + ' · ' + c.topic, link:'#experience/fights/' + c.id,
      note:c.kind + ' · ' + c.sources.length + ' 条来源 · ' + (c.pages.length ? c.pages.length + ' 张图' : '无配图'),
      location:'《' + c.film + '》' + c.scene + '。查功能/web/fight-cases.js 中的 ' + c.id + '，按 sources 核对原始出处。' +
        (c.pages.length ? '图像出处见国漫打戏的来源清单。' : '本例没有附图。') +
        '《' + c.example.title + '》的 ' + c.example.shots.length + ' 镜、' + duration + ' 秒仅属原创练习。',
      ids:new Set(c.sources.map(([,url]) => url)), question:c.question
    });
  }
  for (const n of lessons) {
    const ids = new Set();
    let uncertain = false, shared = false;
    const clips = n.clips.map(c => {
      const key = c.project + '/' + c.video;
      const chain = provenance(key);
      for (const k of chain.ids) {
        if (ids.has(k)) shared = true;
        ids.add(k);
      }
      uncertain ||= chain.uncertain;
      return c.label + ' ' + key + ' ' + c.start + '–' + seconds(c.start+n.duration) + ' 秒';
    });
    const segments = (n.segments || []).map(s => s.label + '（' + s.starts.map((offset,i) =>
      String.fromCharCode(65+i) + ' ' + seconds(n.clips[i].start+offset) + '–' +
      seconds(n.clips[i].start+offset+s.duration) + ' 秒').join('，') + '）');
    items.set('lesson-' + n.id, {
      group:'实片复盘', title:n.film + ' · ' + n.topic, link:'#experience/' + n.id, video:true,
      note:n.clips.length + ' 个片段 · 每段 ' + n.duration + ' 秒 · ' +
        (segments.length ? segments.length + ' 组动作对照' : n.marks.length + ' 个观察点'),
      location:'《' + n.film + '》' + n.topic + '，查功能/web/experience-notes.js 中的 ' + n.id + '。' + clips.join('。') +
        '。观察点相对各片段起点，分别为 ' + n.marks.map(([t]) => t).join('、') + ' 秒。' +
        (segments.length ? '按动作对照时，用各自原片的时间。' + segments.join('、') + '。' : ''),
      ids, uncertain, shared, question:n.title
    });
  }
  for (const [key,v] of byId) {
    const kind = kinds[v.record.kind] || '记录待核对';
    const count = v.reviewPoints?.length || 0;
    items.set('video-' + key, {
      group:v.favorite ? '已收藏视频' : '项目视频', title:v.projectName + ' · ' + v.title, link:'#prompts/' + key, video:true,
      note:kind + ' · ' + (Number.isFinite(v.duration) ? seconds(v.duration) + ' 秒' : '片长待核对') + (count ? ' · ' + count + ' 个复核点' : ''),
      location:'项目 / 视频 ID 为 ' + key + '。' + kind + '。' +
        (v.record.kind === 'edited' ? '先按 sources 追溯原片，区分生成与后期。' : '') +
        (count ? '复核点位于 ' + v.reviewPoints.map(p => p.start).join('、') + ' 秒。' : ''),
      ...provenance(key)
    });
  }
  return items;
}

export function reviewBrief(first, other, topic, question = '') {
  const selected = [first,other].filter(Boolean);
  if (!first || first === other) throw new Error('请选择不同的材料');
  const warnings = [];
  if (selected.some(item => item.shared)) warnings.push('复盘片段包含相同视频或关联版本。');
  if (other && [...first.ids].some(id => other.ids.has(id))) warnings.push('两项有共同来源，可比差异，不能当作两次独立验证。');
  if (selected.some(item => item.uncertain)) warnings.push('部分来源或生成记录待核对，不能据此推断实际输入。');
  const focus = question.trim() || (topic ? '' : first.question);
  const task = [
    (other ? '请对照两组材料，' : '请结合这组材料，') + '评估' + (topic || '创作方法') + '有哪些值得借鉴的地方。' + (focus || ''),
    ...selected.map((item,i) => '材料' + (i+1) + '　' + item.location),
    ...warnings,
    '按漫剧创作区的记录定位材料。' +
      (selected.some(i=>i.video) ? '在 GET /api/video-prompts 中按项目和视频 ID 找到视频，评画面或声音时核对原片或原声。' : '') +
      (selected.some(i=>!i.video) ? '不要从选页推断连续镜头、表演时长或原声。' : '') +
      '区分实际观察、已有评语与推测，材料不足就说明局限。',
    '用具体页、镜或时间点解释效果和代价。' + (other ? '比较两者条件，冲突的做法说明各自适合什么场面。' : '') +
      '若找到可借鉴的做法，换一道原创题对照试写，保持其余条件一致，说明改进与失效情形。证据不足可暂不采用。',
    '指出哪些事实能由项目稳定复核，哪些仍需 AI 逐次判断。只交评估与建议，不改项目或 Skill，不提交生成。'
  ].join('\n\n');
  return {task, warnings};
}

export async function showReview(body, initial, signal, {create, link, button, heading, notice}) {
  document.title = '作品评估 · 漫剧创作台';
  const header = heading('作品评估');
  header.append(link('‹ 创作经验', '#experience', 'fight-back'));
  body.replaceChildren(header, notice('正在读取案例和项目版本…'));
  const data = await readJSON('/api/video-prompts', signal).catch(() => null);
  if (signal.aborted) return;
  const items = reviewCatalog(data?.videos);
  body.replaceChildren(header);
  if (!data || data.unavailable?.length) body.append(notice('部分项目暂时无法读取，仍可选择已有材料。'));
  const layout = create('div','study-layout');
  const edit = create('section','study-edit');
  const output = create('section','study-output');
  const groups = new Map();
  for (const [id,item] of items) {
    if (!groups.has(item.group)) groups.set(item.group,[]);
    groups.get(item.group).push([id,item]);
  }
  function picker(title,optional) {
    const label = create('label','',title);
    const select = create('select');
    if (optional) select.add(new Option('仅评估主材料',''));
    for (const [name,options] of groups) {
      const group = create('optgroup');
      group.label = name;
      for (const [key,entry] of options) group.append(new Option(entry.title,key));
      select.append(group);
    }
    const info = create('p','study-meta');
    label.append(select);
    edit.append(label, info);
    select.onchange = update;
    return {select,info};
  }
  const main = picker('主材料');
  const second = picker('对照材料（可选）',true);
  if (initial && !items.has(initial)) {
    main.select.add(new Option('材料未找到，请重新选择',''),0);
    main.select.options[0].disabled = true;
  }
  if (initial) main.select.value = items.has(initial) ? initial : '';
  const focus = create('label','','评估方向');
  const topic = create('select');
  topic.add(new Option('综合评估',''));
  for (const name of topics) topic.add(new Option(name,name));
  topic.onchange = update;
  focus.append(topic);
  const note = create('label','','特别想学什么（可选）');
  const question = create('textarea');
  question.rows = 3;
  question.placeholder = '例如，镜头切得快，为什么还能看清谁占了上风？';
  question.oninput = update;
  note.append(question);
  edit.append(focus,note);
  const bar = create('div','study-bar');
  const preview = create('pre');
  preview.tabIndex = 0;
  const status = create('p','study-status');
  status.setAttribute('role','status');
  const copy = button('复制评估指令','pv-button',async () => {
    const text = preview.textContent;
    try {
      await navigator.clipboard.writeText(text);
      if (preview.textContent === text) status.textContent = '已复制，粘贴到本工作区的 Codex 会话即可。';
    } catch {
      preview.focus();
      window.getSelection().selectAllChildren(preview);
      status.textContent = '请手动复制选中的指令。';
    }
  });
  bar.append(create('h2','','交给 AI 评估'),copy);
  const warning = create('p','study-warning');
  output.append(bar, warning, preview, status, create('p','study-hint','复制后粘贴到漫剧创作区的 Codex 会话。只整理材料位置与要求，不会上传视频、自动评分或更新 Skill。'));
  layout.append(edit,output);
  body.append(layout);
  function update() {
    const a = items.get(main.select.value);
    for (const option of second.select.options) option.disabled = !!a && option.value === main.select.value;
    if (a && main.select.value === second.select.value) second.select.value = '';
    const b = items.get(second.select.value);
    for (const [choice,item] of [[main,a],[second,b]]) {
      choice.info.replaceChildren();
      if (item) {
        const open = link('查看材料 ↗', item.link);
        open.target = '_blank';
        open.rel = 'noopener';
        choice.info.append(item.note,open);
      }
    }
    copy.disabled = !a;
    status.textContent = '';
    const result = a && reviewBrief(a,b,topic.value,question.value);
    warning.textContent = a ? result.warnings.join(' ') : '请先选一份可用的材料。';
    preview.textContent = result?.task || '';
  }
  update();
}
