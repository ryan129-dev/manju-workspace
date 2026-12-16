import {lessons} from './experience-notes.js';

const media = clip => '/api/projects/' + encodeURIComponent(clip.project) + '/media/' + encodeURIComponent(clip.video);
const stamp = seconds => String(Math.floor(seconds / 60)).padStart(2, '0') + ':' +
  (seconds % 60).toFixed(1).padStart(4, '0').replace(/\.0$/, '');

function comparison(note, signal, {create, button, link, route}, segmentId) {
  const stage = create('section', 'ex-compare');
  stage.setAttribute('aria-label', '实片对照');
  const sections = note.segments?.length ? [note, ...note.segments] : [];
  let current = note.segments?.find(s => s.id === segmentId) || note;
  const chapters = create('nav', 'ex-chapters');
  chapters.setAttribute('aria-label', '按动作对照');
  const evidence = create('section', 'ex-evidence');
  const reading = create('div', 'ex-readings');
  const point = create('p', 'ex-point');
  evidence.append(reading, point);
  const pair = create('div', 'ex-pair');
  const controls = create('div', 'ex-controls');
  const play = button('对照播放', 'ex-play', toggle);
  const position = create('input', 'ex-position');
  position.type = 'range';
  position.min = 0;
  position.step = 0.01;
  position.setAttribute('aria-label', '片段进度');
  const time = create('output', 'ex-time');
  time.setAttribute('aria-live', 'off');
  const speed = create('select', 'ex-speed');
  speed.setAttribute('aria-label', '播放速度');
  speed.add(new Option('1×', '1'));
  speed.add(new Option('0.5×', '0.5'));
  if (sections.length) speed.add(new Option('0.25×', '0.25'));
  const sound = create('select', 'ex-sound');
  sound.setAttribute('aria-label', '试听音轨');
  sound.add(new Option('静音', '-1'));
  const marks = create('div', 'ex-marks');
  const original = note.remix && link(note.remix.label + ' ↗', '', 'ex-original');
  const status = create('p', 'ex-status');
  status.setAttribute('role', 'status');
  const players = [];
  let playing = false, frame = 0, at = 0, attempt = 0, preview = false;
  let audio, nextCorrection = 0;

  note.clips.forEach((clip, index) => {
    const letter = String.fromCharCode(65 + index);
    sound.add(new Option('听 ' + letter, String(index)));
    const panel = create('div', 'ex-panel');
    const screen = button('', 'ex-screen', toggle);
    screen.setAttribute('aria-label', clip.label + '，播放或暂停对照');
    const video = create('video');
    video.playsInline = true;
    video.preload = 'auto';
    video.muted = true;
    const caption = create('div', 'ex-caption');
    const source = link(clip.label + ' ›', route(clip.project, 'videos'));
    source.title = '打开项目视频';
    const clock = create('span', '', stamp(clip.start) + '–' + stamp(clip.start + note.duration));
    caption.append(create('b', '', letter), source);
    if (sections.length) {
      const prompt = link('提示词 ↗', '#prompts/' + clip.project + '/' + clip.video, 'ex-prompt');
      prompt.setAttribute('aria-label', '查看 ' + clip.label + ' 的提交原文');
      caption.append(prompt);
    }
    caption.append(clock);
    const player = {video, screen, clock, start: clip.start, ready: false, failed: false};
    players.push(player);
    screen.append(video);
    panel.append(screen, caption);
    pair.append(panel);

    function unavailable() {
      player.failed = true;
      video.pause();
      screen.replaceChildren(create('span', '', '片段不可用，请查看项目视频'));
      sound.options[index + 1].disabled = true;
      if (+sound.value === index) sound.value = '-1';
      updateControls();
    }
    video.addEventListener('error', unavailable, {signal});
    video.addEventListener('loadedmetadata', () => {
      if (video.duration + 0.01 < clip.start + note.duration) return unavailable();
      video.currentTime = player.start + at;
    }, {signal, once: true});
    video.addEventListener('canplay', () => {
      player.ready = true;
      updateControls();
    }, {signal, once: true});
    video.src = media(clip);
  });

  function updateControls() {
    const available = players.filter(p => !p.failed);
    const loading = available.some(p => !p.ready);
    const disabled = !available.length || loading;
    if (!available.length) pause();
    for (const control of [play, position, speed, sound, ...marks.querySelectorAll('button')]) control.disabled = disabled;
    for (const p of players) p.screen.disabled = disabled || p.failed;
    status.textContent = !available.length ? '原片暂不可用，仍可阅读下方复盘。' : '';
    play.textContent = loading ? '载入片段' : playing ? '暂停' : preview && available.length > 1 ? '从头对照' : at >= current.duration ? '重新播放' :
      available.length > 1 ? '对照播放' : '播放';
    play.classList.toggle('playing', playing);
  }

  function display(seconds) {
    at = Math.max(0, Math.min(current.duration, seconds));
    position.value = at;
    if (sections.length) {
      for (const p of players) p.clock.textContent = (p.start + at).toFixed(2) + ' s';
      time.textContent = at.toFixed(2) + ' / ' + current.duration + 's';
    } else {
      time.textContent = players.every(p => p.start === players[0].start)
        ? '片中 ' + (players[0].start + at).toFixed(original ? 2 : 1) + 's'
        : at.toFixed(1) + ' / ' + current.duration.toFixed(1) + 's';
    }
    position.setAttribute('aria-valuetext', time.textContent);
    if (original) {
      // The archived reference comparison follows the timeline of version B.
      const {flow, video} = note.remix;
      original.href = '#remix/' + flow + '/results/' + video + '~' + (players[1].start + at).toFixed(2);
    }
    current.marks.forEach(([offset], i) => marks.children[i].classList.toggle('selected', Math.abs(at - offset) < 0.03));
  }

  function seek(seconds) {
    preview = false;
    display(seconds);
    for (const p of players) if (!p.failed && p.video.readyState) p.video.currentTime = p.start + at;
    updateControls();
  }

  function pause() {
    ++attempt;
    playing = false;
    cancelAnimationFrame(frame);
    for (const p of players) p.video.pause();
    if (!signal.aborted) {
      play.textContent = at >= current.duration ? '重新播放' : '继续播放';
      play.classList.remove('playing');
    }
  }

  // Follow the audible clip so a clock correction cannot skip a syllable.
  function tick() {
    if (!playing) return;
    const master = players.find(p => !p.failed && !p.video.muted) || players.find(p => !p.failed);
    if (!master) return pause();
    if (!master.video.seeking) {
      display(master.video.currentTime - master.start);
      if (at >= current.duration || master.video.ended) {
        pause();
        seek(current.duration);
        return;
      }
      for (const p of players) {
        if (p === master || p.failed || p.video.seeking) continue;
        if (performance.now() > nextCorrection && Math.abs(p.video.currentTime - p.start - at) > 0.1) {
          p.video.currentTime = p.start + at;
          nextCorrection = performance.now() + 600;
        }
      }
    }
    frame = requestAnimationFrame(tick);
  }

  async function toggle() {
    if (playing) return pause();
    if (preview || at >= current.duration - 0.01) seek(0);
    const token = ++attempt;
    playing = true;
    updateControls();
    try {
      // One audio clock keeps muted and audible video timelines together when switching tracks.
      if (!audio && window.AudioContext) {
        audio = new AudioContext();
        for (const p of players) {
          if (!p.failed) audio.createMediaElementSource(p.video).connect(audio.destination);
        }
      }
      if (audio?.state === 'suspended') void audio.resume();
      await Promise.all(players.filter(p => !p.failed).map(p => p.video.play()));
      if (attempt === token) tick();
    } catch {
      if (attempt !== token) return;
      pause();
      status.textContent = '播放中断，请重新播放或从项目视频查看。';
    }
  }

  // Keep both decoders and the selected soundtrack when switching between actions.
  function selectSection(section) {
    if (playing) pause();
    current = section;
    nextCorrection = 0;
    position.max = current.duration;
    reading.replaceChildren();
    players.forEach((p, i) => {
      p.start = note.clips[i].start + (current.starts?.[i] ?? 0);
      if (current.sides) {
        p.clock.title = '原片 ' + p.start + '–' + (p.start + current.duration) + ' 秒';
        const side = create('p');
        side.append(create('b', '', String.fromCharCode(65 + i)), current.sides[i]);
        reading.append(side);
      }
    });
    sections.forEach((s, i) => {
      if (s === current) chapters.children[i].setAttribute('aria-current', 'true');
      else chapters.children[i].removeAttribute('aria-current');
    });
    point.textContent = current.point || '';
    evidence.hidden = !current.sides && !current.point;
    marks.replaceChildren();
    for (const [offset, label] of current.marks) {
      const mark = button(label, '', () => {
        if (playing) pause();
        seek(offset);
      });
      mark.title = sections.length ? players.map((p, i) =>
        String.fromCharCode(65 + i) + ' ' + (p.start + offset).toFixed(2) + ' 秒').join(' · ') : '定位到片段第 ' + offset + ' 秒';
      marks.append(mark);
    }
    if (original) marks.append(original);
    seek(current.preview || 0);
    preview = at > 0;
    updateControls();
  }
  for (const section of sections) {
    const href = '#experience/' + note.id + (section === note ? '' : '/' + section.id);
    const tab = link(section === note ? '全片' : section.label, href);
    tab.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
      event.preventDefault();
      selectSection(section);
      history.replaceState(history.state, '', href);
    });
    chapters.append(tab);
  }
  position.addEventListener('input', () => seek(+position.value));
  speed.addEventListener('change', () => {
    for (const p of players) p.video.playbackRate = +speed.value;
  });
  sound.addEventListener('change', () => {
    players.forEach((p, index) => { p.video.muted = +sound.value !== index; });
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && playing) pause();
  }, {signal});
  signal.addEventListener('abort', () => {
    pause();
    if (audio) void audio.close();
    for (const p of players) {
      p.video.removeAttribute('src');
      p.video.load();
    }
  }, {once: true});

  selectSection(current);
  controls.append(play, position, time, speed, sound);
  if (sections.length) stage.append(chapters);
  stage.append(pair, controls, status, marks);
  if (sections.length) stage.append(evidence);
  return stage;
}

export function showExperience(body, id, signal, ui, segmentId) {
  const {create, link, heading, notice} = ui;
  const note = lessons.find(item => item.id === id) || lessons[0];
  document.title = note.topic + ' · 创作经验 · 漫剧创作台';
  const total = new Set(lessons.map(item => item.film)).size + ' 部作品 · ' + lessons.length + ' 条经验';
  const layout = create('div', 'ex-layout');
  const index = create('nav', 'ex-index');
  index.setAttribute('aria-label', '经验目录');
  const fights = link('', '#experience/fights', 'ex-entry fight-shortcut');
  const study = create('div');
  study.append(create('strong', '', '国漫打戏 ›'), create('span', '', '读分镜 · 写剧本 · 排场面'));
  fights.append(study);
  index.append(fights);
  const authors = link('', '#experience/authors', 'ex-entry');
  const description = create('div');
  description.append(create('strong', '', '作者蒸馏 ↗'), create('span', '', '4 位作者 · 20 条原帖'));
  authors.append(description);
  index.append(authors);
  for (const item of lessons) {
    const entry = link('', '#experience/' + item.id, 'ex-entry');
    if (note === item) entry.setAttribute('aria-current', 'page');
    const thumb = create('img');
    thumb.alt = '';
    thumb.loading = 'lazy';
    thumb.addEventListener('error', () => { thumb.hidden = true; });
    thumb.src = media(item.cover || item.clips[0]) + '/thumb';
    const label = create('div');
    label.append(create('strong', '', item.topic), create('span', '', item.film));
    entry.append(thumb, label);
    index.append(entry);
  }

  const article = create('article', 'ex-lesson');
  const meta = create('div', 'ex-meta');
  meta.append(create('strong', '', note.film), create('span', '', note.method));
  article.append(meta, create('h2', '', note.title), create('p', 'ex-lead', note.takeaway), comparison(note, signal, ui, segmentId));
  const recap = create('section', 'ex-recap');
  for (const [label, content] of [['观后感', note.impression], ['看实片', note.observation], ['下次试试', note.practice]]) {
    recap.append(create('h3', '', label), create('p', '', content));
  }
  const details = create('details', 'ex-more');
  details.append(create('summary', '', note.testTitle), create('p', '', note.test));
  if (note.experiment) details.append(create('p', '', note.experiment));
  article.append(recap, details);
  layout.append(index, article);
  const header = heading('创作经验', total);
  header.append(link('复刻经验 ›', '#remix/lessons', 'fight-back'));
  header.append(link('作品评估 ›', '#experience/review/lesson-' + note.id, 'fight-back'));
  header.append(link('国漫打戏 · 剧本与分镜 ›', '#experience/fights', 'fight-back fight-mobile-link'));
  body.replaceChildren(header);
  if (id && id !== note.id) body.append(notice('原条目未找到，已展示第一条经验。'));
  body.append(layout);
  const selected = index.querySelector('[aria-current]');
  if (index.scrollWidth > index.clientWidth) index.scrollLeft = selected.offsetLeft - index.offsetLeft - 8;
}
