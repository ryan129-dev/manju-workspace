import {readJSON} from './workbench-api.js';

export const jobKey = (source, mode) => source + '/' + mode;

export function enhancementOptions(video) {
  const high = Number(video.fps) >= 59.9;
  const {width:w, height:h} = video;
  const ratio = w > 0 && h > 0 ? Math.min(1920 / Math.max(w,h), 1080 / Math.min(w,h)) : 0;
  const choices = high ? [] : ['fps60'];
  let size = '';
  if (ratio > 1) {
    const even = n => 2 * Math.round(n * ratio / 2);
    size = even(w) + ' × ' + even(h);
    choices.push('hd');
    if (!high) choices.push('hd60');
  }
  return {choices, size};
}

export function processing(job) {
  return job?.status === 'queued' || job?.status === 'running';
}

// One session per mounted project. The player and all cards share the same jobs.
export function enhancementSession(signal, project, {play, add, warn, update, relatedOnly = false}) {
  const projectUrl = '/api/projects/' + encodeURIComponent(project.id);
  const jobsUrl = projectUrl + '/enhancements';
  const videos = new Map(project.videos.map(video => [video.id, video]));
  const selected = new Map();
  const pending = new Map();
  const errors = new Map();
  let jobs = new Map();
  let available = {};
  let timer;
  let revision = 0;
  signal.addEventListener('abort', () => clearTimeout(timer), {once: true});

  function state(video) {
    const mode = selected.get(video.id) || enhancementOptions(video).choices[0];
    const key = jobKey(video.id, mode);
    const result = videos.get(jobs.get(key)?.resultId);
    return {mode, jobs, result, pending: pending.get(key), error: errors.get(key), available: available[mode]};
  }

  function select(video, mode) {
    if (signal.aborted || !videos.has(video.id) || !enhancementOptions(video).choices.includes(mode)) return;
    selected.set(video.id, mode);
    update();
  }

  async function request(url, body) {
    // Leaving a page cancels its reads, never an explicit submit or cancel.
    if (!body) return readJSON(url, signal);
    const options = {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
    };
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '请求失败，请重试。');
    return data;
  }

  async function act(video, mode) {
    const key = jobKey(video.id, mode);
    if (signal.aborted || pending.has(key) || !videos.has(video.id) ||
        !enhancementOptions(video).choices.includes(mode)) return;
    const job = jobs.get(key);
    if (job?.status === 'succeeded') {
      const result = videos.get(job.resultId);
      return result ? play(result) : refresh();
    }
    const cancel = processing(job);
    if (!available[mode] && !cancel) return;
    selected.set(video.id, mode);
    pending.set(key, cancel ? '正在取消…' : '正在提交…');
    errors.delete(key);
    // A late status response must not overwrite a new submission or cancellation.
    revision++;
    clearTimeout(timer);
    update();
    try {
      const data = cancel
        ? await request(jobsUrl + '/' + encodeURIComponent(job.id) + '/cancel', {})
        : await request(jobsUrl, {sourceId: video.id, mode, requestId: crypto.randomUUID()});
      if (!signal.aborted) jobs.set(key, data.job);
    } catch (error) {
      if (!signal.aborted) errors.set(key, error instanceof TypeError ? '连接失败，请重试。' : error.message);
    } finally {
      pending.delete(key);
      if (!signal.aborted) {
        update();
        void refresh();
      }
    }
  }

  function accept(data) {
    available = {fps60: data.available, hd: data.hdAvailable, hd60: data.available && data.hdAvailable};
    const issues = [];
    if (!available.fps60) issues.push(data.reason || '本机暂时无法补帧。');
    if (!available.hd) issues.push(data.hdReason || '超分服务暂不可用。');
    warn(issues.join(' '));

    // The service lists the newest attempt first. Pre-mode jobs were all fps60.
    const next = new Map();
    for (const job of data.jobs) {
      const key = jobKey(job.sourceId, job.mode || 'fps60');
      if (next.has(key)) continue;
      next.set(key, job);
      const old = jobs.get(key);
      if (job.id !== old?.id || job.status !== old?.status) errors.delete(key);
    }
    jobs = next;

    // Prefer a running job on arrival, but respect changes made while polling.
    for (const status of ['running', 'queued']) {
      for (const job of jobs.values()) {
        const video = videos.get(job.sourceId);
        const mode = job.mode || 'fps60';
        if (video && job.status === status && !selected.has(video.id) &&
            enhancementOptions(video).choices.includes(mode)) selected.set(video.id, mode);
      }
    }
  }

  async function refresh() {
    if (signal.aborted) return;
    clearTimeout(timer);
    const current = ++revision;
    const stale = () => signal.aborted || current !== revision;
    try {
      const data = await request(jobsUrl);
      if (stale()) return;
      accept(data);
      const missing = new Set();
      for (const job of jobs.values()) {
        if (job.status === 'succeeded' && videos.has(job.sourceId) && !videos.has(job.resultId)) {
          missing.add(job.resultId);
        }
      }
      if (missing.size) {
        // Reflect new actions (especially cancel vs retry) before waiting for media.
        update();
        const details = await request(projectUrl);
        if (stale()) return;
        const added = details.videos.filter(video => !videos.has(video.id) && (!relatedOnly || missing.has(video.id)));
        for (const video of added) videos.set(video.id, video);
        if (added.length) add(added);
        if ([...missing].some(id => !videos.has(id))) warn('新版还未出现在项目中，请稍后重新读取。');
      }
    } catch {
      if (stale()) return;
      warn('暂时无法更新增强进度。');
    }
    update();
    if ([...jobs.values()].some(job => videos.has(job.sourceId) && processing(job))) {
      timer = setTimeout(refresh, 1500);
    }
  }

  return {state, select, act, refresh};
}
