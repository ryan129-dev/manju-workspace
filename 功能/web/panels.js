/* Project views for the storyboard workspace. All project edits go through studioData. */
(() => {
  const icons = {
    arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>',
    back: '<path d="m14 6-6 6 6 6"/>',
    edit: '<path d="m14 5 5 5M4 20l4-1 12-12a2.8 2.8 0 0 0-4-4L4 15z"/>',
    play: '<path d="m8 4 12 8-12 8z"/>',
    canvas: '<rect x="3" y="4" width="7" height="6" rx="1.4"/><rect x="14" y="14" width="7" height="6" rx="1.4"/><path d="M6.5 10v4a3 3 0 0 0 3 3H14"/>',
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    star: '<path d="m12 3 2.8 5.7 6.3.9-4.6 4.5 1.1 6.3-5.6-3-5.6 3 1.1-6.3L3 9.6l6.2-.9z"/>',
    x: '<path d="m6 6 12 12M18 6 6 18"/>',
    check: '<path d="m4 12 5 5L20 6"/>',
    film: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4m-4 6h4M17 9h4m-4 6h4"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
  };
  const icon = (name, size = 16) => '<svg aria-hidden="true" width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">' + icons[name] + '</svg>';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const two = n => String(n).padStart(2, '0');
  const data = () => window.studioData;
  const shots = () => data().shots;
  const assets = () => data().assets;
  const nsecs = value => Number.isFinite(Number(value)) ? Number(value) : 0;
  const secs = n => Number(n.toFixed(2)).toString();
  const tagsOf = a => Array.isArray(a.tags) ? a.tags : [];
  const labelType = type => ({character:'角色', person:'角色', scene:'场景', prop:'道具', reference:'参考', shot:'分镜', image:'图像', video:'视频'})[type] || type || '参考';
  const project = () => data().projectName || '借雷锁天';
  const filters = {type:'全部', search:'', starred:false};
  let dialog, scriptDialog, scriptDraft;
  function save() { if (typeof window.storeStudio === 'function') window.storeStudio(); }
  function focusKey() { return document.activeElement instanceof HTMLElement ? document.activeElement : null; }
  function openDialog(label, cls, markup) {
    if (dialog?.open) dialog.close();
    const returnTarget = focusKey();
    const el = document.createElement('dialog');
    el.className = 'pv-dialog ' + cls;
    el.setAttribute('aria-label', label);
    el.innerHTML = markup;
    document.body.append(el);
    dialog = el;
    el.addEventListener('click', event => {
      if (event.target === el) {
        const box = el.getBoundingClientRect();
        if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) el.close();
      }
    });
    el.querySelectorAll('[data-close]').forEach(b => b.addEventListener('click', () => el.close()));
    el.addEventListener('close', () => {
      const v = el.querySelector('video');
      if (v) v.pause();
      el.remove();
      if (dialog === el) dialog = undefined;
      if (returnTarget?.isConnected) returnTarget.focus({preventScroll:true});
    }, {once:true});
    el.showModal();
    return el;
  }
  const closeButton = () => '<button type="button" class="pv-icon" aria-label="关闭" data-close>' + icon('x',18) + '</button>';
  function header(title, meta, actions = '') {
    return '<header class="pv-header"><div><div class="pv-project">' + icon('folder',14) + esc(project()) + '</div><div class="pv-heading"><h1>' + esc(title) + '</h1><span>' + esc(meta) + '</span></div></div><div class="pv-header-actions">' + actions + '</div></header>';
  }
  const sectionHeader = (title, meta = '') => '<div class="pv-section-head"><h2>' + esc(title) + '</h2><span>' + esc(meta) + '</span></div>';
  function thumb(s) { const i=shots().indexOf(s),src=i>=0 ? window.shotPoster(i) : s.image;return src?'<img loading="lazy" src="' + esc(src) + '" alt="">':'<span class="empty-media">待生成</span>'; }
  function scriptLink(id, title, selectedId) {
    const href=id?'#script/'+encodeURIComponent(id):'#script';
    return '<a href="'+esc(href)+'" data-script-id="'+esc(id)+'"'+(id===selectedId?' aria-current="page"':'')+'>'+esc(title)+'</a>';
  }
  function displayCanvasScript(el, scriptId) {
    const files=assets().filter(a=>a.type==='剧本');
    const file=files.find(a=>a.id===scriptId);
    const available=files.filter(a=>!a.trashed).reverse();
    const nav='<nav class="pv-script-sources" aria-label="选择剧本"><section><h2>当前场次 · 工作稿</h2>'+
      scriptLink('',data().script.title,scriptId)+'</section><section><h2>资产库剧本</h2>'+
      (available.map(a=>scriptLink(a.id,a.title,scriptId)).join('')||'<p>暂无导入的剧本</p>')+'</section>'+
      (file?.trashed?'<section><h2>回收站</h2>'+scriptLink(file.id,file.title,scriptId)+'</section>':'')+'</nav>';
    const paper=file?'<article class="pv-paper"><div class="pv-paper-top"><span>'+(file.trashed?'回收站':'资产库剧本')+
      ' · 原文</span>'+tool('script-assets',file.trashed?'返回回收站':'返回资产库')+'</div><div class="pv-file-reader"></div></article>':
      scriptId?'<p>找不到这份剧本。可以从列表中选择其他剧本。</p>':workingScript();
    const shell=el.querySelector('.pv-shell');
    shell.innerHTML='<div class="pv-script-grid">'+nav+'<div class="pv-script-main">'+paper+'</div></div>';
    shell.scrollTop=0;
    if(file) window.readScriptFile(shell.querySelector('.pv-file-reader'),file);
    else bindScriptForm(shell);
    shell.onclick=event=>{
      const link=event.target.closest('[data-script-id]');
      if(link){
        if(event.metaKey||event.ctrlKey||event.altKey||event.shiftKey) return;
        event.preventDefault();
        openCanvasScript(link.dataset.scriptId);
        el.querySelector('[aria-current="page"]')?.focus({preventScroll:true});
        return;
      }
      const button=event.target.closest('[data-action]');
      if(!button)return;
      switch(button.dataset.action){
        case 'edit-script':
          scriptDraft={base:{title:data().script.title,text:data().script.text},changes:{}};
          displayCanvasScript(el,'');
          el.querySelector('textarea').focus();
          break;
        case 'cancel-script':
          scriptDraft=undefined;displayCanvasScript(el,'');
          break;
        case 'focus-shot':
          el.close();window.focusShot(Number(button.dataset.i));break;
        case 'script-assets': {
          const trash=Boolean(file?.trashed);
          el.close();window.go('assets',trash?'trash':'');break;
        }
      }
    };
  }
  function openCanvasScript(scriptId='') {
    if(!scriptDialog?.open){
      const el=openDialog('画布剧本','pv-canvas-script','<header><div><small>'+esc(project())+
        '</small><h2>剧本</h2></div><button type="button" class="pv-button" data-close>'+icon('back')+'返回画布</button></header><div class="pv-shell"></div>');
      scriptDialog=el;
      el.addEventListener('close',()=>{
        if(scriptDialog!==el)return;
        scriptDialog=undefined;
        if(/^#script(?:\/|$)/.test(location.hash)) window.restoreCanvasUrl?.();
      },{once:true});
    }
    const hash=scriptId?'#script/'+encodeURIComponent(scriptId):'#script';
    if(location.hash!==hash)history.replaceState(null,'',hash);
    displayCanvasScript(scriptDialog,scriptId);
  }
  function workingScript() {
    const script = data().script;
    const scriptBody = scriptDraft
      ? '<form class="pv-script-form"><label for="pv-script-title">场次名称</label><input id="pv-script-title" required value="' + esc(scriptDraft.changes.title ?? script.title) + '"><label for="pv-script-text">剧本正文</label><textarea id="pv-script-text" required>' + esc(scriptDraft.changes.text ?? script.text) + '</textarea><div class="pv-edit-buttons"><button type="button" class="pv-button" data-action="cancel-script">取消</button><button type="submit" class="pv-button pv-primary">' + icon('check') + '保存修改</button></div></form>'
      : '<div class="pv-prose">' + (String(script.text ?? '').split(/\n\s*\n/).filter(p=>p.trim()).map(p => '<p>' + esc(p).replace(/\n/g,'<br>') + '</p>').join('') || '<p>点击「编辑工作稿」填写本场剧本。</p>') + '</div>';
    const edit = scriptDraft ? '' : tool('edit-script',icon('edit')+'编辑工作稿');
    return '<article class="pv-paper"><div class="pv-paper-top"><span>当前场次 · 分镜工作稿</span>'+edit+'</div><h2>' + esc(script.title) + '</h2>' + scriptBody + '</article><aside class="pv-related">' + sectionHeader('关联分镜', shots().length + ' 镜') + '<div class="pv-compact-shots">' + shots().map((s,i) =>
      '<button data-action="focus-shot" data-i="' + i + '">' + thumb(s) + '<span><small>SH ' + two(i+1) + '</small><strong>' + esc(s.title) + '</strong></span>' + icon('arrow',15) + '</button>'
    ).join('') + '</div></aside>';
  }
  const selection = new Set();
  let batchMode = false, inTrash = false, migratedOnly = false;
  const isMigrated=a=>a.sourceWorkspace==='创作工作区';
  function scopedAssets() {
    return assets().filter(a => Boolean(a.trashed) === inTrash && (!migratedOnly || isMigrated(a)));
  }
  function libraryNav() {
    const local=assets().some(isMigrated);
    const path='#assets/migrated'+(inTrash?'/trash':'');
    let href=path;
    if(!local){
      const projects=data().localProjects;
      if(!Array.isArray(projects) || !projects.length)return '';
      // Standalone storyboard projects may list only themselves. The main studio defaults to port 8791.
      const port=projects.find(p=>p.name==='借雷锁天')?.port ?? 8791;
      if(!Number.isInteger(port) || port<1 || port>65535 || Number(location.port)===port)return '';
      href='http://127.0.0.1:'+port+'/'+path;
    }
    return '<nav class="pv-library-nav" aria-label="资产范围"><a href="#assets'+(inTrash?'/trash':'')+'"'+(!migratedOnly?' aria-current="page"':'')+
      '>本项目全部</a><a href="'+esc(href)+'"'+(local?(migratedOnly?' aria-current="page"':''):' target="_blank" rel="noopener" title="在新标签页打开借雷锁天主库"')+
      '>创作工作区迁入'+(local?'':' ↗')+'</a></nav>';
  }
  function results() {
    const groups = filters.search.toLocaleLowerCase().split(/[,，、;；\n]+/).map(t=>t.trim()).filter(Boolean);
    // Imports and completed generations append to the project in registration order.
    return scopedAssets().filter(a => {
      if ((filters.type!=='全部' && labelType(a.type)!==filters.type) || (filters.starred && !a.starred)) return false;
      if (!groups.length) return true;
      const text = [a.id, a.title, a.desc, labelType(a.type), ...tagsOf(a), a.sourceWorkspace, a.styleTitle, a.stylePrompt].join(' ').toLocaleLowerCase();
      return groups.some(group => group.split(/\s+/).every(word => text.includes(word)));
    }).reverse();
  }
  function assetResults() {
    const list = results();
    if (!list.length) return '<div class="pv-empty">'+icon('search',27)+'<h2>'+(inTrash && !scopedAssets().length?'回收站为空':'没有匹配的资产')+'</h2><button class="pv-button" data-action="clear-filters">清除筛选</button></div>';
    return '<div class="pv-asset-grid">'+list.map(a => {
      const id = esc(a.id), title = esc(a.title), chosen = selection.has(a.id);
      const image = a.image ? '<img loading="lazy" decoding="async" src="/api/media/'+encodeURIComponent(a.id)+'/thumb" alt="">' : '<span class="pv-file-tile">'+icon('folder',30)+(a.type==='剧本'?'阅读剧本':esc(labelType(a.type)))+'</span>';
      const action = batchMode ? 'select' : a.type==='剧本' ? 'read-script' : a.type==='video' ? 'play-asset' : a.image ? 'large' : 'open-asset';
      const verb = batchMode ? '选择' : a.type==='剧本' ? '阅读剧本' : a.type==='video' ? '播放' : a.image ? '大图预览' : '查看';
      const select = batchMode ? '<button class="pv-select-mark" data-action="select" aria-label="勾选 '+title+'" aria-pressed="'+chosen+'">'+(chosen?'✓':'')+'</button>' : '';
      const star = !batchMode && !inTrash ? '<button class="pv-card-star'+(a.starred?' is-starred':'')+'" data-action="star" aria-label="'+(a.starred?'取消收藏':'收藏')+title+'" aria-pressed="'+Boolean(a.starred)+'">'+icon('star',16)+'</button>' : '';
      return '<article class="pv-asset-card'+(chosen?' is-selected':'')+'" data-id="'+id+'"><button class="pv-asset-open" data-action="'+action+'" aria-label="'+verb+' '+title+'">'+image+'</button>'+
        '<button class="pv-card-info" data-action="'+(batchMode?'select':'open-asset')+'" aria-label="'+(batchMode?'选择':'资产详情')+' '+title+'"><small>'+esc(labelType(a.type))+'</small><strong>'+title+'</strong></button>'+select+star+'</article>';
    }).join('')+'</div>';
  }
  function tool(action,label,disabled=false) {
    return '<button type="button" class="pv-button" data-action="'+action+'"'+(disabled?' disabled':'')+'>'+label+'</button>';
  }
  function batchBar() {
    const list=results(), count=selection.size;
    const summary='<span role="status">'+(batchMode?'已选 '+count+' / ':'')+list.length+' 项</span>';
    if(!batchMode) return summary;
    return summary+tool('select-all','全选筛选结果',!list.length)+tool('deselect','清空选择',!count)+
      (inTrash?tool('restore','恢复所选',!count):tool('edit-selected','批量编辑',!count)+tool('trash','删除所选',!count));
  }
  function assetsPage() {
    const scope=scopedAssets(), types=['全部', ...new Set(scope.map(a=>labelType(a.type)))];
    if(!types.includes(filters.type)) filters.type='全部';
    const visible=new Set(results().map(a=>a.id));
    for(const id of selection) if(!visible.has(id)) selection.delete(id);
    const search='<label class="pv-search">'+icon('search',16)+'<input type="search" aria-label="搜索资产" placeholder="名称、标签或 ID，多项用逗号" value="'+esc(filters.search)+'"></label>';
    const actions=search+tool('toggle-trash',inTrash?'返回资产库':'回收站')+tool('batch',batchMode?'退出多选':'批量管理')+
      (inTrash||migratedOnly?'':'<button class="pv-button pv-primary" data-action="import">导入资产</button>');
    const tabs=types.map(t=>'<button class="pv-filter'+(filters.type===t?' is-active':'')+'" data-action="filter" data-type="'+esc(t)+'" aria-pressed="'+(filters.type===t)+'">'+(t==='剧本'?'剧本文件':esc(t))+'</button>').join('');
    return header(inTrash?'资产回收站':'资产库',scope.length+(migratedOnly?' 项迁入资产':' 项项目资产'),actions)+libraryNav()+
      '<div class="pv-asset-controls"><div class="pv-filters">'+tabs+'</div><button data-action="star-filter" aria-pressed="'+filters.starred+'" class="pv-favorite-filter'+(filters.starred?' is-starred':'')+'">'+icon('star',15)+'已收藏</button></div>'+
      '<div class="pv-batch-bar">'+batchBar()+'</div><div id="pv-results">'+assetResults()+'</div>';
  }
  function refreshResults() {
    const root=document.getElementById('views');
    root.querySelector('#pv-results').innerHTML=assetResults();
    root.querySelector('.pv-batch-bar').innerHTML=batchBar();
  }
  function paintSelection() {
    const root=document.getElementById('views');
    for (const card of root.querySelectorAll('.pv-asset-card')) {
      const chosen=selection.has(card.dataset.id), mark=card.querySelector('.pv-select-mark');
      card.classList.toggle('is-selected',chosen);
      if (mark) {mark.textContent=chosen?'✓':'';mark.setAttribute('aria-pressed',String(chosen));}
    }
    root.querySelector('.pv-batch-bar').innerHTML=batchBar();
  }
  function openLarge(a) {
    const list=results().filter(x=>x.image && x.type!=='video');
    const index=list.findIndex(x=>x.id===a.id);
    const images=index>=0?list:[a];
    window.openImageViewer(images.map(x=>({title:x.title,src:x.url||x.image})),Math.max(0,index));
  }
  function render(resetScroll=false) {
    const root = document.getElementById('views');
    if (!root || root.hidden || !data()) return;
    const scroll=resetScroll?0:root.querySelector('.pv-shell')?.scrollTop;
    root.innerHTML = '<div class="pv-shell">' + assetsPage() + '</div>';
    if(scroll) root.firstElementChild.scrollTop=scroll;
    root.onclick = onClick;
    const search = root.querySelector('input[type=search]');
    if (search) {
      search.oninput = () => {filters.search=search.value;selection.clear();refreshResults();};
      search.onpaste = e => {
        const text=e.clipboardData.getData('text');
        if(!/[\r\n]/.test(text)) return;
        e.preventDefault();search.setRangeText(text.replace(/[\r\n]+/g, '，'),search.selectionStart,search.selectionEnd,'end');search.oninput();
      };
    }
  }
  function bindScriptForm(root) {
    const form = root.querySelector('.pv-script-form');
    if (form) {
      const area = form.querySelector('textarea'),title=form.querySelector('input');
      for(const [key,control] of [['title',title],['text',area]]) {
        // Untouched fields follow the server while the canvas reader is closed.
        if(!(key in scriptDraft.changes)) scriptDraft.base[key]=data().script[key];
        control.oninput=()=>{
          if(control.value===scriptDraft.base[key])delete scriptDraft.changes[key];
          else scriptDraft.changes[key]=control.value;
          control.setCustomValidity('');
        };
      }
      form.onsubmit = e => {
        e.preventDefault();
        if (!area.value.trim()) { area.setCustomValidity('请填写剧本正文'); area.reportValidity(); return; }
        if(!title.value.trim()){title.setCustomValidity('请填写场次名称');title.reportValidity();return;}
        const changed=Object.entries(scriptDraft.changes);
        const conflict=changed.some(([key,value])=>data().script[key]!==scriptDraft.base[key] && data().script[key]!==value.trim());
        if(conflict && !window.confirm('这份工作稿已在其他窗口修改。要保留本次编辑，覆盖相同字段的更新吗？')) return;
        for(const [key,value] of changed)data().script[key]=value.trim();
        scriptDraft=undefined;
        save();window.refreshCanvas?.();displayCanvasScript(scriptDialog,'');
      };
    }
  }
  function show(viewName, selectedScript) {
    if(viewName==='assets'){
      const migrated=location.hash.startsWith('#assets/migrated'),trash=location.hash.endsWith('/trash');
      const changed=migratedOnly!==migrated || inTrash!==trash;
      if(changed){
        migratedOnly=migrated;inTrash=trash;batchMode=false;selection.clear();
        Object.assign(filters,{search:'',type:'全部',starred:false});
      }
      render(changed);
    }
    else if(viewName==='script')openCanvasScript(selectedScript);
  }
  function editShot(i) {
    const fresh = i == null, s=fresh ? {id:'SH-'+crypto.randomUUID(),title:'',desc:'',camera:'',duration:3,image:''} : shots()[i];
    if(!s)return;
    const label=fresh?'新增分镜':'编辑分镜';
    const el = openDialog(label, 'pv-edit-dialog', '<header><div><small>SH ' + two((fresh?shots().length:i)+1) + '</small><h2>'+label+'</h2></div>' + closeButton() + '</header><form class="pv-edit-form"><label>镜头名称<input name="title" value="' + esc(s.title) + '" required></label><label>景别与运镜<input name="camera" value="' + esc(s.camera) + '"></label><label>时长（秒）<input type="number" name="duration" value="'+esc(s.duration)+'" min="0.01" max="3600" step="0.01" required></label><label>画面描述<textarea name="desc" required>' + esc(s.desc) + '</textarea></label><div class="pv-edit-buttons"><button type="button" class="pv-button" data-close>取消</button><button type="submit" class="pv-button pv-primary">保存分镜</button></div></form>');
    const form = el.querySelector('form');
    form.onsubmit = e => {
      e.preventDefault();
      for (const key of ['title','desc']) {
        if (!form.elements[key].value.trim()) {form.elements[key].setCustomValidity('此项不能为空');form.elements[key].reportValidity();return;}
      }
      for (const key of ['title','camera','desc']) s[key] = form.elements[key].value.trim();
      s.duration=Number(form.elements.duration.value);
      if(fresh){shots().push(s);data().graphs.push({shotId:s.id,nodes:[{id:'script',kind:'script',x:8,y:44,w:210},{id:'shot',kind:'shot',x:330,y:102,w:270}],edges:[{from:'script',to:'shot'}]});}
      save();el.close();window.focusShot(shots().indexOf(s));
    };
    form.oninput = e => e.target.setCustomValidity('');
  }
  function assetDetail(i) {
    const a = assets()[i];
    if (!a) return;
    const el = openDialog(a.title, 'pv-asset-dialog', '<header><div><small>' + esc(labelType(a.type)) + '</small><h2>' + esc(a.title) + '</h2></div>' + closeButton() + '</header><div class="pv-detail-scroll"><div class="pv-detail-img">' + thumb(a) + '</div><p class="pv-detail-desc">' + esc(a.desc || '') + '</p><form class="pv-tags-form"><label for="pv-tags">标签</label><div><input id="pv-tags" value="' + esc(tagsOf(a).join('，')) + '" placeholder="用逗号分隔标签"><button class="pv-button">保存标签</button></div><output aria-live="polite"></output></form></div><footer><button type="button" class="pv-button pv-detail-star' + (a.starred?' is-starred':'') + '" aria-pressed="' + Boolean(a.starred) + '">' + icon('star') + (a.starred?'已收藏':'收藏') + '</button><button class="pv-button pv-primary pv-locate">' + icon('canvas') + '在画布中查看</button></footer>');
    const picture = el.querySelector('.pv-detail-img');
    if (a.type==='剧本') {
      picture.className='pv-script-detail-open';
      picture.innerHTML=tool('read-script',icon('arrow')+'阅读全文');
      picture.firstElementChild.onclick=()=>{el.close();window.go('script',a.id);};
    } else if (a.image && a.type!=='video') {
      const enlarge=document.createElement('button');enlarge.type='button';enlarge.className='pv-detail-enlarge';
      enlarge.setAttribute('aria-label','大图预览 '+a.title);
      enlarge.append(...picture.childNodes);picture.append(enlarge);
      enlarge.onclick=()=>openLarge(a);
    }
    const footer=el.querySelector('footer');
    const manage=document.createElement('div');manage.className='pv-detail-manage';
    manage.innerHTML=(a.trashed?'':tool('edit','编辑资产'))+tool('remove',a.trashed?'恢复资产':'删除');
    footer.prepend(manage);
    manage.onclick=e=>{
      const action=e.target.closest('[data-action]')?.dataset.action;
      if(action==='edit') editAssets([a],false);
      if(action==='remove') setTrash([a],!a.trashed);
    };
    const description = el.querySelector('.pv-detail-desc');
    if (a.sourceWorkspace && a.desc) {
      description.before(Object.assign(document.createElement('h3'), {textContent:'原图提示词'}));
      description.style.whiteSpace = 'pre-wrap';
    }
    if (a.stylePrompt) {
      const heading = document.createElement('h3');
      heading.textContent = a.styleTitle || '画风提示词';
      const prompt = document.createElement('p');
      prompt.className = 'pv-detail-desc';
      prompt.style.whiteSpace = 'pre-wrap';
      prompt.textContent = a.stylePrompt;
      description.after(heading, prompt);
    }
    const uses = typeof window.assetUses === 'function' ? window.assetUses(a.id).filter(n => shots()[n]) : [];
    const usesSection = document.createElement('section');
    usesSection.className = 'pv-asset-uses';
    usesSection.innerHTML = sectionHeader('引用镜头',uses.length + ' 镜') + (uses.length
      ? '<div class="pv-compact-shots">' + uses.map(n => '<button type="button" data-locate-shot="' + n + '">' + thumb(shots()[n]) + '<span><small>SH ' + two(n+1) + '</small><strong>' + esc(shots()[n].title) + '</strong></span>' + icon('arrow',14) + '</button>').join('') + '</div>'
      : '<p class="pv-detail-desc">暂无镜头引用。</p>');
    el.querySelector('.pv-tags-form').before(usesSection);
    usesSection.addEventListener('click', e => {
      const button = e.target.closest('[data-locate-shot]');
      if (button) {el.close(); window.focusShot(Number(button.dataset.locateShot));}
    });
    if (a.type === 'video') {
      const play = document.createElement('button');
      play.className = 'pv-button'; play.type = 'button'; play.innerHTML = icon('play',15) + '播放视频';
      play.onclick = () => {el.close();playAsset(a.id);};
      el.querySelector('.pv-locate').before(play);
    }
    const form = el.querySelector('form');
    form.onsubmit = async e => {
      e.preventDefault();a.tags=parseTags(form.querySelector('input').value);
      const button=form.querySelector('button'),output=form.querySelector('output');
      button.disabled=true;
      try {save();await ProjectStore.flush();form.querySelector('input').value=a.tags.join('，');output.textContent='标签已保存';render();}
      catch(err){output.textContent=err.message;}
      finally{button.disabled=false;}
    };
    form.oninput = () => {form.querySelector('output').textContent = '';};
    el.querySelector('.pv-detail-star').onclick = e => {
      a.starred = !a.starred; save(); const btn = e.currentTarget; btn.classList.toggle('is-starred',a.starred);
      btn.setAttribute('aria-pressed', String(a.starred));btn.innerHTML = icon('star') + (a.starred?'已收藏':'收藏'); render();
    };
    if(shots().length && a.type!=='video' && a.image && !a.trashed){
      const choose=document.createElement('form');choose.className='pv-use-form';
      choose.innerHTML='<label>引用到分镜<select name="target">'+shots().map((shot,i)=>'<option value="'+esc(shot.id)+'">SH '+two(i+1)+' · '+esc(shot.title)+'</option>').join('')+'</select></label><button class="pv-button">添加引用</button>';
      el.querySelector('.pv-detail-scroll').append(choose);
      choose.onsubmit=e=>{e.preventDefault();const target=shots().findIndex(s=>s.id===choose.elements.target.value);if(target>=0){el.close();window.useAsset(a.id,target);}};
    }
    if (!shots().length || ((!a.image || a.trashed || a.type==='video') && !uses.length)) el.querySelector('.pv-locate').hidden=true;
    el.querySelector('.pv-locate').onclick = () => { el.close(); window.focusAsset(a.id); };
  }
  function onClick(e) {
    const btn = e.target.closest('[data-action]'); if (!btn) return;
    switch(btn.dataset.action) {
      case 'import': importAssets();break;
      case 'filter': filters.type=btn.dataset.type;selection.clear();render();break;
      case 'star-filter': filters.starred=!filters.starred;selection.clear();render();break;
      case 'clear-filters': Object.assign(filters,{search:'',type:'全部',starred:false});selection.clear();render();break;
      case 'toggle-trash': location.hash='assets'+(migratedOnly?'/migrated':'')+(inTrash?'':'/trash');break;
      case 'batch': batchMode=!batchMode;selection.clear();render();break;
      case 'select-all': results().forEach(a=>selection.add(a.id));paintSelection();break;
      case 'deselect': selection.clear();paintSelection();break;
      case 'edit-selected': editAssets(results().filter(a=>selection.has(a.id)),true);break;
      case 'trash': case 'restore': setTrash(results().filter(a=>selection.has(a.id)),btn.dataset.action==='trash');break;
      default: {
        const id=btn.closest('[data-id]')?.dataset.id;
        const a=assets().find(item=>item.id===id);if(!a)return;
        switch(btn.dataset.action) {
          case 'select': if(selection.has(id))selection.delete(id);else selection.add(id);paintSelection();break;
          case 'star': a.starred=!a.starred;save();render();break;
          case 'open-asset': assetDetail(assets().indexOf(a));break;
          case 'read-script': window.go('script',a.id);break;
          case 'large': openLarge(a);break;
          case 'play-asset': playAsset(id);break;
        }
      }
    }
  }
  const imageTypes = ['image','角色','场景','道具'];
  const typeOptions = () => imageTypes.map(t=>'<option value="'+esc(t)+'">'+esc(labelType(t))+'</option>').join('');
  const parseTags = text => [...new Set(text.split(/[,，、;；\n]/).map(t=>t.trim()).filter(Boolean))];
  function editAssets(items, multiple) {
    if(!items.length) return;
    const first=items[0], images=items.every(a=>a.image && a.type!=='video');
    const category=images?'<label>分类<select name="category"><option value="">保持原分类</option>'+typeOptions()+'</select></label>':'';
    const fields=multiple?
      '<label>批量命名<input name="prefix" placeholder="填写后按 名称 01、名称 02 编号"></label>'+category+
      '<label>添加标签<input name="add" placeholder="多个标签用逗号分隔"></label><label>移除标签<input name="remove"></label>'+
      '<label>收藏<select name="favorite"><option value="">保持原状态</option><option value="yes">收藏</option><option value="no">取消收藏</option></select></label>':
      '<label>名称<input name="title" required value="'+esc(first.title)+'"></label>'+category+
      '<label>说明 / 提示词<textarea name="desc">'+esc(first.desc||'')+'</textarea></label><label>标签<input name="tags" value="'+esc(tagsOf(first).join('，'))+'"></label>';
    const name=multiple?'批量编辑 '+items.length+' 项资产':'编辑资产';
    const el=openDialog(name,'pv-edit-dialog','<header><h2>'+esc(name)+'</h2>'+closeButton()+'</header><form class="pv-edit-form">'+fields+
      '<output role="status"></output><div class="pv-edit-buttons"><button type="button" class="pv-button" data-close>取消</button><button class="pv-button pv-primary">保存修改</button></div></form>');
    const form=el.querySelector('form'), fieldsOf=form.elements;
    if(!multiple && images && imageTypes.includes(first.type)) fieldsOf.category.value=first.type;
    form.onsubmit=async e=>{
      e.preventDefault();
      const output=form.querySelector('output'), submit=e.submitter || form.querySelector('.pv-primary');
      if(!multiple && !fieldsOf.title.value.trim()) {output.textContent='请填写资产名称';return;}
      const add=multiple?parseTags(fieldsOf.add.value):[], remove=multiple?parseTags(fieldsOf.remove.value):[];
      if(add.some(t=>remove.includes(t))) {output.textContent='同一标签不能同时添加和移除';return;}
      submit.disabled=true;
      for(const [index,a] of items.entries()) {
        if(multiple) {
          const prefix=fieldsOf.prefix.value.trim();
          if(prefix) a.title=prefix+' '+String(index+1).padStart(2,'0');
          if(add.length || remove.length) a.tags=[...new Set([...tagsOf(a).filter(t=>!remove.includes(t)),...add])];
          if(fieldsOf.favorite.value) a.starred=fieldsOf.favorite.value==='yes';
        } else {
          a.title=fieldsOf.title.value.trim(); a.desc=fieldsOf.desc.value; a.tags=parseTags(fieldsOf.tags.value);
        }
        if(fieldsOf.category?.value) a.type=fieldsOf.category.value;
      }
      try {save();await ProjectStore.flush();el.close();render();notify('已保存 '+items.length+' 项资产');}
      catch(err) {output.textContent=err.message;}
      finally {submit.disabled=false;}
    };
  }
  function setTrash(items, trash) {
    if(!items.length) return;
    const title=(trash?'移至回收站':'恢复资产')+' · '+items.length+' 项';
    const text=trash?'素材可以在回收站恢复。已引用这些素材的分镜仍可使用原文件。':'恢复后可在资产库中查看和引用。';
    const el=openDialog(title,'pv-edit-dialog','<header><h2>'+esc(title)+'</h2>'+closeButton()+'</header><form class="pv-edit-form"><p>'+esc(items.length===1?items[0].title:'已选 '+items.length+' 项资产')+'</p><p class="pv-detail-desc">'+text+'</p><output role="status"></output><div class="pv-edit-buttons"><button type="button" class="pv-button" data-close>取消</button><button class="pv-button pv-primary">'+(trash?'确认删除':'确认恢复')+'</button></div></form>');
    el.querySelector('form').onsubmit=async e=>{
      e.preventDefault();const btn=el.querySelector('.pv-primary');btn.disabled=true;
      try {
        items.forEach(a=>{a.trashed=trash;});save();await ProjectStore.flush();
        selection.clear();el.close();render();notify((trash?'已移至回收站':'已恢复')+' · '+items.length+' 项');
      } catch(err){el.querySelector('output').textContent=err.message;btn.disabled=false;}
    };
  }
  function importAssets(){
    const el=openDialog('导入资产','pv-edit-dialog','<header><h2>导入资产</h2>'+closeButton()+'</header><form class="pv-edit-form"><label>选择文件<input name="files" type="file" accept=".png,.jpg,.jpeg,.webp,.mp4,.txt,.md" multiple required></label><p class="pv-import-help">支持多选图片、H.264 MP4 视频和 UTF-8 剧本。</p><label>图片分类<select name="category">'+typeOptions()+'</select></label><output role="status"></output><div class="pv-edit-buttons"><button class="pv-button pv-primary">开始导入</button></div></form>');
    const form=el.querySelector('form'),input=form.elements.files,category=form.elements.category;
    const output=form.querySelector('output'),submit=form.querySelector('.pv-primary'),close=el.querySelector('[data-close]');
    let entries=[], running=false, lockedType;
    input.onchange=()=>{
      entries=Array.from(input.files,file=>({file,id:crypto.randomUUID(),done:false}));
      lockedType=undefined;category.disabled=false;submit.textContent='开始导入';output.textContent='已选择 '+entries.length+' 个文件';
    };
    el.addEventListener('cancel',e=>{if(running)e.preventDefault();});
    el.addEventListener('click',e=>{if(running && e.target===el)e.stopImmediatePropagation();},true);
    form.onsubmit=async e=>{
      e.preventDefault();if(running||!entries.length)return;
      running=true;input.disabled=category.disabled=submit.disabled=close.disabled=true;
      lockedType ??= category.value;
      const failures=[];
      try {
        await ProjectStore.flush();
        for (const [i,item] of entries.entries()) {
          if(item.done) continue;
          const file=item.file, ext=file.name.split('.').pop().toLowerCase();
          const type=ext==='mp4'?'video':['md','txt'].includes(ext)?'剧本':lockedType;
          output.textContent='正在导入 '+(i+1)+' / '+entries.length+' · '+file.name;
          try {
            const args=new URLSearchParams({name:file.name,type,requestId:item.id});
            const res=await fetch('/api/assets/file?'+args,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file});
            const packet=await res.json();if(!res.ok)throw new Error(packet.error || '导入失败');
            if(packet.id!==item.id) throw new Error('导入回执不完整，请重试');
            item.done=true;
          } catch(err){failures.push(file.name+'：'+err.message);}
        }
        const count=entries.filter(x=>x.done).length;
        if(count) await ProjectStore.update(await ProjectStore.json('/api/project'));
        if(failures.length){
          output.textContent='已导入 '+count+' / '+entries.length+'\n'+failures.join('\n');submit.textContent='重试失败文件';
        } else {
          selection.clear();batchMode=false;inTrash=false;Object.assign(filters,{search:'',type:'全部',starred:false});
          el.close();render();notify('已导入 '+count+' 项资产');
        }
      }catch(err){output.textContent=err.message;}
      finally{running=false;input.disabled=submit.disabled=close.disabled=false;}
    };
  }
  function sampleSpan(asset,i){
    const s=shots()[i];if(!asset?.sample||s?.sampleStart==null)return null;
    const start=Number(s.sampleStart);
    const end=Math.min(...shots().filter(x=>x.sampleStart!=null&&x.sampleStart>start).map(x=>Number(x.sampleStart)),Number(asset.duration)||Infinity);
    return {start,span:end-start};
  }
  function playAsset(id,shotIndex){
    const a=assets().find(x=>x.id===id);if(!a?.url||a.type!=='video')return;
    const bounds=sampleSpan(a,shotIndex);
    const el=openDialog(a.title,'pv-player','<header><div><small>视频资产</small><h2>'+esc(a.title)+'</h2></div>'+closeButton()+'</header><div class="pv-screen"><video controls playsinline preload="metadata"></video></div><p class="pv-media-note" role="status"></p>');
    const v=el.querySelector('video');v.src=a.url;v.poster=bounds?shots()[shotIndex].image||'':a.image||'';
    v.onloadedmetadata=()=>{if(bounds)v.currentTime=bounds.start;v.play().catch(()=>{});};
    v.ontimeupdate=()=>{if(bounds && !v.paused && v.currentTime>=bounds.start+bounds.span-.035)v.pause();};
    v.onerror=()=>{el.querySelector('.pv-media-note').textContent='无法读取此视频文件。';};
  }
  function preview(shotIndex=0){
    const clips=shots();if(!clips.length)return;
    const el=openDialog('分镜连播','pv-player','<header><div><small>分镜连播</small><h2>'+esc(project())+' <span>/</span> '+esc(data().script.title)+'</h2></div>'+closeButton()+'</header><div class="pv-screen"></div><div class="pv-now"><strong></strong><span></span></div><div class="pv-player-shots">'+clips.map((s,i)=>'<button type="button" data-start="'+i+'">'+thumb(s)+'<span><small>SH '+two(i+1)+'</small><b>'+esc(s.title)+'</b></span></button>').join('')+'</div>');
    const screen=el.querySelector('.pv-screen'),buttons=Array.from(el.querySelectorAll('[data-start]'));let timer,index,epoch=0;
    function start(i){
      clearTimeout(timer);const token=++epoch;
      screen.querySelector('video')?.pause();screen.replaceChildren();index=i;
      const s=clips[i],a=window.shotResult(i,'video'),poster=window.shotPoster(i),bounds=sampleSpan(a,i);
      const advance=()=>{if(token===epoch&&el.open&&i+1<clips.length)start(i+1);};
      buttons.forEach((b,n)=>{b.classList.toggle('is-current',n===i);b.setAttribute('aria-pressed',String(n===i));});
      el.querySelector('.pv-now strong').textContent='SH '+two(i+1)+' / '+s.title;
      const status=el.querySelector('.pv-now span');status.textContent=(s.camera?s.camera+' · ':'')+secs(nsecs(s.duration))+' 秒';
      if(a?.url) {
        const v=document.createElement('video');v.playsInline=true;v.controls=true;v.preload='metadata';
        v.poster=(a.sample ? s.image : a.image)||'';screen.append(v);
        v.onloadedmetadata=()=>{if(token!==epoch)return;v.currentTime=bounds?.start||0;v.play().catch(()=>{});};
        v.ontimeupdate=()=>{if(token!==epoch||v.paused)return;const end=(bounds?.start||0)+Math.min(nsecs(s.duration),bounds?.span||Infinity);
          if(v.currentTime>=end-.035){v.pause();advance();}};
        v.onended=advance;v.onerror=()=>{status.textContent='此镜视频无法播放，可选择下方其他镜头。';};
        v.src=a.url;
      } else {
        const frame=document.createElement('div');frame.className='pv-still-frame';
        if(poster){const img=document.createElement('img');img.src=poster;img.alt=s.title;frame.append(img);}
        else {const text=document.createElement('p');text.textContent='此镜尚无画面';frame.append(text);}
        const toggle=document.createElement('button');toggle.className='pv-button pv-still-toggle';frame.append(toggle);screen.append(frame);
        let remaining=nsecs(s.duration)*1000,started=performance.now(),playing=true;
        function run(){started=performance.now();playing=true;toggle.textContent='暂停';timer=setTimeout(()=>{playing=false;remaining=0;toggle.textContent='重播';advance();},remaining);}
        toggle.onclick=()=>{if(playing){clearTimeout(timer);remaining=Math.max(0,remaining-(performance.now()-started));playing=false;toggle.textContent='继续';}else{if(!remaining)remaining=nsecs(s.duration)*1000;run();}};
        status.textContent=(poster?'关键帧预览':'空镜占位')+' · '+secs(nsecs(s.duration))+' 秒';run();
      }
    }
    buttons.forEach((b,i)=>b.onclick=()=>start(i));el.addEventListener('close',()=>{epoch++;clearTimeout(timer);});
    start(Math.min(Math.max(0,shotIndex),clips.length-1));
  }
  window.Panels = {show,preview,playAsset,assetDetail,editShot,openCanvasScript,closeCanvasScript:()=>scriptDialog?.close(),hasDraft:()=>Boolean(scriptDraft && scriptDialog?.open)};
})();
