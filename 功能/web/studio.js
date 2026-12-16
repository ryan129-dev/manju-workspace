'use strict';

const paths = {
  folder:'<path d="M3 7V5a1 1 0 0 1 1-1h5l2 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  workflow:'<rect x="3" y="3" width="6" height="6" rx="1.3"/><rect x="15" y="9" width="6" height="6" rx="1.3"/><rect x="3" y="15" width="6" height="6" rx="1.3"/><path d="M9 6h2a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H9m4-6h2"/>',
  script:'<path d="M7 3h8l4 4v13a1 1 0 0 1-1 1H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5M9 12h6m-6 4h6"/>',
  film:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16m10-16v16M3 9h4m-4 6h4m10-6h4m-4 6h4"/>',
  layers:'<path d="m3 8 9-5 9 5-9 5zm0 5 9 5 9-5M3 17l9 5 9-5"/>',
  tasks:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="m7 9 1.4 1.5 2.3-3m2.3 2H17m-10 6h3m3 0h4"/>',
  help:'<circle cx="12" cy="12" r="9"/><path d="M9.7 9a2.4 2.4 0 1 1 4.1 1.7c-.7.6-1.8 1.1-1.8 2.8m0 3h.01"/>',
  play:'<path d="m7 4 13 8-13 8z" fill="currentColor" stroke="none"/>',
  pointer:'<path d="m5 3 14 10-6 .9 3.1 6-2.6 1.3-3-6-4.4 3z"/>',
  hand:'<path d="M8 13V6a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v6c0 5-2.6 7-6.5 7h-.7c-2.7 0-4.5-1.5-6.2-3.8L3.7 13a1.6 1.6 0 0 1 2.6-1.8L8 13z"/>',
  link:'<path d="m10 13.8 4-4M8.8 15l-1.4 1.4a3.5 3.5 0 1 1-5-5l4-4a3.5 3.5 0 0 1 5 0m1.1 1.6 1.4-1.4a3.5 3.5 0 1 1 5 5l-4 4a3.5 3.5 0 0 1-5 0" transform="translate(1 0)"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',minus:'<path d="M5 12h14"/>',fit:'<path d="M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5"/>',arrow:'<path d="M4 12h15m-5-5 5 5-5 5"/>',chevRight:'<path d="m9 5 7 7-7 7"/>',
  sliders:'<path d="M4 7h6m5 0h5M4 17h2m5 0h9"/><circle cx="12.5" cy="7" r="2.5"/><circle cx="8.5" cy="17" r="2.5"/>',x:'<path d="m6 6 12 12M18 6 6 18"/>',
  image:'<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9" r="1.3"/><path d="m5 18 4-4 2 2 4-5 5 6"/>',
  video:'<rect x="3" y="6" width="12" height="12" rx="2"/><path d="m15 10 6-3v10l-6-3"/>',
  edit:'<path d="m4 20 1.2-5 11-11a2.1 2.1 0 0 1 3 3l-11 11zM14.4 6.8l3 3"/>',
  magic:'<path d="m4 20 10-10 2 2L6 22zm11-17 1 3 3 1-3 1-1 3-1-3-3-1 3-1zm4 12 .7 2.2 2.3.8-2.3.8L19 21l-.7-2.2-2.3-.8 2.3-.8zM6 5l.6 2L9 8l-2.4.6L6 11l-.8-2.4L3 8l2.2-.9z"/>',trash:'<path d="M4 6h16m-14 0 1 14h10l1-14M9 6V3h6v3m-5 4v6m4-6v6"/>',
  box:'<path d="m3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10"/>',person:'<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.5 3.2-7 8-7s8 2.5 8 7"/>',
  mountain:'<path d="m2 20 8-15 5 8 2-3 5 10zM7 11l3 2 2-3"/>',corner:'<path d="M4 5v6a3 3 0 0 0 3 3h12m-5-5 5 5-5 5"/>'
};
window.icon = (name,size=18) => '<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round">'+(paths[name] || '<circle cx="12" cy="12" r="3"/>')+'</svg>';
const $ = id => document.getElementById(id);
const escapeHtml = value => String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const two = n => String(n).padStart(2,'0');
let data, providers={}, jobs=[], polling=false;
const submitting=new Set();
window.storeStudio=()=>ProjectStore.changed();
const typeNames={script:'场次剧本',asset:'参考资产',shot:'分镜',image:'关键帧',video:'视频片段'};
const typeIcons={script:'script',asset:'layers',shot:'film',image:'image',video:'video'};
const colors={script:'#9eafbb',asset:'#91b2a5',shot:'#efbb70',image:'#af9fc7',video:'#8aaebe'};
const refIcons={角色:'person',场景:'mountain',道具:'box'};
const findAsset=id=>data.assets.find(a=>a.id===id);
let current=0, selected='shot', page='canvas', canvasScope='scene', tool='pointer', transform={x:0,y:0,k:1}, spaceDown=false;
let activeDrag=null,draftWire=null,toastTimer,uid=0;
const graph=()=>data.graphs[current],shot=()=>data.shots[current];
const byId=id=>graph()?.nodes.find(n=>n.id===id);
const nodeTitle=n=>n.title||(n.kind==='script'?data.script.title:n.kind==='asset'?findAsset(n.ref)?.title:n.kind==='shot'?shot().title:findAsset(n.ref)?.title || (n.kind==='image'?'关键帧':'视频片段'));
const nodeCode=n=>n.kind==='script'?'SC.01':n.kind==='shot'?'SH.'+two(current+1):n.kind==='asset'?({aspect:'CH.02',character:'CH.01',scene:'BG.01',prop:'PR.01'}[n.ref]||'REF'):n.kind==='image'?'IMG.'+two(current+1):'VID.'+two(current+1);
function notify(message){const el=$('notice');el.textContent=message;el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,3200);}
function sourceAsset(n){return data.assets.find(a=>a.id===n.ref);}
const visual = (src,cls,text) => src ? '<img class="'+cls+'" src="'+escapeHtml(src)+'" alt="">' : '<div class="empty-media '+cls+'">'+escapeHtml(text||'尚无画面')+'</div>';
function resultAsset(index,kind) {
  const g=data.graphs[index];if(!g)return;
  const control=window.GenerationInputs.shotVideoFrame(g);
  if(control && kind==='image')return findAsset(control.ref);
  const connected=new Set(g.nodes.filter(n=>n.kind==='shot').map(n=>n.id));
  for(let i=0;i<g.nodes.length;i++){const before=connected.size;g.edges.forEach(e=>{if(connected.has(e.from))connected.add(e.to);});if(before===connected.size)break;}
  const latestFrame=g.nodes.findLast(n=>n.kind==='image' && connected.has(n.id));
  for(const n of [...g.nodes].reverse()){
    if(n.kind!==kind)continue;
    const a=findAsset(n.ref);
    if(!a)continue;
    if(control && kind==='video'){
      if(g.edges.some(e=>e.from===control.id && e.to===n.id))return a;
      continue;
    }
    const inputs=a.generationInputs;
    if(kind==='video' && inputs?.videoProfile==='gr-seedance-2.5'){
      const direct=inputs.videoInputMode==='reference'
        ? g.edges.some(e=>e.from==='shot'&&e.to===n.id)
        : g.nodes.some(src=>src.kind==='asset' && src.ref===inputs.refs[0] && g.edges.some(e=>e.from===src.id&&e.to===n.id));
      if(direct)return a;
    }
    if(!connected.has(n.id))continue;
    if(kind==='video' && latestFrame && !g.edges.some(e=>e.from===latestFrame.id&&e.to===n.id))continue;
    return a;
  }
}
window.shotResult=resultAsset;
window.shotPoster=(index)=>resultAsset(index,'image')?.image || data.shots[index]?.image || '';
const generationContext=node=>({node,shot:shot(),graph:graph(),providers,jobs,shotIndex:current,title:nodeTitle});
function nodeMarkup(n){
  const asset=sourceAsset(n),s=shot(),name=escapeHtml(nodeTitle(n)),type=n.kind;
  const tag=type==='asset'?({image:'图像',video:'视频'}[asset?.type]||asset?.type||'资产')+'参考':typeNames[type];
  const cap='<div class="node-cap"><span class="type-glyph">'+icon(type==='asset'?(refIcons[asset?.type]||'layers'):typeIcons[type])+'</span>'+escapeHtml(tag)+'<span class="code">'+nodeCode(n)+'</span></div>';
  let body='';
  if(type==='script')body='<div class="node-txt"><div class="node-title-row"><h3>'+name+'</h3><button class="node-script-open" type="button">阅读全文</button></div><p>'+escapeHtml(data.script.text.split(/\n\s*\n/).filter(Boolean)[0]||'')+'</p></div>';
  if(type==='asset')body=n.compact?'<div class="asset-mini">'+visual(asset?.image,'','无预览')+'<div><h3>'+name+'</h3><small>'+escapeHtml(asset?.tags?.slice(0,2).join(' / ')||asset?.type)+'</small></div></div>':visual(asset?.image,'media')+'<div class="node-txt node-title-row"><h3>'+name+'</h3></div>';
  if(type==='shot')body=visual(window.shotPoster(current),'media','尚无关键帧')+'<div class="node-txt"><div class="node-title-row"><h3>'+name+'</h3><small>'+Number(s.duration).toFixed(2)+' s</small></div><p>'+escapeHtml(s.camera)+'</p></div>';
  if(type==='image')body=visual(asset?.image||n.image,'media')+'<div class="node-txt node-title-row"><h3>'+name+'</h3><small>'+escapeHtml(n.version||'')+'</small></div>';
  if(type==='video'){
    const poster=asset?.sample ? s.image : (asset?.image || n.image);
    const length=asset?.sample ? s.duration : asset?.duration;
    body='<div class="clip-image">'+visual(poster,'media','视频片段')+(asset?.url?'<button class="clip-play" title="播放视频" aria-label="播放视频">'+icon('play')+'</button>':'')+(length?'<span class="time-overlay">'+Number(length).toFixed(2)+' s</span>':'')+'</div><div class="node-txt node-title-row"><h3>'+name+'</h3><small>'+escapeHtml(n.version||'')+'</small></div>';
  }
  if(['shot','image','video'].includes(type)){
    body+='<button class="node-inputs" type="button" aria-label="查看'+name+'的参考图和提示词">'+window.GenerationInputs.card(generationContext(n))+'</button>';
  }
  const port=(side,label)=>'<button class="port '+side+'" data-port="'+side+'" aria-label="'+name+'的'+label+'" title="'+label+'"></button>';
  return cap+body+(type==='script'||type==='asset'?'':port('in','输入端口'))+(type==='video'?'':port('out','输出端口'));
}
function renderGraph(){
  const holder=$('nodes');holder.replaceChildren();
  graph().nodes.forEach(n=>{const el=document.createElement('article');el.className='cnode n-'+n.kind+(selected===n.id?' active':'')+(n.compact?' compact-asset':'');el.tabIndex=0;el.dataset.node=n.id;el.setAttribute('aria-label',typeNames[n.kind]+' '+nodeTitle(n));el.style.cssText='left:'+n.x+'px;top:'+n.y+'px;width:'+n.w+'px;--tint:'+colors[n.kind];el.innerHTML=nodeMarkup(n);holder.append(el);});
  $('graphCount').textContent=graph().nodes.length+' 节点 · '+graph().edges.length+' 连线';
  paintEdges();
}
function cardElement(id){return $('nodes').querySelector('[data-node="'+CSS.escape(id)+'"]');}
function endpoint(n,side){const card=cardElement(n.id);return {x:n.x+(side==='out'?n.w:0),y:n.y+(card?.offsetHeight||120)/2};}
function edgePath(a,b,source,target){
  if(source&&target&&Math.abs(source.x-target.x)<source.w*.4&&target.y>source.y){
    const far=Math.max(a.x,b.x+target.w)+20,near=Math.min(b.x,a.x-source.w)-20,mid=(source.y+(cardElement(source.id)?.offsetHeight||132)+target.y)/2;
    return 'M '+a.x+' '+a.y+' C '+far+' '+a.y+' '+far+' '+a.y+' '+far+' '+(a.y+16)+' V '+(mid-12)+' Q '+far+' '+mid+' '+(far-12)+' '+mid+' H '+(near+12)+' Q '+near+' '+mid+' '+near+' '+(mid+12)+' V '+(b.y-14)+' Q '+near+' '+b.y+' '+b.x+' '+b.y;
  }
  const d=Math.max(44,Math.abs(b.x-a.x)*.47);return 'M '+a.x+' '+a.y+' C '+(a.x+d)+' '+a.y+' '+(b.x-d)+' '+b.y+' '+b.x+' '+b.y;
}
function paintEdges(){
  let html='';
  graph().edges.forEach(e=>{const a=byId(e.from),b=byId(e.to);if(!a||!b)return;const active=e.from===selected||e.to===selected,color=e.from===selected?colors.shot:colors[a.kind];html+='<path d="'+edgePath(endpoint(a,'out'),endpoint(b,'in'),a,b)+'" fill="none" stroke="'+color+'" opacity="'+(active?.83:.51)+'" stroke-width="'+(active?1.65:1.3)+'"/>';});
  if(draftWire){const source=byId(draftWire.from);if(source)html+='<path d="'+edgePath(endpoint(source,'out'),draftWire.pos)+'" fill="none" stroke="#f3c98c" stroke-dasharray="5 4" stroke-width="1.8"/>';}
  $('wires').innerHTML=html;
}
function setTransform(){const {x,y,k}=transform;$('world').style.transform='translate('+x+'px,'+y+'px) scale('+k+')';$('zoomText').value=Math.round(k*100)+'%';$('viewport').style.backgroundPosition=x+'px '+y+'px';$('viewport').style.backgroundSize=(17*k)+'px '+(17*k)+'px';}
function bounds(){
  const all=graph().nodes;
  const left=Math.min(0,...all.map(n=>n.x)),top=Math.min(0,...all.map(n=>n.y));
  const right=Math.max(945,...all.map(n=>n.x+n.w+22)),bottom=Math.max(420,...all.map(n=>n.y+(cardElement(n.id)?.offsetHeight||135)));
  return {left,top,w:right-left,h:bottom-top};
}
function fit(focusOnSmall=false){
  const v=$('viewport'),b=bounds(),pad=v.clientWidth<650?16:24;
  if(!v.clientWidth||!v.clientHeight)return;
  const k=Math.min(1.25,(v.clientWidth-pad*2)/b.w,(v.clientHeight-58-pad*1.2)/b.h);
  if(focusOnSmall===true&&v.clientWidth<560){
    const node=byId(selected)||byId('shot'),height=cardElement(node.id)?.offsetHeight||145;
    const level=Math.min(1.05,(v.clientWidth-45)/node.w);
    transform={k:level,x:v.clientWidth/2-(node.x+node.w/2)*level,y:(v.clientHeight-48)/2-(node.y+height/2)*level};
  }else transform={k,x:(v.clientWidth-b.w*k)/2-b.left*k,y:(v.clientHeight-48-b.h*k)/2-b.top*k};
  setTransform();
}
function zoom(k,cx,cy){const v=$('viewport'),x=cx??v.clientWidth/2,y=cy??v.clientHeight/2,old=transform.k;const val=Math.min(4,Math.max(Math.min(.2,old),k));transform.x=x-(x-transform.x)*val/old;transform.y=y-(y-transform.y)*val/old;transform.k=val;setTransform();}
function bindCanvasGestures(viewport,{scaleBy,panBy,beforePinch,singleTouchPan=false}){
  let prior=null,pinch=false,safariScale=0;
  viewport.addEventListener('wheel',e=>{
    if(e.target.closest('select,input,textarea,.toolbar'))return;
    e.preventDefault();
    if(safariScale)return;
    const unit=e.deltaMode===1?16:e.deltaMode===2?viewport.clientHeight:1;
    const x=e.deltaX*unit,y=e.deltaY*unit;
    if(!e.ctrlKey && !e.metaKey && (e.shiftKey || Math.abs(x)>Math.abs(y))) {
      if(e.shiftKey)panBy(0,-(y || x));else panBy(-x,-y);
    }else{
      const sensitivity=(e.ctrlKey || e.metaKey) ? .01 : .002;
      scaleBy(Math.exp(Math.max(-1,Math.min(1,-y*sensitivity))),e.clientX,e.clientY);
    }
  },{passive:false});
  function sample(touches){
    const a=touches[0],b=touches[1];
    return b ? {x:(a.clientX+b.clientX)/2,y:(a.clientY+b.clientY)/2,d:Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY)} :
      {x:a.clientX,y:a.clientY,d:0};
  }
  viewport.addEventListener('touchstart',e=>{
    if(e.target.closest('.toolbar,select'))return;
    prior=sample(e.touches);
    if(e.touches.length>=2) {
      e.preventDefault();pinch=true;viewport.dataset.pinching='true';beforePinch?.();
    }
  },{passive:false});
  viewport.addEventListener('touchmove',e=>{
    if(!prior || (!pinch && !singleTouchPan))return;
    e.preventDefault();
    const next=sample(e.touches);
    if(prior.d && next.d)scaleBy(next.d/prior.d,prior.x,prior.y);
    panBy(next.x-prior.x,next.y-prior.y);prior=next;
  },{passive:false});
  function endTouch(e){
    prior=e.touches.length?sample(e.touches):null;
    if(!prior){pinch=false;delete viewport.dataset.pinching;}
  }
  viewport.addEventListener('touchend',endTouch);viewport.addEventListener('touchcancel',endTouch);
  // Safari sends trackpad pinch as a gesture event rather than a wheel event.
  viewport.addEventListener('gesturestart',e=>{e.preventDefault();if(!prior)safariScale=e.scale||1;},{passive:false});
  viewport.addEventListener('gesturechange',e=>{
    e.preventDefault();
    if(safariScale && !pinch && e.scale>0){scaleBy(e.scale/safariScale,e.clientX,e.clientY);safariScale=e.scale;}
  },{passive:false});
  viewport.addEventListener('gestureend',e=>{e.preventDefault();safariScale=0;},{passive:false});
}
function point(cx,cy){const r=$('viewport').getBoundingClientRect();return {x:(cx-r.left-transform.x)/transform.k,y:(cy-r.top-transform.y)/transform.k};}
function refresh(){
  const scene=canvasScope==='scene';
  $('canvasView').dataset.scope=canvasScope;
  $('canvasView').dataset.ready='true';
  $('sceneCanvas').hidden=!scene;$('viewport').hidden=scene;$('inspector').hidden=scene;
  $('canvasTitle').textContent=scene?'全场画布':'分镜画布';
  document.querySelector('.page-heading .scene-path span').textContent='第一场 · '+data.script.title;
  if(scene){
    $('graphCount').textContent='';
    window.renderSceneCanvas($('sceneCanvas'),{
      openShot:window.focusShot,openNode:window.focusShotNode,
      editShot:i=>Panels.editShot(i),addShot:()=>Panels.editShot(null),
      openScript:id=>goPage('script',id||''),
      inputCard:(index,node)=>window.GenerationInputs.card({node,shot:data.shots[index],graph:data.graphs[index],providers,jobs})
    });
  }else{
    $('canvasView').dataset.shotId=shot().id;
    $('shotSelector').replaceChildren(...data.shots.map((s,i)=>new Option('SH '+two(i+1)+' · '+s.title,s.id,false,i===current)));
    renderGraph();inspect();
  }
}
window.refreshCanvas=()=>{if(page==='canvas')refresh();};
function selectNode(id){
  if(!byId(id))return;
  selected=id;document.querySelectorAll('.cnode').forEach(el=>el.classList.toggle('active',el.dataset.node===id));
  paintEdges();inspect();
}
function openNodeInputs(id,preferPlanned=false,mode){
  selectNode(id);
  const inspector=$('inspector');
  inspector.classList.add('revealed');
  inspector.querySelector('[data-ins="props"][aria-pressed="false"]')?.click();
  const kind=!preferPlanned && window.GenerationInputs.recorded(generationContext(byId(id)))?'recorded':'planned';
  if(kind==='planned' && ['shot','image','video'].includes(byId(id).kind)){
    const intended=mode || (byId(id).kind==='video'?'video':'image');
    inspector.querySelector('[data-mode="'+intended+'"][aria-pressed="false"]')?.click();
  }
  const preview=inspector.querySelector('[data-generation-preview="'+kind+'"]');
  if(preview){preview.focus({preventScroll:true});preview.scrollIntoView({block:'nearest'});}
}
function inspect(){
  if(canvasScope!=='shot'||page!=='canvas'||!window.renderInspector)return;
  window.renderInspector({node:byId(selected),shot:shot(),shotIndex:current,graph:graph(),select:selectNode,reveal:id=>{selectNode(id);fit(true);},refresh,title:nodeTitle,
    providers,jobs,jobPending:kind=>submitting.has(JSON.stringify([shot().id,selected,kind]))||jobs.some(j=>!j.done&&j.shotId===shot().id&&j.origin===selected&&j.kind===kind),generate:submitJob,
    refreshInputCard:(kind,rawPrompt)=>{const b=cardElement(selected)?.querySelector('.node-inputs');if(b){b.dataset.mode=kind;b.innerHTML=window.GenerationInputs.card(generationContext(byId(selected)),kind,rawPrompt);}},
    unlink:(from,to)=>{graph().edges=graph().edges.filter(e=>!(e.from===from&&e.to===to));storeStudio();refresh();notify('已断开连线');}});
}
function cancelWire(){
  if(!draftWire)return;
  draftWire=null;$('nodes').querySelector('.linking')?.classList.remove('linking');if(graph())paintEdges();
}
function setTool(mode){tool=mode;$('viewport').classList.toggle('hand',mode==='hand');['pointer','hand'].forEach(t=>{const b=$(t+'Tool');b.classList.toggle('on',t===mode);b.setAttribute('aria-pressed',String(t===mode));});if(mode==='hand')cancelWire();}
function canvasUrl(){return canvasScope==='shot'?'#canvas/'+encodeURIComponent(shot().id):'#canvas';}
function setHash(hash){if(location.hash!==hash)history.replaceState(null,'',hash);}
window.restoreCanvasUrl=()=>{if(page==='canvas')setHash(canvasUrl());};
function navigatePage(name){
  // 项目库/画布/资产共用同一套顶栏和左侧栏；从项目库进入编辑器时只切换右侧内容。
  if(document.body.dataset.surface==='projects'){location.hash='#'+name;return;}
  goPage(name);
}
function goPage(name,target=''){
  const script=name==='script',alreadyOnCanvas=page==='canvas' && $('canvasView').dataset.ready;
  if(!script)window.Panels.closeCanvasScript();
  if(!script || page!=='canvas')canvasScope=name==='shot' && shot()?'shot':'scene';
  $('playAll').disabled=!data.shots.length;
  page=name==='assets'?'assets':'canvas';
  setHash(script || page==='assets'?'#'+name+(target?'/'+(script?encodeURIComponent(target):target):''):canvasUrl());
  closeMenu();cancelWire();$('inspector').classList.remove('revealed');
  document.querySelector('.library-entry')?.removeAttribute('aria-current');
  document.querySelectorAll('[data-page]').forEach(b=>{if(b.dataset.page===page)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
  $('canvasView').hidden=page!=='canvas';$('views').hidden=page==='canvas';
  if(page==='assets'){window.Panels.show('assets');return;}
  if(!script||!alreadyOnCanvas){refresh();if(canvasScope==='shot')fit(true);}
  if(script)window.Panels.openCanvasScript(target);
}
window.go=goPage;
window.showSceneCanvas=()=>goPage('canvas');
window.focusShot=i=>{if(!data.shots[i])return;current=i;selected='shot';goPage('shot');};
window.focusShotNode=(i,id)=>{if(!data.graphs[i]?.nodes.some(n=>n.id===id))return;current=i;selected=id;goPage('shot');openNodeInputs(id);};
window.assetUses=id=>data.graphs.map((g,i)=>g.nodes.some(n=>n.ref===id&&g.edges.some(e=>e.from===n.id||e.to===n.id))?i:-1).filter(i=>i>=0);
window.useAsset=(id,index)=>{if(!data.shots[index])return;window.focusShot(index);addReference(id,true);};
window.focusAsset=id=>{
  if(!data.shots.length){notify('请先新增分镜，再引用资产');return;}
  const uses=window.assetUses(id),i=uses.includes(current)?current:(uses[0]??data.graphs.findIndex(g=>g.nodes.some(n=>n.ref===id)));
  if(i>=0){current=i;selected=graph().nodes.find(n=>n.ref===id).id;goPage('shot');}
  else {window.focusShot(current);addReference(id);notify('已将项目资产放入当前镜头的画布');}
};
function uidFor(prefix){return prefix+'-'+Date.now().toString(36)+'-'+(++uid);}
function availableLocation(nodes,baseX,baseY,w,h){
  let y=baseY;while(nodes.some(n=>n.x<baseX+w+12&&n.x+n.w+12>baseX&&n.y<y+h+14&&n.y+160>y))y+=170;
  return {x:baseX,y,w};
}
function addReference(id,connect=false){
  const a=findAsset(id);if(!a || a.trashed || !a.image || a.type==='video')return;
  const exists=graph().nodes.find(n=>n.ref===id&&n.kind==='asset');
  if(exists){if(connect&&!graph().edges.some(e=>e.from===exists.id&&e.to==='shot')){graph().edges.push({from:exists.id,to:'shot'});storeStudio();refresh();}selectNode(exists.id);return;}
  const n={id:uidFor('ref'),kind:'asset',ref:id,...availableLocation(graph().nodes,8,165,210,145)};
  graph().nodes.push(n);if(connect)graph().edges.push({from:n.id,to:'shot'});selected=n.id;storeStudio();refresh();fit();notify(connect?'已引用到该镜头':'已添加参考节点，可从右侧端口连向分镜');
}
function closeMenu(){$('addMenu').hidden=true;$('addNode').setAttribute('aria-expanded','false');}
function openMenu(connect=false,mode){
  const m=$('addMenu');
  const available=data.assets.filter(a=>!a.trashed && a.image && a.type!=='video').reverse();
  const origin=selected;
  m.innerHTML='<label class="menu-label" for="ref-search">'+(connect?'连接参考图到当前分镜':'添加参考图节点')+'</label><input id="ref-search" type="search" placeholder="搜索名称、分类或标签"><div class="ref-options"></div>';
  const search=m.querySelector('input'),options=m.querySelector('.ref-options');
  function showMatches(){
    const term=search.value.trim().toLocaleLowerCase();
    const matches=available.filter(a=>[a.title,a.type,...(a.tags||[])].join(' ').toLocaleLowerCase().includes(term));
    options.innerHTML=matches.map(a=>'<button data-asset="'+escapeHtml(a.id)+'"><img loading="lazy" alt="" src="/api/media/'+encodeURIComponent(a.id)+'/thumb"><span>'+escapeHtml(a.title)+'</span></button>').join('')||'<p class="menu-label">没有匹配的参考图</p>';
  }
  showMatches();search.oninput=showMatches;
  m.hidden=false;$('addNode').setAttribute('aria-expanded','true');const r=$('addNode').getBoundingClientRect();
  m.style.top=(r.bottom+5)+'px';m.style.left=Math.max(5,r.right-m.offsetWidth)+'px';
  search.focus();
  m.onclick=e=>{
    const id=e.target.closest('[data-asset]')?.dataset.asset;if(!id)return;
    closeMenu();addReference(id,connect);
    if(connect)openNodeInputs(origin,true,mode);
  };
}
window.chooseShotReference=mode=>openMenu(true,mode);
function finishWire(to){
  const from=draftWire?.from,a=byId(from),b=byId(to);
  if(!a||!b){cancelWire();return;}
  const allowed={script:['shot'],asset:['shot','image','video'],shot:['image','video'],image:['video'],video:[]};
  if(!allowed[a.kind].includes(b.kind)){notify('该节点无法作为这个输入的来源');cancelWire();return;}
  if(graph().edges.some(e=>e.from===from&&e.to===to)){notify('这两个节点已经相连');cancelWire();return;}
  graph().edges.push({from,to});cancelWire();storeStudio();refresh();notify('已连接「'+nodeTitle(a)+'」与「'+nodeTitle(b)+'」');
}
function beginPointer(e){
  if(e.pointerType==='touch' && (!e.isPrimary || $('viewport').dataset.pinching))return;
  if(e.button!==0&&e.button!==1)return;
  if(e.target.closest('.toolbar,.clip-play,.node-inputs,.node-script-open'))return;
  const holder=$('viewport'),card=e.target.closest('.cnode'),port=e.target.closest('.port'),p=point(e.clientX,e.clientY);
  if(tool==='hand'||spaceDown||e.button===1){e.preventDefault();activeDrag={kind:'pan',x:e.clientX,y:e.clientY,initialX:transform.x,initialY:transform.y};}
  else if(port){
    e.preventDefault();
    if(port.dataset.port==='in'){if(draftWire)finishWire(card.dataset.node);else notify('先选来源节点右侧的输出端口');return;}
    if(draftWire?.from===card.dataset.node){cancelWire();return;}
    cancelWire();draftWire={from:card.dataset.node,pos:p};port.classList.add('linking');activeDrag={kind:'wire',x:e.clientX,y:e.clientY};paintEdges();
  }else if(card){
    cancelWire();selectNode(card.dataset.node);card.focus({preventScroll:true});
    const n=byId(selected);activeDrag={kind:'node',n,el:card,x:e.clientX,y:e.clientY,initialX:n.x,initialY:n.y};card.classList.add('dragging');
  }else{cancelWire();activeDrag={kind:'pan',x:e.clientX,y:e.clientY,initialX:transform.x,initialY:transform.y};}
  if(activeDrag){holder.setPointerCapture(e.pointerId);if(activeDrag.kind==='pan')holder.classList.add('dragging');}
}
function movePointer(e){
  if(draftWire){draftWire.pos=point(e.clientX,e.clientY);paintEdges();}
  const d=activeDrag;if(!d)return;
  const dx=e.clientX-d.x,dy=e.clientY-d.y;
  if(d.kind==='pan'){transform.x=d.initialX+dx;transform.y=d.initialY+dy;setTransform();}
  if(d.kind==='node'){d.n.x=Math.round(d.initialX+dx/transform.k);d.n.y=Math.round(d.initialY+dy/transform.k);d.el.style.left=d.n.x+'px';d.el.style.top=d.n.y+'px';paintEdges();}
}
function endPointer(e,cancelled=false){
  const d=activeDrag;if(!d)return;
  if(d.kind==='node'){d.el.classList.remove('dragging');if(d.n.x!==d.initialX||d.n.y!==d.initialY)storeStudio();}
  if(d.kind==='wire'&&draftWire){
    const hit=document.elementFromPoint(e.clientX,e.clientY)?.closest('.port.in');
    if(hit&&!cancelled)finishWire(hit.closest('.cnode').dataset.node);
    else if(cancelled||Math.hypot(e.clientX-d.x,e.clientY-d.y)>5)cancelWire();
  }
  if($('viewport').hasPointerCapture(e.pointerId))$('viewport').releasePointerCapture(e.pointerId);
  $('viewport').classList.remove('dragging');activeDrag=null;
}
async function submitJob(kind,prompt,preview){
  const s=shot(),origin=selected;
  if(!preview || preview.problem){notify(preview?.problem||'请先查看生成输入');return;}
  const {source,refs}=preview,input={refs,prompt:preview.prompt};
  if(preview.videoProfile){
    input.videoProfile=preview.videoProfile;
    input.videoInputMode=preview.videoInputMode;
  }
  const p=providers[kind];
  if(!p?.available){notify(p?.detail||'生成服务尚未就绪');return;}
  const guard=JSON.stringify([s.id,origin,kind]);
  if(submitting.has(guard)||jobs.some(j=>!j.done&&j.shotId===s.id&&j.origin===origin&&j.kind===kind))return;
  submitting.add(guard);inspect();
  const retryKey='mj-job:'+guard;
  try{
    await ProjectStore.flush();
    let previous;try{previous=JSON.parse(sessionStorage.getItem(retryKey));}catch{}
    const requestId=(previous?.prompt===prompt && previous?.source===source && previous?.input?.prompt===input.prompt &&
      previous.input.videoProfile===input.videoProfile && previous.input.videoInputMode===input.videoInputMode &&
      JSON.stringify(previous.input.refs)===JSON.stringify(refs) ? previous.requestId : '') || crypto.randomUUID();
    sessionStorage.setItem(retryKey,JSON.stringify({requestId,prompt,source,input}));
    const {job}=await ProjectStore.json('/api/jobs','POST',{requestId,shotId:s.id,origin,source,kind,prompt,preview:input});
    sessionStorage.removeItem(retryKey);jobs=[job,...jobs.filter(j=>j.id!==job.id)];
    notify('已提交'+(kind==='image'?'生图':'生视频')+'任务');renderJobs();void poll();
  }catch(e){notify(e.message);}
  finally{submitting.delete(guard);inspect();}
}
function renderJobs(){
  $('jobDot').hidden=!jobs.some(j=>!j.done);
  const labels={submitting:'正在提交',queued:'排队中',running:'生成中',processing:'生成中',completed:'已完成',succeeded:'已完成',failed:'失败',interrupted:'已中断',cancelled:'已取消'};
  $('jobsList').innerHTML=jobs.length?jobs.map(j=>'<div class="job-line">'+icon(typeIcons[j.kind])+'<div><strong>'+escapeHtml(data.shots.find(s=>s.id===j.shotId)?.title || '镜头')+' · '+(j.kind==='image'?'生图':'生视频')+'</strong><small>'+escapeHtml(labels[j.status]||j.status)+' '+escapeHtml(j.error||'')+'</small></div>'+(j.done&&j.result?'<button data-job="'+escapeHtml(j.id)+'">定位结果</button>':'')+'</div>').join(''):'<div class="jobs-empty">暂无生成任务。</div>';
}
function repaintRemote(){
  if(!data || page==='projects')return;
  $('playAll').disabled=!data.shots.length;
  if(page==='canvas' && canvasScope==='shot'){
    const index=data.shots.findIndex(s=>s.id===$('canvasView').dataset.shotId);
    if(index<0){current=0;selected='shot';goPage('canvas');return;}
    current=index;
  }else current=Math.max(0,Math.min(current,data.shots.length-1));
  if(!byId(selected))selected='shot';
  if(page==='canvas')refresh();else Panels.show(page);
}
async function poll(){
  if(polling || page==='projects')return;polling=true;
  try{
    const packet=await ProjectStore.json('/api/jobs');ProjectStore.connection(true);
    const changed=JSON.stringify(jobs)!==JSON.stringify(packet.jobs);
    jobs=packet.jobs;renderJobs();
    await ProjectStore.pollProject(packet.revision);
    if(changed && page==='canvas')ProjectStore.requestPaint();
    ProjectStore.idleRefresh();
  }catch{ProjectStore.connection(false);}
  finally{polling=false;}
}
window.openVideoSettings=()=>{
  const d=document.createElement('dialog');d.className='pv-dialog pv-edit-dialog';d.setAttribute('aria-label','配置视频账户');
  d.innerHTML='<header><div><small>视频生成</small><h2>配置视频账户</h2></div><button class="pv-icon" aria-label="关闭">×</button></header><form class="pv-edit-form" autocomplete="off"><label>漫剧专用 GlobalRouter API Key<input type="password" name="apiKey" autocomplete="new-password" placeholder="输入新的 API Key" required></label><output aria-live="polite"></output><div class="pv-edit-buttons"><button class="pv-button pv-primary">保存账户</button></div></form>';
  const form=d.querySelector('form'),input=form.elements.apiKey,output=form.querySelector('output'),submit=form.querySelector('button');
  d.querySelector('header button').onclick=()=>d.close();d.onclose=()=>{input.value='';d.remove();};
  form.onsubmit=async e=>{e.preventDefault();if(!input.value.trim())return;submit.disabled=true;output.textContent='正在保存…';
    try{await ProjectStore.json('/api/settings/video','POST',{apiKey:input.value.trim()});input.value='';providers=await ProjectStore.json('/api/providers');d.close();inspect();notify('视频账户配置已保存');}
    catch{output.textContent='配置未完成，请检查本地服务并重试。';submit.disabled=false;}
  };document.body.append(d);d.showModal();
};
function boot(){
  document.querySelector('.project-crumb b').textContent=data.projectName || '借雷锁天';
  document.querySelectorAll('[data-page]').forEach(el=>el.onclick=()=>navigatePage(el.dataset.page));
  $('playAll').onclick=()=>Panels.preview(0);
  $('addNode').onclick=()=>{if($('addMenu').hidden)openMenu();else closeMenu();};
  $('overview').onclick=()=>goPage('canvas');$('inspectOpen').onclick=()=>$('inspector').classList.add('revealed');
  document.addEventListener('pointerdown',e=>{if(!e.target.closest('#addMenu,#addNode'))closeMenu();});
  $('shotSelector').onchange=e=>window.focusShot(data.shots.findIndex(s=>s.id===e.target.value));
  $('pointerTool').onclick=()=>setTool('pointer');$('handTool').onclick=()=>setTool('hand');$('wireHelp').onclick=()=>{setTool('pointer');notify('从右侧端口拖到另一节点的左端口，也可依次点选两个端口。');};
  $('zoomIn').onclick=()=>zoom(transform.k*1.2);$('zoomOut').onclick=()=>zoom(transform.k/1.2);$('fit').onclick=()=>fit();
  const vp=$('viewport');vp.onpointerdown=beginPointer;vp.onpointermove=movePointer;vp.onpointerup=e=>endPointer(e);vp.onpointercancel=e=>endPointer(e,true);
  bindCanvasGestures(vp,{
    scaleBy:(ratio,cx,cy)=>{
      const r=vp.getBoundingClientRect();
      zoom(transform.k*ratio,Number.isFinite(cx)?cx-r.left:undefined,Number.isFinite(cy)?cy-r.top:undefined);
    },
    panBy:(dx,dy)=>{transform.x+=dx;transform.y+=dy;setTransform();},
    beforePinch:()=>{
      if(activeDrag?.kind==='node'){
        const d=activeDrag;d.n.x=d.initialX;d.n.y=d.initialY;
        d.el.style.left=d.n.x+'px';d.el.style.top=d.n.y+'px';d.el.classList.remove('dragging');paintEdges();
      }
      cancelWire();activeDrag=null;vp.classList.remove('dragging');
    }
  });
  $('nodes').onclick=e=>{
    const card=e.target.closest('.cnode');if(!card)return;
    const inputs=e.target.closest('.node-inputs');
    if(inputs){openNodeInputs(card.dataset.node,Boolean(inputs.dataset.mode),inputs.dataset.mode);return;}
    if(e.target.closest('.node-script-open')){goPage('script');return;}
    if(e.target.closest('.clip-play')){Panels.playAsset(byId(card.dataset.node).ref,current);return;}
    if(e.detail!==0)return;
    const port=e.target.closest('.port');if(!port)return;
    if(port.dataset.port==='out'){cancelWire();draftWire={from:card.dataset.node,pos:endpoint(byId(card.dataset.node),'out')};port.classList.add('linking');}
    else if(draftWire)finishWire(card.dataset.node);
  };
  $('nodes').onkeydown=e=>{if(e.target.classList.contains('cnode')&&(e.key==='Enter'||e.key===' ')){e.preventDefault();e.stopPropagation();selectNode(e.target.dataset.node);if(innerWidth<=820)$('inspector').classList.add('revealed');}};
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'){if(draftWire)cancelWire();closeMenu();$('inspector').classList.remove('revealed');return;}
    if(page!=='canvas'||canvasScope!=='shot'||document.querySelector('dialog[open]')||e.metaKey||e.ctrlKey||e.altKey||e.target.closest('input,textarea,select,[contenteditable],button,a'))return;
    if(e.key.toLowerCase()==='f')fit(false);if(e.key.toLowerCase()==='v')setTool('pointer');if(e.key.toLowerCase()==='h')setTool('hand');
    if(e.code==='Space'){e.preventDefault();spaceDown=true;vp.classList.add('space');}
  });
  function releaseSpace(){spaceDown=false;vp.classList.remove('space');}
  document.addEventListener('keyup',e=>{if(e.code==='Space')releaseSpace();});window.addEventListener('blur',releaseSpace);
  $('jobsOpen').onclick=()=>{renderJobs();$('jobDialog').showModal();};$('jobsClose').onclick=()=>$('jobDialog').close();
  $('jobsList').onclick=e=>{const id=e.target.closest('[data-job]')?.dataset.job,j=jobs.find(job=>job.id===id);if(!j)return;$('jobDialog').close();ProjectStore.json('/api/project').then(p=>ProjectStore.update(p)).then(()=>window.focusShotNode(data.shots.findIndex(s=>s.id===j.shotId),j.result)).catch(e=>notify(e.message));};
  new ResizeObserver(()=>{if(page==='canvas'&&canvasScope==='shot'&&!activeDrag)fit(true);}).observe(vp);
  setTool('pointer');renderJobs();setInterval(poll,2200);
}
function enterEditorFromUrl(){
  const target=location.hash.slice(1);
  const library=target.match(/^assets\/(migrated(?:\/trash)?|trash)$/);
  if(library){goPage('assets',library[1]);return;}
  const match=target.match(/^(script|canvas)\/(.+)$/);
  if(match){
    let id;try{id=decodeURIComponent(match[2]);}catch{goPage('canvas');return;}
    if(match[1]==='script'){goPage('script',id);return;}
    const i=data.shots.findIndex(s=>s.id===id);if(i>=0){window.focusShot(i);return;}
  }
  goPage(target==='script'||target==='assets'?target:'canvas');
}
function libraryRoute(){
  const path=location.hash.slice(1);
  if(!path || path==='projects')return {};
  if(!path.startsWith('projects/'))return null;
  const [,id,tab]=path.split('/');
  try{return {id:decodeURIComponent(id),tab};}catch{return {};}
}

let editorLoad, routeVersion=0;
async function loadEditor(){
  data=await ProjectStore.load({refresh:repaintRemote,blocked:()=>Boolean(activeDrag || window.Panels?.hasDraft() || window.inspectorHasDraft?.())});
  jobs=data.jobs||[];
  try{providers=await ProjectStore.json('/api/providers');}catch{}
  boot();
  window.offerLegacyDraft();
  window.addEventListener('focus',async()=>{
    if(page==='projects')return;
    try{
      const latest=await ProjectStore.json('/api/providers');
      if(JSON.stringify(providers)!==JSON.stringify(latest)){providers=latest;ProjectStore.requestPaint();}
    }catch{}
  });
}
async function enterFromUrl(){
  const version=++routeVersion;
  const route=libraryRoute();
  if(route){
    if(data && page!=='projects'){
      window.Panels.closeCanvasScript();
      closeMenu();cancelWire();
    }
    page='projects';
    document.body.dataset.surface='projects';
    document.querySelectorAll('[data-page]').forEach(b=>b.removeAttribute('aria-current'));
    document.querySelector('.library-entry')?.setAttribute('aria-current','page');
    window.ProjectLibrary.render($('projectLibrary'),route.id,route.tab);
    return;
  }
  window.ProjectLibrary.leave();
  document.body.dataset.surface='editor';
  document.querySelector('.library-entry')?.removeAttribute('aria-current');
  try{
    editorLoad ??= loadEditor();
    await editorLoad;
    if(version!==routeVersion)return;
    document.title=(data.projectName || '借雷锁天')+' · 漫剧创作台';
    enterEditorFromUrl();
    void poll();
  }catch(e){
    if(version!==routeVersion)return;
    const view=$('canvasView');view.hidden=false;view.replaceChildren();const box=document.createElement('div');box.className='load-failed';const title=document.createElement('h2');title.textContent='无法读取项目';const msg=document.createElement('p');msg.textContent=e.message;const retry=document.createElement('button');retry.className='gold';retry.textContent='重新连接';retry.onclick=()=>location.reload();box.append(title,msg,retry);view.append(box);
  }
}
document.addEventListener('DOMContentLoaded',()=>{
  document.querySelectorAll('[data-ico]').forEach(el=>el.innerHTML=icon(el.dataset.ico));
  // 项目库页面还没有加载项目数据时，左侧栏也要能切到画布/资产；具体加载交给路由。
  document.querySelectorAll('[data-page]').forEach(el=>el.onclick=()=>navigatePage(el.dataset.page));
  $('jobsOpen').onclick=()=>{
    if(!data){notify('进入项目后可查看生成任务');return;}
    renderJobs();$('jobDialog').showModal();
  };
  window.addEventListener('hashchange',enterFromUrl);
  void enterFromUrl();
});
