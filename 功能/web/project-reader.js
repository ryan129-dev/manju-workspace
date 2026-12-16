import {create, link, notice, previewDialog} from './workbench-ui.js';
import {readScriptFile, renderScriptText} from './script-reader.js';

export function scriptSources(project) {
  const sources = [];
  if (project.script?.text?.trim()) {
    sources.push({working: true, title: project.script.title || project.name});
  }
  return sources.concat(project.scripts);
}

export function scriptView(project, sources, signal, dialog) {
  if (!sources.length) return notice('这个项目还没有剧本。');
  const area = create('section', 'pl-script');
  const reader = create('article', 'pl-reader');
  const select = create('select', 'pl-source-select');
  const actions = create('div', 'pl-script-actions');
  if (sources.length > 1) {
    const label = create('label', 'pl-source', '剧本版本');
    const sourceName = source => source.working ? '工作稿 · ' + source.title : source.title;
    sources.forEach((source, index) => select.add(new Option(sourceName(source), String(index))));
    label.append(select);
    actions.append(label);
  }
  const plan = link('拆分镜', '#skills/short-drama-storyboard/' + encodeURIComponent(project.id), 'pv-button');
  plan.addEventListener('click', () => area.closest('dialog')?.close());
  actions.append(plan);
  area.append(actions, reader);
  let request;
  function stopReading() {
    request?.abort();
  }
  signal.addEventListener('abort', stopReading, {once: true});
  dialog?.addEventListener('close', () => {
    stopReading();
    signal.removeEventListener('abort', stopReading);
  }, {once: true});
  function show(index) {
    stopReading();
    request = new AbortController();
    const source = sources[index];
    plan.href = '#skills/short-drama-storyboard/' + encodeURIComponent(project.id) + '/' +
      encodeURIComponent(source.working ? 'working' : source.id);
    // Each request writes into its own reader, including when users switch sources mid-load.
    const content = create('div', 'pl-prose');
    reader.replaceChildren(content);
    if (source.working) renderScriptText(content, project.script.text, source.title);
    else void readScriptFile(content, source, request.signal);
  }
  select.addEventListener('change', () => show(Number(select.value)));
  show(0);
  return area;
}

export function showScript(project, sources, signal) {
  const dialog = previewDialog('剧本预览', 'pl-script-dialog');
  const body = create('div', 'pl-dialog-body');
  body.append(scriptView(project, sources, signal, dialog));
  dialog.append(body);
  document.body.append(dialog);
  dialog.showModal();
}
