// Экранируем текстовые значения, которые электронная таблица может
// интерпретировать как формулу. Обычные отрицательные числа оставляем числами.
function tableValue(cell) {
  const value = cell.textContent.trim().replace(/[\r\n\t]+/g, ' ');
  if (/^[=+@\-]/.test(value) && !/^-\d+([.,]\d+)?$/.test(value)) return "'" + value;
  return value;
}

function tableTools(wrap, index) {
  const table = wrap.querySelector('table');
  const rows = [...table.tBodies[0]?.rows || []];
  const panel = element('div', 'table-panel');
  const bar = element('div', 'table-actions');
  wrap.before(panel);
  panel.append(bar, wrap);
  const filter = element('input');
  filter.type = 'search';
  filter.placeholder = tr('Фильтр строк', 'Filter rows');
  filter.setAttribute('aria-label', filter.placeholder);
  const count = element('span', 'table-count');
  count.setAttribute('role', 'status');
  const foldText = s => s.toLowerCase().replaceAll('ё', 'е');
  const texts = rows.map(row => foldText([...row.cells].map(cell => cell.textContent).join(' ')));
  function update() {
    const term = foldText(filter.value.trim());
    let visible = 0;
    rows.forEach((row, i) => {
      row.hidden = !texts[i].includes(term);
      if (!row.hidden) visible++;
    });
    count.textContent = visible + ' / ' + rows.length;
    wrap.scrollTop = 0;
  }
  filter.oninput = update;
  wrap.addEventListener('reveal-match', () => {
    filter.value = '';
    update();
  });
  update();
  function exportRows(csv) {
    return [...table.rows].filter(row => !row.hidden).map(row =>
      [...row.cells].map(tableValue).map(v => csv ? '"' + v.replaceAll('"', '""') + '"' : v)
        .join(csv ? ',' : '\t')).join('\r\n');
  }
  const copy = button(tr('Копировать таблицу', 'Copy table'), icon('copy'), async () => {
    const text = exportRows(false);
    try {
      await navigator.clipboard.writeText(text);
      copied(copy);
    } catch {
      const box = dialog(copy.title, 'manual-copy');
      const field = element('textarea');
      field.value = text;
      box.append(field);
      box.onclose = () => box.remove();
      box.showModal();
      field.select();
    }
  });
  const csv = button(tr('Скачать CSV', 'Download CSV'), 'CSV', () => {
    const data = new Blob(['\ufeff', exportRows(true)], {type:'text/csv;charset=utf-8'});
    const url = URL.createObjectURL(data);
    download('table-' + (index + 1) + '.csv', url);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  const expand = button(tr('Развернуть таблицу', 'Expand table'), icon('expand'), () => {
    const box = dialog(tr('Таблица ', 'Table ') + (index + 1), 'viewer content table-viewer');
    const place = element('div');
    place.style.height = panel.offsetHeight + 'px';
    panel.replaceWith(place);
    box.append(panel);
    expand.hidden = true;
    // Оставляем исходную таблицу живой, чтобы поиск и ссылки не теряли привязку.
    box.onclose = () => {
      place.replaceWith(panel);
      expand.hidden = false;
      box.remove();
      expand.focus({preventScroll:true});
    };
    box.onclick = e => {
      if (e.target.closest('a[href^="#"]') && !e.ctrlKey && !e.metaKey) box.close();
    };
    box.showModal();
  });
  bar.append(filter, count, copy, csv, expand);
}
main.querySelectorAll('.table-wrap').forEach(tableTools);
