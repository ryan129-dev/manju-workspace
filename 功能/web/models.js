import {readJSON} from './workbench-api.js';
import {catalog, checked, platforms, media, tasks, searchModels, seconds, samplesFor} from './model-catalog.js';
import {showSpecs} from './model-specs.js';

const states = {verified:'已实测', limited:'有限制', pending:'待核实'};
const address = key => '#models/' + key;

async function writeNote(url, signal, method, payload) {
  const r = await fetch(url, {method, signal, headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)});
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || '读取本地记录失败');
  return data;
}

function download(items, task) {
  const records = items.map(({supported,samples,...m}) => ({...m, supported:[...supported],
    samples:samplesFor({samples},task).map(({thumb,...info})=>info)}));
  const file = {checked, task, records};
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(file,null,2)], {type:'application/json'}));
  a.download = '模型能力-' + items.length + '项.json';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}

function samplesView(host,m,ui) {
  const {create,link,button,notice} = ui;
  if (!m.samples.length) return host.append(notice('当前条件下没有匹配的模型直出。试片入库并登记实际模型和提交参数后，会在这里出现。'));
  const filters = create('div','mc-methods'), grid = create('div','mc-samples');
  const cases = [...m.samples].sort((a,b)=>Number(!!b.measured?.billedSeconds)-Number(!!a.measured?.billedSeconds) ||
    (b.measured?.billedSeconds || 0)-(a.measured?.billedSeconds || 0));
  const buttons = [];
  function select(filter) {
    for (const [key,b] of buttons) b.setAttribute('aria-pressed',String(key===filter));
    grid.replaceChildren();
    for (const sample of cases) {
      if (filter && sample.task !== filter) continue;
      const s = sample.measured;
      const a = link('', '#prompts/' + sample.ref, 'mc-sample');
      if (sample.thumb) {
        const img = create('img'); img.src=sample.thumb; img.alt=''; img.loading='lazy'; a.append(img);
      }
      const body = create('div');
      const inputs = sample.task === 'mixed' ? sample.images+' 张图 + '+sample.videos+' 段视频' : tasks.video[sample.task] || '输入待核';
      const fields = [inputs, sample.task !== 'mixed' && sample.refs && sample.refs+' 份素材',
        sample.duration && sample.duration+' 秒',sample.resolution,sample.ratio,
        sample.audio == null ? '' : sample.audio ? '请求有声' : '请求无声'];
      body.append(create('b','',sample.title),create('p','',fields.filter(Boolean).join(' · ')));
      if (s) {
        body.append(create('p','mc-muted',['实测 '+s.width+' × '+s.height,s.fps && s.fps+' fps',
          s.audioTracks != null && s.audioTracks+' 条音轨'].filter(Boolean).join(' · ')));
        if (s.cost != null) {
          const parts = ['回执 cost '+s.cost];
          if (s.billedSeconds != null) parts.push('输入 '+s.inputSeconds+' + 输出 '+s.outputSeconds+' = '+s.billedSeconds+' 计费秒');
          if (s.usageResolution) parts.push('回执 '+s.usageResolution);
          const bill = create('p','mc-receipt',parts.join(' · '));
          bill.title = s.source ? sample.project + ' / 制作 / ' + s.source : '';
          body.append(bill);
        }
      }
      a.append(body,create('span','mc-open','›')); grid.append(a);
    }
  }
  for (const key of new Set(['',...cases.map(s=>s.task)])) {
    const b = button(tasks.video[key] || '全部原片','mc-method',()=>select(key));
    buttons.push([key,b]); filters.append(b);
  }
  if (m.cost) host.append(create('p','mc-highlight',m.cost));
  const hint = cases.some(s=>s.measured?.cost != null) ? '回执未注币种，历史 cost 仅供对照。' : '';
  host.append(create('p','mc-muted', hint+'点击原片可看视频、参考顺序和提交原文。'),filters,grid);
  select('');
}

export async function showModels(root,signal,ui) {
  const {create,link,button,notice,heading} = ui;
  const [records, saved] = await Promise.all([
    readJSON('/api/video-prompts', signal).catch(()=>null), readJSON('/api/model-notes', signal).catch(()=>null),
  ]);
  if (signal.aborted) return;
  const items = catalog(records?.videos || [],saved?.notes || []);
  let current, visible = [], page = 'spec', type = 'video';
  document.title = '模型能力 · 漫剧创作台';
  root.classList.add('mc');
  const header = heading('模型能力', '目录核对于 ' + checked);
  const exportBtn = button('导出筛选结果','pv-button',()=>download(visible,task.value));
  header.append(exportBtn);
  const bar = create('div','mc-filters'), types = create('div','mc-types');
  const query = create('input'); query.type = 'search'; query.placeholder = '搜模型、作品或笔记';
  query.setAttribute('aria-label',query.placeholder);
  function selector(label, values) {
    const el = create('select'); el.setAttribute('aria-label',label);
    for (const [key,title] of Object.entries(values)) el.add(new Option(title,key));
    return el;
  }
  const platform = selector('平台',{});
  const task = selector('生成方式',{});
  const only = create('label','mc-only'), used = create('input'); used.type='checkbox'; only.append(used,'有原片');
  for (const [k,title] of Object.entries(media)) {
    const b = button(title+' '+items.filter(m=>m.type===k).length,'',()=>{
      if (type===k) return;
      init(k); filter();
    });
    b.dataset.type=k; types.append(b);
  }
  bar.append(types,query,platform,task,only);
  const layout = create('div','mc-layout'), sidebar = create('aside','mc-side');
  const count = create('div','mc-caption'), list = create('nav','mc-list');
  list.setAttribute('aria-label','模型列表');
  const picker = selector('查看模型',{}); picker.className='mc-picker';
  picker.addEventListener('change',()=>{ location.hash = address(picker.value); });
  const main = create('article','mc-main');
  sidebar.append(count,list,picker); layout.append(sidebar,main); root.replaceChildren(header,bar);
  if (!saved) root.append(notice('笔记服务暂不可用，仍可查阅目录。请确认工作台服务已更新。'));
  if (!records || records.unavailable?.length) root.append(notice('部分项目暂时无法读取，原片统计可能不全。'));
  root.append(layout);
  const drafts = new Map();

  function init(kind) {
    type=kind; query.value=''; used.checked=false;
    platform.replaceChildren(new Option('全部平台',''));
    for (const [key,name] of Object.entries(platforms)) {
      if (items.some(m=>m.platform===key && m.type===kind)) platform.add(new Option(name,key));
    }
    platform.hidden=platform.options.length<=2;
    for (const b of types.children) b.setAttribute('aria-pressed',String(b.dataset.type === type));
    task.replaceChildren(new Option('全部方式',''));
    for (const [k,title] of Object.entries(tasks[type])) task.add(new Option(title,k));
    only.hidden=type!=='video'; task.hidden=task.options.length<=2;
  }
  function results() {
    return searchModels(items,{type,platform:platform.value,task:task.value,used:used.checked,query:query.value.trim()});
  }
  function populate() {
    const total = visible.reduce((sum,m)=>sum+samplesFor(m,task.value).length,0);
    count.textContent = visible.length+' 个条目'+(type==='video' ? '　·　'+total+' 条直出' : '');
    exportBtn.disabled = !visible.length;
    list.replaceChildren(); picker.replaceChildren(); picker.disabled = !visible.length;
    for (const m of visible) {
      const a = link('',address(m.key),'mc-entry');
      if (m===current) a.setAttribute('aria-current','page');
      const hint = create('span','mc-hint',platforms[m.platform]);
      const n = samplesFor(m,task.value).length;
      if (n) hint.append(create('em','',n+' 条原片'));
      if (m.notes.length) hint.append(create('em','mc-dot',m.notes.length+' 笔记'));
      a.append(create('strong','',m.name),hint); a.title = m.id;
      list.append(a);
      picker.add(new Option(m.name + ' · '+platforms[m.platform]+(n?' · '+n+' 条原片':''),m.key));
    }
    if (current) picker.value=current.key;
  }
  function filter() {
    visible=results();
    if (!visible.includes(current)) current=visible[0];
    if (current) history.replaceState(null,'',address(current.key));
    page='spec'; populate(); draw();
  }
  query.addEventListener('input',filter);
  for (const el of [platform,task,used]) el.addEventListener('change',filter);

  function notesView(host,m) {
    if (!saved) return host.append(notice('尚未连接笔记服务。'));
    const form=create('form','mc-note-form');
    const draft=drafts.get(m.key) || {id:crypto.randomUUID(),status:'pending',text:'',source:''};
    const status = selector('核实状态',states); status.value=draft.status;
    const source=create('input'); source.maxLength=120; source.value=draft.source;
    source.placeholder='来源，如片名和版本（选填）'; source.setAttribute('aria-label','来源');
    const input=create('textarea'); input.value=draft.text; input.required=true; input.rows=3; input.maxLength=500;
    input.placeholder='记录输入组合、实测表现或限制，例如哪些音效和音乐混在了一起。';
    input.setAttribute('aria-label','实测内容');
    const commit=create('button','pv-button mc-primary','保存笔记'); commit.type='submit';
    const msg=create('span','mc-muted','保存在本机工作区，请勿填写凭据、链接或完整回执。');
    msg.setAttribute('role','status');
    const line=create('div','mc-form-line'); line.append(status,source);
    const tail=create('div','mc-form-line'); tail.append(msg,commit);
    form.append(line,input,tail); host.append(form);
    form.addEventListener('input',()=>{
      Object.assign(draft,{text:input.value,status:status.value,source:source.value});
      drafts.set(m.key,draft);
    });
    function refresh() {
      if (signal.aborted) return;
      visible=results();
      if (current && !visible.includes(current)) { query.value=''; visible=results(); }
      populate();
      if (current===m && page==='notes') draw();
    }
    form.addEventListener('submit',async event=>{
      event.preventDefault();
      if (commit.disabled || !input.value.trim()) return;
      commit.disabled=true;
      const payload={model:m.key,text:input.value.trim(),source:source.value.trim(),status:status.value};
      try {
        const {note} = await writeNote('/api/model-notes/'+draft.id,signal,'PUT',payload);
        if (!m.notes.some(n=>n.id===note.id)) m.notes.unshift(note);
        drafts.delete(m.key); refresh();
      } catch (e) {msg.textContent=e.message;commit.disabled=false;}
    });
    if (!m.notes.length) host.append(create('p','mc-muted','尚无笔记。个人观察单独保存，不会改变平台参数或原始提交记录。'));
    for (const note of m.notes) {
      const row=create('div','mc-note');
      const date=new Date(note.createdAt).toLocaleDateString('zh-CN');
      const top=create('div','mc-form-line');
      const remove=button('删除','mc-remove',async()=>{
        if (!confirm('删除这条模型笔记？')) return;
        remove.disabled=true;
        try {
          await writeNote('/api/model-notes/'+note.id,signal,'POST',{});
          m.notes=m.notes.filter(n=>n.id!==note.id); refresh();
        } catch(e) {msg.textContent=e.message;remove.disabled=false;}
      });
      top.append(create('b','',states[note.status]),create('span','mc-muted',[date,note.source].filter(Boolean).join(' · ')),remove);
      row.append(top,create('p','',note.text)); host.append(row);
    }
  }
  function draw() {
    main.replaceChildren(); main.scrollTop=0;
    const m=current;
    if (!m) {
      main.append(notice('没有符合这些条件的模型。未列明的能力仍需核实。'),
        button('清空筛选','pv-button pl-empty-action',()=>{init(type);filter();}));
      return;
    }
    const banner=create('header','mc-banner');
    const label=create('div');
    const overline=create('div','mc-brand',platforms[m.platform]+'　/　'+media[type]);
    label.append(overline,create('h2','',m.name),create('code','',m.id));
    const add=button('＋ 记一条','pv-button mc-primary',()=>{
      page='notes';draw();main.querySelector('textarea')?.focus();
    });
    add.disabled=!saved;banner.append(label,add);main.append(banner);
    const tabs=create('div','mc-tabs');
    const samples = samplesFor(m,task.value);
    const names = {spec:'能力与限制',...(type==='video'?{samples:'原片实测 '+samples.length}:{}),notes:'使用笔记 '+m.notes.length};
    for (const [key,name] of Object.entries(names)) {
      const control=button(name,'',()=>{page=key;draw();});
      control.setAttribute('aria-pressed',String(key===page));tabs.append(control);
    }
    main.append(tabs);
    if (page==='notes') return notesView(main,m);
    if (page==='samples') return samplesView(main,{...m,samples},ui);
    if (m.summary) main.append(create('p','mc-summary',m.summary));
    if (samples.length) {
      const feat=create('button','mc-feature'); feat.type='button';
      const detail=create('span');
      const unique=k=>[...new Set(samples.map(s=>s[k]).filter(Boolean))];
      detail.append(create('b','','已出片　'+unique('task').map(t=>tasks.video[t]).join(' · ')),
        create('small','',[seconds(unique('duration')),unique('resolution').join(' / '),'查看原片 ›'].filter(Boolean).join('　')));
      const ref=samples.find(s=>s.project.includes('雾林')) || samples.find(s=>s.task==='mixed' && s.duration===35) || samples[0];
      if (ref.thumb) { const img=create('img'); img.src=ref.thumb; img.alt=''; feat.append(img); }
      feat.append(detail);feat.addEventListener('click',()=>{page='samples';draw();});main.append(feat);
      if (m.cost) main.append(create('p','mc-cost',m.cost));
    }
    showSpecs(main,m,task.value,ui);
  }
  function select(key) {
    const item=items.find(m=>m.key===key);
    if (!key || !item || item.type!==type || !results().includes(item)) init(item?.type || 'video');
    visible=results(); current=item || visible[0]; page='spec';
    const top=list.scrollTop;
    populate(); list.scrollTop=top;
    const tag = list.querySelector('[aria-current]');
    if (tag && (tag.offsetTop<top || tag.offsetTop+tag.offsetHeight>top+list.clientHeight))
      list.scrollTop=tag.offsetTop;
    draw();
  }
  init('video');
  return {select};
}
