import './marked-vendor.js';

/* Read-only script preview. Format Markdown without interpreting embedded HTML. */
const headingsSelector = 'h2,h3,h4,h5,h6';
const allowedTags = new Map(Object.entries({
  a:['href', 'title'], blockquote:[], br:[], code:[], del:[], em:[],
  h2:[], h3:[], h4:[], h5:[], h6:[], hr:[],
  img:['src', 'alt', 'title'], input:['type', 'checked'], li:[], ol:['start'],
  p:[], pre:[], strong:[], table:[], tbody:[], td:['align'], th:['align'],
  thead:[], tr:[], ul:[]
}));
const escapeEntities = {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'};

function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function focusHeading(heading) {
  heading.tabIndex = -1;
  heading.focus({preventScroll:true});
  heading.scrollIntoView({block:'start'});
}

function chapterMenu(headings) {
  const label = element('label', '章节');
  label.className = 'pv-reader-jump';
  const select = element('select');
  select.setAttribute('aria-label', '跳转到章节');
  select.add(new Option('跳转到章节…', ''));
  headings.forEach((heading, index) => select.add(new Option(heading.textContent, String(index))));
  select.addEventListener('change', () => {
    if (!select.value) return;
    focusHeading(headings[Number(select.value)]);
    select.selectedIndex = 0;
  });
  label.append(select);
  return label;
}

function chapterTargets(fragment) {
  const targets = new Map();
  for (const heading of fragment.querySelectorAll(headingsSelector)) {
    const base = heading.textContent.trim().toLowerCase().replace(/[^\p{L}\p{N}\p{M}\s_-]+/gu, '').replace(/\s+/g, '-');
    let slug = base || '章节';
    for (let index = 1; targets.has(slug); index++) slug = (base || '章节') + '-' + index;
    targets.set(slug, heading);
  }
  return targets;
}

function safeUrl(value, base, image = false) {
  if (!value) return '';
  try {
    const url = new URL(value, base);
    if (url.protocol === 'http:' || url.protocol === 'https:' || (!image && url.protocol === 'mailto:')) return url.href;
  } catch {
    // Invalid URLs leave their labels in place without opening a destination.
  }
  return '';
}

function prepareLink(node, base, targets) {
  const raw = node.getAttribute('href')?.trim() || '';
  if (raw.startsWith('#')) {
    let slug;
    try { slug = decodeURIComponent(raw.slice(1)); }
    catch { slug = ''; }
    const heading = targets.get(slug);
    if (heading) {
      node.addEventListener('click', event => {
        event.preventDefault();
        focusHeading(heading);
      });
    } else node.removeAttribute('href');
    return;
  }
  const url = safeUrl(raw, base);
  if (!url) {
    node.removeAttribute('href');
    return;
  }
  node.href = url;
  node.target = '_blank';
  node.rel = 'noopener noreferrer';
}

function prepareImage(node, base) {
  const url = safeUrl(node.getAttribute('src'), base, true);
  const replaceWithLabel = () => node.replaceWith(document.createTextNode(node.alt));
  if (!url) {
    replaceWithLabel();
    return;
  }
  node.loading = 'lazy';
  node.decoding = 'async';
  node.referrerPolicy = 'no-referrer';
  node.addEventListener('error', replaceWithLabel, {once:true});
  node.src = url;
}

function markdownFragment(text, base) {
  const template = element('template');
  const parser = new window.marked.Marked({gfm:true, breaks:true});
  parser.use({renderer:{
    html({text: raw, block}) {
      const literal = raw.replace(/[&<>"']/g, char => escapeEntities[char]);
      return block ? '<pre>' + literal.trimEnd() + '</pre>' : literal;
    },
    heading({tokens, depth}) {
      const tag = 'h' + Math.min(depth + 1, 6);
      return '<' + tag + '>' + this.parser.parseInline(tokens) + '</' + tag + '>';
    }
  }});
  template.innerHTML = parser.parse(text);
  const fragment = template.content;
  const targets = chapterTargets(fragment);

  // Filter the inert fragment before attaching content to the page.
  for (const node of fragment.querySelectorAll('*')) {
    const tag = node.localName;
    const attrs = allowedTags.get(tag);
    if (!attrs) {
      node.remove();
      continue;
    }
    for (const {name} of Array.from(node.attributes)) {
      if (!attrs.includes(name)) node.removeAttribute(name);
    }
    if (tag === 'a') prepareLink(node, base, targets);
    else if (tag === 'img') prepareImage(node, base);
    else if (tag === 'input') {
      node.type = 'checkbox';
      node.disabled = true;
      node.setAttribute('aria-label', '剧本中的任务项');
    } else if (tag === 'table') {
      const wrap = element('div');
      wrap.className = 'pv-reader-table';
      wrap.tabIndex = 0;
      wrap.setAttribute('role', 'region');
      wrap.setAttribute('aria-label', '剧本表格');
      node.replaceWith(wrap);
      wrap.append(node);
    }
  }
  return fragment;
}

export function renderScriptText(container, text, title, plain = false, sourceUrl = document.baseURI) {
  text = String(text ?? '').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  const body = element('div');
  body.className = 'pv-reader-prose';
  if (plain || !window.marked) {
    const paragraph = element('p', text);
    paragraph.className = 'pv-reader-plain';
    body.append(paragraph);
  } else {
    body.append(markdownFragment(text, sourceUrl));
  }
  if (!body.firstElementChild?.matches(headingsSelector)) body.prepend(element('h2', title));
  const headings = Array.from(body.querySelectorAll(headingsSelector)).slice(1);
  container.replaceChildren(body);
  if (headings.length) container.prepend(chapterMenu(headings));
}

export async function readScriptFile(container, asset, signal) {
  container.replaceChildren(element('p', '正在读取剧本…'));
  try {
    const url = new URL(asset.url, document.baseURI).href;
    const response = await fetch(url, {signal});
    if (!response.ok) throw new Error();
    const text = await response.text();
    if (signal?.aborted || !container.isConnected) return;
    const filename = asset.importSignature?.[0] || '';
    const contentType = response.headers.get('Content-Type') || '';
    const plain = /\.txt$/i.test(filename) || (!/\.md$/i.test(filename) && /^text\/plain\b/i.test(contentType));
    renderScriptText(container, text, asset.title, plain, response.url || url);
  } catch {
    if (signal?.aborted || !container.isConnected) return;
    const retry = element('button', '重新读取');
    retry.type = 'button';
    retry.className = 'pv-button';
    retry.onclick = () => readScriptFile(container, asset, signal);
    container.replaceChildren(element('p', '暂时无法读取剧本原文。'), retry);
  }
}
