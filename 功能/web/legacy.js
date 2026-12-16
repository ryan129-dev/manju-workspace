(() => {
  function mergeDraft(official,legacy) {
    const state=structuredClone(official);
    for(const field of ['title','text']) if(typeof legacy.script?.[field]==='string'&&legacy.script[field].trim())state.script[field]=legacy.script[field];
    const edges={script:['shot'],asset:['shot','image','video'],shot:['image','video'],image:['video'],video:[]};
    const knownAssets=new Set(state.assets.filter(a=>a.type!=='video').map(a=>a.id));
    legacy.shots.forEach((old,i)=>{
      const index=state.shots.findIndex(s=>s.id===old.id);if(index<0)return;
      const shot=state.shots[index],graph=state.graphs[index],prev=legacy.graphs?.[i];
      for(const k of ['title','desc','camera'])if(typeof old[k]==='string' && (k!=='title'||old[k].trim()))shot[k]=old[k];
      if(Number.isFinite(old.duration)&&old.duration>0&&old.duration<=3600)shot.duration=old.duration;
      if(!prev?.nodes?.some(n=>n.id==='shot'&&n.kind==='shot')||!Array.isArray(prev.edges))return;
      for(const n of prev.nodes){
        if(!n || typeof n.id!=='string'|| !/^[A-Za-z0-9_.:-]{1,140}$/.test(n.id))continue;
        let target=graph.nodes.find(ex=>ex.id===n.id&&ex.kind===n.kind);
        if(!target&&n.kind==='asset'&&knownAssets.has(n.ref)){target={id:n.id,kind:'asset',ref:n.ref,w:210,x:8,y:168};graph.nodes.push(target);}
        if(!target)continue;
        for(const k of ['x','y'])if(Number.isFinite(n[k]))target[k]=n[k];
        const prompt=legacy.nodePrompts?.[i+':'+n.id];if(prompt&&typeof prompt==='object'){
          const valid={};for(const key of ['image','video'])if(typeof prompt[key]==='string')valid[key]=prompt[key];
          if(Object.keys(valid).length)(state.nodePrompts||={})[shot.id+':'+n.id]=valid;
        }
      }
      const map=new Map(graph.nodes.map(n=>[n.id,n])),seen=new Set();
      graph.edges=prev.edges.filter(e=>{
        if(!e||!edges[map.get(e.from)?.kind]?.includes(map.get(e.to)?.kind))return false;
        const key=e.from+'/'+e.to;if(seen.has(key))return false;seen.add(key);return true;
      }).map(({from,to})=>({from,to}));
    });
    return state;
  }
  window.offerLegacyDraft=()=>{
    let raw,legacy;
    try{raw=localStorage.getItem('manju.design.borrowed-thunder.v1');legacy=JSON.parse(raw);}catch{return;}
    if(!Array.isArray(legacy?.shots)||!Array.isArray(legacy.graphs))return;
    const entry=document.createElement('button');entry.className='legacy-button';entry.textContent='设计稿草稿';
    document.querySelector('.top-actions').prepend(entry);
    entry.onclick=async()=>{
      let initial=false;
      try{await ProjectStore.flush();const fresh=await ProjectStore.json('/api/project');await ProjectStore.update(fresh);initial=fresh.revision===1;}catch{}
      const d=document.createElement('dialog');d.className='pv-dialog pv-edit-dialog';d.setAttribute('aria-label','设计稿草稿');
      d.innerHTML='<header><h2>设计稿草稿</h2><button type="button" class="pv-icon" aria-label="关闭">×</button></header><div class="pv-edit-form"><p></p><div class="pv-edit-buttons"><button class="pv-button" data-download>下载原草稿</button>'+(initial?'<button class="pv-button pv-primary" data-import>迁入当前项目</button>':'')+'</div></div>';
      d.querySelector('p').textContent=initial?'可迁入已有样片镜号对应的剧本、分镜、节点位置、参考关系和提示词。设计稿中的模拟生成保留在原草稿中。':'项目已开始编辑。可下载原草稿以核对、恢复其中的文本和画布记录。';
      d.querySelector('[data-download]').onclick=()=>{const url=URL.createObjectURL(new Blob([raw],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='漫剧设计稿草稿.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),4000);};
      const migrate=d.querySelector('[data-import]');
      if(migrate)migrate.onclick=async()=>{
        migrate.disabled=true;
        try {
          const fresh=await ProjectStore.json('/api/project');
          if(fresh.revision!==1)throw new Error('项目已有更新，原草稿仍可下载。');
          const migrated=mergeDraft(fresh.state,legacy);
          const result=await ProjectStore.json('/api/project','PUT',{revision:fresh.revision,state:migrated});
          await ProjectStore.update(result);d.close();notify('设计稿修改已迁入项目');
        }catch(e){d.querySelector('p').textContent=e.message;migrate.disabled=false;}
      };
      d.querySelector('header button').onclick=()=>d.close();d.onclose=()=>d.remove();document.body.append(d);d.showModal();
    };
  };
})();
