import {readJSON, readProject} from './workbench-api.js';
import {renderScriptText} from './script-reader.js';
// Source text is kept in this view only. Copying never submits a generation job.
const modes = [
  ['short-drama-storyboard', '剧本拆镜', '剧情节拍与首尾帧', '按剧情变化决定在哪里切镜。把对白、声音和可见动作逐一落到画面里，每镜附一条可复制的单幅首帧提示词，只有构图必须锁定时才写尾帧。'],
  ['short-drama-director', '打戏调度', '按场面选择拍法', '先定地标与站位，按剧情选择写实、武侠或玄幻的拍法，写清主动权转换和每一回合付出的代价。'],
  ['sd-combat-engine', '武侠交锋', '身法、攻防与节奏', '用连贯的双人景交代交手距离和先后变化。让身法与地形共同影响落点，换镜接住上一镜的动势。'],
  ['sd-real-engine', '写实动作', '重量、支点与反应', '用可见的支撑、惯性、受压和恢复表现重量。保留完整的接触与反应，使用真实的现场材质和声音。'],
  ['sd-xuanhuan-engine', '玄幻法相', '尺度与特效因果', '提前交代可辨认的地标，保持变身前后身份连续。特效从接触点向远处传播，改变承重或通路，使下一轮交锋必须换打法。']
];

function field(ui, title, element) {
  const label = ui.create('label','pd-field',title);
  element.setAttribute('aria-label',title);
  label.append(element);
  return label;
}

function directionPanel(host, skill, project, selected, signal, ui, command, study) {
  const {create, button, link, copyButton} = ui;
  const method = create('select');
  for (const [id,name,label] of modes) method.add(new Option(name + ' · ' + label, id));
  const layout = create('div','sk-layout pd-layout');
  const edit = create('section','pd-edit');
  const view = create('section','sk-reader');
  const version = create('select');
  const body = create('textarea','sk-idea pd-script');
  body.placeholder = '粘贴一段剧本、动作场景或已有的视频提示词。';
  body.setAttribute('aria-label','剧本原文');
  const sources = [...(project?.scripts || [])];
  if (study) {
    const {title, script, shots} = study.example;
    const length = shots.reduce((sum, shot) => sum + shot[0], 0);
    sources.push({id: selected, title: '原创练习 · ' + title, text: '《' + title + '》 · ' + length + ' 秒\n\n' + script});
  }
  if (project?.script?.text.trim()) sources.unshift({id:'working',title:'工作稿 · ' + project.script.title, text:project.script.text});
  for (const f of sources) version.add(new Option(f.title, f.id));
  version.add(new Option('手动输入', 'custom'));
  if (selected) {
    version.value = sources.some(f => f.id === selected) ? selected : 'custom';
    if (selected !== 'custom' && version.value === 'custom') {
      edit.append(ui.notice('原链接中的剧本版本不存在，请另选版本或手动输入。'));
    }
  }
  const inputs = create('div','pd-row');
  const seconds = create('input');
  seconds.type = 'number';
  seconds.min = 1;
  seconds.step = 'any';
  seconds.placeholder = '自动';
  const ratio = create('select');
  for (const r of ['沿用原稿','16:9','21:9','9:16','4:3','1:1','3:4']) ratio.add(new Option(r));
  const extra = create('textarea','sk-idea');
  extra.rows = 2;
  extra.placeholder = '例如全程一镜到底，特效不得遮住交手。';
  extra.setAttribute('aria-label','补充要求');
  const format = create('select');
  format.add(new Option('分镜表与首帧', 'shots'));
  format.add(new Option('一次直出 Prompt', 'direct'));
  inputs.append(field(ui,'总秒数',seconds),field(ui,'画幅',ratio),field(ui,'交付',format));
  const editBar = create('div','sk-details');
  const count = create('span');
  editBar.append(create('strong','','剧本原文'),count);
  const sourceBar = create('div','pd-row pd-script-mode');
  sourceBar.append(field(ui,'剧本版本',version),field(ui,'拍法',method));
  edit.append(sourceBar,editBar,body,inputs,extra,
    create('p','sk-limit','仅编辑当前副本。复制指令后粘贴到漫剧创作区的 Codex 新会话。'));
  const tabs = create('div','sk-choices');
  const toolbar = create('div','sk-toolbar');
  const output = create('article','sk-article');
  output.tabIndex = 0;
  const description = create('span');
  let active = 0, guide = '', content = '', request = 0, references;
  const copy = copyButton('复制创作指令', () => content, ui);
  const docs = new Map(skill.files.map(f => [f.path,f.text]));
  const documentList = create('select');
  documentList.setAttribute('aria-label','选择创作参考');
  documentList.onchange = () => readGuide(documentList.value);
  const original = copyButton('复制原文',()=>docs.get(guide) || '',ui);
  const instructionTab = button('创作指令','',()=>{guide=''; update(); output.scrollTop=0});
  const guideTab = button('Skill 与参考','',()=>readGuide(modes[active][0]+'/SKILL.md'));
  tabs.append(instructionTab, guideTab);
  toolbar.append(description,copy);
  view.append(tabs,toolbar,output);
  const drafts = new Map();
  function remember() {
    if (!body.disabled) drafts.set(version.value,[body.value,seconds.value,ratio.value]);
    if (!guide) update();
    else count.textContent = Array.from(body.value).length.toLocaleString('zh-CN') + ' 字符';
  }
  function readGuide(path) {
    guide = path;
    update();
    output.scrollTop = 0;
    if (references) return;
    references = readJSON('/api/skills/short-drama-storyboard/references', signal).then(({files})=>{
      for (const f of files) docs.set(f.path,f.text);
      if (guide && !signal.aborted) update();
    }).catch(()=>{
      references = null;
      if (!signal.aborted && guide) toolbar.append(button('重载参考','sk-link',()=>readGuide(guide)));
    });
  }
  function renderDocument() {
    documentList.replaceChildren();
    const folder = modes[active][0] + '/';
    for (const [path,text] of docs) {
      if (!path.startsWith(folder)) continue;
      const title = path.endsWith('/SKILL.md') ? 'Skill 原文' :
        (text.match(/^#+\s+(.+)/m)?.[1] || path.slice(folder.length)).replace(/\s*\([A-Za-z].*$/, '');
      documentList.add(new Option(title,path));
    }
    documentList.value = guide;
    toolbar.replaceChildren(documentList,original);
    const text = docs.get(guide);
    if (!text) return output.replaceChildren(ui.notice('正在读取参考文档…'));
    const base = new URL('/skill-files/' + guide,location.origin);
    renderScriptText(output,text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/,''),documentList.selectedOptions[0].text,false,base.href);
    for (const a of output.querySelectorAll('a[href]')) {
      if (a.getAttribute('href').startsWith('#')) continue;
      const url = new URL(a.href);
      if (url.origin !== location.origin) continue;
      const path = url.pathname.replace(/^\/skill-files\//,'');
      const index = modes.findIndex(([name])=>path.startsWith(name+'/'));
      if (index < 0 || !docs.has(path)) {a.removeAttribute('href');continue;}
      a.removeAttribute('target');
      a.onclick = event=>{
        event.preventDefault();
        guide = path;
        choose(index,true);
      };
    }
  }
  function update() {
    const [slug,,,direction] = modes[active];
    const direct = format.value === 'direct';
    const valid = seconds.validity.valid && body.value.trim() && !body.disabled;
    count.textContent = Array.from(body.value).length.toLocaleString('zh-CN') + ' 字符';
    const settings = [seconds.value ? seconds.value + ' 秒' : '按原稿时长或剧情节奏分配',ratio.value === '沿用原稿' ? '' : ratio.value].filter(Boolean).join('，');
    const instructions = direct && active === 0 ? '按剧情变化决定在哪里切镜，把对白、声音和可见动作逐一落到画面里。' : direction;
    const workflow = active === 0 ? '$wancai-film' : '$wancai-film 和 $wancai-clash';
    const result = direct ?
      '结合 ' + workflow + ' 先在内部排镜，按本片人物选择、可见后果和声画衔接确定拍法。最终只交一条能一次提交的连续视频 Prompt。按时间段写画面与声音，段落属于同一次生成，不拆成独立任务。' :
      '输出 Markdown 分镜表，逐镜列出镜号、起止秒数、景别与机位、运镜、画面起止、动作衔接、声音和单幅首帧提示词。';
    content = [
      '$' + slug + ' ' + (project && version.value !== 'custom' ? '《' + project.name + '》' : '') + settings + '。' + result,
      instructions + ' 保留原稿的角色、场地和结局，逐镜检查方位、动作连续性与总时长。只做文字创作，不提交生成。',
      extra.value.trim(), '以下为原稿。以本次选择的时长、画幅和补充要求为准。', body.value.trim()
    ].filter(Boolean).join('\n\n');
    copy.disabled = !valid;
    instructionTab.setAttribute('aria-pressed',String(!guide));
    guideTab.setAttribute('aria-pressed',String(Boolean(guide)));
    description.textContent = skill.unmatched?.length ? '安装与下载包不一致，请核对本机版本' :
      (active === 0 ? '短剧分镜 · 0.14.1' : '漫剧老李 · 8.2.0 打戏专项版');
    if (guide) return renderDocument();
    if (!toolbar.contains(copy)) toolbar.replaceChildren(description,copy);
    const label = !seconds.validity.valid ? '总秒数应为正数。' : (body.disabled ? '正在读入剧本…' : '请选择剧本或输入素材。');
    output.replaceChildren(create('pre','sk-source',valid ? content : label));
  }
  function choose(i,keepGuide=false) {
    active = i;
    if (guide && !keepGuide) guide = modes[i][0]+'/SKILL.md';
    method.selectedIndex = i;
    const call = '$' + modes[i][0];
    command.replaceChildren(create('code','',call),copyButton('复制调用',call,ui));
    output.scrollTop = 0;
    update();
  }
  method.onchange = () => choose(method.selectedIndex);
  async function readSource() {
    const n = ++request;
    const source = sources.find(s=>s.id===version.value);
    body.disabled = true;
    body.value = '';
    update();
    try {
      let draft = drafts.get(version.value);
      if (!draft) {
        let text = source?.text ?? '';
        if (source?.url) {
          const response = await fetch(source.url,{signal});
          if (!response.ok) throw new Error();
          text = (await response.text()).replace(/^\uFEFF/,'');
        }
        if (signal.aborted || n !== request) return;
        const first = text.slice(0,150);
        const duration = first.match(/(?:^|[^\d.\-~—–至到])(\d+(?:\.\d+)?)\s*(?:秒|s\b)/i)?.[1] || '';
        const aspect = first.match(/\b(16:9|21:9|9:16|4:3|1:1|3:4)\b/)?.[1] || '沿用原稿';
        draft = [text,duration,aspect];
      }
      [body.value,seconds.value,ratio.value] = draft;
      body.disabled = false;
      update();
    } catch {
      if (signal.aborted || n !== request) return;
      output.replaceChildren(ui.notice('未能读入这个版本。'), button('重新读取','pv-button',readSource));
    }
  }
  version.onchange = readSource;
  body.oninput = seconds.oninput = ratio.onchange = remember;
  extra.oninput = format.onchange = update;
  const foot = create('div','sk-foot');
  const upstream = link('drama-skills ↗','https://github.com/zenstory-ai/drama-skills','sk-link');
  const action = link('漫剧老李 ↗','https://github.com/lixiaoxiao9888-create/manju-laoli-skill','sk-link');
  for (const a of [upstream, action]) {a.target='_blank'; a.rel='noopener noreferrer';}
  foot.append(upstream,action,create('span','','5 个 Skill · 48 份参考'));
  view.append(foot);
  layout.append(edit,view);
  host.append(layout);
  choose(0);
  void readSource();
}

const postTasks = {
  check: ['只检查', '只做检查，列出具体时间点、问题和依据，保留原片，不剪辑或生成。', '例如 8 秒附近为什么卡顿？'],
  edit: ['剪辑与节奏', '根据实际动作与声音检查切点，只按下方要求剪辑。', '写下时间点和调整要求'],
  sound: ['声音与配乐', '先听原声并核对分轨，只按下方要求处理声音。', '例如对白时压低配乐，保留脚步声'],
  fps: ['补帧', '按动作选择补帧范围，检查重影，保留原尺寸与声音。', '可补充帧率或指定片段'],
  hd: ['超分', '只提高分辨率，保留原帧率、画幅与声音。', '可补充目标分辨率'],
};

function postPanel(bar, area, project, selected, ui, videosView) {
  const {create, button, copyButton} = ui;
  const version = create('select');
  const task = create('select');
  const note = create('input');
  note.type = 'text';
  note.setAttribute('aria-label','后期要求');
  const cards = new Map();
  const drafts = new Map();
  for (const [id, [name]] of Object.entries(postTasks)) task.add(new Option(name, id));
  const panel = create('section','pd-post');
  panel.setAttribute('aria-label','后期指令');
  const preview = create('details','pd-instruction');
  const content = create('p');
  const copy = copyButton('复制后期指令', () => content.textContent, ui);
  preview.append(create('summary','','查看指令'),content);

  function update() {
    const item = cards.get(version.value);
    const [,action,hint] = postTasks[task.value];
    const needsNote = task.value === 'edit' || task.value === 'sound';
    note.placeholder = hint;
    note.disabled = task.disabled = !item;
    note.required = needsNote;
    copy.disabled = !item || (needsNote && !note.value.trim());
    content.textContent = !item ? '请选择视频版本。' : copy.disabled ? '请先填写具体要求。' : [
      '$manju-video-toolbox 《' + project.name + '》 · ' + item.video.title,
      '项目 ID ' + project.id + '　视频 ID ' + item.video.id,
      action, note.value.trim(),
      task.value === 'check' ? '' : '使用本地工具，保留原版，另存并登记新版。'
    ].filter(Boolean).join('\n');
  }

  function selectVersion(id, syncUrl = true) {
    version.value = id;
    for (const [key, entry] of cards) {
      const current = key === id;
      entry.card.classList.toggle('pd-selected',current);
      entry.pick.textContent = current ? '已选' : '选用';
      entry.pick.setAttribute('aria-pressed',String(current));
    }
    task.value = drafts.get(id)?.task || 'check';
    note.value = drafts.get(id)?.notes.get(task.value) || '';
    if (syncUrl) history.replaceState(history.state,'',
      '#skills/post/' + encodeURIComponent(project.id) + '/' + encodeURIComponent(id));
    area.scrollTop = 0;
    update();
  }

  function decorateCard(card, video) {
    const pick = button('选用','pd-pick',()=>{
      selectVersion(video.id);
      panel.scrollIntoView({block:'nearest'});
      task.focus({preventScroll:true});
    });
    pick.setAttribute('aria-label','选作后期 · ' + video.title);
    pick.setAttribute('aria-pressed','false');
    card.classList.add('pd-version-card');
    card.append(pick);
    cards.set(video.id,{card, pick, video});
    version.add(new Option(video.title,video.id));
  }
  // A diagnostic comment about a cut must not silently become an instruction to edit.
  function remember() {
    const draft = drafts.get(version.value) || {task:'check',notes:new Map()};
    if (draft.task !== task.value) note.value = draft.notes.get(task.value) || '';
    draft.task = task.value;
    draft.notes.set(task.value, note.value);
    drafts.set(version.value,draft);
    update();
  }
  task.onchange = note.oninput = remember;
  version.onchange = () => selectVersion(version.value);
  bar.classList.add('pd-post-bar');
  bar.insertBefore(field(ui,'视频版本',version),bar.children[1]);
  panel.append(field(ui,'后期任务',task),note,copy,preview);
  const videos = videosView(project,null,()=>update(),decorateCard);
  area.append(panel,videos);
  if (selected && !cards.has(selected)) {
    const missing = new Option('原视频不可用，请重新选择','');
    missing.disabled = true;
    version.add(missing,0);
    selectVersion('',false);
  } else selectVersion(selected || project.videos[0].id,false);
}

export async function productionDesk(host, skill, projectId, selected, signal, ui, command) {
  const {create,link,notice,route} = ui;
  const post = skill.id === 'manju-video-toolbox';
  const video = post || skill.id === 'rea-video';
  const picker = create('select');
  const bar = create('div','pd-projects');
  const loading = notice('正在读取项目…');
  host.append(loading);
  try {
    const {projects} = await readProject(null, signal);
    const options = projects.filter(p=>p.id === projectId || (video ? p.videoCount : p.scriptCount));
    for(const p of options) picker.add(new Option(p.name,p.id));
    if (!video) picker.add(new Option('自由创作','custom'));
    if (projectId) {
      if (Array.from(picker.options).some(p=>p.value===projectId)) picker.value = projectId;
      else {
        const missing = new Option('项目不存在，请重新选择','');
        missing.disabled = true;
        picker.add(missing,0);
        picker.value = '';
      }
    }
    picker.disabled = !picker.options.length;
    picker.onchange = ()=>{location.hash='skills/'+(post?'post':skill.id)+'/'+encodeURIComponent(picker.value)};
    const project = picker.value && picker.value !== 'custom' ? await readProject(picker.value, signal) : null;
    if(signal.aborted) return;
    bar.append(field(ui,'项目',picker));
    if(project) {
      bar.append(link('查看项目 ›',route(project.id, video ? 'videos' : 'script'),'sk-link'));
      ui.scopeProject?.(project.id);
    }
    if (!post) bar.append(create('span','pd-scope', video ? '本机反拆' : '文字创作'));
    host.append(bar);
    if (!video) {
      let study;
      if (projectId === 'custom' && selected?.startsWith('fight-')) {
        const {studies} = await import('./fight-cases.js');
        if (signal.aborted) return;
        study = studies.find(entry => 'fight-' + entry.id === selected);
        if (study) bar.append(link('返回打戏案例 ›', '#experience/fights/' + study.id, 'sk-link'));
      }
      return directionPanel(host,skill,project,selected,signal,ui,command,study);
    }
    const {videosView} = await import('./project-videos.js');
    if (signal.aborted) return;
    const area = create('section','pd-videos');
    if (!post) area.append(create('p','sk-take','点「反拆分镜」在本机识别切点。点任一首帧从该镜播放，原片和正式分镜保持不变。'),
      create('p','sk-limit','识别结果按原片缓存。闪白、甩镜和大面积特效可能误判切点，请对照原片复核。'));
    if (post && project?.videos.length) postPanel(bar, area, project, selected, ui, videosView.bind(null, signal));
    else if (project?.videos.length) area.append(videosView(signal, project));
    else area.append(notice(project ? '这个项目还没有已入库的视频。' :
      (options.length ? '请选择要查看的项目。' : '还没有已入库的视频。')));
    host.append(area);
  } catch {
    if(!signal.aborted) loading.replaceWith(notice('项目读取失败，请刷新重试。'));
  } finally {
    loading.remove();
  }
}
