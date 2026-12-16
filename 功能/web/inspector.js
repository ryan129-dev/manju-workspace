(() => {
  const kindName = {script:'剧本',asset:'资产',shot:'分镜',image:'图像结果',video:'视频结果'};
  const kindIcon = {script:'script',asset:'layers',shot:'film',image:'image',video:'video'};
  const assetType = t => ({scene:'场景',character:'角色',prop:'道具',image:'图像',video:'视频'})[t] || t || '参考资产';
  const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const ico = (name,size) => window.icon(name,size || 16);
  const no = n => String(n+1).padStart(2,'0');
  const section = s => '<section class="insp-section">' + s + '</section>';
  const label = (s,control='') => '<h3 class="section-label"><span>' + esc(s) + '</span>' + control + '</h3>';
  const button = (act, text, name, cls='') => '<button type="button" data-ins="' + act + '" class="' + cls + '">' + (name ? ico(name) : '') + esc(text) + '</button>';
  const state = {id:null, tab:'props', mode:'image', draft:null};
  const assetFor = n => window.studioData.assets.find(a => a.id === n.ref);
  const inspectorKey = ctx => ctx.shot.id + ':' + ctx.node.id;
  function tabs() {
    return '<div class="inspector-tabs"><button type="button" data-ins="props" class="' + (state.tab==='props'?'active':'') + '" aria-pressed="' + (state.tab==='props') + '">' + ico('sliders') + '节点属性</button><button type="button" data-ins="relations" class="' + (state.tab==='relations'?'active':'') + '" aria-pressed="' + (state.tab==='relations') + '">' + ico('link') + '连线</button><span class="small-inspect"><button type="button" aria-label="关闭节点检查器" data-ins="close" class="icon-btn">' + ico('x') + '</button></span></div>';
  }
  function head(ctx) {
    const {node,shotIndex} = ctx;
    return section('<div class="inspector-head"><span class="shot-stamp">' + (node.kind==='shot' ? no(shotIndex) : ico(kindIcon[node.kind],20)) + '</span><div><h2>' + esc(ctx.title(node)) + '</h2><div class="type-line">' + esc(kindName[node.kind]) + '节点' + (node.kind==='shot' ? ' <span>·</span> <span class="code">SH ' + no(shotIndex) + '</span>' : '') + '</div></div></div>');
  }
  function shotInfo(ctx) {
    const {shot} = ctx;
    const edit = state.draft !== null;
    const action = edit ? '<div>' + button('cancel-desc','取消') + '　' + button('save-desc','保存','check') + '</div>' : button('edit-desc','编辑','edit');
    return section(label('画面描述',action) + (edit ? '<textarea class="desc-input" aria-label="编辑分镜描述" required>' + esc(state.draft) + '</textarea>' : '<p class="ins-desc">' + esc(shot.desc) + '</p>') + '<div class="meta-grid"><div><span>景别与运镜</span><strong>' + esc(shot.camera) + '</strong></div><div><span>镜头时长</span><strong>' + Number(shot.duration).toFixed(2) + ' s</strong></div></div>');
  }
  function relationSection(ctx,dir) {
    const incoming = dir === 'in';
    const edges = ctx.graph.edges.filter(e => e[incoming ? 'to':'from']===ctx.node.id);
    return section(label(incoming ? '输入连线':'输出连线','<small>' + String(edges.length).padStart(2,'0') + '</small>') + (edges.length ? edges.map(e => {
      const other = ctx.graph.nodes.find(n => n.id===e[incoming?'from':'to']);
      if (!other) return '';
      return '<div class="relation-row"><button type="button" data-select="' + esc(other.id) + '"><small>' + esc(kindName[other.kind]) + '</small>' + esc(ctx.title(other)) + '</button><button type="button" class="icon-btn" aria-label="断开与' + esc(ctx.title(other)) + '的连线" title="断开连线" data-from="' + esc(e.from) + '" data-to="' + esc(e.to) + '">' + ico('x') + '</button></div>';
    }).join('') : '<p class="help-copy">暂无' + (incoming?'输入':'输出') + '连线。</p>'));
  }
  function rememberPrompt(ctx,v) {
    const bank = window.studioData.nodePrompts ||= {};
    (bank[inspectorKey(ctx)] ||= {})[state.mode] = v;
    window.storeStudio();
  }
  function generator(ctx) {
    const kind = state.mode;
    const pending = ctx.jobPending(kind);
    const verb = kind==='image' ? '生图' : '生视频';
    const provider=ctx.providers?.[kind],available=Boolean(provider?.available);
    const last = ctx.jobs?.find(j=>j.done&&j.result&&j.shotId===ctx.shot.id&&j.origin===ctx.node.id&&j.kind===kind);
    const result = last ? '<button type="button" class="last-result" data-result="'+esc(last.result)+'">查看上次生成结果 '+ico('chevRight',12)+'</button>' : '';
    const modes = ctx.node.kind === 'asset' ? ['video'] : ['image','video'];
    const choices = modes.map(k=>'<button type="button" data-mode="'+k+'" class="'+(kind===k?'active':'')+'" aria-pressed="'+(kind===k)+'">'+ico(k)+(k==='image'?'生图':'生视频')+'</button>').join('');
    const setup=kind==='video' ? button('settings','配置视频账户',null,'inline-link') : '';
    const authored=GenerationInputs.authoredPrompt(ctx,kind);
    const inputs=GenerationInputs.plan(ctx,kind,authored);
    const add=kind==='image' || (ctx.node.kind==='shot' && GenerationInputs.usesVideoReferences() && !GenerationInputs.shotVideoFrame(ctx.graph))
      ? button('add-reference','添加参考图','plus','inline-link') : '';
    const refs='<div class="gi-ref-list">'+GenerationInputs.refImages(inputs.refs)+'</div>';
    return '<section class="insp-section" tabindex="-1" data-generation-preview="planned">'+label('生成输入',setup)+
      '<div class="gen-tabs">'+choices+'</div>'+label(GenerationInputs.refsLabel(kind,inputs),add)+refs+
      '<label class="gi-label">Prompt<textarea class="gen-prompt" aria-label="'+verb+'提示词" placeholder="填写生成提示词" rows="3" required>'+esc(authored)+'</textarea></label>'+
      '<details class="gi-final"'+(kind==='image'?' open':'')+'><summary>完整 Prompt 预览</summary><p class="gi-prompt">'+esc(inputs.prompt)+'</p></details>'+
      '<p class="gi-problem" role="status">'+esc(inputs.problem)+'</p>'+
      (kind==='video' && !inputs.source ? button('prepare-frame','去生成关键帧',null,'inline-link') : '')+
      '<div class="gen-info"><span>'+esc(available ? provider.provider : [provider?.provider,provider?.detail||'服务尚未就绪'].filter(Boolean).join(' · '))+'</span></div>'+
      '<button type="button" class="gold gen-action" data-ins="generate"'+(pending||!available||inputs.problem?' disabled':'')+'>'+
      ico('magic')+(pending?'任务进行中':'开始'+verb)+'</button>'+result+'</section>';
  }
  function originalInputs(ctx) {
    const record=GenerationInputs.recorded(ctx);
    return '<section class="insp-section" tabindex="-1" data-generation-preview="recorded">'+label('生成时输入')+
      (record?label(GenerationInputs.refsLabel(ctx.node.kind,record))+
        (record.refs.length?'<div class="gi-ref-list">'+GenerationInputs.refImages(record.refs)+'</div>':'<p class="help-copy">此次生成未使用参考图。</p>')+
        label(record.exact?'提交的完整 Prompt':'任务记录的 Prompt')+'<p class="gi-prompt">'+esc(record.prompt)+'</p>':
        '<p class="help-copy">此结果没有生成输入记录。</p>')+'</section>';
  }
  function mediaFor(ctx) {
    if (ctx.node.kind==='asset') return assetFor(ctx.node)?.image;
    if (ctx.node.kind==='video') {const a=assetFor(ctx.node);return a?.sample ? ctx.shot?.image : (a?.image || ctx.node.image);}
    return ctx.node.image || assetFor(ctx.node)?.image || ctx.shot?.image;
  }
  function details(ctx) {
    const n=ctx.node;
    if (n.kind==='shot' && ctx.shot) return shotInfo(ctx) + generator(ctx);
    if (n.kind==='script') return section(label('本场剧本') + '<p class="ins-desc">' + esc(window.studioData.script.text) + '</p>') + section(button('open-script','查看完整剧本','script','outline-action'));
    const a = assetFor(n);
    const src = mediaFor(ctx);
    const playable = n.kind==='video' || (n.kind==='asset' && a?.type==='video');
    const meta = a?.desc || ctx.shot?.desc || '';
    const mediaButton = playable ? button('play','播放视频','play','outline-action') : button('view-image','查看大图','image','outline-action');
    const result = n.kind==='image' || n.kind==='video';
    const canUseFrame = n.kind==='asset' && GenerationInputs.usesVideoReferences() && a?.image && !playable && a.type!=='剧本';
    return section(label(n.kind==='asset' ? assetType(a?.type) + '资产' : '结果预览') + (src ? '<img class="insp-photo" src="' + esc(src) + '" alt="' + esc(ctx.title(n)) + '">' : '') + (src || playable ? mediaButton : '')) + (n.kind==='asset' && meta ? section(label('资产说明') + '<p class="ins-desc">' + esc(meta) + '</p>') : '') + (result ? originalInputs(ctx) : '') + (result || canUseFrame ? generator(ctx) : '');
  }
  function viewImage(ctx) {
    const a = assetFor(ctx.node);
    const src = a?.type !== 'video' && a?.image ? (a.url || a.image) : mediaFor(ctx);
    if (src) window.openImageViewer([{title:ctx.title(ctx.node), src}]);
  }
  function render(ctx) {
    const el = document.getElementById('inspector');
    if (!ctx?.node) { el.innerHTML='<div class="insp-section"><p class="help-copy">选择画布节点查看属性。</p></div>'; return; }
    const key = inspectorKey(ctx);
    if (state.id!==key) {
      const controlFrame = ctx.node.kind==='image' && ctx.node.id===GenerationInputs.shotVideoFrame(ctx.graph)?.id;
      state.id=key;state.tab='props';state.mode=ctx.node.kind==='video'||ctx.node.kind==='asset'||controlFrame?'video':'image';state.draft=null;el.scrollTop=0;
    }
    el.innerHTML=tabs() + head(ctx) + (state.tab==='props' ? details(ctx) : relationSection(ctx,'in')+relationSection(ctx,'out'));
    const prompt = el.querySelector('.gen-prompt');
    let shown=prompt ? GenerationInputs.plan(ctx,state.mode,prompt.value) : null;
    if (prompt) prompt.oninput = () => {
      prompt.setCustomValidity('');rememberPrompt(ctx,prompt.value);
      shown=GenerationInputs.plan(ctx,state.mode,prompt.value);
      el.querySelector('.gi-final .gi-prompt').textContent=shown.prompt;
      el.querySelector('.gi-problem').textContent=shown.problem;
      el.querySelector('[data-ins="generate"]').disabled=Boolean(shown.problem || ctx.jobPending(state.mode) || !ctx.providers?.[state.mode]?.available);
      ctx.refreshInputCard?.(state.mode,prompt.value);
    };
    const desc = el.querySelector('.desc-input');
    if (desc) desc.oninput = () => {desc.setCustomValidity('');state.draft=desc.value;};
    el.onclick = e => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.result) {ctx.reveal(b.dataset.result);return;}
      if (b.dataset.select) {ctx.select(b.dataset.select);return;}
      if (b.dataset.from && b.dataset.to) {ctx.unlink(b.dataset.from,b.dataset.to);return;}
      if (b.dataset.previewRef) {
        const a=window.studioData.assets.find(a=>a.id===b.dataset.previewRef);
        if(a?.image) window.openImageViewer([{title:a.title,src:a.url||a.image}]);
        return;
      }
      if (b.dataset.mode) {
        state.mode=b.dataset.mode;
        render(ctx);
        ctx.refreshInputCard?.(state.mode,GenerationInputs.authoredPrompt(ctx,state.mode));
        return;
      }
      switch (b.dataset.ins) {
        case 'props':case 'relations':state.tab=b.dataset.ins;render(ctx);break;
        case 'close':el.classList.remove('revealed');break;
        case 'edit-desc':state.draft=ctx.shot.desc;render(ctx);el.querySelector('.desc-input')?.focus();break;
        case 'cancel-desc':state.draft=null;render(ctx);break;
        case 'save-desc':
          if (!state.draft?.trim()) {desc.setCustomValidity('请填写画面描述');desc.reportValidity();return;}
          ctx.shot.desc=state.draft.trim();state.draft=null;window.storeStudio();ctx.refresh();break;
        case 'generate':
          if (!prompt.value.trim()) {prompt.setCustomValidity('请填写生成提示词');prompt.reportValidity();return;}
          if(shown?.problem || !shown)return;
          rememberPrompt(ctx,prompt.value);ctx.generate(state.mode,prompt.value.trim(),shown);break;
        case 'add-reference':window.chooseShotReference(state.mode);break;
        case 'prepare-frame':
          ctx.select('shot');
          el.querySelector('[data-mode="image"]')?.click();
          el.querySelector('[data-generation-preview="planned"]')?.scrollIntoView({block:'start'});
          break;
        case 'open-script':window.go('script');break;
        case 'play':window.Panels.playAsset(ctx.node.ref,ctx.node.kind==='asset'?undefined:ctx.shotIndex);break;
        case 'settings':window.openVideoSettings();break;
        case 'view-image':viewImage(ctx);break;
      }
    };
  }
  window.renderInspector=render;
  window.inspectorHasDraft=()=>state.draft!==null;
})();
