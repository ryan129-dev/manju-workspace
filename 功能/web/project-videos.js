import {enhancementOptions, enhancementSession, jobKey, processing} from './video-enhancements.js';
import {button, create, link, notice, picture, previewDialog, videoSpecs} from './workbench-ui.js';
import {videoBreakdown} from './video-breakdown.js';

const enhancementInfo = '本机可单独超分、补帧或同时处理。保留原片与原声，另存新版。';
const modes = {fps60: '60 帧 · 原尺寸', hd: '1080p 超分 · 原帧率', hd60: '1080p 超分 + 60 帧'};

function promptLink(project, video) {
  const anchor = link('查看 Prompt', '#prompts/' + encodeURIComponent(project.id) + '/' + encodeURIComponent(video.id), 'pl-prompt-link');
  anchor.setAttribute('aria-label', '查看 Prompt · ' + video.title);
  return anchor;
}

function showVideo(video, controls, project, analyze) {
  const dialog = previewDialog(video.title, 'pl-video-dialog');
  const body = create('div', 'pl-dialog-body');
  const media = create('video', 'pl-video-player');
  media.controls = true;
  media.playsInline = true;
  media.src = video.url;
  if (video.posterUrl) media.poster = video.posterUrl;
  const error = notice('视频读取失败。');
  error.hidden = true;
  media.addEventListener('error', () => { error.hidden = false; });
  const specs = videoSpecs(video);
  body.append(media, error);
  const meta = create('div', 'pl-video-meta');
  const download = link('下载 MP4', video.url, 'pl-download');
  download.download = (video.title || '视频').replace(/\.mp4$/i, '') + '.mp4';
  if (specs) meta.append(create('p', 'pl-video-specs', specs));
  const feedback = create('p', 'pl-time-feedback');
  feedback.hidden = true;
  feedback.setAttribute('role', 'status');
  const copyPoint = button('复制时间点', 'pl-copy-point', async () => {
    const stamp = media.currentTime.toFixed(3) + ' 秒';
    const marker = '《' + project.name + '》 · ' + video.title + ' · ' + stamp;
    try {
      await navigator.clipboard.writeText(marker);
      feedback.textContent = '已复制片名、版本和时间点（' + stamp + '）';
    } catch {
      feedback.textContent = '请手动复制　' + marker;
    }
    feedback.hidden = false;
  });
  meta.append(promptLink(project, video), copyPoint, download);
  body.append(meta, feedback);
  body.append(controls.root);
  if (controls.choices.length) body.append(create('p', 'pl-enhance-info', enhancementInfo));
  if (video.desc) body.append(create('p', 'pl-video-desc', video.desc));
  dialog.append(body);
  dialog.addEventListener('close', () => {
    media.pause();
    media.removeAttribute('src');
    media.load();
  }, {once: true});
  document.body.append(dialog);
  dialog.showModal();
  const start = videoBreakdown(dialog, body, media, meta, project, video, {create, button, picture});
  if (analyze) start();
  else media.play().catch(() => {});
  return dialog;
}

function enhancementBar(video, onAction, onMode) {
  const root = create('div', 'pl-enhance');
  const {choices, size} = enhancementOptions(video);
  const tools = create('div', 'pl-enhance-tools');
  const picker = create('select', 'pl-enhance-mode');
  picker.setAttribute('aria-label', '增强方式 · ' + video.title);
  for (const mode of choices) picker.add(new Option(modes[mode], mode));
  picker.addEventListener('change', () => onMode(picker.value));
  const details = create('div', 'pl-enhance-details');
  const status = create('span');
  status.setAttribute('role', 'status');
  const progress = create('progress');
  progress.max = 100;
  progress.setAttribute('aria-label', '增强进度');
  const action = button('60 帧增强', 'pv-button pl-enhance-action', () => onAction(picker.value));
  details.append(status, progress);
  tools.append(picker, action);
  tools.hidden = !choices.length;
  root.append(tools, details);
  function update({mode, jobs, result, pending, error, available}) {
    let otherBusy = 0;
    for (const opt of picker.options) {
      const task = jobs.get(jobKey(video.id,opt.value));
      const busy = processing(task);
      if (opt.value !== mode && busy) otherBusy++;
      const label = modes[opt.value] + (busy ? ' · 处理中' : task?.status === 'succeeded' ? ' ✓' : '');
      if (opt.text !== label) opt.text = label;
    }
    if (mode) picker.value = mode;
    picker.disabled = choices.length < 2;
    const job = jobs.get(jobKey(video.id,mode));
    const busy = processing(job);
    const percent = Math.min(100, Math.max(0, Math.round(job?.progress || 0)));
    let label = mode === 'fps60' ? '60 帧增强' : '开始增强';
    let message = mode === 'fps60' ? '' : '预计输出 ' + size;
    if (!mode) {
      message = '当前规格无需增强';
    } else if (job?.status === 'succeeded') {
      label = result ? '查看新版' : '重新读取';
      message = result ? '已完成 · ' + videoSpecs(result) : '已完成，正在读取新版';
    } else if (busy) {
      label = '取消';
      const stage = job.stage || (job.status === 'queued' ? '排队中' : '正在增强');
      message = job.status === 'queued' ? stage : stage + ' · ' + percent + '%';
    } else if (job?.status === 'failed') {
      label = '重试';
      message = job.error || '增强失败';
    } else if (job?.status === 'cancelled') {
      message = '已取消';
    }
    root.dataset.state = error || job?.status === 'failed' ? 'error' : job?.status || '';
    const text = [error || message, otherBusy && '另有 ' + otherBusy + ' 项处理中'].filter(Boolean).join(' · ');
    if (status.textContent !== text) status.textContent = text;
    details.hidden = !text;
    progress.hidden = !busy;
    if (busy) progress.value = percent;
    action.disabled = Boolean(pending) || (!available && !busy && job?.status !== 'succeeded');
    action.textContent = pending || label;
  }
  return {root, choices, update};
}

export function videosView(signal, project, count, onVersion, decorateCard) {
  if (!project.videos.length) return notice('这个项目还没有已入库的视频。');
  const area = create('section');
  const grid = create('div', 'pl-video-grid');
  const info = create('div', 'pl-enhance-info');
  const help = create('div', 'pl-toolbox-guide');
  help.id = 'pl-toolbox-guide';
  help.hidden = true;
  const toggle = button('后期工具箱', 'pl-toolbox-toggle', () => {
    help.hidden = !help.hidden;
    toggle.setAttribute('aria-expanded', String(!help.hidden));
  });
  toggle.setAttribute('aria-controls', help.id);
  toggle.setAttribute('aria-expanded', 'false');
  info.append(toggle, create('span', '', enhancementInfo));
  help.append(create('p', '', '在播放器里点「复制时间点」，把片名、版本和时间点粘贴给 Codex，再说出你想改的地方。'));
  const examples = create('dl');
  for (const [label, sample] of [
    ['提升分辨率', '按片源使用 Apple 本机超分 1.5 或 2 倍，再等比适配 1920 × 1080，竖屏对调，不裁剪。'],
    ['动作与节奏', '冲刺时补帧，落地那两帧保留顿挫。'],
    ['剪辑与特效', '这里先放慢，命中时轻推镜头，别加闪光。'],
    ['配乐与音效', '对白开始时压低配乐，保留脚步声。'],
    ['成片检查', '看看这里为什么卡，先别改片。'],
  ]) {
    examples.append(create('dt', '', label), create('dd', '', sample));
  }
  help.append(examples);
  const warning = create('span', 'pl-enhance-warning');
  warning.setAttribute('role', 'status');
  const reload = button('重新读取', 'pl-enhance-reload', () => session.refresh());
  reload.hidden = true;
  info.append(warning, reload);
  area.append(info, help, grid);

  const bars = new Map();
  let preview;
  const session = enhancementSession(signal, project, {
    play,
    relatedOnly: Boolean(onVersion),
    add(videos) {
      // Keep the current player, playback position and existing controls intact.
      grid.prepend(...videos.map(card));
      if (count) count.textContent = String(bars.size);
      onVersion?.(videos);
    },
    warn(message) {
      warning.textContent = message;
      reload.hidden = !message;
    },
    update() {
      bars.forEach((bar, video) => bar.update(session.state(video)));
      if (preview) preview.bar.update(session.state(preview.video));
    },
  });

  function controls(video) {
    return enhancementBar(video, mode => session.act(video, mode), mode => session.select(video, mode));
  }

  function play(video, analyze = false) {
    if (signal.aborted) return;
    preview?.dialog.close();
    const bar = controls(video);
    bar.update(session.state(video));
    const dialog = showVideo(video, bar, project, analyze);
    preview = {video, bar, dialog};
    dialog.addEventListener('close', () => {
      if (preview?.dialog === dialog) preview = null;
    }, {once: true});
  }

  function card(video) {
    const entry = create('article', 'pl-video-card');
    const open = button('', 'pl-video-open', () => play(video));
    open.setAttribute('aria-label', '播放 · ' + video.title);
    const cover = create('div', 'pl-video-cover');
    if (video.posterUrl) cover.append(picture(video.posterUrl, video.thumbUrl));
    const icon = create('span', 'pl-video-play');
    icon.setAttribute('aria-hidden', 'true');
    cover.append(icon);
    const caption = create('div', 'pl-card-info');
    caption.append(create('h2', '', video.title));
    const specs = videoSpecs(video);
    if (specs) caption.append(create('p', 'pl-stats', specs));
    open.append(cover, caption);
    const bar = controls(video);
    const analyze = button('反拆分镜', 'pl-breakdown-action', () => play(video, true));
    analyze.setAttribute('aria-label', '反拆分镜 · ' + video.title);
    bar.root.prepend(promptLink(project, video), analyze);
    entry.append(open, bar.root);
    decorateCard?.(entry, video);
    bars.set(video, bar);
    bar.update(session.state(video));
    return entry;
  }

  signal.addEventListener('abort', () => preview?.dialog.close(), {once: true});
  window.addEventListener('focus', session.refresh, {signal});
  grid.append(...project.videos.map(card));
  void session.refresh();
  return area;
}
