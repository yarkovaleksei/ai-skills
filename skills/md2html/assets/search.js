// Держим исходные узлы, чтобы находить фразы через границы выделения и ссылок.
// Замена innerHTML нарушила бы разметку и обработчики внутри текста.
let indexed;
function textBlocks() {
  if (indexed) return indexed;
  const sections = new Map(nodes.map(n => [n.heading, n]));
  const blocks = [];
  let section = nodes[0], block;
  const walk = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const text = walk.currentNode;
    const el = text.parentElement;
    if (el.closest('button,svg,footer,summary,.doc-meta,.anchor,pre.mermaid,.table-actions,.code-bar')) continue;
    const parent = el.closest('h1,h2,h3,h4,h5,h6,p,li,th,td,pre,figcaption,.doc-eyebrow');
    if (!parent) continue;
    section = sections.get(parent) || section;
    if (block?.parent !== parent) {
      block = {section, parent, text:'', spans:[], index:blocks.length};
      blocks.push(block);
    }
    block.spans.push({text, start:block.text.length});
    block.text += text.data;
  }
  let offset = 0;
  for (const block of blocks) {
    block.start = offset;
    offset += block.text.length + 1;
  }
  indexed = blocks;
  return blocks;
}

function textRange(block, start, end, last = block) {
  const {spans} = block;
  const a = spans.findLast(s => s.start <= start);
  const b = last.spans.findLast(s => s.start < end);
  const range = new Range();
  range.setStart(a.text, start - a.start);
  range.setEnd(b.text, end - b.start);
  return range;
}

function showRange(block, range) {
  const {parent} = block;
  rememberOrigin();
  const details = parent.closest('details');
  if (details) details.open = true;
  if (CSS.highlights) CSS.highlights.set('found', new Highlight(range));
  else {
    getSelection().removeAllRanges();
    getSelection().addRange(range);
  }
  const table = parent.closest('.table-wrap');
  if (parent.closest('tr[hidden]')) table.dispatchEvent(new Event('reveal-match'));
  let rect = range.getBoundingClientRect();
  const scroller = parent.closest('pre,.table-wrap');
  if (scroller) {
    const view = scroller.getBoundingClientRect();
    scroller.scrollLeft += rect.left - view.left - view.width / 3;
    if (table) {
      table.scrollTop += rect.top - view.top - view.height / 2;
      rect = range.getBoundingClientRect();
    }
  }
  const heading = block.section.heading.getBoundingClientRect();
  // Дальний переход не должен раскрывать все промежуточные ветки при прокрутке.
  const top = Math.min(rect.top - 95, Math.max(heading.top - 80, rect.top - innerHeight * .4));
  scrollBy({top, behavior:'instant'});
}

function setupSearch() {
  const title = tr('Поиск по документу', 'Search document');
  const box = dialog(title, 'search-box');
  const input = element('input');
  input.type = 'search';
  input.placeholder = tr('Слово или фраза', 'Word or phrase');
  input.setAttribute('aria-label', title);
  input.autofocus = true;
  const count = element('div', 'count');
  count.setAttribute('role', 'status');
  const list = element('div', 'hits');
  list.id = 'results';
  list.setAttribute('role', 'listbox');
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-controls', list.id);
  input.setAttribute('aria-expanded', 'true');
  box.append(input, count, list);
  const trigger = button(title, icon('search'), open, 'search-trigger');
  trigger.append(tr('Поиск', 'Search'), element('kbd', '', 'Ctrl K'));
  document.querySelector('.toc-tools').prepend(trigger);
  actions.prepend(button(title, icon('search'), open, 'icon-btn quick-search'));
  function open() {
    closeDrawer();
    box.showModal();
    input.select();
  }
  document.addEventListener('keydown', e => {
    if (e.isComposing || e.altKey || document.querySelector('dialog[open]')) return;
    if (e.key === 'Escape') CSS.highlights?.delete('found');
    const slash = e.key === '/' && !e.ctrlKey && !e.metaKey && !e.target.matches('input,textarea,select');
    if (slash || ((e.ctrlKey || e.metaKey) && e.code === 'KeyK')) {
      e.preventDefault();
      open();
    }
  });

  let matches, selected;
  function choose(i) {
    list.children[selected]?.setAttribute('aria-selected', 'false');
    selected = i;
    const row = list.children[i];
    row.setAttribute('aria-selected', 'true');
    input.setAttribute('aria-activedescendant', row.id);
    row.scrollIntoView({block:'nearest'});
  }
  function visit(i) {
    const {block, start, end} = matches[i];
    box.close();
    showRange(block, textRange(block, start, end));
  }
  // Добавляем длинную выдачу порциями, не ограничивая число доступных совпадений.
  function appendRows() {
    const limit = Math.min(matches.length, list.childElementCount + 40);
    for (let i = list.childElementCount; i < limit; i++) {
      const {block, start, end} = matches[i];
      const {section, text} = block;
      const row = element('div', 'hit');
      row.id = 'hit-' + i;
      row.setAttribute('role', 'option');
      const heading = block.parent.matches('h1,h2,h3');
      const path = (heading ? section.path : [...section.path, section]).map(n => n.title).join('  ›  ');
      row.append(element('small', '', path), start > 55 ? '…' : '',
        text.slice(Math.max(start-55, 0), start), element('mark', '', text.slice(start, end)),
        text.slice(end, end+90), text.length > end+90 ? '…' : '');
      const next = textBlocks()[block.index+1];
      if (heading && next?.section === section)
        row.append(element('span', 'preview', next.text.slice(0, 115) + (next.text.length > 115 ? '…' : '')));
      row.onclick = () => visit(i);
      list.append(row);
    }
  }
  list.onscroll = () => {
    if (list.scrollHeight - list.scrollTop - list.clientHeight < 120) appendRows();
  };
  input.oninput = () => {
    list.replaceChildren();
    input.removeAttribute('aria-activedescendant');
    const query = input.value.trim();
    matches = [];
    if (!query) {
      count.textContent = tr('Поиск в заголовках, тексте, таблицах и коде', 'Search headings, text, tables and code');
      return;
    }
    // Литеральный запрос. Регулярное выражение сохраняет смещения даже для разных пробелов.
    const literal = query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/[её]/gi, '[её]').replace(/\s+/g, '\\s+');
    const pattern = new RegExp(literal, 'giu');
    for (const block of textBlocks()) {
      for (const m of block.text.matchAll(pattern))
        matches.push({block, start:m.index, end:m.index + m[0].length});
    }
    count.textContent = matches.length ? tr('Найдено · ', 'Matches · ') + matches.length : tr('Ничего не найдено', 'No results');
    if (matches.length) {
      appendRows();
      choose(0);
    }
  };
  input.onkeydown = e => {
    if (e.isComposing) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      box.close();
      return;
    }
    if (!matches.length) return;
    if (e.key === 'Enter') {
      e.preventDefault();
      visit(selected);
    }
    if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
    e.preventDefault();
    const next = selected + (e.key === 'ArrowDown' ? 1 : -1);
    if (next === list.childElementCount) appendRows();
    if (matches[next]) choose(next);
  };
  input.oninput();
}
setupSearch();
