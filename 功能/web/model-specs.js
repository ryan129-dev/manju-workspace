import {methods, modes, seconds, checked} from './model-catalog.js';

const doc = 'https://home.globalrouter.com/docs/reference/videos/';
const join = list => list?.map(x => x === 'adaptive' ? '自适应' : x).join('、');
const option = b => b === true ? '支持' : b === false ? '不支持' : '目录未列明';
const uploadType = {image:'图片',video:'视频',audio:'音频'};
const range = (min,max) => min && max ? min + '–' + max : max ? '≤ ' + max : min ? '≥ ' + min : '';

export function capabilityRows(c) {
  const {parameters:p, input:{slots, upload:u}} = c;
  const list = [];
  const duration = p.duration_seconds ? range(p.duration_seconds.min,p.duration_seconds.max) + ' 秒' : seconds(p.durations);
  if (duration) list.push(['输出时长',duration + (p.durations?.includes(-1) ? '，另有 -1 选项' : '')]);
  if (p.resolutions) list.push(['分辨率', join(p.resolutions)]);
  if (p.aspect_ratio_source === 'first_frame') list.push(['画幅','随首帧']);
  else if (p.aspect_ratios) list.push(['画幅', join(p.aspect_ratios)]);
  if (p.custom_size) list.push(['自定尺寸','宽×高与画幅、分辨率互斥，' +
    range(p.custom_size.min_pixels,p.custom_size.max_pixels) + ' 像素，长宽比上限 ' + p.custom_size.max_aspect_ratio]);
  if (p.output_formats) list.push(['输出格式', join(p.output_formats)]);
  if (p.generate_audio_switch) list.push(['音频开关','默认' + (p.generate_audio_switch.default ? '开启' : '关闭')]);
  if (p.prompt?.max_length) list.push(['提示词上限', p.prompt.max_length + ' 字符']);
  if (p.prompt_max_tokens) list.push(['提示词上限', p.prompt_max_tokens + ' tokens']);
  for (const s of slots) {
    const count = s.min === s.max ? s.max : s.min + '–' + s.max;
    list.push([s.key === 'source_video' ? '源视频' : '参考输入', count + ' 份 · ' + s.media_types.map(t=>uploadType[t] || t).join(' / ') +
      (s.media_types.length > 1 ? (u.allow_mixed_media_types ? '，可混用' : '，混用待核') : '')]);
  }
  for (const [k,title] of Object.entries(uploadType)) {
    const cap = u['max_'+k+'_count'], bytes = u[k+'_max_bytes'];
    const total = range(u['min_'+k+'_total_duration_seconds'],u['max_'+k+'_total_duration_seconds']);
    const each = range(u['min_'+k+'_duration_seconds'],u['max_'+k+'_duration_seconds']);
    const fields = [cap && '最多 ' + cap + (k === 'image' ? ' 张' : ' 段'),
      bytes && ('单文件 ≤ ' + (bytes % 1048576 ? bytes + ' B' : bytes/1048576 + ' MiB')),
      each && '单段 ' + each + ' 秒', total && '合计 ' + total + ' 秒',
      u['max_'+k+'_long_px'] && '长边 ≤ ' + u['max_'+k+'_long_px'] + ' px',
      u.format_constraints?.[k]?.join(' / ')].filter(Boolean);
    if (fields.length) list.push([title+'限制', fields.join(' · ')]);
  }
  const other = [u.max_total_count && '总数 ≤ ' + u.max_total_count,
    u.min_short_px && '短边 ≥ ' + u.min_short_px + ' px', u.max_long_px && '长边 ≤ ' + u.max_long_px + ' px',
    u.min_width && '宽 ≥ ' + u.min_width + ' px', u.max_width && '宽 ≤ ' + u.max_width + ' px',
    u.max_image_pixels && '图片像素 ≤ ' + u.max_image_pixels, u.require_non_audio && '须包含非音频素材'].filter(Boolean);
  if (other.length) list.push(['合并限制',other.join(' · ')]);
  if (c.parameter_keys.includes('voice_id')) list.push(['音色','可指定 voice_id']);
  if (c.capability === 'MusicGenerator') list.push(['用途','独立生成音乐，按新片动作和情绪剪配。目录未给出固定曲长或可选参数。']);
  return list;
}

export function showSpecs(host, model, task, {create,link,button}) {
  function grid(parent, rows) {
    const list = create('dl','mc-specs');
    for (const [label,value] of rows) {
      list.append(create('dt','',label),create('dd','',value || '目录未列明'));
    }
    parent.append(list);
  }
  function sourceLink(title, dest) {
    const a = link(title+' ↗', doc + dest);
    a.target = '_blank'; a.rel = 'noreferrer noopener';
    return a;
  }
  const {spec:m} = model;
  if (model.routes) {
    host.append(create('h3','','本地制作入口'));
    const wrap = create('div','mc-overflow');
    const table = create('table','mc-routes');
    const head = table.createTHead().insertRow();
    for (const text of ['入口','输入','长度','规格','声音']) head.append(create('th','',text));
    const rows = table.createTBody();
    for (const fields of model.routes) {
      const tr = rows.insertRow();
      for (const text of fields) tr.append(create('td','',text));
    }
    wrap.append(table);
    host.append(wrap);
    const limits = create('ul','mc-limits');
    for (const line of model.limits) limits.append(create('li','',line));
    host.append(limits,create('p','mc-muted','依据 · '+model.source));
  }
  if (model.platform === 'gr') {
    const section = create(model.routes ? 'details' : 'section','mc-provider');
    section.append(create(model.routes ? 'summary' : 'h3','','GlobalRouter 目录参数'));
    const frames = m.supported_frame_images?.map(k=>({first_frame:'首帧',last_frame:'尾帧'})[k] || k);
    grid(section,[['时长字段',seconds(m.supported_durations)],['分辨率',join(m.supported_resolutions)],
      ['画幅',join(m.supported_aspect_ratios)],['关键帧角色',join(frames)],
      ['生成音频',option(m.generate_audio)],['随机种子',option(m.seed)]]);
    if (m.supported_durations?.length) section.append(create('p','mc-alert','时长字段只列目录返回值。已有长于 8 秒的原片，不能据此推断实际时长上限。'));
    if (model.docs?.length) section.append(create('p','mc-muted',model.key.includes('seedance') ?
      '官方示例列出文生、首帧、首尾帧、多模态参考、编辑和延长。' : '官方示例列出文本、参考素材、首帧和首尾帧。'));
    const src = create('p','mc-muted','核对于 '+checked+' · ');
    src.append(sourceLink('模型目录字段','list-video-models'),'　',sourceLink('视频接口示例','create-video'));
    section.append(src);
    host.append(section);
  }
  if (model.platform === 'flova') {
    const title = create('h3','','Flova 模式与参数');
    const bar = create('div','mc-methods'), slot = create('div','mc-detail');
    const controls = [];
    function select(c) {
      controls.forEach((b,i) => b.setAttribute('aria-pressed',String(m.capabilities[i]===c)));
      slot.replaceChildren();
      grid(slot, capabilityRows(c));
      if (c.capability === 'MultiModalToVideo' && !m.capabilities.some(k=>k.capability === 'TextToVideo') && c.input.slots[0]?.min === 0)
        slot.append(create('p','mc-muted','此模式允许零份参考，目录未单列文生视频模式。纯文字调用需另行核对。'));
      slot.append(create('p','mc-muted','模式 ID · ' + c.capability));
    }
    for (const c of m.capabilities) {
      const b = button(methods[c.capability] || c.capability,'mc-method',()=>select(c));
      controls.push(b); bar.append(b);
    }
    const initial = m.capabilities.find(c=>modes(c).includes(task)) ||
      m.capabilities.find(c=>c.capability === 'MultiModalToVideo') || m.capabilities[0];
    select(initial);
    host.append(title,bar,slot,create('p','mc-muted','Flova 模型目录 · ' + checked +
      (m.member ? ' · 目录标注会员模型' : '') + ' · 具体权限与参数组合在提交时核验。'));
  }
}
