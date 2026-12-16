/* Opened on demand. Closing the player stops polling, not the local job. */
export function videoBreakdown(dialog, body, media, meta, project, video, {create, button, picture}) {
  const url = '/api/projects/' + encodeURIComponent(project.id) + '/videos/' + encodeURIComponent(video.id) + '/breakdown';
  const panel = create('section', 'vb-panel');
  const status = create('p', 'vb-status');
  status.setAttribute('role', 'status');
  const list = create('div', 'vb-list');
  const retry = button('重试', 'pv-button', start);
  panel.append(status, list, retry);
  panel.hidden = retry.hidden = true;
  dialog.append(panel);

  const toggle = button('反拆分镜', 'pl-breakdown-action', () => panel.hidden ? start() : expand(false));
  toggle.title = '本机离线拆镜，保留原片和正式分镜';
  toggle.setAttribute('aria-expanded', 'false');
  meta.insertBefore(toggle, meta.querySelector('.pl-copy-point'));
  const controller = new AbortController();
  const signal = controller.signal;
  let timer, started = false;
  dialog.addEventListener('close', () => {
    clearTimeout(timer);
    controller.abort();
  }, {once: true});

  function expand(open) {
    dialog.classList.toggle('vb-open', open);
    panel.hidden = !open;
    toggle.textContent = open ? '收起反拆' : '反拆分镜';
    toggle.setAttribute('aria-expanded', String(open));
    if (open) body.scrollTop = 0;
  }

  function start() {
    expand(true);
    if (started) return;
    media.pause();
    started = true;
    retry.hidden = true;
    status.textContent = '正在读取本机反拆结果…';
    void load(true);
  }

  async function load(submit) {
    try {
      const options = submit ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'} : {};
      const response = await fetch(url, {...options, signal, cache: 'no-store'});
      const data = await response.json();
      if (signal.aborted) return;
      if (data.status === 'running') {
        status.textContent = '本机正在反拆 · ' + data.elapsed + ' 秒。关闭播放器后会继续处理。';
        timer = setTimeout(() => load(false), 1200);
        return;
      }
      if (!response.ok || data.status !== 'succeeded') throw new Error(data.error || '本机任务已中断，请重试。');
      show(data.shots);
    } catch (error) {
      if (signal.aborted) return;
      status.textContent = error instanceof TypeError ? '本机服务连接失败。' : error.message;
      started = false;
      retry.hidden = false;
    }
  }

  function show(shots) {
    status.textContent = '自动识别 ' + shots.length + ' 镜 · 点关键帧从该镜播放。结果仅供参考，未写入正式分镜。';
    const rows = shots.map(({number, start, end}) => {
      const row = button('', 'vb-shot', () => {
        media.currentTime = start;
        media.play().catch(() => {});
      });
      const label = create('span');
      label.append(create('strong', '', '第 ' + number + ' 镜'), create('span', '', start.toFixed(3) + ' – ' + end.toFixed(3) + ' 秒'));
      row.append(picture(url + '/frames/' + number), label);
      return row;
    });
    list.replaceChildren(...rows);
    let previous;
    function highlight() {
      const time = media.currentTime;
      const current = rows[shots.findIndex(shot => shot.start <= time && time < shot.end)];
      if (previous === current) return;
      previous?.removeAttribute('aria-current');
      current?.setAttribute('aria-current', 'true');
      previous = current;
    }
    media.addEventListener('timeupdate', highlight, {signal});
    highlight();
  }
  return start;
}
