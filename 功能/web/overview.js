/* Scene canvas. Shot order belongs to the script, production links to each shot graph. */
(() => {
  const ns = 'http://www.w3.org/2000/svg';
  const canvases = new WeakMap();
  const pad = n => String(n).padStart(2, '0');
  const columns = {
    source: {x:20, width:222, title:'剧本与参考'},
    shot:   {x:330, width:257, title:'分镜顺序'},
    image:  {x:655, width:192, title:'关键帧'},
    video:  {x:907, width:192, title:'视频'}
  };
  function create(tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }
  function button(cls, text, action) {
    const el = create('button', cls, text);
    el.type = 'button';
    el.onclick = action;
    return el;
  }
  function imagePreview(asset, fallback) {
    const src = asset?.image || fallback;
    if (!src) return create('span', 'empty-media', '暂无画面');
    const img = create('img');
    img.loading = 'lazy';
    img.decoding = 'async';
    img.draggable = false;
    img.alt = '';
    img.src = asset?.id ? '/api/media/'+encodeURIComponent(asset.id)+'/thumb' : src;
    if (asset?.id) img.onerror = () => { img.onerror = null; img.src = src; };
    return img;
  }
  function sceneProjection(data) {
    const assets = new Map(data.assets.map(a=>[a.id,a]));
    const script = {key:'script',kind:'script',title:data.script.title,shots:new Set()};
    const sources = new Map([[script.key,script]]);
    const rows = [], links = [];
    data.shots.forEach((shot,index) => {
      const graph = data.graphs[index];
      const row = {shot,index,images:[],videos:[],key:'shot:'+index};
      const keys = new Map();
      for (const n of graph?.nodes || []) {
        if (n.kind==='script') keys.set(n.id,'script');
        else if (n.kind==='shot') { keys.set(n.id,row.key); row.node=n; }
        else if (n.kind==='asset' && assets.has(n.ref)) {
          const key = 'asset:'+n.ref;
          if (!sources.has(key)) sources.set(key,{key,kind:'asset',asset:assets.get(n.ref),index,id:n.id,shots:new Set()});
          keys.set(n.id,key);
        } else if (n.kind==='image' || n.kind==='video') {
          const key = JSON.stringify([index,n.id]);
          keys.set(n.id,key);
          (n.kind==='image'?row.images:row.videos).push({key,node:n,asset:assets.get(n.ref)});
        }
      }
      for (const e of graph?.edges || []) {
        const from = keys.get(e.from), to = keys.get(e.to);
        if (!from || !to || from===to) continue;
        sources.get(from)?.shots.add(index);
        links.push({from,to,index});
      }
      rows.push(row);
    });
    return {sources:[...sources.values()],rows,links};
  }

  function renderSceneCanvas(host, actions) {
    const old = canvases.get(host);
    const scroll = old ? {x:old.viewport.scrollLeft,y:old.viewport.scrollTop} : null;
    old?.observer.disconnect();
    host.classList.add('ov-scene');
    host.innerHTML = '<div class="ov-scene-toolbar"><div class="ov-position"></div><div class="ov-scene-actions"></div></div><div class="ov-viewport" tabindex="0" role="region" aria-label="整场分镜节点画布，拖动空白处平移，滚轮或双指缩放"><div class="ov-plane"><div class="ov-scaled"><div class="ov-board"></div></div></div></div><div class="ov-footer"><span class="ov-summary"></span><div class="ov-tools" title="滚轮缩放，按住 Shift 滚动或拖动画布平移"><button type="button" data-zoom="out" aria-label="缩小整场画布">−</button><output aria-label="缩放比例"></output><button type="button" data-zoom="in" aria-label="放大整场画布">＋</button><button type="button" data-zoom="fit" title="显示整张画布">适配</button></div></div>';
    const data = window.studioData;
    const {sources,rows,links} = sceneProjection(data);
    const activeColumns = {...columns};
    if (!rows.length) delete activeColumns.shot;
    if (!rows.some(row=>row.images.length)) delete activeColumns.image;
    if (!rows.some(row=>row.videos.length)) delete activeColumns.video;
    if (activeColumns.video && !activeColumns.image) activeColumns.video = {...columns.video,x:columns.image.x};
    const lastColumn = Object.values(activeColumns).at(-1);
    const width = lastColumn.x + lastColumn.width + 20;
    const viewport = host.querySelector('.ov-viewport'), board = host.querySelector('.ov-board'), scaled = host.querySelector('.ov-scaled');
    const stage = {viewport,factor:old?.factor ?? 1,auto:old?.auto ?? 'readable',observer:null};
    canvases.set(host,stage);
    const nextShot = create('select','ov-jump');
    nextShot.setAttribute('aria-label','定位分镜');
    nextShot.add(new Option('定位分镜…',''));
    rows.forEach(({shot,index})=>nextShot.add(new Option('SH '+pad(index+1)+' · '+shot.title,String(index))));
    host.querySelector('.ov-position').append(rows.length ? nextShot : create('span','','暂无分镜'));
    const tools = host.querySelector('.ov-scene-actions');
    tools.append(button('ov-script-shortcut','阅读剧本',()=>actions.openScript('')),button('ov-add-shot','＋ 新增分镜',actions.addShot));
    host.querySelector('.ov-summary').append(create('span','ov-order-key','分镜顺序'),create('span','ov-input-key','制作连线'));
    const wireLayer = document.createElementNS(ns,'svg');
    wireLayer.setAttribute('class','ov-wires');
    wireLayer.setAttribute('aria-hidden','true');
    board.append(wireLayer);
    Object.values(activeColumns).forEach(col=>{
      const label = create('div','ov-label',col.title);
      label.style.left = col.x+'px';
      board.append(label);
    });

    const points = new Map(), names = new Map(), items = [];
    function position(el, key, kind, top, height, title, shots) {
      const {x,width:w} = activeColumns[kind];
      Object.assign(el.style,{left:x+'px',width:w+'px',top:top+'px',height:height+'px'});
      el.dataset.key = key;
      board.append(el);
      points.set(key,{x,w,top,height,y:top+height/2,el});
      names.set(key,title);
      items.push({el,shots});
    }
    function inputPreview(index,node,clickable) {
      const markup = node && actions.inputCard?.(index,node);
      if (!markup) return null;
      const preview = clickable ? button('ov-input-preview',null,()=>actions.openNode(index,node.id)) : create('span','ov-input-preview');
      if (clickable) preview.setAttribute('aria-label','查看镜头 '+pad(index+1)+' 的参考图和 Prompt');
      preview.innerHTML = markup;
      return preview;
    }
    const shotHeight = actions.inputCard ? 172 : 116;
    const outputHeight = actions.inputCard ? 158 : 102;
    let rowTop = 54;
    rows.forEach(row=>{
      const {index,shot,key} = row, membership = new Set([index]);
      row.top = rowTop;
      const card = create('article','ov-card ov-shot');
      const open = button('ov-shot-open',null,()=>actions.openShot(index));
      open.setAttribute('aria-label','打开镜头 '+pad(index+1)+' '+shot.title);
      const shotSrc = window.shotPoster(index);
      const poster = row.images.findLast(r=>r.asset?.image===shotSrc)?.asset;
      const picture = create('span','ov-shot-picture');
      picture.append(imagePreview(poster,shotSrc));
      const stamp = create('span','ov-shot-stamp','SH '+pad(index+1));
      picture.append(stamp);
      const copy = create('span','ov-shot-copy');
      copy.append(create('small','',Number(shot.duration || 0)+' 秒'),create('strong','',shot.title),create('span','ov-shot-desc',shot.desc));
      open.append(picture,copy);
      const edit = button('ov-shot-edit','编辑',()=>actions.editShot(index));
      edit.setAttribute('aria-label','编辑镜头 '+pad(index+1)+' '+shot.title);
      card.append(open,edit);
      const shotInputs=inputPreview(index,row.node,true);
      if (shotInputs) card.append(shotInputs);
      position(card,key,'shot',rowTop,shotHeight,shot.title,membership);
      for (const [kind,bucket] of [['image',row.images],['video',row.videos]]) {
        bucket.forEach(({key:outputKey,node,asset},j)=>{
          const kindLabel = kind==='image'?'关键帧':'视频';
          const title = node.title || asset?.title || (shot.title+' · '+kindLabel);
          const output = button('ov-card ov-output ov-'+kind,null,()=>actions.openNode(index,node.id));
          output.setAttribute('aria-label','查看镜头 '+pad(index+1)+' '+title+'的生成详情');
          const picture = create('span','ov-output-picture');
          picture.append(asset?.sample && kind==='video' ? imagePreview(null,shot.image) : imagePreview(asset,node.image));
          const line = create('span','ov-output-line');
          line.append(create('strong','',title),create('small','',node.version || (bucket.length>1?'第 '+(j+1)+' 版':kindLabel)));
          output.append(picture,line);
          const outputInputs=inputPreview(index,node,false);
          if(outputInputs) output.append(outputInputs);
          position(output,outputKey,kind,rowTop+7+j*(outputHeight+10),outputHeight,title,membership);
        });
      }
      rowTop += Math.max(shotHeight+38,Math.max(row.images.length,row.videos.length)*(outputHeight+10)+32);
    });

    let sourceBottom = 54;
    const documents = data.assets.filter(a=>a.type==='剧本' && !a.trashed);
    sources.forEach((source,index)=>{
      const script = source.kind==='script';
      const height = script ? (documents.length?146:106) : 58;
      const top = index===0 ? 54 : Math.max(sourceBottom+12,(rows[source.index]?.top ?? 54)+24);
      let card;
      if (script) {
        card = create('article','ov-card ov-source ov-script');
        const open = button('ov-read-script',null,()=>actions.openScript(''));
        open.setAttribute('aria-label','阅读当前场次剧本 '+source.title);
        const excerpt = data.script.text.split(/\r?\n/).map(s=>s.trim()).find(s=>s && !/^#{1,6}\s/.test(s));
        open.append(create('small','','当前场次 · 工作稿'),create('strong','',source.title),create('span','ov-script-excerpt',excerpt || (data.script.text.trim()?'阅读剧本':'填写本场剧本')));
        card.append(open);
        if (documents.length) {
          const select = create('select','ov-script-files');
          select.setAttribute('aria-label','阅读资产库剧本原文');
          select.add(new Option('阅读资产库剧本…',''));
          documents.forEach(a=>select.add(new Option(a.title,a.id)));
          select.onchange = () => { const id=select.value; select.selectedIndex=0; if(id) actions.openScript(id); };
          card.append(select);
        }
      } else {
        const a = source.asset;
        card = button('ov-card ov-source',null,()=>actions.openNode(source.index,source.id));
        card.append(imagePreview(a));
        const copy = create('span','ov-source-copy');
        const type = {character:'角色',scene:'场景',prop:'道具',image:'图像',video:'视频'}[a.type] || a.type;
        copy.append(create('small','',type+' · '+source.shots.size+' 镜引用'),create('strong','',a.title));
        card.append(copy);
      }
      position(card,source.key,'source',top,height,source.title || source.asset?.title || '场次工作稿',source.shots);
      sourceBottom = top+height;
    });
    const height = Math.max(rowTop,sourceBottom)+16;
    board.style.width = width+'px';
    board.style.height = height+'px';
    wireLayer.setAttribute('width',width);
    wireLayer.setAttribute('height',height);
    function draw(pathData, cls, from, to, shots) {
      const path = document.createElementNS(ns,'path');
      path.setAttribute('d',pathData);
      if (cls) path.setAttribute('class',cls);
      const title = document.createElementNS(ns,'title');
      title.textContent = names.get(from)+' → '+names.get(to);
      path.append(title);
      wireLayer.append(path);
      items.push({el:path,shots});
    }
    const sourceLanes = new Map(sources.map((s,i)=>[s.key,i%6]));
    links.forEach(({from,to,index})=>{
      const a=points.get(from), b=points.get(to);
      if (!a || !b) return;
      const start=a.x+a.w, end=b.x, control=Math.max(24,(end-start)*.45);
      const lane=start+20+(sourceLanes.get(from) || 0)*7;
      const direct = 'M '+start+' '+a.y+' C '+(start+control)+' '+a.y+' '+(end-control)+' '+b.y+' '+end+' '+b.y;
      const routed = sourceLanes.has(from) && Math.abs(a.y-b.y)>100 && end===columns.shot.x;
      draw(routed?'M '+start+' '+a.y+' H '+lane+' V '+b.y+' H '+end:direct,'',from,to,new Set([index]));
    });
    for (let i=1;i<rows.length;i++) {
      const from=rows[i-1].key,to=rows[i].key,a=points.get(from),b=points.get(to);
      const x=a.x+a.w/2, bottom=b.top-3;
      draw('M '+x+' '+(a.top+a.height)+' V '+bottom+' m -4 -5 l 4 5 4 -5','ov-order-wire',from,to,new Set([i-1,i]));
    }
    let hovered=null, focused=null;
    function highlight() {
      const active=hovered ?? focused;
      items.forEach(({el,shots})=>{
        el.classList.toggle('ov-muted',active!==null && !shots.has(active));
        el.classList.toggle('ov-emphasis',active!==null && shots.has(active));
      });
    }
    rows.forEach(row=>{
      for (const key of [row.key,...row.images.map(o=>o.key),...row.videos.map(o=>o.key)]) {
        const el=points.get(key).el;
        el.onpointerenter = () => {hovered=row.index;highlight();};
        el.onpointerleave = () => {hovered=null;highlight();};
        el.onfocusin = () => {focused=row.index;highlight();};
        el.onfocusout = () => {focused=null;highlight();};
      }
    });
    function wholeFactor(){
      return Math.min(1.2,(viewport.clientWidth-32)/width,(viewport.clientHeight-32)/height);
    }
    function scale(value) {
      stage.factor = Math.min(4,Math.max(Math.min(.2,wholeFactor()),value));
      scaled.style.width=width*stage.factor+'px';scaled.style.height=height*stage.factor+'px';
      board.style.transform='scale('+stage.factor+')';
      host.querySelector('output').textContent=Math.round(stage.factor*100)+'%';
    }
    function fit() {
      if (!viewport.clientWidth || !viewport.clientHeight) return;
      if(stage.auto==='whole'){
        scale(wholeFactor());
        place(width/2,height/2,viewport.clientWidth/2,viewport.clientHeight/2);
        return;
      }
      const readable = viewport.clientWidth<640 ? Math.min(1.08,(viewport.clientWidth-32)/columns.shot.width) : .73;
      scale(Math.min(1.2,Math.max(readable,(viewport.clientWidth-32)/width)));
    }
    function place(x,y,viewX,viewY){
      const boardRect=board.getBoundingClientRect(), view=viewport.getBoundingClientRect();
      viewport.scrollBy(boardRect.left+x*stage.factor-view.left-viewX,boardRect.top+y*stage.factor-view.top-viewY);
    }
    function zoomBy(ratio,cx,cy){
      const before=board.getBoundingClientRect(),view=viewport.getBoundingClientRect();
      cx=cx??(view.left+viewport.clientWidth/2);cy=cy??(view.top+viewport.clientHeight/2);
      const x=(cx-before.left)/stage.factor,y=(cy-before.top)/stage.factor;
      stage.auto=false;scale(stage.factor*ratio);place(x,y,cx-view.left,cy-view.top);
    }
    function scrollToShot(index,focus) {
      const p=points.get(rows[index]?.key);
      if (!p) return;
      place(p.x+p.w/2,index===0?0:p.top,viewport.clientWidth/2,index===0?16:24);
      if(focus) p.el.querySelector('button').focus({preventScroll:true});
    }
    nextShot.onchange=()=>{if(nextShot.value!=='')scrollToShot(Number(nextShot.value),true);nextShot.selectedIndex=0;};
    host.querySelector('.ov-tools').onclick=e=>{
      const mode=e.target.closest('button')?.dataset.zoom;
      if (!mode) return;
      if(mode==='fit'){stage.auto='whole';fit();}
      else zoomBy(mode==='out'?1/1.2:1.2);
    };
    const plane=viewport.querySelector('.ov-plane');
    // A margin around the graph lets zoom keep even its edge nodes under the cursor.
    function resizeMargins(){plane.style.padding=viewport.clientHeight+'px '+viewport.clientWidth+'px';}
    resizeMargins();
    if (stage.auto) fit(); else scale(stage.factor);
    if (scroll && rows.length) viewport.scrollTo(scroll.x,scroll.y);
    else if (viewport.clientWidth<640 && rows.length) scrollToShot(0,false);
    else place(width/2,0,viewport.clientWidth/2,16);
    let viewWidth=viewport.clientWidth,viewHeight=viewport.clientHeight;
    stage.observer=new ResizeObserver(()=>{
      if(!viewport.clientWidth || (viewport.clientWidth===viewWidth && viewport.clientHeight===viewHeight))return;
      const before=board.getBoundingClientRect(),v=viewport.getBoundingClientRect();
      const centerX=(v.left+viewWidth/2-before.left)/stage.factor,centerY=(v.top+viewHeight/2-before.top)/stage.factor;
      viewWidth=viewport.clientWidth;viewHeight=viewport.clientHeight;resizeMargins();
      if(stage.auto)fit();
      if(stage.auto!=='whole')place(centerX,centerY,viewWidth/2,viewHeight/2);
    });
    stage.observer.observe(viewport);
    bindCanvasGestures(viewport,{scaleBy:zoomBy,panBy:(dx,dy)=>viewport.scrollBy(-dx,-dy),singleTouchPan:true});
    let pan=null;
    viewport.onpointerdown=e=>{
      if(e.pointerType==='touch'||(e.button!==0&&e.button!==1)||
        (e.button===0 && e.target.closest('.ov-card,button,select')))return;
      e.preventDefault();pan={id:e.pointerId,x:e.clientX,y:e.clientY,left:viewport.scrollLeft,top:viewport.scrollTop};
      viewport.setPointerCapture(e.pointerId);viewport.classList.add('ov-panning');
    };
    viewport.onpointermove=e=>{if(pan?.id===e.pointerId)viewport.scrollTo(pan.left+pan.x-e.clientX,pan.top+pan.y-e.clientY);};
    viewport.onlostpointercapture=()=>{pan=null;viewport.classList.remove('ov-panning');};
  }
  window.renderSceneCanvas=renderSceneCanvas;
  window.openOverview=()=>window.go('canvas');
})();
