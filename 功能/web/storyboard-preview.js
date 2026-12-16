import {openImageViewer} from './image-viewer.js';
/* A contact sheet for cutting continuity, with the scene reference held beside it. */
const formatSeconds = value => Number(value).toLocaleString('zh-CN', {maximumFractionDigits: 2});
const shotNumber = index => String(index + 1).padStart(2, '0');

function pagesFor(shots) {
  const pages = [];
  shots.forEach((shot, index) => {
    let page = pages.at(-1);
    if (!page || page.scene?.id !== shot.scene?.id || page.shots.length === 4) {
      page = {scene: shot.scene, shots: []};
      pages.push(page);
    }
    page.shots.push({shot, index});
  });
  return pages;
}

function addImage(holder, frame, label, create) {
  const message = create('span', 'sb-media-placeholder', label);
  if (!frame) {
    holder.append(message);
    return;
  }
  const image = create('img');
  image.alt = '';
  image.src = frame.thumbUrl || frame.url;
  image.addEventListener('error', () => {
    if (image.getAttribute('src') !== frame.url) image.src = frame.url;
    else image.replaceWith(message);
  });
  holder.append(image);
}

export function storyboardPreview(shots, selectedId, {create, button, notice, scriptDialog}) {
  if (!shots.length) return notice('这个项目还没有分镜。');

  const pages = pagesFor(shots);
  let groupIndex = Math.max(0, pages.findIndex(page => page.shots.some(({shot}) => shot.id === selectedId)));
  let selected = Math.max(0, pages[groupIndex].shots.findIndex(({shot}) => shot.id === selectedId));
  const area = create('section', 'sb-review');
  const board = create('section', 'sb-board');
  const toolbar = create('header', 'sb-toolbar');
  const sectionTitle = create('h2', '', '四宫格分镜');
  const pagination = create('div', 'sb-pagination');
  const previous = button('‹', 'pv-icon', () => changePage(-1));
  previous.setAttribute('aria-label', '上一组分镜');
  const next = button('›', 'pv-icon', () => changePage(1));
  next.setAttribute('aria-label', '下一组分镜');
  const position = create('output', 'sb-position');
  position.setAttribute('aria-live', 'polite');
  pagination.append(previous, position, next);
  toolbar.append(sectionTitle, pagination);
  const sheet = create('div', 'sb-grid');
  const details = create('section', 'sb-details');
  const reference = create('section', 'sb-reference');
  const side = create('aside', 'sb-side');
  if (scriptDialog) side.append(button('对照剧本', 'pv-button sb-script-open', scriptDialog));
  side.append(reference, details);
  board.append(toolbar, sheet);
  area.append(board, side);

  function changePage(delta) {
    groupIndex += delta;
    selected = 0;
    renderPage();
    const clicked = delta < 0 ? previous : next;
    if (clicked.disabled) sheet.querySelector('button')?.focus({preventScroll: true});
  }

  function showShot(page) {
    const {shot, index} = page.shots[selected];
    for (const [i, card] of [...sheet.querySelectorAll('button')].entries()) {
      card.setAttribute('aria-pressed', String(i === selected));
    }
    const heading = create('header', 'sb-detail-head');
    heading.append(create('h3', '', shotNumber(index) + ' · ' + shot.title));
    if (shot.frame) {
      const frames = page.shots.filter(entry => entry.shot.frame);
      heading.append(button('查看大图', 'pv-button', () => {
        openImageViewer(
          frames.map(entry => ({title: entry.shot.title, src: entry.shot.frame.url})),
          frames.findIndex(entry => entry.shot.id === shot.id)
        );
      }));
    }
    details.replaceChildren(heading);
    const fields = [
      ['机位与运镜', shot.camera], ['画面说明', shot.desc], ['动作', shot.action],
      ['效果', shot.effects], ['对白', shot.dialogue], ['声音', shot.sound],
    ].filter(([, text]) => typeof text === 'string' && text.trim());
    if (!fields.length) {
      details.append(create('p', 'sb-empty', '暂无这镜的画面说明。'));
      return;
    }
    const list = create('dl', 'sb-notes');
    fields.forEach(([label, text]) => list.append(create('dt', '', label), create('dd', '', text)));
    details.append(list);
  }

  function showReference(scene) {
    reference.replaceChildren(create('h2', '', '场景基准'));
    if (!scene) {
      reference.append(create('p', 'sb-empty', '本组还没有关联场景参考。'));
      return;
    }
    reference.append(create('p', 'sb-scene-title', scene.title));
    if (!scene.reference) {
      reference.append(create('p', 'sb-empty', '关联的场景参考暂不可用。'));
      return;
    }
    const open = button('', 'sb-reference-image', () => {
      openImageViewer([{title: scene.title, src: scene.reference.url}]);
    });
    open.setAttribute('aria-label', '放大场景参考 · ' + scene.title);
    addImage(open, scene.reference, '参考图读取失败', create);
    reference.append(open);
    if (scene.fourGrid) {
      const views = create('ul', 'sb-views');
      for (const view of ['全景定场', '陈设特写', '纵深透视', '气氛光效']) views.append(create('li', '', view));
      reference.append(views);
    } else {
      reference.append(create('p', 'sb-empty', '同场各镜共用这张场景参考。'));
    }
  }

  function renderPage() {
    const page = pages[groupIndex];
    const first = page.shots[0].index, last = page.shots.at(-1).index;
    position.textContent = first === last ? `第 ${first + 1} 镜 · 共 ${shots.length} 镜` :
      `第 ${first + 1}–${last + 1} 镜 · 共 ${shots.length} 镜`;
    previous.disabled = groupIndex === 0;
    next.disabled = groupIndex === pages.length - 1;
    sheet.replaceChildren();
    page.shots.forEach(({shot, index}, slot) => {
      const card = button('', 'sb-shot', () => {
        selected = slot;
        showShot(page);
      });
      card.title = shot.title;
      const media = create('div', 'sb-frame');
      addImage(media, shot.frame, '暂无关键帧', create);
      const caption = create('div', 'sb-shot-caption');
      const meta = create('div', 'sb-shot-meta');
      meta.append(create('b', '', shotNumber(index)));
      if (shot.end > shot.start) {
        meta.append(create('span', '', `${formatSeconds(shot.start)}–${formatSeconds(shot.end)} 秒`));
      }
      caption.append(meta, create('strong', '', shot.title));
      card.append(media, caption);
      sheet.append(card);
    });
    for (let slot = page.shots.length; slot < 4; slot++) {
      const empty = create('div', 'sb-shot-spacer');
      empty.setAttribute('aria-hidden', 'true');
      sheet.append(empty);
    }
    showShot(page);
    showReference(page.scene);
  }

  renderPage();
  return area;
}
