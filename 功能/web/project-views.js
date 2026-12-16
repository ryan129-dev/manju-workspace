import {openImageViewer} from './image-viewer.js';
import {create, button, heading, link, notice, picture} from './workbench-ui.js';
import {route, legacyDestination} from './workbench-routes.js';

function projectCard(project, tab) {
  const card = link('', route(project.id, tab), 'pl-project-card');
  const cover = create('div', 'pl-cover');
  if (project.coverUrl) cover.append(picture(project.coverUrl));
  const info = create('div', 'pl-card-info');
  const count = [
    project.scriptCount + ' 份剧本', project.shotCount + ' 镜',
    project.videoCount + ' 个视频', project.imageCount + ' 张图',
  ].join(' · ');
  info.append(create('h2', '', project.name), create('p', 'pl-stats', count));
  card.append(cover, info);
  return card;
}

function collection(shell, projects, videosOnly) {
  const title = videosOnly ? '选择视频项目' : '项目库';
  document.title = title + ' · 漫剧创作台';
  const visible = projects.filter(project => videosOnly ? project.videoCount : !(project.id === 'main' && project.name === '工作区'));
  if (videosOnly) shell.append(link('‹ 返回项目库', '#projects', 'pl-back'));
  const header = heading(title, visible.length + ' 个项目');
  if (!videosOnly) header.append(link('国漫打戏 · 剧本与分镜 ›', '#experience/fights', 'fight-back'));
  shell.append(header);
  if (videosOnly && !visible.length) return shell.append(notice('还没有已入库的视频。'));
  if (videosOnly) shell.append(create('p', 'pl-enhance-info', '选择项目后，点视频下方的「反拆分镜」查看切点和关键帧。'));
  if (!visible.length) {
    shell.append(notice('项目库还没有项目。'), link('打开资产库', '#assets', 'pv-button pl-empty-action'));
    return;
  }
  const grid = create('div', 'pl-card-grid');
  grid.append(...visible.map(project => projectCard(project, videosOnly ? 'videos' : '')));
  shell.append(grid);
}

function imagesView(images) {
  if (!images.length) return notice('没有可预览的图片。');
  const grid = create('div', 'pl-image-grid');
  const originals = images.map(image => ({title: image.title, src: image.url}));
  images.forEach((image, index) => {
    const open = button('', 'pl-image-card', () => openImageViewer(originals, index));
    open.setAttribute('aria-label', '查看大图 · ' + image.title);
    const media = create('div', 'pl-image-cover');
    media.append(picture(image.url, image.thumbUrl));
    open.append(media, create('span', 'pl-image-caption', image.title));
    grid.append(open);
  });
  return grid;
}

function browseImages(images) {
  if (!images.length) return imagesView(images);
  const section = create('section');
  const bar = create('div', 'pl-filter');
  const results = create('div');
  const search = create('input');
  search.type = 'search';
  search.placeholder = '搜索图片名称';
  search.setAttribute('aria-label', '搜索图片名称');
  const type = create('select');
  type.setAttribute('aria-label', '图片类型');
  type.add(new Option('全部类型', ''));
  const types = [...new Set(images.map(image => image.type))];
  types.forEach(kind => type.add(new Option(kind === 'image' ? '图片' : kind, kind)));
  const count = create('output', 'pl-total');
  count.setAttribute('aria-live', 'polite');
  bar.append(search);
  if (types.length > 1) bar.append(type);
  bar.append(count);
  function filter() {
    const keyword = search.value.trim().toLowerCase();
    const matched = images.filter(image => (!type.value || image.type === type.value) && image.title.toLowerCase().includes(keyword));
    count.textContent = matched.length + ' 张';
    results.replaceChildren(imagesView(matched));
  }
  search.addEventListener('input', filter);
  type.addEventListener('change', filter);
  section.append(bar, results);
  filter();
  return section;
}

async function projectView(shell, project, tab, item, signal) {
  shell.append(link('‹ 返回项目库', '#projects', 'pl-back'), heading(project.name));
  const nav = create('nav', 'pl-tabs');
  nav.setAttribute('aria-label', '项目内容');
  const sections = [
    ['script', '剧本', project.scriptCount], ['shots', '分镜', project.shots.length],
    ['videos', '视频', project.videos.length], ['images', '图片', project.images.length],
  ];
  const current = sections.find(([key]) => key === tab) || sections[0];
  document.title = project.name + ' · ' + current[1] + ' · 漫剧创作台';
  sections.forEach(([key, name, count]) => {
    const anchor = link(name, route(project.id, key));
    if (count) anchor.append(create('span', 'pl-tab-count', count));
    if (key === current[0]) anchor.setAttribute('aria-current', 'page');
    nav.append(anchor);
  });
  for (const skill of project.skills || []) {
    const anchor = link(skill.id === 'wancai-film' ? '原创案例' : skill.title, '#skills/' + encodeURIComponent(skill.id));
    anchor.title = '查看 ' + skill.title + ' 的 Skill 和制作素材';
    nav.append(anchor);
  }
  shell.append(nav);
  const section = current[0];
  if (section === 'images') {
    shell.append(browseImages(project.images));
  } else if (section === 'videos') {
    const {videosView} = await import('./project-videos.js');
    if (!signal.aborted) shell.append(videosView(signal, project, nav.querySelector('[aria-current] .pl-tab-count')));
  } else {
    const [reader, board] = await Promise.all([
      import('./project-reader.js'),
      section === 'shots' && import('./storyboard-preview.js'),
    ]);
    if (signal.aborted) return;
    const sources = reader.scriptSources(project);
    if (board) {
      const scriptDialog = sources.length ? () => reader.showScript(project, sources, signal) : null;
      shell.append(board.storyboardPreview(project.shots, item, {create, button, notice, scriptDialog}));
    } else {
      shell.append(reader.scriptView(project, sources, signal));
    }
  }
}

function huaixuReferences(shell, groups) {
  document.title = '槐序 · 参考图 · 资产库 · 漫剧创作台';
  function external(label, url) {
    const anchor = link(label, url);
    anchor.target = '_blank';
    anchor.rel = 'noopener noreferrer';
    return anchor;
  }
  const intro = create('div', 'pl-ref-row');
  intro.append(create('p', '', '图片仅作参考，尚未核实使用授权。'), link('作者蒸馏', '#experience/authors'));
  shell.append(intro);
  for (const [kind, url] of [
    ['场景', 'https://www.douyin.com/note/7718076212506010594'],
    ['角色', 'https://www.douyin.com/note/7717999893436873443'],
  ]) {
    const images = groups[kind];
    images.sort((a, b) => a.title.localeCompare(b.title, 'zh-CN', {numeric: true}));
    const section = create('section', 'pl-ref-group');
    section.classList.add(kind === '场景' ? 'pl-ref-scenes' : 'pl-ref-people');
    const header = create('header', 'pl-ref-row');
    header.append(create('h2', '', kind), create('span', 'pl-total', images.length + ' 张'), external(kind + '原帖 ↗', url));
    section.append(header, imagesView(images));
    shell.append(section);
  }
  const related = create('div', 'pl-ref-row pl-ref-related');
  related.append(create('span', '', '相关视频'),
    external('渡海·重逢 ↗', 'https://www.douyin.com/video/7715379038457593000'),
    external('照海 ↗', 'https://www.douyin.com/video/7712887584323069658'),
    external('角色出场·精卫 ↗', 'https://www.douyin.com/video/7712551806510278735'));
  shell.append(related);
}

async function assetLibrary(shell, project, tab, signal) {
  document.title = '资产库 · 漫剧创作台';
  shell.append(heading('资产库'));
  const groups = {场景: [], 角色: []};
  for (const image of project.images) {
    const match = /^槐序·(场景|角色)\d{2,}·/.exec(image.title);
    if (match) groups[match[1]].push(image);
  }
  const hasHuaixu = groups.场景.length || groups.角色.length;
  if (hasHuaixu || project.images.some(image => image.title.startsWith('国漫打戏·'))) {
    const nav = create('nav', 'pl-tabs');
    nav.setAttribute('aria-label', '资产分类');
    const all = link('全部资产', '#assets');
    const references = link('槐序 · 参考图', '#assets/huaixu');
    const selected = hasHuaixu && tab === 'huaixu';
    (selected ? references : all).setAttribute('aria-current', 'page');
    nav.append(all);
    if (hasHuaixu) nav.append(references);
    nav.append(link('国漫打戏 ›', '#experience/fights'));
    shell.append(nav);
    if (selected) return huaixuReferences(shell, groups);
  }
  shell.append(browseImages(project.images));
  if (project.videos.length) {
    const {videosView} = await import('./project-videos.js');
    if (!signal.aborted) shell.append(create('h2', 'pl-assets-heading', '视频'), videosView(signal, project));
  }
}

export function showProjects(body, target, data, signal) {
  if (target.legacy) {
    location.replace(legacyDestination(target, data.currentId));
    return;
  }
  body.replaceChildren();
  if (target.page === 'assets') return assetLibrary(body, data, target.tab, signal);
  if (target.id) return projectView(body, data, target.tab, target.item, signal);
  collection(body, data.projects, target.videosOnly);
}
