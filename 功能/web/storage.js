/* Revisioned project synchronization. Graph arrays follow the order of the shot list on the wire. */
(() => {
  const clone = value => value === undefined ? undefined : structuredClone(value);
  function same(a,b) {
    if(a===b)return true;
    if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
    const keys=Object.keys(a);
    return keys.length===Object.keys(b).length && keys.every(k=>Object.hasOwn(b,k)&&same(a[k],b[k]));
  }
  const keyed = (list, field) => Array.isArray(list) && list.every(x => x && typeof x === 'object' && (field === 'edges' ? typeof x.from === 'string' && typeof x.to === 'string' : typeof x.id === 'string'));
  const keyOf = (obj,field) => field === 'edges' ? JSON.stringify([obj.from,obj.to]) : obj.id;
  function normalize(state) {
    const value = clone(state);
    value.graphs = value.shots.map((shot,i) => ({...value.graphs[i],id:shot.id}));
    return value;
  }
  function wire(value) {
    const mapped = new Map(value.graphs.map(({id,...g}) => [id,g]));
    return {...value,graphs:value.shots.map(s => mapped.get(s.id) || {nodes:[],edges:[]})};
  }
  function merge(base,local,remote,conflicts,decisions,path=[]) {
    if (same(local,remote) || same(base,remote)) return clone(local);
    if (same(local,base)) return clone(remote);
    const field = path.at(-1);
    if ([base,local,remote].every(v => keyed(v,field))) {
      const maps = [base,local,remote].map(arr => new Map(arr.map(x => [keyOf(x,field),x])));
      const keys = [...new Set([...maps[2].keys(),...maps[1].keys()])];
      return keys.map(k => merge(...maps.map(m => m.get(k)),conflicts,decisions,[...path,k])).filter(v=>v!==undefined);
    }
    const obj = v => v && typeof v === 'object' && !Array.isArray(v);
    if ((base===undefined || obj(base)) && obj(local) && obj(remote)) {
      const out = {};
      for (const k of new Set([...Object.keys(local),...Object.keys(remote),...Object.keys(base||{})])) {
        const val = merge(base?.[k],local[k],remote[k],conflicts,decisions,[...path,k]);
        if (val!==undefined) Object.defineProperty(out,k,{value:val,configurable:true,enumerable:true,writable:true});
      }
      return out;
    }
    const key = JSON.stringify(path); conflicts.push({key,path,local,remote});
    return clone(decisions[key] === 'remote' ? remote : local);
  }
  function combine(original,working,latest,choices={}) {
    const a=normalize(original),b=normalize(working),c=normalize(latest),conflicts=[];
    b.jobs=c.jobs;a.jobs=c.jobs;
    return {state:wire(merge(a,b,c,conflicts,choices)),conflicts};
  }
  function commitValue(to,from,field='') {
    if (Array.isArray(to) && Array.isArray(from)) {
      const list = keyed(to,field) && keyed(from,field);
      const map = list ? new Map(to.map(x=>[keyOf(x,field),x])) : null;
      const values = from.map((v,i)=>commitValue(list ? map.get(keyOf(v,field)) : to[i],v));
      to.splice(0,to.length,...values);return to;
    }
    if (to && from && typeof to==='object' && typeof from==='object' && !Array.isArray(to) && !Array.isArray(from)) {
      for (const k of Object.keys(to)) if (!(k in from)) delete to[k];
      for (const k of Object.keys(from)) to[k]=commitValue(to[k],from[k],k);
      return to;
    }
    return clone(from);
  }
  let revision=0,base,live,dirty=false,busy=null,timer,pendingConflict=null,deferredRefresh=false,connected=true;
  let tabId;
  try {tabId=sessionStorage.getItem('mj-tab') || crypto.randomUUID();sessionStorage.setItem('mj-tab',tabId);} catch {tabId='current';}
  const draftKey='mj-project-draft:'+tabId;
  let hooks={};
  const badge=()=>document.querySelector('.draft-status');
  function status(s,action='') {
    const el=badge();if(!el)return;
    el.textContent=s;el.dataset.action=action;el.title=action==='conflict'?'点击逐项处理保存冲突':action==='retry'?'点击重新连接并保存':'';
    el.disabled=!action;
  }
  function remember() {
    try {if(dirty||pendingConflict)sessionStorage.setItem(draftKey,JSON.stringify({revision,base,live}));else sessionStorage.removeItem(draftKey);}catch{}
  }
  function connection(up) {
    if(up===connected)return;
    connected=up;
    if(!pendingConflict&&!busy){
      if(!up)status(dirty?'离线草稿 · 重试':'离线 · 可编辑',dirty?'retry':'');
      else if(!dirty)status('已保存');
    }
  }
  function apply(state) {
    live=commitValue(live,state);window.studioData=live;
  }
  const blockedView=()=>hooks.blocked?.() || document.querySelector('dialog[open], .pv-script-form, .desc-input') || document.activeElement?.matches('input,textarea,select,[contenteditable=true]');
  function paint() {if(blockedView())deferredRefresh=true;else {deferredRefresh=false;hooks.refresh?.();}}
  async function json(path,method='GET',body) {
    const r=await fetch(path,{method,cache:'no-store',headers:body ? {'Content-Type':'application/json'} : {},body:body ? JSON.stringify(body) : undefined});
    const value=await r.json();if(!r.ok){const e=new Error(value.error || ('请求失败 '+r.status));e.status=r.status;e.value=value;throw e;}return value;
  }
  function absorb(packet,choices) {
    const combined=combine(base,live,packet.state,choices);
    if(combined.conflicts.length && !choices) {
      pendingConflict={packet,issues:combined.conflicts};dirty=true;remember();status('保存冲突 · 查看','conflict');return false;
    }
    const changed=!same(live,combined.state);
    base=clone(packet.state);revision=packet.revision;apply(combined.state);pendingConflict=null;dirty=!same(base,live);remember();
    if(changed)paint();return true;
  }
  function changed() {
    dirty=true;remember();clearTimeout(timer);
    if(pendingConflict){status('保存冲突 · 查看','conflict');return;}
    status('等待保存');timer=setTimeout(()=>flush().catch(()=>{}),350);
  }
  async function drain() {
    if(pendingConflict)throw new Error('请先处理项目保存冲突');
    while(dirty) {
      const sent=clone(live),rev=revision;status('保存中…');
      let packet;
      try {
        packet=await json('/api/project','PUT',{revision:rev,state:sent});
      } catch(e) {
        if(e.status===409 && e.value?.state) {
          if(!absorb(e.value))throw new Error('请先处理项目保存冲突');
          continue;
        }
        status('未保存 · 重试','retry');remember();throw e;
      }
      // Edits made during the request remain pending against the acknowledged snapshot.
      base=sent;
      if(!absorb(packet))throw new Error('请先处理项目保存冲突');
    }
    status('已保存');remember();
  }
  async function flush() {
    clearTimeout(timer);if(busy) {await busy;if(dirty)return flush();return;}
    busy=drain();try {await busy;}finally{busy=null;}
  }
  function conflictDialog() {
    if(!pendingConflict)return;
    const d=document.createElement('dialog');d.className='pv-dialog pv-edit-dialog';d.setAttribute('aria-label','解决保存冲突');
    const head=document.createElement('header');const title=document.createElement('h2');title.textContent='解决保存冲突';head.append(title);d.append(head);
    const form=document.createElement('form');form.className='pv-edit-form';d.append(form);
    const intro=document.createElement('p');intro.textContent='同一处内容也在其他窗口发生了变化。当前草稿已保留，请逐项选择要保存的版本。';form.append(intro);
    const choices={};
    for(const issue of pendingConflict.issues) {
      const label=document.createElement('label');label.textContent=issue.path.join(' / ');const select=document.createElement('select');
      for(const val of ['local','remote']) {
        const o=document.createElement('option');o.value=val;const v=issue[val];
        o.textContent=(val==='local'?'我的草稿 · ':'服务器 · ')+(v===undefined?'删除':typeof v==='string'?v:JSON.stringify(v));select.append(o);
      }
      choices[issue.key]='local';select.onchange=()=>choices[issue.key]=select.value;label.append(select);form.append(label);
    }
    const foot=document.createElement('div');foot.className='pv-edit-buttons';
    const later=document.createElement('button');later.type='button';later.className='pv-button';later.textContent='保留草稿，稍后处理';later.onclick=()=>d.close();
    const save=document.createElement('button');save.className='pv-button pv-primary';save.textContent='应用并保存';foot.append(later,save);form.append(foot);
    form.onsubmit=e=>{e.preventDefault();const p=pendingConflict.packet;d.close();absorb(p,choices);dirty=true;flush().catch(()=>{});};
    d.onclose=()=>{d.remove();paint();};document.body.append(d);d.showModal();
  }
  async function load(callbacks) {
    hooks=callbacks;
    let cached;
    try {
      let raw=sessionStorage.getItem(draftKey);
      if(!raw){
        raw=localStorage.getItem(draftKey);
        if(raw){sessionStorage.setItem(draftKey,raw);localStorage.removeItem(draftKey);}
      }
      cached=JSON.parse(raw);
    }catch{}
    let p;
    try{p=await json('/api/project');}catch(e){if(!cached?.base)throw e;}
    if(cached?.base && cached.live) {
      base=cached.base;apply(cached.live);revision=cached.revision;dirty=true;
      if(p && absorb(p))changed();
      else if(!p)status('离线草稿 · 重试','retry');
    } else {
      base=clone(p.state);revision=p.revision;apply(p.state);status('已保存');
    }
    badge().onclick=()=>{if(pendingConflict)conflictDialog();else flush().catch(()=>{});};
    window.addEventListener('online',()=>{if(dirty)flush().catch(()=>{});});
    window.addEventListener('offline',()=>connection(false));
    window.addEventListener('beforeunload',e=>{if(dirty){remember();e.preventDefault();e.returnValue='';}});
    return live;
  }
  async function update(p,background=false) {
    if(busy)await busy.catch(()=>{});
    // An editor can open while the snapshot request or a previous save is in flight.
    // The next poll fetches a fresh snapshot after the editor commits or cancels.
    if((background && blockedView()) || pendingConflict || p.revision<=revision)return;
    if(absorb(p)){if(dirty)changed();else status('已保存');}
  }
  async function pollProject(serverRevision) {
    if(serverRevision>revision && !pendingConflict && !blockedView())
      await update(await json('/api/project'),true);
  }
  function idleRefresh(){if(deferredRefresh&&!blockedView())paint();}
  window.ProjectStore={load,changed,flush,update,pollProject,json,connection,idleRefresh,requestPaint:paint,editing:blockedView,revision:()=>revision};
})();
