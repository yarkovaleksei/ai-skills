const root = document.documentElement;
const tr = (ru, en) => root.lang === 'ru' ? ru : en;
const byId = id => document.getElementById(id);
const main = byId('main');
const mobile = matchMedia('(max-width: 900px)');
const actions = document.querySelector('.topbar-actions');
const preferencesKey = 'md2html-reader';
const pageKey = 'md2html-page:' + location.pathname;

// В локальном файле и в приватном режиме хранилище может быть недоступно.
function load(key) {
  try { return JSON.parse(localStorage.getItem(key)) || {}; } catch { return {}; }
}
function save(key, data) {
  try { localStorage.setItem(key, JSON.stringify(data)); return true; } catch { return false; }
}
const prefs = load(preferencesKey);
const state = load(pageKey);
function element(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text) node.textContent = text;
  return node;
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS(svg.namespaceURI, 'use');
  svg.setAttribute('class', 'icon');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('viewBox', '0 0 24 24');
  use.setAttribute('href', '#i-' + name);
  svg.append(use);
  return svg;
}
function button(label, content, click, cls = 'icon-btn') {
  const btn = element('button', cls);
  btn.title = label;
  btn.setAttribute('aria-label', label);
  btn.append(content);
  btn.addEventListener('click', click);
  return btn;
}
function dialog(title, cls) {
  const box = element('dialog', cls);
  box.setAttribute('aria-label', title);
  const head = element('div', 'dialog-head');
  head.append(element('strong', '', title),
    button(tr('Закрыть', 'Close'), icon('x'), () => box.close()));
  box.append(head);
  box.addEventListener('click', e => {
    if (e.target !== box) return;
    const r = box.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) box.close();
  });
  document.body.append(box);
  return box;
}

const toc = byId('toc');
const menu = byId('toc-toggle');
const nav = byId('toc-nav');
const crumbs = byId('crumbs');
const nodes = [];
const stack = [];
const folded = new Set(Array.isArray(state.folded) ? state.folded : []);
let source;
// Одна иерархия для оглавления, пути в шапке, поиска и восстановления позиции.
for (const link of [...nav.children]) {
  const id = decodeURIComponent(link.hash.slice(1));
  const level = Number(link.className.replace('lvl-', ''));
  if (level === 1) {
    // Только заголовок главы может быть родителем другого файла.
    while (stack.length && (stack.at(-1).level !== 1 || stack.length >= Number(link.dataset.depth))) stack.pop();
    source = link.dataset.source;
  } else {
    while (stack.length && stack.at(-1).level >= level) stack.pop();
  }
  const key = source + id.slice(id.indexOf('-'));
  const row = element('div', 'toc-row');
  const node = {link, level, key, row, heading: byId(id), path: [...stack], title: link.textContent};
  const parent = stack.at(-1);
  if (parent && !parent.group) {
    parent.group = element('div', 'toc-group');
    parent.row.after(parent.group);
    parent.toggle = button(parent.title, icon('next'), () => {
      fold(parent, !parent.group.hidden);
      rememberTree();
    }, 'branch');
    parent.row.prepend(parent.toggle);
    fold(parent, folded.has(parent.key));
  }
  (parent?.group || nav).append(row);
  row.append(link);
  nodes.push(node);
  stack.push(node);
}
function fold(node, closed) {
  node.group.hidden = closed;
  node.toggle.setAttribute('aria-expanded', String(!closed));
  if (closed) folded.add(node.key);
  else folded.delete(node.key);
}
function rememberTree() {
  state.folded = [...folded];
  save(pageKey, state);
}
const branches = nodes.filter(n => n.group);
if (branches.length) {
  const tools = element('div', 'tree-tools');
  for (const [closed, label] of [[false, tr('Развернуть всё', 'Expand all')], [true, tr('Свернуть всё', 'Collapse all')]]) {
    tools.append(button(label, label, () => {
      for (const node of branches) fold(node, closed);
      rememberTree();
    }, 'plain'));
  }
  document.querySelector('.toc-tools').append(tools);
}

// При смене шрифта и ширины строки тот же scrollY указывает уже на другой текст.
function reflow(change) {
  const end = scrollY + innerHeight >= root.scrollHeight - 1;
  const block = scrollY > 0 && [...main.children].find(el => el.getBoundingClientRect().bottom > 100);
  const y = block && block.getBoundingClientRect().top;
  change();
  if (block) {
    const top = end ? root.scrollHeight : scrollY + block.getBoundingClientRect().top - y;
    scrollTo({top, behavior:'instant'});
  }
}

function drawer(open) {
  const small = mobile.matches;
  document.body.classList.toggle('toc-open', small && open);
  root.classList.toggle('no-toc', !small && !open);
  menu.setAttribute('aria-expanded', String(open));
  toc.inert = !open;
  main.inert = actions.parentElement.inert = small && open;
  if (small && open) document.querySelector('.toc-close').focus({preventScroll:true});
  if (open) reveal();
}
menu.onclick = () => {
  if (!mobile.matches) {
    prefs.hidden = !prefs.hidden;
    save(preferencesKey, prefs);
  }
  reflow(() => drawer(mobile.matches || !prefs.hidden));
};
function closeDrawer() {
  if (document.body.classList.contains('toc-open')) {
    drawer(false);
    menu.focus({preventScroll:true});
  }
}
document.querySelector('.toc-close').onclick = closeDrawer;
document.querySelector('.toc-backdrop').onclick = closeDrawer;
nav.addEventListener('click', e => { if (e.target.closest('a')) closeDrawer(); });
mobile.addEventListener('change', () => drawer(!mobile.matches && !prefs.hidden));
byId('print').onclick = () => window.print();

const grip = element('div', 'grip');
grip.tabIndex = 0;
grip.setAttribute('role', 'separator');
grip.setAttribute('aria-orientation', 'vertical');
grip.setAttribute('aria-label', tr('Ширина оглавления', 'Contents width'));
grip.setAttribute('aria-valuemin', 210);
grip.setAttribute('aria-valuemax', 440);
toc.before(grip);
function setWidth(width) {
  prefs.tocWidth = Math.max(210, Math.min(440, width));
  grip.setAttribute('aria-valuenow', prefs.tocWidth);
  root.style.setProperty('--toc-width', prefs.tocWidth + 'px');
}
setWidth(prefs.tocWidth || 260);
grip.onpointerdown = e => grip.setPointerCapture(e.pointerId);
grip.onpointermove = e => {
  if (grip.hasPointerCapture(e.pointerId)) setWidth(Math.round(e.clientX - toc.getBoundingClientRect().left - 12));
};
grip.onlostpointercapture = () => save(preferencesKey, prefs);
grip.onkeydown = e => {
  if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
  e.preventDefault();
  setWidth(prefs.tocWidth + (e.key === 'ArrowLeft' ? -10 : 10));
  save(preferencesKey, prefs);
};

let active;
function reveal() {
  if (!active || toc.inert || nav.hidden) return;
  for (const parent of active.path) fold(parent, false);
  const top = document.querySelector('.toc-tools').getBoundingClientRect().bottom;
  const row = active.row.getBoundingClientRect();
  const bottom = toc.getBoundingClientRect().bottom;
  if (row.top < top || row.bottom > bottom) toc.scrollTop += row.top - (top + bottom) / 2;
}
const chapters = nodes.filter(n => n.level === 1);
const stops = chapters.length > 1 ? chapters : nodes.filter(n => n.level < 3);
function jumpLink(node, name, symbol) {
  const a = element('a', 'icon-btn', symbol);
  a.href = node.link.hash;
  a.title = name + ' · ' + node.title;
  a.setAttribute('aria-label', a.title);
  return a;
}
const pager = element('div', 'pager');
actions.prepend(pager);
const topButton = button(tr('Наверх', 'Back to top'), '↑', () => scrollTo(0, 0), 'icon-btn float-top');
const back = button(tr('Вернуться к тексту', 'Return to previous position'), '↶', () => {
  scrollTo(0, back.position);
  back.hidden = true;
});
back.hidden = true;
menu.after(back);
document.body.append(topButton);
function rememberOrigin() {
  back.position = scrollY;
  back.hidden = false;
}
document.addEventListener('click', e => {
  if (e.target.closest('a[href^="#"]') && !e.defaultPrevented && !e.ctrlKey && !e.metaKey) {
    rememberOrigin();
    CSS.highlights?.delete('found');
  }
});
function track() {
  const max = root.scrollHeight - root.clientHeight;
  byId('scroll-progress').style.width = (max > 0 ? scrollY / max * 100 : 0) + '%';
  topButton.hidden = scrollY < 400;
  const current = max > 0 && scrollY >= max - 1 ? nodes.at(-1)
    : nodes.findLast(n => n.heading.getBoundingClientRect().top <= 110) || nodes[0];
  if (active === current) return;
  active?.link.removeAttribute('aria-current');
  active?.link.classList.remove('active');
  active = current;
  active.link.classList.add('active');
  active.link.setAttribute('aria-current', 'location');
  reveal();
  const path = [...active.path, active];
  if (path[0] !== nodes[0]) path.unshift(nodes[0]);
  crumbs.replaceChildren(...path.map(n => {
    const link = n.link.cloneNode(true);
    link.title = n.title;
    return link;
  }));
  const index = stops.indexOf(path.findLast(n => stops.includes(n)));
  pager.replaceChildren();
  if (index > 0) pager.append(jumpLink(stops[index-1], tr('Предыдущая глава', 'Previous chapter'), '‹'));
  if (index + 1 < stops.length) pager.append(jumpLink(stops[index+1], tr('Следующая глава', 'Next chapter'), '›'));
}

// Предлагаем продолжить чтение. Явная ссылка на раздел всегда имеет приоритет.
const previous = nodes.find(n => n.key === state.position?.key);
const resume = element('div', 'resume');
if (previous && !location.hash) {
  const label = tr('Продолжить чтение', 'Continue reading');
  const go = button(label, label, () => {
    const top = previous.heading.getBoundingClientRect().top + scrollY;
    scrollTo({top:top + state.position.offset, behavior:'instant'});
    resume.remove();
  }, 'plain');
  go.append(element('span', '', previous.title));
  resume.append(go, button(tr('Закрыть', 'Close'), icon('x'), () => {
    delete state.position;
    save(pageKey, state);
    resume.remove();
  }));
  document.body.append(resume);
}
function rememberPosition() {
  if (scrollY < 120) return;
  resume.remove();
  state.position = {key: active.key, offset: -active.heading.getBoundingClientRect().top};
  save(pageKey, state);
}
let timer;
addEventListener('scroll', () => {
  track();
  clearTimeout(timer);
  timer = setTimeout(rememberPosition, 250);
}, {passive:true});
addEventListener('pagehide', rememberPosition);
addEventListener('resize', track);
new ResizeObserver(track).observe(main);

const contentsTab = toc.querySelector('.toc-title');
const tabs = new Map([[contentsTab, nav]]);
function showTab(tab) {
  for (const [toggle, panel] of tabs) {
    panel.hidden = tab !== toggle;
    toggle.setAttribute('aria-pressed', String(!panel.hidden));
  }
  const tools = toc.querySelector('.tree-tools');
  if (tools) tools.hidden = nav.hidden;
  toc.scrollTop = 0;
  if (!nav.hidden) reveal();
}
function tabCount(tab, count) {
  tab.textContent = tab.title;
  if (count) tab.append(element('small', '', String(count)));
}
contentsTab.onclick = () => showTab(contentsTab);
function sidebarTab(title, panel) {
  const tab = button(title, title, () => showTab(panel.hidden ? tab : contentsTab), 'saved-tab');
  tab.setAttribute('aria-pressed', 'false');
  panel.hidden = true;
  panel.setAttribute('aria-label', title);
  tabs.set(tab, panel);
  toc.querySelector('.toc-close').before(tab);
  toc.append(panel);
  return tab;
}
const savedNav = element('nav', 'toc-nav bookmarks');
const savedTab = sidebarTab(tr('Закладки', 'Bookmarks'), savedNav);
savedNav.addEventListener('click', e => { if (e.target.closest('a')) closeDrawer(); });
const saved = new Set(state.bookmarks || []);
function refreshBookmarks() {
  const entries = nodes.filter(n => saved.has(n.key));
  tabCount(savedTab, entries.length);
  savedNav.replaceChildren();
  if (!entries.length) {
    savedNav.append(element('p', '', tr('Нажмите значок закладки рядом с заголовком раздела.',
      'Use the bookmark icon next to a heading.')));
  }
  for (const n of entries) {
    const row = element('div', 'saved-entry');
    const link = element('a', '', n.title);
    link.href = n.link.hash;
    if (n.path.length) link.prepend(element('small', '', n.path.map(p => p.title).join(' › ')));
    row.append(link, button(tr('Удалить закладку', 'Remove bookmark') + ' · ' + n.title,
      icon('x'), () => changeBookmark(n), 'plain'));
    savedNav.append(row);
  }
}
function changeBookmark(n) {
  if (saved.has(n.key)) saved.delete(n.key);
  else saved.add(n.key);
  n.bookmark.setAttribute('aria-pressed', String(saved.has(n.key)));
  state.bookmarks = [...saved];
  save(pageKey, state);
  refreshBookmarks();
}

for (const box of main.querySelectorAll('input[data-task]')) {
  const key = box.dataset.task;
  box.checked = state.tasks?.[key] ?? box.defaultChecked;
  box.onchange = () => {
    state.tasks ||= {};
    if (box.checked === box.defaultChecked) delete state.tasks[key];
    else state.tasks[key] = box.checked;
    save(pageKey, state);
  };
}

for (const node of nodes) {
  const h = node.heading.querySelector('.doc-title') || node.heading;
  const link = element('a', 'anchor');
  link.href = node.link.hash;
  link.title = tr('Копировать ссылку на раздел', 'Copy section link');
  link.setAttribute('aria-label', link.title);
  link.append(icon('link'));
  link.onclick = async e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    try {
      await navigator.clipboard.writeText(link.href);
      copied(link);
    } catch { window.prompt(link.title, link.href); }
  };
  node.bookmark = button(tr('Закладка', 'Bookmark') + ' · ' + node.title,
    icon('bookmark'), () => changeBookmark(node), 'anchor bookmark');
  node.bookmark.setAttribute('aria-pressed', String(saved.has(node.key)));
  h.append(link, node.bookmark);
}
refreshBookmarks();
function copied(btn) {
  const original = btn.firstChild;
  if (btn.dataset.copied) return;
  btn.dataset.copied = 'true';
  btn.replaceChildren(icon('check'));
  setTimeout(() => {
    btn.replaceChildren(original);
    delete btn.dataset.copied;
  }, 1500);
}
for (const code of main.querySelectorAll('pre > code')) {
  const btn = button(tr('Копировать код', 'Copy code'), icon('copy'), async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      copied(btn);
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      getSelection().removeAllRanges();
      getSelection().addRange(range);
    }
  }, 'copy-btn');
  const pre = code.parentElement;
  const lines = code.textContent.replace(/\n$/, '').split('\n').length;
  const name = code.className.replace(/^language-/, '') || tr('Код', 'Code');
  const bar = element('div', 'code-bar');
  bar.append(element('span', '', name), btn);
  pre.before(bar);
  if (lines > 1) {
    // Номера находятся вне кода и не попадают в поиск или буфер обмена.
    const gutter = element('span', 'line-numbers');
    gutter.setAttribute('aria-hidden', 'true');
    gutter.dataset.lines = Array.from({length:lines}, (_, i) => i+1).join('\n');
    pre.prepend(gutter);
  }
}

const systemTheme = matchMedia('(prefers-color-scheme: dark)');
const settingsTitle = tr('Настройки чтения', 'Reading settings');
const settings = dialog(settingsTitle, 'settings');
actions.prepend(button(settingsTitle, 'Aa', () => settings.showModal()));
const options = [
  ['size', tr('Размер текста', 'Text size'), [14,15,16,17,18,19,20,21,22].map(n => [String(n), n + ' px'])],
  ['width', tr('Ширина текста', 'Text width'), [['normal',tr('Обычная','Normal')],['narrow',tr('Узкая','Narrow')],['wide',tr('Широкая','Wide')]]],
  ['font', tr('Шрифт', 'Font'), [['sans',tr('Без засечек','Sans serif')],['serif',tr('С засечками','Serif')]]],
  ['spacing', tr('Интервал', 'Line spacing'), [['1.65',tr('Обычный','Normal')],['1.4',tr('Компактный','Compact')],['1.95',tr('Свободный','Relaxed')]]],
  ['theme', tr('Тема', 'Theme'), [['system',tr('Системная','System')],['light',tr('Светлая','Light')],['dark',tr('Тёмная','Dark')],['sepia',tr('Сепия','Sepia')]]]
];
const selects = {};
try { prefs.theme ||= localStorage.getItem('md2html-theme'); } catch {}
for (const [key, label, values] of options) {
  const field = element('label', '', label);
  const select = selects[key] = element('select');
  for (const [value, name] of values) select.add(new Option(name, value));
  select.value = prefs[key] || (key === 'size' ? '16' : values[0][0]);
  if (select.selectedIndex < 0) select.selectedIndex = 0;
  select.onchange = () => {
    prefs[key] = select.value;
    save(preferencesKey, prefs);
    reflow(apply);
  };
  field.append(select);
  settings.append(field);
}
function apply() {
  main.style.fontSize = selects.size.value + 'px';
  main.style.lineHeight = selects.spacing.value;
  root.dataset.width = selects.width.value;
  root.dataset.font = selects.font.value;
  const mode = selects.theme.value;
  const theme = mode === 'system' ? (systemTheme.matches ? 'dark' : 'light') : mode;
  if (root.dataset.theme !== theme || !revision) {
    root.dataset.theme = theme;
    draw();
  }
  byId('theme-icon-use').setAttribute('href', theme === 'dark' ? '#i-sun' : '#i-moon');
}
systemTheme.onchange = apply;
byId('theme-toggle').onclick = () => {
  selects.theme.value = root.dataset.theme === 'dark' ? 'light' : 'dark';
  selects.theme.onchange();
};
function focusMode(on) {
  reflow(() => root.classList.toggle('reading', on));
  exitReading.hidden = !on;
  if (on) exitReading.focus({preventScroll:true});
}
const exitReading = button(tr('Выйти из режима чтения', 'Exit reading mode'), icon('x'), () => focusMode(false), 'icon-btn exit-reading');
exitReading.hidden = true;
document.body.append(exitReading);
const focusLabel = tr('Режим чтения', 'Reading mode');
settings.append(button(focusLabel, focusLabel, () => {
  settings.close();
  focusMode(true);
}, 'primary'));
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && !document.querySelector('dialog[open]')) {
    closeDrawer();
    if (!exitReading.hidden) focusMode(false);
  }
});
