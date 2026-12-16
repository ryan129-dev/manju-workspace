import {checked, globalRouter, flova} from './model-snapshot.js';
import {evidence} from './model-evidence.js';

export {checked};
export const platforms = {gr: 'GlobalRouter', flova: 'Flova', local: '工作台'};
export const media = {video: '视频', image: '图片', music: '音乐', audio: '音频'};
export const methods = {
  TextToVideo: '文生视频', FirstFrameToVideo: '首帧', VideoInterp: '首尾帧',
  FirstFrameToVideoWithAudio: '首帧有声', VideoInterpWithAudio: '首尾帧有声',
  ImagesToVideo: '图片参考', MultiModalToVideo: '多模态参考', VideoEdit: '视频编辑',
  VideoExtend: '视频延长', ImageToVideoByAudio: '音频驱动人物',
  TextToImage: '文生图', ImageToImage: '图生图', MusicGenerator: '独立配乐',
  TextToSpeech: '语音合成', MultiModalToAudio: '多模态音频',
};
export const tasks = {
  video: {text:'文生视频', first:'首帧', last:'首尾帧', images:'图片参考', mixed:'图片 + 视频',
    video:'纯视频参考', edit:'视频编辑', extend:'视频延长', voice:'音频驱动'},
  image: {draw:'文生图', redraw:'图生图'}, audio:{tts:'语音合成',sound:'多模态音频'},
  music:{music:'独立配乐'},
};
const taskByMethod = {
  TextToVideo:'text', FirstFrameToVideo:'first', FirstFrameToVideoWithAudio:'first',
  VideoInterp:'last', VideoInterpWithAudio:'last', ImagesToVideo:'images', VideoEdit:'edit',
  VideoExtend:'extend', ImageToVideoByAudio:'voice', TextToImage:'draw', ImageToImage:'redraw',
  MusicGenerator:'music', TextToSpeech:'tts', MultiModalToAudio:'sound',
};
const six = '16:9、9:16、1:1、4:3、3:4、21:9';
const modelGuides = {
  'gr:happywan': {
    summary:'月下石台 Skill 默认使用自有模特图、场景图和新稿，只借鉴运镜、打斗和特效。工作台手动复刻页另附无声视频。',
    routes:[['月下石台 · 默认','每人 1 张自有图 + 自有场景图','2–45 秒','默认 480p','开启'],
      ['月下石台 · 保留原表演','每人 1 张图 + 场景图 + 1 段等长无声视频','2–45 秒','默认 480p','开启']],
    limits:[
      '脚本允许六种画幅（' + six + '），480p 或 720p，提示词最多 25,000 字符。银发花翎 V2 用独立双图脚本跑通 720p、32 秒。月下石台新版纯图流程已离线检查，在线结果待核。',
      '单图 PNG、JPEG、WebP ≤ 20 MiB。仅保留原表演时在图片后附视频。本地转为 H.264、30 fps、长边 ≤ 1280 px、≤ 24 MB。',
      '生成的声音可能混有配乐。独立 BGM 要在后期单独混入，先听检现场声，避免把旧曲一起带入。',
    ],
    source:'月下石台 / scripts / prepare.py、gr.py',
    cost:'《大漠孤烟》同为 32 秒，V1 纯文本计 32 秒，V2 带等长视频计 64 秒。V4 输入 35 秒、输出 35 秒，合计 70 计费秒。',
  },
  'gr:doubao-seedance-2.5': {
    name:'Seedance 2.5', alias:'SD2.5 SD25 万彩 雾林',
    summary:'纯文本原创可以用万彩脚本。首帧续接和多图参考走工作台队列，两条入口的参数不同。',
    routes:[['万彩脚本','纯文本','4–30 秒','480p','可开关'],['工作台队列','单首帧，画幅自适应','4–30 秒','480p','开启'],
      ['工作台队列','1–30 张参考图，16:9','4–30 秒','480p','开启']],
    limits:[
      '万彩接受整秒，画幅可选 ' + six + '。工作台队列时长向上取整，单图 PNG、JPEG、WebP ≤ 20 MiB。',
      '平台文档另列首尾帧、多模态参考、视频编辑及延长。上面的本地入口未接入视频输入。仅有多张图的记录按图片参考统计。',
      '声音开关控制是否请求生成音频，无法保证模型把音乐和拟音分轨。已有开启声音的原片，关闭后的输出待核。',
    ],
    source:'万彩 / scripts / generate.py、功能/server/video_provider.py、store.py',
    cost:'部分请求为 480p，回执写 720p。请区分请求、实测画面和计费字段，单次费用差异还需核对用量。',
    docs:['text','first','last','edit','extend'],
  },
  'gr:doubao-seedance-2.0': {
    name:'Seedance 2.0', alias:'SD2.0',
    summary:'工作台旧版队列，适用于已有单张首帧的镜头。',
    routes:[['工作台队列','单首帧，16:9','4–15 秒','720p','关闭']],
    limits:['单图 PNG、JPEG、WebP ≤ 20 MiB。时长向上取整，最少提交 4 秒。队列关闭声音，平台的音频能力单列。'],
    source:'功能/server/video_provider.py、store.py',
  },
  'gr:wan3.0-video': {docs:['text','first','last','images','video'],summary:'平台示例涵盖文生、参考素材和首尾帧，接入前核对具体路由。'},
  'gr:wan3.0-video-prime': {docs:['text','first','last','images','video']},
  'flova:video_seedance_2_5': {
    alias:'SD2.5 SD25', summary:'可按模式核对参考素材数量、总时长和文件大小。标准版与 Draft、Flash 分开记录。',
  },
  'flova:video_seedance_2_5_flash':{alias:'SD2.5 SD25'},
  'flova:video_seedance_2_5_draft':{alias:'SD2.5 SD25'},
  'flova:video_happywan': {
    summary:'已有首帧生成的长镜头样本。图片加视频的月下石台案例走的是 GlobalRouter，费用分开核对。',
  },
  'local:keyframe': {
    alias:'gpt-image-2-codex gpt-image-2.6-sunburst 模特 场景 三视图',
    summary:'为模特和场景单独准备参考图。工作台的实际模型随生图服务配置变化。',
    routes:[['关键帧队列','文本或 1–3 张图片','单图','按画幅裁剪','—']],
    limits:[
      '图片支持 PNG、JPEG 和 WebP，压缩后单张 ≤ 8 MB。尺寸取最接近的 1536×1024、1024×1024、1024×1536 或 864×1536，再按目标比例居中裁剪。',
      '本地 53 份图片记录中，接单标识为 gpt-image-2.6-sunburst 或 gpt-image-2，服务返回的模型字段为 gpt-image-2-codex。请保留这两类字段。',
    ],
    source:'功能/server/image_provider.py 及 image-engine 生成元数据',
  },
};

export function modelKey(record) {
  const id = record?.model;
  if (!id || !/^[\w.-]+$/.test(id)) return '';
  const p = (record.provider || '').toLowerCase();
  if (p === 'flova' && flova.some(m=>m.model === id)) return 'flova:' + id;
  if (['globalrouter','doubao','ali','gr'].includes(p) && globalRouter.some(m => m.id === id)) return 'gr:' + id;
  return '';
}

function referenceCounts(refs = []) {
  const videos = refs.filter(r => !r.assetId && r.resourceId?.startsWith('video-')).length;
  const images = refs.filter(r => r.assetId || r.resourceId?.startsWith('image-')).length;
  return {images,videos};
}

export function referenceType({mode, refs = []}) {
  if (mode === 'text') return 'text';
  if (mode === 'first_frame') return 'first';
  if (mode !== 'reference' || !refs.length) return '';
  const {images,videos} = referenceCounts(refs);
  if (videos + images !== refs.length) return '';
  return videos ? (images ? 'mixed' : 'video') : 'images';
}

export function modes(c) {
  if (c.capability !== 'MultiModalToVideo') return [taskByMethod[c.capability]].filter(Boolean);
  const slot = c.input.slots.find(s => s.key === 'references');
  const img = slot?.media_types.includes('image'), video = slot?.media_types.includes('video');
  return [img && 'images', video && 'video', img && video && slot.max >= 2 &&
    c.input.upload.allow_mixed_media_types && 'mixed'].filter(Boolean);
}

function projectSample(v) {
  const r = v.record;
  const probe = evidence[v.projectId + '/' + v.id];
  return {project:v.projectName, title:v.title, ref:v.projectId + '/' + v.id, thumb:v.thumbUrl,
    task:referenceType(r), refs:r.refs?.length || 0, ...referenceCounts(r.refs), duration:r.duration, resolution:r.resolution,
    ratio:r.ratio, audio:r.audio, measured:probe || (v.width && v.height ? {width:v.width,height:v.height,fps:v.fps} : undefined)};
}

export function catalog(videos, notes) {
  const map = new Map();
  function add(platform, id, name, type, spec) {
    const key = platform + ':' + id;
    const guide = modelGuides[key] || {};
    const supported = new Set(guide.docs);
    if (platform === 'gr') {
      if (spec.supported_frame_images?.includes('first_frame')) {
        supported.add('first');
        if (spec.supported_frame_images.includes('last_frame')) supported.add('last');
      }
    } else if (platform === 'flova') {
      for (const c of spec.capabilities) for (const task of modes(c)) supported.add(task);
    } else {
      supported.add('draw');
      supported.add('redraw');
    }
    if (key === 'gr:happywan') supported.add('images').add('mixed');
    if (key === 'gr:doubao-seedance-2.5') supported.add('images');
    map.set(key,{key,id,platform,name,type,spec,...guide,supported,samples:[],notes:[]});
  }
  for (const m of globalRouter) add('gr', m.id, m.name, 'video', m);
  for (const m of flova) add('flova', m.model, m.name, m.media_type, m);
  add('local','keyframe','关键帧生图','image',null);
  for (const v of videos) {
    if (v.record?.kind !== 'generated') continue;
    const item = map.get(modelKey(v.record));
    if (!item || item.type !== 'video') continue;
    const sample = projectSample(v);
    item.samples.push(sample);
    if (sample.task) item.supported.add(sample.task);
  }
  for (const n of notes) map.get(n.model)?.notes.push(n);
  const order = ['gr:happywan','gr:doubao-seedance-2.5','flova:video_happywan','flova:video_seedance_2_5',
    'flova:video_seedance_2_5_draft','flova:video_seedance_2_5_flash','gr:doubao-seedance-2.0','local:keyframe'];
  const rank = item => order.includes(item.key) ? order.indexOf(item.key) : 100;
  return [...map.values()].sort((a,b) => rank(a)-rank(b) || a.name.localeCompare(b.name,'zh-CN'));
}

export function samplesFor(model, task) {
  return task ? model.samples.filter(s=>s.task===task) : model.samples;
}

export function searchModels(items,{type,platform,task,used,query}) {
  const norm = s => s.toLowerCase().replace(/[\s_.-]/g,'');
  return items.filter(m => (!type || m.type === type) && (!platform || m.platform === platform) &&
    (!task || m.supported.has(task)) && (!used || samplesFor(m,task).length) &&
    (!query || norm([m.name,m.id,m.alias,platforms[m.platform],m.summary,...m.notes.flatMap(n => [n.text,n.source]),
      ...samplesFor(m,task).flatMap(s => [s.project,s.title])].join(' ')).includes(norm(query))));
}

// Collapse consecutive integers only. A list such as 5,8 never implies 6 or 7.
export function seconds(values) {
  const groups = [];
  for (const v of [...new Set(values || [])].filter(n => n > 0).sort((a,b) => a-b)) {
    const last = groups.at(-1);
    if (last && last[1]+1 === v) last[1]=v;
    else groups.push([v,v]);
  }
  return groups.map(([a,b]) => a === b ? String(a) : a + '–' + b).join('、') + (groups.length ? ' 秒' : '');
}
