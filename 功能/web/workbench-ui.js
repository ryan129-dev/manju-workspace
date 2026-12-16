export function create(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function link(label, href, className) {
  const anchor = create('a', className, label);
  anchor.href = href;
  return anchor;
}

export function button(label, className, action) {
  const node = create('button', className, label);
  node.type = 'button';
  node.addEventListener('click', action);
  return node;
}

export function notice(text) {
  const paragraph = create('p', 'pl-notice', text);
  paragraph.setAttribute('role', 'status');
  return paragraph;
}

export function picture(original, preview) {
  const image = create('img');
  image.alt = '';
  image.loading = 'lazy';
  image.decoding = 'async';
  image.src = preview || original;
  image.addEventListener('error', () => {
    if (image.getAttribute('src') !== original) image.src = original;
    else image.remove();
  });
  return image;
}

export function heading(title, count) {
  const header = create('header', 'pl-heading');
  header.append(create('h1', '', title));
  if (count) header.append(create('span', 'pl-total', count));
  return header;
}

export function previewDialog(title, className) {
  const dialog = create('dialog', 'pv-dialog pl-dialog ' + className);
  dialog.setAttribute('aria-label', title);
  const header = create('header', 'pl-dialog-header');
  const close = button('关闭', 'pv-button', () => dialog.close());
  close.autofocus = true;
  header.append(create('h2', '', title), close);
  dialog.append(header);
  dialog.addEventListener('close', () => dialog.remove(), {once: true});
  return dialog;
}

export function videoSpecs(video) {
  return [
    Number.isFinite(video.duration) && video.duration > 0 ? video.duration.toFixed(2).replace(/\.?0+$/, '') + ' 秒' : '',
    video.width && video.height ? video.width + ' × ' + video.height : '',
    video.fps ? Number(video.fps).toLocaleString('zh-CN', {maximumFractionDigits: 2}) + ' fps' : '',
  ].filter(Boolean).join(' · ');
}
