/* Single entry point for the local workbench. Each page owns its requests and listeners. */
import {projectSkillHref} from './skill-hub.js';
import {createNavigator} from './workbench-navigation.js';
import {pages} from './workbench-pages.js';
import {navigationFor, readRoute} from './workbench-routes.js';
import {button, create, link, notice} from './workbench-ui.js';

const container = document.getElementById('projectLibrary');
const styles = new Map();

function loadStyle(name) {
  if (!styles.has(name)) {
    const sheet = create('link');
    sheet.rel = 'stylesheet';
    sheet.href = name + '.css';
    styles.set(name, new Promise((resolve, reject) => {
      sheet.onload = resolve;
      sheet.onerror = () => {
        styles.delete(name);
        sheet.remove();
        reject(new Error('样式表加载失败'));
      };
    }));
    document.head.append(sheet);
  }
  return styles.get(name);
}

function highlight(target, body, signal) {
  const {selector, project} = navigationFor(target);
  document.querySelectorAll('.rail [aria-current], .skill-bar [aria-current]').forEach(a => a.removeAttribute('aria-current'));
  document.querySelector(selector)?.setAttribute('aria-current', 'page');

  function scopeProject(id = project) {
    if (signal.aborted) return;
    for (const a of document.querySelectorAll('.skill-bar [data-skill]')) {
      a.href = projectSkillHref('#skills/' + a.dataset.skill, id);
    }
    for (const a of body.querySelectorAll('.sk-subnav a')) {
      a.dataset.baseHref ??= a.hash;
      a.href = projectSkillHref(a.dataset.baseHref, id);
    }
  }
  scopeProject();
  return scopeProject;
}

function restoreFocus(previous, body) {
  const selectors = [
    ['.pl-tabs', '.pl-tabs [aria-current]'],
    ['.sk-authors', '.sk-authors [aria-current]'],
    ['.fight-index', previous?.matches('select') ? '.fight-picker' : '.fight-entry[aria-current]'],
    ['.ex-index', '.ex-index [aria-current]'],
    ['.pl-back, .pl-project-card, .pl-error-back', 'h1'],
  ];
  const match = selectors.find(([from]) => previous?.closest(from));
  const next = match && body.querySelector(match[1]);
  if (!next || document.activeElement !== document.body) return;
  if (next.matches('h1')) next.tabIndex = -1;
  next.focus({preventScroll: true});
}

async function mount(target, signal) {
  const page = pages[target.page];
  const focused = document.activeElement;
  const shell = create('div', 'pl-shell');
  const body = create('div', 'pl-inner');
  const scopeProject = highlight(target, body, signal);
  body.append(notice(page.loading));
  shell.append(body);
  container.replaceChildren(shell);
  await Promise.all((page.styles || []).map(loadStyle));
  if (signal.aborted) return;
  const select = await page.mount(body, target, signal, scopeProject);
  if (!signal.aborted) restoreFocus(focused, body);
  return select;
}

function showError(target, error) {
  const missing = target.id && error.status === 404;
  const message = missing ? '找不到这个项目。' : pages[target.page].error;
  document.title = (missing ? '找不到项目' : '读取失败') + ' · 漫剧创作台';
  const body = create('div', 'pl-inner');
  body.append(notice(message), button('重新读取', 'pv-button pl-empty-action', render));
  if (target.id) body.append(link('返回项目库', '#projects', 'pl-error-back'));
  container.replaceChildren(body);
}

const navigate = createNavigator(mount, showError);
function render() {
  // A modal sits outside the page container. Close nested viewers before their parents.
  const dialogs = document.querySelectorAll('body > dialog.pv-dialog[open]');
  for (const dialog of [...dialogs].reverse()) dialog.close();
  void navigate(readRoute(location.hash));
}

window.addEventListener('hashchange', render);
render();
