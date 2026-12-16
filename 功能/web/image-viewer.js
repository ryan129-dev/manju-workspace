/* The library, canvas inspector and overview use the same original-image viewer. */
export function openImageViewer(items, start = 0, onClose) {
  if (!items.length) return;
  const dialog = document.createElement('dialog');
  dialog.className = 'pv-dialog image-viewer';
  dialog.setAttribute('aria-label', '大图预览');
  dialog.innerHTML = `<header><div><h2></h2><small aria-live="polite"></small></div>
    <button type="button" class="pv-icon" data-tool="close" aria-label="关闭大图">✕</button></header>
    <div class="iv-stage" tabindex="0" aria-label="原图，可拖动查看"><div class="iv-plane"><img draggable="false" alt=""></div></div>
    <footer><div class="iv-nav"><button class="pv-button" data-tool="prev" aria-label="上一张">‹</button><span></span><button class="pv-button" data-tool="next" aria-label="下一张">›</button></div>
    <div class="iv-tools"><button class="pv-button" data-tool="out" aria-label="缩小图片">−</button><output></output><button class="pv-button" data-tool="in" aria-label="放大图片">＋</button>
    <button class="pv-button" data-tool="actual">原始大小</button><button class="pv-button" data-tool="fit">适应窗口</button></div></footer>`;
  const stage = dialog.querySelector('.iv-stage'), img = stage.querySelector('img');
  const status = dialog.querySelector('small'), percent = dialog.querySelector('output');
  const button = name => dialog.querySelector('[data-tool="'+name+'"]');
  let index = start, scale = 1, fit = true, ready = false, drag;
  function fitScale() {
    return Math.min(stage.clientWidth / img.naturalWidth, stage.clientHeight / img.naturalHeight, 1);
  }
  function size(value, x = stage.clientWidth/2, y = stage.clientHeight/2) {
    if (!ready) return;
    const before = img.getBoundingClientRect(), bounds = stage.getBoundingClientRect();
    const px = bounds.left+x, py = bounds.top+y;
    const u = (px-before.left)/before.width, v = (py-before.top)/before.height;
    scale = Math.max(Math.min(fitScale(), 0.1), Math.min(8, value));
    img.style.width = Math.max(1, Math.round(img.naturalWidth*scale))+'px';
    img.style.height = Math.max(1, Math.round(img.naturalHeight*scale))+'px';
    const after = img.getBoundingClientRect();
    stage.scrollLeft += after.left+after.width*u-px;
    stage.scrollTop += after.top+after.height*v-py;
    percent.value = Math.round(scale*100)+'%';
    stage.classList.toggle('can-pan', stage.scrollWidth>stage.clientWidth || stage.scrollHeight>stage.clientHeight);
  }
  function load() {
    ready = false; fit = true; percent.value = '—'; img.style.visibility = 'hidden';
    const item = items[index];
    dialog.querySelector('h2').textContent = item.title;
    dialog.querySelector('.iv-nav span').textContent = (index+1)+' / '+items.length;
    dialog.querySelector('.iv-nav').hidden = items.length===1;
    button('prev').disabled = index===0; button('next').disabled = index===items.length-1;
    status.textContent = '正在载入原图…'; img.alt = item.title;
    img.onload = () => {
      ready = true; img.style.visibility = '';
      status.textContent = img.naturalWidth+' × '+img.naturalHeight;
      size(fitScale()); stage.scrollTo(0,0);
    };
    img.onerror = () => { ready=false; status.textContent='原图读取失败'; };
    img.src = item.src;
  }
  function act(tool) {
    if (tool==='close') return dialog.close();
    if (tool==='next' && index+1<items.length) { index++; load(); return; }
    if (tool==='prev' && index>0) { index--; load(); return; }
    if (!ready || !['fit','actual','in','out'].includes(tool)) return;
    fit = tool==='fit';
    size(fit ? fitScale() : tool==='actual' ? 1 : scale*(tool==='in' ? 1.4 : 1/1.4));
  }
  dialog.onclick = e => { const b=e.target.closest('[data-tool]'); if(b) act(b.dataset.tool); };
  stage.ondblclick = () => act(fit ? 'actual' : 'fit');
  stage.addEventListener('wheel', e => {
    e.preventDefault(); if (!ready) return;
    const box=stage.getBoundingClientRect(); fit=false;
    size(scale*Math.exp(-Math.sign(e.deltaY)*0.16), e.clientX-box.left, e.clientY-box.top);
  }, {passive:false});
  stage.onpointerdown = e => {
    if (e.button!==0 || !stage.classList.contains('can-pan')) return;
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,left:stage.scrollLeft,top:stage.scrollTop};
    stage.setPointerCapture(e.pointerId); stage.classList.add('dragging');
  };
  stage.onpointermove = e => {
    if (drag?.id===e.pointerId) stage.scrollTo(drag.left+drag.x-e.clientX, drag.top+drag.y-e.clientY);
  };
  stage.onlostpointercapture = () => {drag=null;stage.classList.remove('dragging');};
  dialog.onkeydown = e => {
    const tool = {'ArrowLeft':'prev','ArrowRight':'next','+':'in','=':'in','-':'out','0':'fit','1':'actual'}[e.key];
    if (tool) {e.preventDefault();act(tool);}
  };
  const observer = new ResizeObserver(() => {if(fit && ready) size(fitScale());});
  dialog.addEventListener('close',()=>{observer.disconnect();dialog.remove();onClose?.(index);},{once:true});
  document.body.append(dialog); dialog.showModal(); observer.observe(stage); load();
  return dialog;
}
