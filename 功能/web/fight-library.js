import {openImageViewer} from './image-viewer.js';
import {studies, pictures} from './fight-cases.js';

const caseUrl = item => '#experience/fights/' + encodeURIComponent(item.id);
const number = index => String(index + 1).padStart(2, '0');

function directory(current, {create, link}) {
  const nav = create('nav', 'fight-index');
  nav.setAttribute('aria-label', '国漫打戏目录');
  const list = create('div', 'fight-list');
  const picker = create('select', 'fight-picker');
  picker.setAttribute('aria-label', '选择打戏案例');
  picker.addEventListener('change', () => { location.hash = picker.value; });
  let index = 0;
  for (const group of new Set(studies.map(item => item.group))) {
    const options = create('optgroup');
    options.label = group;
    list.append(create('h2', '', group));
    for (const item of studies.filter(entry => entry.group === group)) {
      const order = number(index++);
      const entry = link('', caseUrl(item), 'fight-entry');
      entry.append(create('span', '', order), create('strong', '', item.topic), create('small', '', item.film));
      if (item === current) entry.setAttribute('aria-current', 'page');
      list.append(entry);
      options.append(new Option(order + '  ' + item.topic + ' · ' + item.film, entry.hash));
    }
    picker.append(options);
  }
  picker.value = caseUrl(current);
  nav.append(list, picker);
  return nav;
}

function gallery(pages, signal, {create, button}) {
  const images = pages.map(([key]) => {
    const {title, id} = pictures[key];
    return {title, src: '/api/projects/main/media/' + encodeURIComponent(id)};
  });
  let index = 0;
  const figure = create('figure', 'fight-gallery');
  const caption = create('figcaption');
  const bar = create('div', 'fight-bar');
  const label = create('strong');
  const note = create('p');
  note.setAttribute('aria-live', 'polite');
  const count = create('span');
  const previous = button('上一张', 'pv-button', () => display(index - 1));
  const next = button('下一张', 'pv-button', () => display(index + 1));
  const view = button('', 'fight-image', () => {
    const dialog = openImageViewer(images, index, position => {
      signal.removeEventListener('abort', close);
      if (!signal.aborted && index !== position) display(position);
    });
    const close = () => dialog.close();
    signal.addEventListener('abort', close, {once:true});
  });
  const img = create('img');
  const error = create('span', '', '图片未能加载，可从上方来源查看。');
  img.addEventListener('error', () => {
    view.hidden = true;
    error.hidden = false;
  });
  img.addEventListener('load', () => {
    figure.classList.toggle('is-tall', img.naturalHeight > img.naturalWidth);
  });
  function display(at) {
    if (figure.isConnected && caption.getBoundingClientRect().top > figure.getBoundingClientRect().top + 2) {
      figure.scrollIntoView({block: 'start'});
    }
    index = at;
    const {title, src} = images[index];
    label.textContent = title;
    count.textContent = (index + 1) + ' / ' + images.length;
    previous.disabled = index === 0;
    next.disabled = index === images.length - 1;
    note.textContent = pages[index][1];
    view.setAttribute('aria-label', '放大查看' + title);
    error.hidden = true;
    view.hidden = false;
    img.alt = title;
    img.src = src;
  }
  bar.append(label, create('small', '', '点图放大'));
  if (images.length > 1) bar.append(previous, count, next);
  caption.append(bar, note);
  view.append(img);
  figure.append(caption, view, error);
  display(0);
  return figure;
}

function exercise(item, {create, link}) {
  const section = create('section', 'fight-exercise');
  section.append(create('h3', '', '动手练习'), create('p', '', item.task));
  const {title, script, shots} = item.example;
  const details = create('details', 'fight-example');
  const summary = create('summary', '', '对照原创示例 · ' + title);
  const list = create('ol', 'fight-shots');
  list.setAttribute('aria-label', '练习分镜');
  let elapsed = 0;
  for (const [seconds, camera, action, sound] of shots) {
    const start = elapsed;
    elapsed = Number((start + seconds).toFixed(3));
    const shot = create('li');
    const stamp = create('div');
    stamp.append(create('span', '', start + '–' + elapsed + ' 秒'), create('strong', '', camera));
    const description = create('div');
    description.append(create('p', '', action), create('small', '', '声音 · ' + sound));
    shot.append(stamp, description);
    list.append(shot);
  }
  summary.append(create('small', '', shots.length + ' 镜 · ' + elapsed + ' 秒'));
  const actions = create('div', 'fight-bar');
  actions.append(
    link('用这段练拆镜', '#skills/short-drama-storyboard/custom/fight-' + encodeURIComponent(item.id), 'pv-button'),
    link('在国漫打戏编导中打开', '#skills/guoman-fight/' + encodeURIComponent(item.id), 'pv-button'));
  details.append(summary, create('p', 'fight-script', script),
    create('h4', '', '练习分镜 · 时间从练习片段起算'), list, actions);
  const check = create('p', 'fight-check');
  check.append(create('strong', '', '自检'), item.check);
  section.append(details, check);
  return section;
}

export function showFightLibrary(body, id, signal, ui) {
  const {create, link, heading, notice} = ui;
  const current = studies.find(item => item.id === id) || studies[0];
  document.title = current.topic + ' · 国漫打戏 · 漫剧创作台';
  const header = heading('国漫打戏', studies.length + ' 个案例 · ' + Object.keys(pictures).length + ' 张图');
  header.append(link('作品评估 ›', '#experience/review/case-' + encodeURIComponent(current.id), 'fight-back'));
  header.append(link('‹ 返回创作经验', '#experience', 'fight-back'));
  const layout = create('div', 'fight-layout');
  const nav = directory(current, ui);
  const article = create('article', 'fight-lesson');
  const meta = create('div', 'fight-meta');
  meta.append(create('strong', '', current.film), create('span', '', current.scene), create('small', '', current.kind));
  article.append(meta, create('h2', '', current.question), create('p', 'fight-fact', current.fact));

  const sources = create('div', 'fight-sources');
  for (const [title, url, hint] of current.sources) {
    const row = create('div');
    const source = link(title + ' ↗', url);
    source.target = '_blank';
    source.rel = 'noopener noreferrer';
    row.append(source, create('span', '', hint));
    sources.append(row);
  }
  const practice = exercise(current, ui);
  const jump = ui.button('看练习 ↓', 'fight-jump', () => {
    practice.scrollIntoView({block:'start'});
    practice.querySelector('summary').focus({preventScroll:true});
  });
  meta.append(jump);
  article.append(sources);
  const reading = create('div', 'fight-reading');
  if (current.pages.length) reading.append(gallery(current.pages, signal, ui));
  const analysis = create('section', 'fight-analysis');
  const scene = create('h3', '', '场面拆写');
  scene.append(create('small', '', '据资料整理，非原剧本'));
  analysis.append(scene, create('p', 'fight-scene', current.sceneText));

  const beats = create('ol', 'fight-beats');
  current.beats.forEach(([title, content], i) => {
    const beat = create('li');
    beat.append(create('span', '', number(i)), create('strong', '', title), create('p', '', content));
    beats.append(beat);
  });
  const footer = create('footer');
  const following = studies[studies.indexOf(current) + 1];
  footer.append(link(current.related[0] + ' ›', current.related[1]));
  if (following) footer.append(link('下一例 · ' + following.topic + ' →', caseUrl(following)));
  analysis.append(create('h3', '', '教学拆解'), beats);
  reading.append(analysis);
  article.append(reading, practice, footer,
    create('small', 'fight-rights', '参考资料仅供个人学习，商用或转载授权尚未核实。'));
  layout.append(nav, article);
  body.replaceChildren(header);
  if (id && id !== current.id) body.append(notice('没有找到该案例，已展示第一例。'));
  body.append(layout);

  // Keep the directory visible without scrolling the surrounding reading pane.
  const list = nav.querySelector('.fight-list');
  const active = list.querySelector('[aria-current]');
  function reveal() {
    if (!list.clientHeight) return;
    const bottom = active.offsetTop + active.offsetHeight;
    if (active.offsetTop < list.scrollTop || bottom > list.scrollTop + list.clientHeight) {
      list.scrollTop = active.offsetTop - (list.clientHeight - active.offsetHeight) / 2;
    }
  }
  reveal();
  window.addEventListener('resize', reveal, {signal});
}
