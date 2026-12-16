import {readJSON} from './workbench-api.js';
import {videosView} from './project-videos.js';
import {pickCharacter} from './remix-gallery.js';
import {openImageViewer} from './image-viewer.js';
import {compareAtPlayer} from './remix-compare.js';
import {lessons as filmReviews} from './experience-notes.js';
/* The URL identifies a draft and a step. Media and job state belong to the server. */
const base = '/api/remix';
const stages = [['source','原片分析'],['design','角色、场景与声音'],['plan','生成参数'],['results','审片与后期'],['learn','提炼经验']];
const labels = {analyzing:'正在分析',needsSource:'待补原片',ready:'编辑中',preparing:'正在准备',prepared:'待确认',submitting:'正在提交',tracking:'制作中',interrupted:'待核单',completed:'已出片',failed:'生成失败'};
const busy = ['analyzing','preparing','submitting','tracking'];
const bamboo = 'case-p-966503bc989a42c2999a';
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const sec = n => Number(Number(n).toFixed(2))+' 秒';
const stamp = value => {
  const units=Math.round(Number(value)*100);
  return String(Math.floor(units/6000)).padStart(2,'0')+':'+((units%6000)/100).toFixed(2).padStart(5,'0');
};
const opts = (items,value) => items.map(div => {
  const [key,label] = Array.isArray(div) ? div : [div,div];
  return '<option value="'+esc(key)+'" '+(key===value?'selected':'')+'>'+esc(label)+'</option>';
}).join('');
const msg = (v,cls='') => '<p class="rx-callout '+cls+'">'+esc(v)+'</p>';
const movie = (url,poster='') => '<video playsinline controls preload="metadata" src="'+esc(url)+'" '+(poster?'poster="'+esc(poster)+'"':'')+'></video>';
const btn = (text,action,cls='') => '<button type="button" data-do="'+action+'" class="rx-btn '+cls+'">'+esc(text)+'</button>';
const noteCards = [
  {time:1.79,title:'换位后再认一次人',observation:'蓝光翻身时，直出把黑发错换成了白发。修订版借用了后段的同角色镜头，裁切后画质稍软。',method:'写明每人的首次动作和独有标记。交错、闪光和遮挡前后都核对发型、衣色与运动轨迹。',scope:'双人同框、高速换位或光效遮脸。',limit:'只按画面左右标记，反打时容易串角。'},
  {time:16.25,title:'让特效跟着角色走',observation:'莲心在模型直出中出现黑发。后期接入白发反应近景，原片的连续俯推因此缩短。',method:'分别写清谁引出效果、谁受到影响、特效散去后谁留在原地。',scope:'多角色分别控制不同视觉效果。',limit:'局部插镜可以修正人物归属，也可能打断连续运镜。'},
  {time:26,title:'区分实景与短暂幻境',observation:'慢镜中花海过早退回竹林，修订版叠入本片花海与落瓣，局部仍见竹影。',method:'先定同一场地的地标和光向，再标出幻境进入、保持和退出的动作节点。',scope:'同一场地出现暂时的环境变化。',limit:'持续变景需要独立场景参考。单张空镜不足以确定持续时间。'},
];
const caseNotes = {
  [bamboo]:noteCards,
  'case-p-7a189e1ced28d1c573d9':[
    {time:.71,title:'需要逐句复现的旁白单独核对',observation:'《雪关》V1 的服装和风中衣袖保留了，开头两句旁白却缺失。12.12 秒能听到生成的人声。',method:'对关键台词标出人物、原句和入点。试听时逐句比对，缺失处预留后期补录的空间。',scope:'对白或旁白承担剧情信息的复刻。',limit:'整条音轨有声音，无法证明每一句都已生成。'}
  ],
  'case-p-6332bc7a8d8aef869fd8':[
    {time:2.5,title:'配乐里也可能混入人声',observation:'《万相焚墟》银发特写处的生成配乐出现了短暂的女声哼唱。',method:'纯器乐段落写明不含演唱、哼鸣或和声，验收时单独听这一段。',scope:'希望依靠器乐和环境声留出空间的镜头。',limit:'这条提示写法仍待换题验证，合成音轨里的人声不一定能单独去除。'}
  ],
};
const libraryNotes=Object.values(caseNotes).flat();
async function write(url,body,method = 'POST') {
  const options={method,cache:'no-store'};
  if (body instanceof File) {
    options.headers={'Content-Type':'application/octet-stream'};
    options.body=body;
  } else if (body) {
    options.headers={'Content-Type':'application/json'};
    options.body=JSON.stringify(body);
    if(method==='PUT' && new Blob([options.body]).size<60000)options.keepalive=true;
  }
  const r=await fetch(url,options);
  const data=await r.json();
  if (!r.ok) throw new Error(data.error || '请求失败，请重试');
  return data;
}
function pickFile(accept) {
  const input=document.createElement('input');
  input.type='file';
  input.accept=accept;
  return new Promise(resolve=>{
    input.onchange=()=>resolve(input.files[0]);
    input.oncancel=()=>resolve(null);
    input.click();
  });
}
function recipe(item,controls='') {
  return `<article class="rx-recipe"><div class="rx-line"><b>${esc(item.title)}</b>${controls}</div>
    <p>${esc(item.method)}</p><div class="rx-muted">适用　${esc(item.scope)}</div>
    <div class="rx-muted">局限　${esc(item.limit)}</div><details><summary>查看依据</summary>
    <p>${esc(item.observation)}</p></details></article>`;
}
function savedLesson(n, index, apply=false) {
  const e=n.evidence;
  return recipe(n,`<div class="rx-line"><a href="#remix/${esc(e.flowId)}/results/${esc(e.videoId)}~${Number(e.second)}">${esc(e.title)} · ${stamp(e.second)} ↗</a>
    ${n.kind==='skill'?`<a href="${base}/lessons/${esc(n.id)}/download">下载 Skill ↓</a>`:''}
    ${apply?btn('用到本版','use-'+index):''}</div>`);
}

export async function showRemix(body, target, signal) {
  document.title='视频复刻 · 漫剧创作台';
  body.classList.add('rx');
  const $=s=>body.querySelector(s), all=s=>Array.from(body.querySelectorAll(s));
  // The last draft save can outlive a page. Its status requests cannot.
  const request = (path, body, method) => body ? write(path, body, method) : readJSON(path, signal);
  const flow=target.flow||'', url=base+'/'+flow;
  const route=step=>'#remix/'+flow+'/'+step;
  const media=key=>url+'/media/'+encodeURIComponent(key);
  const here=()=>!signal.aborted && body.isConnected;
  let d, c, locked, errorTimer, interval, saveTimer, saving=Promise.resolve(), dirty=0, saved=0;
  const step=stages.some(([k])=>k===target.step)?target.step:'source';
  const showError=err=>{
    if(!here()) return;
    const box=$('.rx-error');
    if(!box) return;
    box.hidden=false;
    box.textContent=err.message || String(err);
    clearTimeout(errorTimer);
    errorTimer=setTimeout(()=>{box.hidden=true;},9000);
  };
  const act=(selector,fn)=>{
    const el=$(selector);
    if(!el)return;
    el.onclick=async e=>{
      e.preventDefault();
      if (el.disabled) return;
      el.disabled=true;
      try{await fn(e,el);}catch(err){showError(err);}
      finally{el.disabled=false;}
    };
  };
  const on=(key,fn)=>act('[data-do="'+key+'"]',fn);
  const start=async (data,file)=>{
    const res=file?await request(base+'/upload?title='+encodeURIComponent(data.title||''),file):await request(base,data);
    if(here()) location.hash='#remix/'+res.id+'/source';
  };
  const back='<a class="pl-back" href="#skills/remix">‹ 复刻</a>　<a class="pl-back" href="#remix">原表演与历史记录</a>';
  const error='<div role="alert" class="rx-error" hidden></div>';
  signal.addEventListener('abort',()=>{
    clearTimeout(interval);
    clearTimeout(errorTimer);
    clearTimeout(saveTimer);
    all('video').forEach(v=>v.pause());
    if(dirty>saved) void flush().catch(()=>{});
  },{once:true});
  window.addEventListener('pagehide',()=>{
    if(dirty>saved)void flush().catch(()=>{});
  },{signal});
  if (!flow) {
    const [data,lessons]=await Promise.all([request(base),request(base+'/lessons')]);
    if (!here()) return;
    body.innerHTML=error+`
      <a class="pl-back" href="#skills/remix">‹ 返回复刻 · 借鉴技法</a>
      <header class="pl-heading"><h1>保留原表演</h1><a class="rx-plain" href="#remix/lessons">复刻经验与 Skill 草稿　${lessons.items.length} ›</a></header>
      <section class="rx-import">
        <div class="rx-line"><h2>从一条原片开始</h2><span class="rx-muted">本机分析 · 不提交生成</span></div>
        <form class="rx-line"><input type="text" id="rx-link" aria-label="视频链接" placeholder="粘贴抖音分享链接、收藏页链接或视频直链" required maxlength="4096">
        <button class="rx-btn primary">分析原片</button><span class="rx-muted">或</span>${btn('上传视频','upload')}</form>
        <p class="rx-muted">此流程在确认生成时会上传无声参考片并沿用原表演。只借鉴运镜、打斗和特效请用<a href="#skills/remix">「借鉴技法」</a>。支持 MP4 / MOV，最长 3 分钟、512 MB。</p>
      </section>
      ${data.drafts.length?`<div class="rx-section"><h2>继续制作</h2><span>${data.drafts.length} 个流程</span></div><div class="rx-drafts">${data.drafts.map(item=>
        `<a href="#remix/${item.id}/${['completed','tracking','interrupted','submitting'].includes(item.state)?'results':item.state==='prepared'?'plan':'source'}">
        <b>${esc(item.title)}</b><span>${item.duration?item.duration+' 秒 · ':''}${item.runs} 版</span><span>${new Date(item.updated*1000).toLocaleString('zh-CN')}</span><em>${esc(labels[item.state])}　›</em></a>`).join('')}</div>`:''}
      ${data.cases.length?`<div class="rx-section"><h2>复刻案例</h2><span>按原始记录回看输入、直出和后期</span></div>
        <div class="rx-cases">${data.cases.map(row=>`<a class="rx-case" href="#remix/${row.id}/source">
        <div><img src="${esc(row.cover)}" alt=""><time>${row.duration} 秒</time></div>
        <h3>${esc(row.title)}<span>↗</span></h3><p>${row.cast} 个角色　${row.scenes} 个场景　${row.beats} 段节拍</p></a>`).join('')}</div>`:''}
      ${data.cases.some(row=>row.id===bamboo)?`<div class="rx-section"><h2>从实片学到什么</h2><span>《竹林·一念花海》修订记录</span></div>
        <div class="rx-tips">${noteCards.map(n=>`<a href="#remix/${bamboo}/results/~${n.time}"><span>${stamp(n.time)}　↗</span><b>${n.title}</b><p>${n.observation}</p></a>`).join('')}</div>`:''}`;
    $('form').onsubmit=async e=>{
      e.preventDefault();
      const b=$('form button.primary');
      if(b.disabled)return;
      b.disabled=true;
      try {await start({link:$('#rx-link').value});}catch(err){showError(err);b.disabled=false;}
    };
    on('upload',async ()=>{
      const f=await pickFile('video/mp4,video/quicktime,.mov');
      if(f) await start({title:f.name.replace(/\.[^.]+$/,'').slice(0,30)},f);
    });
    return;
  }
  if(flow==='lessons'){
    const [data,library]=await Promise.all([request(base+'/lessons'),request(base)]);
    const available=new Set(library.cases.map(row=>row.id));
    const reviews=filmReviews.filter(n=>n.remix && library.drafts.some(d=>d.id===n.remix.flow));
    if(!here())return;
    const list=data.items.filter(item=>!target.step||target.step===item.kind);
    body.innerHTML=back+`<header class="pl-heading"><h1>复刻经验与 Skill</h1></header>
      <nav class="pl-tabs">${[['','全部'],['experience','经验'],['skill','Skill 草稿']].map(([k,l])=>`<a href="#remix/lessons${k?'/'+k:''}" ${(target.step||'')===k?'aria-current="page"':''}>${l}</a>`).join('')}</nav>
      ${list.map((item,i)=>savedLesson(item,i)).join('')||msg('还没有保存的个人记录。在审片页选好满意的版本和时间点，就能把做法、证据与局限保存在这里。')}
      ${target.step==='skill'?'':'<div class="rx-section"><h2>实片复盘</h2><span>做法供试用 · 未计入个人验收</span></div>'+
        reviews.map(n=>`<article class="rx-recipe"><div class="rx-line"><b>${esc(n.film)} · ${esc(n.topic)}</b><a href="#experience/${esc(n.id)}">对照看片 ↗</a></div><p>${esc(n.takeaway)}</p></article>`).join('')+
        Object.entries(caseNotes).filter(([k])=>available.has(k)).map(([key,notes])=>notes.map(n=>recipe(n,'<a href="#remix/'+key+'/results/~'+n.time+'">回看 '+stamp(n.time)+' ↗</a>')).join('')).join('')}
      <p class="rx-muted">保存在本机。下载的 Skill 草稿需经换题验证，已有 Skill 保持原样。</p>`;
    return;
  }
  if(!/^(case-p-[a-f0-9]{20}|[a-f0-9]{32})$/.test(flow)) throw new Error('复刻编号无效');
  async function flush() {
    clearTimeout(saveTimer);
    if (dirty<=saved) return saving;
    const version=dirty, config=structuredClone(c);
    saving=saving.catch(()=>{}).then(async()=>{
      if (saved>=version)return;
      const r=await request(url+'/config',{config,revision:d.revision},'PUT');
      Object.assign(d,r);
      saved=version;
      if(here()&&$('.rx-save')) $('.rx-save').textContent=dirty===saved?'已保存':'保存中…';
    }).catch(e=>{
      if (here()&&$('.rx-save')) $('.rx-save').textContent='保存失败 · 点此重试';
      throw e;
    });
    return saving;
  }
  function mark() {
    dirty++;
    if($('.rx-save'))$('.rx-save').textContent='保存中…';
    clearTimeout(saveTimer);
    saveTimer=setTimeout(()=>flush().catch(showError),450);
  }
  async function go(next) {
    await flush();
    if(here())location.hash=route(next);
  }
  async function redraw(){
    await flush();
    if (here())await render();
  }
  function schedule(){
    clearTimeout(interval);
    interval=setTimeout(()=>render().catch(e=>{showError(e);if(here())schedule();}),2100);
  }
  async function render(){
    const data=await request(url);
    if(!here())return;
    d=data; c=d.config;
    locked=!!d.archived||busy.includes(d.state)||d.state==='interrupted';
    const progress=busy.includes(d.state);
    const ready=Boolean(c);
    document.title=d.title+' · 视频复刻';
    body.innerHTML=error+back+`<header class="rx-head"><h1>${esc(d.title)}</h1>
      <span class="rx-state">${d.archived?'历史案例':esc(labels[d.state])}</span>
      ${d.archived?btn('用原片开新版','fork','primary'):ready&&!locked?btn('已保存','save','rx-save'):''}</header>
      <nav class="rx-steps">${stages.map(([key,label],i)=>`<button type="button" data-do="nav-${key}" ${!ready||progress?'disabled':''} ${step===key?'aria-current="step"':''}><span>0${i+1}</span>${label}</button>`).join('')}</nav>
      <div id="rx-content"></div>`;
    stages.forEach(([key])=>on('nav-'+key,()=>go(key)));
    on('save',flush);
    on('fork',()=>start({link:d.link}));
    const panel=$('#rx-content');
    if(progress||!ready||d.state==='interrupted'||(d.state==='failed'&&step==='results')){
      const receipt=d.runs.at(-1)?.receipt;
      panel.innerHTML=`<section class="rx-panel rx-wait">${progress?'<progress></progress>':''}<h2>${esc(labels[d.state])}</h2>
       <p>${esc(d.message)}</p>
       ${d.state==='needsSource'&&d.pendingLink?`<a href="${esc(d.pendingLink)}" target="_blank" rel="noreferrer">打开原作品 ↗</a><small>确认是该作品的原片后补传。下次粘贴同一链接可复用本地副本。</small>`:''}${receipt?.requestId?'<code>核单编号　'+esc(receipt.id||receipt.requestId)+'</code>':''}
       ${d.state==='needsSource'?btn('补传本地原片','attach','primary'):d.state==='interrupted'?btn('续查原单','resume'):progress?'<p class="rx-muted">可以离开页面，进度将保存在这条流程中。</p>':btn('检查参数','plan')}
       </section>`;
      on('attach',async()=>{const f=await pickFile('video/mp4,video/quicktime,.mov');if(f){await request(url+'/source',f);await redraw();}});
      on('resume',async()=>{await request(url+'/resume',{revision:d.revision});await redraw();});
      on('plan',()=>go('plan'));
      if(progress)schedule();
      return;
    }

    $('.rx-steps [aria-current]')?.scrollIntoView({block:'nearest',inline:'nearest'});
    if(step==='source')source(panel);
    if(step==='design')await design(panel);
    if(step==='plan')await plan(panel);
    if(step==='results'||step==='learn')await results(panel);
  }
  function jump(video,t){
    video.currentTime=Number(t);
    video.pause();
  }
  function source(p){
    const a=d.analysis, audio=a.audio;
    const details=[['角色',c.cast.length+' 人'],['场景',c.scenes.length+' 处'],['画面节拍',c.timeline.length+' 段'],['原片时长',sec(a.duration)]];
    p.innerHTML=`<div class="rx-split"><div>
      ${movie(media('preview'))}
      <div class="rx-section"><span>${a.width} × ${a.height}　·　${a.sourceAudioAvailable===false?'无声参考片':a.hasAudio?'原片有声':'无音轨'}</span>
      ${d.link?`<a href="${esc(d.link)}" target="_blank" rel="noreferrer">查看原作品 ↗</a>`:''}</div>
      </div><div class="rx-summary"><div class="rx-metrics">${details.map(([k,v])=>'<div><small>'+k+'</small><b>'+v+'</b></div>').join('')}</div>
      <p class="rx-muted">${esc(a.method)}</p>
      <h3>人物与空间</h3><p>${esc(c.cast.map(s=>s.name).join('、')||'未确认角色，可手动增加或沿用原片')}　·　${esc(c.scenes.map(s=>s.name).join('、')||'沿用原场景')}</p>
      <h3>声音建议</h3><p>${esc(audio.voiceAdvice)} ${esc(audio.bgmAdvice)}</p>
      <details><summary>分析依据与待核项</summary><p>${esc(audio.evidence)}</p>
      ${(a.notes||[]).map(v=>'<p>'+esc(v)+'</p>').join('')}</details>
      ${a.duration>45?msg('原片超过 45 秒。本版先选前 45 秒，可在生成参数里更改。'):''}
      ${btn(d.archived?'查看选角和场景　→':'核对角色、场景和声音　→','next','primary')}</div></div>
      <div class="rx-section"><h2>原片时间线</h2><span>点击时间定位播放　·　${d.archived?'本版节拍稿':'可在下一步修订'}</span></div>
      <div class="rx-timeline">${c.timeline.map((row,i)=>`<button data-do="seek-${i}">
       ${a.timeline?.[i]?.frame?`<img loading="lazy" src="${media(a.timeline[i].frame)}/thumb" alt="">`:''}
       <time>${stamp(row.start)}</time><span>${esc(row.text||'待补充表演与运镜')}</span></button>`).join('')}</div>`;
    c.timeline.forEach((row,i)=>on('seek-'+i,()=>{jump($('video'),row.start);$('video').scrollIntoView({block:'nearest'});}));
    on('next',()=>go('design'));
  }
  const field=(name,title,options={})=>{
    const value=name.split('.').reduce((o,k)=>o?.[k],c);
    const attr=`data-field="${name}" ${locked?'disabled':''}`;
    const el=options.list?`<select ${attr}>${opts(options.list,value)}</select>`:
      options.lines?`<textarea ${attr} rows="${options.lines}" placeholder="${esc(options.hint)}" maxlength="${options.limit||2000}">${esc(value)}</textarea>`:
      options.check?`<input type="checkbox" ${attr} ${value?'checked':''}>`:
      `<input ${attr} type="${options.number?'number':'text'}" ${options.number?'min="0" step="0.01"':'maxlength="100"'} value="${esc(value)}" placeholder="${esc(options.hint)}">`;
    return options.check?`<label class="rx-check">${el} ${title}</label>`:`<label class="rx-field"><span>${title}</span>${el}</label>`;
  };
  function fields(after=()=>{}){
    if(locked)return;
    all('[data-field]').forEach(el=>{
      el.oninput=()=>{
        const path=el.dataset.field, parts=path.split('.'), k=parts.pop();
        const obj=parts.reduce((o,n)=>o[n],c);
        obj[k]=el.type==='checkbox'?el.checked:el.type==='number'?Number(el.value):el.value;
        if(k==='audio'&&!c.audio){c.voice=false;c.bgm=false;}
        mark();
        after(path,el);
      };
    });
  }
  const customWarning=()=>c.prompt&&!d.archived?msg('已启用手写 Prompt。调整映射或声音后，请在生成参数页一起修改原文，或恢复自动编写。','warm'):'';
  async function design(p){
    const lessons=await request(base+'/lessons');
    if(!here())return;
    function cards(key){
      const person=key==='cast', list=c[key];
      return `<div class="rx-section"><h2>${person?'角色映射':'场景参考'}　<small>${list.length}</small></h2>
        ${locked?'':btn(person?'＋ 添加角色':'＋ 添加场景','add-'+key)}</div>
        ${!list.length?msg(person?'没有指定换角。将沿用原片表演，可添加需要替换的角色。':'场景跟随原片，添加一张环境图可以指定地点和光色。'):''}
        <div class="rx-slots">${list.map((row,i)=>{
          const id=key+i, path=key+'.'+i+'.';
          return `<article class="rx-slot"><div class="rx-pic">
            <button type="button" data-do="view-${id}" ${row.image?'':'disabled'}>${row.image?`<img src="${media(row.image)}/thumb" alt="${esc(row.name)}">`:'待选参考图'}</button>
            ${locked?'':(person?btn('选三视图','pick-'+i,'gold'):btn('从原片选帧','frame-'+i))+btn('上传图片','file-'+id)}</div>
            <div>${field(path+'name',person?'角色名':'场景名')}${field(path+'look',person?'外貌与服装':'环境、地标与光线',{lines:3,hint:person?'按参考图的脸、发型、服饰，可补充识别标记':'画面纵深、主光和固定地标'})}
            ${person?field(path+'track','对应原片中的谁、做什么',{lines:3,hint:'首次出场、位置、动作、特效归属'}):!locked?`<div class="rx-line">${field(path+'start','起点 / 秒',{number:true})}${field(path+'end','终点 / 秒',{number:true})}</div>`:''}
            ${locked?'':`<div class="rx-actions">${i?btn('前移','up-'+id,'bare'):''}${btn('移除','remove-'+id,'bare')}</div>`}</div></article>`;
        }).join('')}</div>`;
    }
    const a=d.analysis;
    const replaced=c.cast.some((slot,i)=>a.cast?.[i]?.image && slot.image!==a.cast[i].image);
    const hint=replaced?msg('你已修改选角。请核对角色名、动作归属和下方各段文字中原有的称呼，避免发色或服装描述冲突。','warm'):'';
    const help=locked?'':msg('通过「选三视图」打开创作工作台资产库。每人选一张，场景可从原片选帧或上传图片。');
    p.innerHTML=hint+customWarning()+help+cards('cast')+cards('scenes')+`
      <div class="rx-section"><h2>声音设计</h2><span>参考片去声 · 新声音由视频模型共同生成</span></div>
      <section class="rx-panel"><p class="rx-muted">${esc(a.audio.voiceAdvice)} ${esc(a.audio.bgmAdvice)}</p>
        <div class="rx-line">${field('audio','生成声音与环境音',{check:true})}${c.voice===null?'<span>配音与 BGM 见完整 Prompt</span>':field('voice','新配音',{check:true})+field('bgm','原创 BGM',{check:true})}</div>
        <div class="rx-cols">${field('voiceText','说话人、台词、情绪和时机',{lines:3,hint:'示例　女声在转身前轻声说“等一下”。'})}
        ${field('music','配乐走向',{lines:3,hint:'乐器、起落点和给对白留出的空间'})}</div>
        <p class="rx-muted">配音和 BGM 通过提示词控制。请同步检查节拍稿中已有的台词和音乐要求。关掉生成声音会将 generate_audio 设为 false。</p></section>
      <details class="rx-panel"><summary>逐段核对表演与运镜　·　${c.timeline.length} 段</summary>
      ${c.timeline.map((row,i)=>`<div class="rx-beat">${a.timeline?.[i]?.frame?`<img loading="lazy" src="${media(a.timeline[i].frame)}/thumb" alt="">`:''}
        ${field('timeline.'+i+'.text',stamp(row.start),{lines:2,hint:'这一段保留什么表演、运镜或声音'})}</div>`).join('')}</details>
      ${locked?'':`<section class="rx-panel">${field('instructions','本版优先调整',{lines:3,hint:'希望保留、改变和避免的具体内容',limit:5000})}
       <details><summary>可复用的技巧　·　${lessons.items.length} 条个人记录</summary>
       ${(a.tips||[]).map(t=>msg(t)).join('')}
       ${libraryNotes.map((n,i)=>recipe(n,btn('用到本版','tip-'+i))).join('')}
       ${lessons.items.map((n,i)=>savedLesson(n,i,true)).join('')}</details></section>`}
      <div class="rx-footer">${btn('查看生成参数　→','next','primary')}</div>`;
    const toggle=()=>{
      for(const k of ['voice','bgm']){
        const el=$('[data-field="'+k+'"]');
        if(!el)continue;
        el.disabled=locked||!c.audio;
        el.checked=c.audio&&c[k];
        $('[data-field="'+(k==='voice'?'voiceText':'music')+'"]').disabled=locked||!el.checked;
      }
    };
    fields(toggle); toggle();
    function addMethod(item){
      if(!c.instructions.includes(item.method)){
        c.instructions=[c.instructions,item.method].filter(Boolean).join('\n');
        $('[data-field="instructions"]').value=c.instructions;
        mark();
      }
      $('[data-field="instructions"]').focus();
    }
    lessons.items.forEach((n,i)=>on('use-'+i,()=>addMethod(n)));
    libraryNotes.forEach((n,i)=>on('tip-'+i,()=>addMethod(n)));
    for (const key of ['cast','scenes']){
      const list=c[key], person=key==='cast';
      on('add-'+key,()=>{
        if(list.length>=12)throw new Error('请先合并重复人物或场景。');
        list.push({name:(person?'角色 ':'场景 ')+(list.length+1),look:'',image:'',...(person?{track:''}:{start:0,end:a.duration})});
        mark();return redraw();
      });
      list.forEach((row,i)=>{
        const id=key+i;
        on('view-'+id,()=>openImageViewer([{title:row.name,src:media(row.image)}],0));
        if(locked)return;
        on('remove-'+id,()=>{list.splice(i,1);mark();return redraw();});
        on('up-'+id,()=>{[list[i-1],list[i]]=[list[i],list[i-1]];mark();return redraw();});
        const change=async data=>{
          if(!here())return;
          row.image=data.image;
          row.look='';
          mark();
          await redraw();
          const text=$('[data-field="'+key+'.'+i+'.look"]');
          if(text)text.placeholder='已替换图片。请核对名称、动作归属和节拍中旧角色的称呼。';
        };
        on('file-'+id,async()=>{
          const f=await pickFile('image/jpeg,image/png,image/webp');
          if(f)await change(await request(url+'/images',f));
        });
        if(person)on('pick-'+i,async()=>{
          const item=await pickCharacter();
          if(!item||!here())return;
          const result=await request(url+'/gallery',{id:item.id});
          if(/^角色\s*\d+$/.test(row.name)) row.name=item.title.slice(0,28);
          await change(result);
        });
        else on('frame-'+i,()=>{
          const dlg=document.createElement('dialog');
          dlg.className='pv-dialog rx rx-frame';
          const frames=[...new Set([...a.scenes,...a.timeline].map(v=>v.frame).filter(Boolean))];
          dlg.innerHTML='<header><h2>选择场景参考帧</h2><button class="rx-btn">关闭</button></header><div class="rx-cases">'+frames.map(k=>
            `<button data-key="${esc(k)}"><img loading="lazy" src="${media(k)}/thumb" alt="场景帧">${(t=>t==null?'归档参考图':stamp(t))(a.timeline.find(r=>r.frame===k)?.at??a.scenes.find(r=>r.frame===k)?.at)}</button>`).join('')+'</div>';
          dlg.querySelector('header button').onclick=()=>dlg.close();
          dlg.querySelectorAll('[data-key]').forEach(b=>b.onclick=()=>{dlg.close();change({image:b.dataset.key}).catch(showError);});
          dlg.onclose=()=>dlg.remove();
          signal.addEventListener('abort',()=>dlg.close(),{once:true});
          document.body.append(dlg);dlg.showModal();
        });
      });
    }
    on('next',()=>go('plan'));
  }
  async function plan(p){
    const [preview,lib]=await Promise.all([request(url+'/preview'),locked?{}:request('/api/projects')]);
    if(!here())return;
    const projects=lib.projects?.filter(x=>x.id!=='main')||[];
    const current=d.runs.at(-1), frozen=d.state==='prepared', historical=d.archived;
    if (!locked && !c.projectId && projects.some(project=>project.name===c.projectName))
      preview.warnings.push('新项目名已存在，请直接选择已有项目或修改名称。');
    const refHTML=v=>{
      const names=[...c.cast,...c.scenes];
      const usage=historical?current.receipt.usage:null;
      return `<div class="rx-section"><h2>提交顺序</h2><span>${v.refs.length>1?'多模态参考 · 图片 + 视频':'视频参考'}　·　${v.refs.length} 项</span></div>
        <div class="rx-refs">${v.refs.map((r,i)=>{
          const slot=Number.isInteger(r.slot)?(r.kind==='角色'?c.cast:c.scenes)[r.slot]:names.find(row=>row.name.trim()===r.title), key=slot?.image;
          return `<button data-ref="${i}" type="button" data-image="${esc(key)}" ${key&&r.kind!=='视频'?'':'disabled'}>
            ${r.kind==='视频'?'<span class="rx-film">▷<small>无声</small></span>':key?`<img src="${media(key)}/thumb" alt="">`:'<span class="rx-film">缺图</span>'}
            <b>${esc(r.tag)} · ${esc(r.kind)}</b><small>${esc(r.title)}</small></button>`;
        }).join('')}</div>
        <div class="rx-section"><h2>${historical?'实际用量记录':'预计计费时长'}</h2><strong>${esc(v.billableSeconds??'待核')} 秒</strong></div>
        <p class="rx-muted">输入 ${v.payload.duration} 秒 + 输出 ${v.payload.duration} 秒　·　${usage?'回执 cost '+esc(usage.cost??'未标')+'，'+esc(usage.currency||'币种未注明'):'实际用量与费用以平台回执为准'}</p>
        <div class="rx-stats">${esc(c.ratio)}　${esc(c.resolution)}　${c.audio?'生成声音':'关闭声音'}　${v.frames?v.frames+' 帧 · '+(v.referenceBytes/1e6).toFixed(1)+' MB':'无声参考 30 fps'}</div>
        ${v.errors.map(x=>msg(x,'bad')).join('')}${v.warnings.map(x=>msg(x)).join('')}
        ${v.tailAdjustment>0&&historical?msg('末帧补齐 '+sec(v.tailAdjustment)+'，保留原有节奏。'):''}
        ${frozen||historical||d.state==='completed'?`<details><summary>播放本版无声参考片</summary>${movie(media(historical?'reference':current.id))}</details>`:''}
        <details><summary>查看请求 JSON　·　素材地址已本地化</summary><pre>${esc(JSON.stringify(v.payload,null,2))}</pre></details>`;
    };
    p.innerHTML=`<div class="rx-section"><h2>HappyWan　<span>GlobalRouter / ali</span></h2><a href="#models/gr:happywan">查看规格与实测 ↗</a></div>
      ${d.error||d.state==='failed'||frozen?msg(d.message,d.error?'bad':'warm'):''}
      <div class="rx-plan"><div class="rx-panel">
        <div class="rx-cols">${field('title','版本名')}${locked?field('projectName','归档项目'):field('projectId','归档项目',{list:[['','＋ 新建项目'],...projects.map(x=>[x.id,x.name])]})}</div>
        ${!locked?field('projectName','新项目名称'):''}
        <div class="rx-cols">${field('start','原片起点 / 秒',{number:true})}${field('duration','时长 / 2–45 整秒',{number:true})}
        ${field('ratio','输出画幅',{list:['16:9','9:16','4:3','3:4','1:1','21:9']})}${field('resolution','清晰度',{list:['480p','720p']})}</div>
        <p class="rx-muted">原片全长 ${sec(d.analysis.duration)}。按选段筛选场景与节拍，人物按选角顺序传入。</p>
        <div class="rx-section"><h2>${historical?'实际提交的 Prompt':'最终 Prompt'}</h2>
          ${!locked?btn(c.prompt?'恢复自动编写':'手动修改','custom','bare'):''}</div>
        <textarea class="rx-prompt" aria-label="最终 Prompt" rows="13" maxlength="25000" ${locked||!c.prompt?'readonly':''}>${esc(preview.prompt)}</textarea>
        <small class="rx-count">${preview.prompt.length} 字</small>
        ${!locked?customWarning():''}
       </div><aside class="rx-side"><div class="rx-panel rx-request">${refHTML(preview)}</div>
        <div class="rx-actions">${btn('返回调整素材','back')}${historical||d.state==='completed'?btn('查看生成结果　→','done','primary'):''}</div>
        <div class="rx-final"></div></aside></div>`;
    let view=preview, serial=0, timer;
    const bindRefs=()=>all('[data-image]').forEach(b=>b.onclick=()=>openImageViewer([{title:b.textContent,src:media(b.dataset.image)}],0));
    bindRefs();
    on('back',()=>go('design'));
    on('done',()=>go('results'));
    if(locked)return;
    function setName(){
      const el=$('[data-field="projectName"]');
      el.parentElement.hidden=Boolean(c.projectId);
      if(c.projectId) el.value=c.projectName=projects.find(x=>x.id===c.projectId)?.name||'';
    }
    setName();
    function controls(){
      const final=$('.rx-final');
      if(d.state==='completed'){final.innerHTML=msg('编辑方案后可准备下一版。已归档的版本仍在本流程中。');return;}
      if(d.state!=='prepared'){
        final.innerHTML=btn('本地准备并核对','prepare','primary')+'<p class="rx-muted">仅在本机压制参考片，不上传、不下单。</p>';
        $('[data-do="prepare"]').disabled=Boolean(view.errors.length);
        on('prepare',async()=>{
          await flush();
          await request(url+'/prepare',{revision:d.revision});
          await redraw();
        });
      } else {
        final.innerHTML=`<label class="rx-check"><input type="checkbox" id="rx-confirm">
          我确认将上述 ${view.refs.length-1} 张图、${c.duration} 秒无声片和提示词上传到 GlobalRouter，提交一单，预计按 ${view.billableSeconds} 秒计费。</label>
          ${btn('确认上传并生成一版','submit','primary')}`;
        const sub=$('[data-do="submit"]');sub.disabled=true;
        $('#rx-confirm').onchange=e=>sub.disabled=!e.target.checked;
        on('submit',async()=>{
          if(!$('#rx-confirm')?.checked||dirty!==saved)return;
          $('#rx-confirm').disabled=true;
          await request(url+'/submit',{revision:d.revision,confirmed:true,planSha256:view.planSha256,runId:current.id});
          await go('results');
        });
      }
    }
    function refresh(){
      const n=++serial;
      clearTimeout(timer);
      $('.rx-final').innerHTML=msg('正在更新方案…');
      timer=setTimeout(async()=>{
        try{
          await flush();
          const v=await request(url+'/preview');
          if(!here()||n!==serial||!p.isConnected)return;
          view=v;
          $('.rx-request').innerHTML=refHTML(view);
          if(!c.prompt)$('.rx-prompt').value=view.prompt;
          $('.rx-count').textContent=view.prompt.length+' 字';
          bindRefs();
          controls();
        }catch(err){showError(err);}
      },360);
    }
    signal.addEventListener('abort',()=>clearTimeout(timer),{once:true});
    fields(key=>{if(key==='projectId')setName();refresh();});
    const prompt=$('.rx-prompt');
    prompt.oninput=()=>{c.prompt=prompt.value;mark();refresh();};
    on('custom',async()=>{
      if(c.prompt){
        if(!window.confirm('恢复自动编写将替换当前手写内容。继续吗？'))return;
        c.prompt='';
      }else c.prompt=view.prompt;
      mark();await redraw();
      if(c.prompt)$('.rx-prompt')?.focus();
    });
    controls();
  }
  async function results(p){
    const {videos}=await request(url+'/results');
    if(!here())return;
    if(!videos.length){
      p.innerHTML=msg('这条流程还没有归档结果。先到生成参数页核对素材与 Prompt，生成完成后各版会出现在这里。')+btn('查看参数','back');
      on('back',()=>go('plan'));return;
    }
    const [id,at]=(target.item||'').split('~');
    const selected=videos.find(v=>v.id===id)||videos.find(v=>v.id===d.runs.at(-1).versions?.[0])||videos.find(v=>v.runId===d.runs.at(-1).id)||videos[0];
    const run=d.runs.find(r=>r.id===selected.runId), pid=selected.projectId;
    const offset=Number(at)>=0 && Number(at)<selected.duration?Number(at):0;
    const learn=step==='learn', evidence=selected.reviewPoints||[];
    const notes=selected.id===run.versions?.[0]?(caseNotes[flow]||[]):[];
    const choices=videos.map(v=>[v.id,(v.direct?'直出　':'后期　')+v.title]);
    const recorded=run.receipt?.usage;
    const card=msg('选择满意的结果并定位到具体时间点。记录保留在本机，可在下一条复刻的「可复用的技巧」里使用。');
    const seekButtons=evidence.map((x,i)=>`<button data-do="time-${i}"><time>${stamp(x.start)}</time><span>${esc(x.text)}</span></button>`).join('');
    p.innerHTML=`<div class="rx-section"><h2>${learn?'选取实片证据':'审看版本'}　<small>${videos.length} 版</small></h2>
       <a href="#projects/${pid}/videos">项目视频 ↗</a></div>
      <div class="rx-split"><div>
      <label class="rx-field"><span>结果版本</span><select id="rx-versions">${opts(choices,selected.id)}</select></label>
      ${movie(selected.url,selected.posterUrl)}
      <div class="rx-section"><span>${selected.width} × ${selected.height}　·　${sec(selected.duration)}　·　${Number(selected.fps).toFixed(2)} fps</span>
      <a href="#prompts/${pid}/${esc(run.receipt.videoId)}">实际输入 ↗</a></div>
      <div class="rx-line">${btn('取当前时间点','mark')}<output id="rx-time">${stamp(offset)}</output>
       <a href="${esc(selected.url)}" download="${esc(selected.title)}.mp4">下载 MP4 ↓</a></div>
      ${recorded?`<p class="rx-muted">本轮模型回执　输入 ${esc(recorded.input_duration??'—')} 秒　输出 ${esc(recorded.output_duration??'—')} 秒　计费 ${esc(recorded.billable_duration??'—')} 秒</p>`:''}
      ${learn?'<div class="rx-timeline rx-points">'+seekButtons+'</div>':''}
      </div><div>
      ${learn?`${card}<form id="rx-learn">
        ${notes.length?'<div class="rx-line">'+notes.map((n,i)=>btn(n.title,'fill-'+i)).join('')+'</div>':''}
        <label class="rx-field"><span>标题</span><input name="title" required maxlength="160" placeholder="一句话概括可复用的方法"></label>
        ${[['observation','实片观察','这个时间点具体发生了什么，来自直出还是修订？',2000],['method','可复用的做法','下次怎样写、怎样拍或怎样剪？',4000],['scope','适用条件','哪些画面或表演值得采用？',1200],['limit','失效情形','什么情况会失效，有什么代价？',1200]].map(([name,title,hint,max])=>
         `<label class="rx-field"><span>${title}</span><textarea name="${name}" rows="2" required maxlength="${max}" placeholder="${hint}"></textarea></label>`).join('')}
        <label class="rx-check"><input type="checkbox" required name="approved">我满意当前版本，已核对时间点和观察</label>
        <div class="rx-line"><button class="rx-btn primary" value="experience">保存为经验</button><button class="rx-btn" value="skill">提炼为 Skill 草稿</button></div>
        <p class="rx-muted">草稿含实片证据与换题验证建议。下载后可自行审阅，不改动已安装的 Skill。</p>
        <div class="rx-learned" role="status"></div></form>`:`
        <div class="rx-section"><h2>${evidence.length?'复核时间点':'看片记录'}</h2>${btn('提炼经验 / Skill　→','learn','primary')}</div>
        ${evidence.length?'<div class="rx-timeline rx-points">'+seekButtons+'</div>':msg('播放后取一个有代表性的时间点。把可见效果、适用范围与局限分开记录。')}
        ${notes.map(n=>recipe(n,`<a href="#remix/${flow}/learn/${selected.id}~${n.time}">引用到复盘 ›</a>`)).join('')}`}
      </div></div>${!learn?'<div class="rx-section"><h2>后期与版本</h2><span>单独保存新版，自动回到此流程</span></div><div class="rx-post"></div>':''}`;
    const el=$('video'),form=$('#rx-learn');
    if(run.receipt?.warning) p.insertAdjacentHTML('afterbegin',msg(run.receipt.warning,'warm'));
    if(!learn){
      const candidates=[{url:media(d.archived?'reference':run.id),label:'对照 · 本轮无声参考片'}];
      for(const v of videos)if(v.id!==selected.id)candidates.push({url:v.url,label:v.direct?'对照 · 模型直出 · '+v.title:'对照 · '+v.title});
      compareAtPlayer($('.rx-split'),el,candidates,signal);
    }
    const version=$('#rx-versions');
    version.onchange=()=>{location.hash=route(step)+'/'+version.value;};
    let second=offset;
    function markPoint(t){
      second=Math.max(0,Math.min(Math.round(t*1000)/1000,selected.duration-.001));
      $('#rx-time').textContent=stamp(second);
      all('.rx-points button').forEach((b,i)=>b.classList.toggle('current',Math.abs(evidence[i].start-second)<.01));
      if(form)form.elements.approved.checked=false;
    }
    function seek(t){
      markPoint(t);jump(el,t);
    }
    if(offset>0)seek(offset);else markPoint(0);
    on('mark',()=>markPoint(el.currentTime));
    evidence.forEach((x,i)=>on('time-'+i,()=>seek(x.start)));
    if(!learn){
      on('learn',()=>go('learn/'+selected.id+'~'+(el.currentTime||second)));
      const related=videos.filter(v=>v.projectId===pid);
      const project={id:pid,name:c.projectName,videos:related};
      $('.rx-post').append(videosView(signal,project,null,added=>{
        for(const v of added) if(!Array.from(version.options).some(o=>o.value===v.id))
          version.add(new Option('后期　'+v.title,v.id));
      }));
      return;
    }
    const fill=n=>{
      for(const key of ['title','observation','method','scope','limit'])form.elements[key].value=n[key];
      seek(n.time);
    };
    notes.forEach((n,i)=>on('fill-'+i,()=>fill(n)));
    const match=notes.find(n=>n.time===offset);
    if(match)fill(match);
    form.onsubmit=async e=>{
      e.preventDefault();
      const kind=e.submitter?.value||'experience';
      const data=Object.fromEntries(new FormData(form));
      const controls=Array.from(form.querySelectorAll('button'));
      controls.forEach(b=>b.disabled=true);
      try{
        const item=await request(url+'/lessons',{...data,kind,approved:form.elements.approved.checked,videoId:selected.id,projectId:pid,second});
        if(here())$('.rx-learned').innerHTML=msg('已保存到本机复刻经验库。','warm')+`<div class="rx-line"><a href="#remix/lessons">查看个人记录 ↗</a>${kind==='skill'?'<a class="rx-btn primary" href="'+base+'/lessons/'+item.id+'/download">下载 Skill ZIP ↓</a>':''}</div>`;
      }catch(err){showError(err);}
      finally{controls.forEach(b=>b.disabled=false);}
    };
  }
  await render();
}
