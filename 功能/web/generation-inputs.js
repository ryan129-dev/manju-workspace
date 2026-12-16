(() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const asset = id => window.studioData.assets.find(a => a.id === id);
  const picture = a => a?.image && a.type !== 'video' && a.type !== '剧本';

  function authoredPrompt({node,shot}, kind) {
    const draft = window.studioData.nodePrompts?.[shot.id + ':' + node.id]?.[kind];
    if (typeof draft === 'string') return draft;
    return kind === 'video' ? [shot.camera,shot.desc].filter(Boolean).join('。') : shot.desc || shot.title;
  }

  function usesVideoReferences() {
    return window.studioData.videoProfile === 'gr-seedance-2.5';
  }

  function shotVideoFrame(graph) {
    const id = graph.videoFrameNodeId;
    if (!id || !graph.edges.some(e => e.from === 'shot' && e.to === id)) return;
    return graph.nodes.find(n => n.id === id && n.kind === 'image' && picture(asset(n.ref)));
  }

  function plan({node,shot,graph,providers}, kind, rawPrompt) {
    const nodes = new Map(graph.nodes.map(n => [n.id, n]));
    const incoming = graph.edges.filter(e => e.to === node.id).map(e => nodes.get(e.from)).filter(Boolean);
    let source = 'shot', refs = [], problem = '';
    const videoOptions = {};
    if (kind === 'video') {
      let frame;
      if (node.kind === 'image' || node.kind === 'asset') frame = node;
      if (node.kind === 'video') frame = incoming.find(n => n.kind === 'image') || incoming.find(n => n.kind === 'asset');
      const multi = usesVideoReferences();
      const fromShot = node.kind === 'shot' || incoming.some(n => n.id === 'shot');
      if (fromShot && !frame) frame = shotVideoFrame(graph);
      if (multi && fromShot && !frame) {
        const bound = graph.edges.filter(e => e.to === 'shot').map(e => nodes.get(e.from)).filter(n => n?.kind === 'asset');
        refs = [...new Set(bound.map(n => n.ref))];
      }
      if (refs.length) {
        const limit = providers?.video?.maxReferenceImages ?? 30;
        if (refs.length > limit) problem = '视频最多使用 ' + limit + ' 张参考图，请在分镜连线中调整。';
      } else {
        if (!frame) frame = graph.nodes.findLast(n => n.kind === 'image' && graph.edges.some(e => e.from === 'shot' && e.to === n.id));
        source = frame?.id;
        if (frame?.ref) refs.push(frame.ref);
        if (!frame) problem = multi ? '请给分镜连接参考图，或选一张关键帧。' : '请先生成关键帧，再用于视频首帧。';
      }
      if (multi) {
        videoOptions.videoProfile = window.studioData.videoProfile;
        videoOptions.videoInputMode = frame ? 'first_frame' : 'reference';
      }
    } else {
      if (node.kind === 'asset' || node.kind === 'image') refs.push(node.ref);
      for (const edge of graph.edges) {
        const from = nodes.get(edge.from);
        if ((edge.to === source || edge.to === node.id) && from?.kind === 'asset') refs.push(from.ref);
      }
      refs = [...new Set(refs)];
      if (!refs.length) problem = '请先连接至少一张参考图。';
      else if (refs.length > 3) problem = '最多使用 3 张参考图，请在连线中调整。';
    }
    if (refs.some(id => !picture(asset(id)))) problem = '参考图无法使用，请调整节点连线。';
    const raw = (rawPrompt ?? authoredPrompt({node,shot},kind)).trim();
    if (!raw && !problem) problem = '请填写生成 Prompt。';
    return {source, refs, prompt:raw, problem, ...videoOptions};
  }

  function refsLabel(kind, inputs) {
    if (kind === 'video' && inputs.videoInputMode !== 'reference') return '视频首帧';
    const name = kind === 'video' ? '视频参考图' : '参考图';
    return inputs.refs.length ? name + ' ' + inputs.refs.length : name;
  }

  function recorded({node,shot,jobs}) {
    if (node.kind !== 'image' && node.kind !== 'video') return null;
    const a = asset(node.ref);
    return a?.generationInputs || jobs?.find(j => j.shotId === shot.id && j.result === node.id && j.id === (a?.jobId || node.ref))?.inputs;
  }

  function refImages(refs, compact = false) {
    return refs.map(id => {
      const a = asset(id);
      const title = esc(a?.title || '参考图已移除');
      const image = picture(a) ? '<img loading="lazy" decoding="async" src="/api/media/' + encodeURIComponent(id) + '/thumb" alt="' + title + '">' : '';
      if (compact) return image;
      if (!image) return '<span class="gi-missing">' + title + '</span>';
      return '<button type="button" class="gi-ref" data-preview-ref="' + esc(id) + '" title="查看原图 · ' + title + '">' + image + '<span>' + title + '</span></button>';
    }).join('');
  }

  function card(ctx, mode, rawPrompt) {
    const {node} = ctx;
    if (!['shot','image','video'].includes(node.kind)) return '';
    const kind = mode || (node.kind === 'video' ? 'video' : 'image');
    const record = !mode && recorded(ctx);
    const inputs = record || plan(ctx,kind,rawPrompt);
    const full = inputs.prompt;
    const excerpt = record ? full : (rawPrompt ?? authoredPrompt(ctx,kind)).trim();
    return '<span class="gi-card"><span class="gi-card-head"><span>' + (record ? '生成时输入' : kind === 'video' ? '待生视频' : '待生图') + '</span><span>' +
      (inputs.refs.length ? refsLabel(kind,inputs) : '缺少参考图') + '</span></span><span class="gi-card-row">' +
      refImages(inputs.refs.slice(0,3), true) + '<span title="' + esc(full) + '">' + esc(excerpt || '填写 Prompt') + '</span></span></span>';
  }

  window.GenerationInputs = {authoredPrompt, plan, recorded, refImages, refsLabel, usesVideoReferences, shotVideoFrame, card};
})();
