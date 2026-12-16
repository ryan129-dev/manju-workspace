import {openImageViewer} from './image-viewer.js';
/* Read-only character picker. Only the caller imports the confirmed original. */
export function pickCharacter() {
  return new Promise(resolve => {
    const dialog = document.createElement('dialog');
    dialog.className = 'pv-dialog rg-picker';
    dialog.setAttribute('aria-label', '从创作工作台选择三视图');
    dialog.innerHTML = `
      <header>
        <div><small>创作工作台 · 资产库</small><h2>选择角色三视图</h2></div>
        <button type="button" class="pv-icon rg-close" aria-label="关闭三视图选择">✕</button>
      </header>
      <div class="rg-search">
        <input type="search" autofocus maxlength="128" placeholder="搜索名称、标签或提示词" aria-label="搜索三视图">
        <span class="rg-count" aria-live="polite"></span>
        <div class="rg-pages">
          <button class="pv-button rg-prev" aria-label="上一页">‹</button>
          <span></span>
          <button class="pv-button rg-next" aria-label="下一页">›</button>
        </div>
      </div>
      <div class="rg-body">
        <div class="rg-grid" aria-label="三视图列表"></div>
        <aside hidden>
          <button class="rg-preview" aria-label="查看原图">
            <span>查看原图</span>
          </button>
          <div class="rg-info" aria-live="polite">
            <h3></h3>
            <p></p>
            <button class="rg-view">查看原图</button>
          </div>
        </aside>
      </div>
      <footer>
        <small>选用后将原图复制到本次复刻，保留源资产。</small>
        <button class="pv-button rg-cancel">取消</button>
        <button class="pv-button rg-choose" disabled>选用三视图</button>
      </footer>`;
    const find = selector => dialog.querySelector(selector);
    const search = find('input'), grid = find('.rg-grid'), side = find('aside');
    const prev = find('.rg-prev'), next = find('.rg-next'), pages = find('.rg-pages span');
    const choose = find('.rg-choose'), preview = find('.rg-preview'), count = find('.rg-count');
    let controller, timer, selected, currentCard, result = null;

    function select(item, card) {
      currentCard?.setAttribute('aria-pressed', 'false');
      currentCard = card;
      card.setAttribute('aria-pressed', 'true');
      selected = item;
      choose.disabled = true;
      side.hidden = false;
      find('.rg-info h3').textContent = item.title;
      const details = find('.rg-info p');
      details.textContent = [
        item.width && item.height ? item.width + ' × ' + item.height : '',
        item.sourceGroup, item.createdAt?.slice(0, 10)
      ].filter(Boolean).join(' · ');
      const image = new Image();
      image.alt = item.title;
      image.onload = () => { if (selected === item) choose.disabled = false; };
      image.onerror = () => {
        if (selected === item) details.textContent = '原图读取失败，请重新选择。';
      };
      preview.querySelector('img')?.remove();
      preview.prepend(image);
      image.src = item.url;
    }

    function tile(item) {
      const card = document.createElement('button');
      card.className = 'rg-card';
      card.title = item.title;
      card.setAttribute('aria-pressed', 'false');
      const image = new Image();
      image.loading = 'lazy';
      image.alt = '';
      image.onerror = () => {
        image.onerror = null;
        image.src = item.url;
      };
      image.src = item.thumbUrl;
      const label = document.createElement('span');
      label.textContent = item.title;
      card.append(image, label);
      card.onclick = () => select(item, card);
      return card;
    }

    function notice(message, action, handler) {
      const box = document.createElement('div');
      box.className = 'rg-notice';
      box.setAttribute('role', 'status');
      box.textContent = message;
      if (action) {
        const button = document.createElement('button');
        button.textContent = action;
        button.onclick = handler;
        box.append(button);
      }
      grid.replaceChildren(box);
    }

    function load(offset, delay = 0) {
      clearTimeout(timer);
      controller?.abort();
      controller = new AbortController();
      const {signal} = controller;
      const q = search.value.trim();
      selected = currentCard = null;
      side.hidden = choose.disabled = prev.disabled = next.disabled = true;
      count.textContent = pages.textContent = '';
      notice('正在读取三视图…');
      timer = setTimeout(async () => {
        try {
          const params = new URLSearchParams({q, offset, limit: 24});
          const response = await fetch('/api/remix/gallery?' + params, {signal});
          const data = await response.json();
          if (signal.aborted) return;
          if (!response.ok) throw new Error(data.error || '无法读取资产库');
          const {items, total, limit} = data;
          if (offset && !items.length) return load(0);
          count.textContent = total + ' 张';
          if (!items.length) {
            if (q) notice('没有匹配的三视图。', '清空搜索', () => {
              search.value = '';
              search.focus();
              load(0);
            });
            else notice('创作工作台中还没有可用的三视图。', '刷新', () => load(0));
            return;
          }
          pages.textContent = (Math.floor(offset / limit) + 1) + ' / ' + Math.ceil(total / limit);
          prev.disabled = offset === 0;
          next.disabled = offset + limit >= total;
          prev.onclick = () => load(Math.max(0, offset - limit));
          next.onclick = () => load(offset + limit);
          grid.replaceChildren(...items.map(tile));
          grid.scrollTop = 0;
          select(items[0], grid.firstElementChild);
        } catch (err) {
          if (!signal.aborted) notice(err.message || '三视图加载失败。', '重试', () => load(offset));
        }
      }, delay);
    }

    search.oninput = event => {
      if (!event.isComposing) load(0, 230);
    };
    search.oncompositionend = () => load(0, 230);
    preview.onclick = find('.rg-view').onclick = () => {
      if (selected) openImageViewer([{title: selected.title, src: selected.url}]);
    };
    find('.rg-close').onclick = find('.rg-cancel').onclick = () => dialog.close();
    choose.onclick = () => {
      if (!selected || choose.disabled) return;
      const {id, title, url, thumbUrl} = selected;
      result = {id, title, url, thumbUrl};
      dialog.close();
    };
    dialog.onclose = () => {
      clearTimeout(timer);
      controller?.abort();
      dialog.remove();
      resolve(result);
    };
    document.body.append(dialog);
    dialog.showModal();
    load(0);
  });
}
