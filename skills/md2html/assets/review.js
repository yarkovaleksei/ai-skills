function setupNotes() {
  const title = tr('Заметки', 'Notes');
  const panel = element('section', 'notes');
  const tab = sidebarTab(title, panel);
  const colors = {
    honey: tr('Жёлтый', 'Yellow'), mint: tr('Зелёный', 'Green'),
    sky: tr('Голубой', 'Blue'), rose: tr('Розовый', 'Pink')
  };
  const key = 'md2html-notes:' + location.pathname;
  const stored = load(key);
  const notes = Array.isArray(stored) ? stored : [];
  const anchors = new Map();
  const toolbar = element('div', 'selection-tools');
  toolbar.hidden = true;
  toolbar.setAttribute('role', 'toolbar');
  toolbar.setAttribute('aria-label', title);
  document.body.append(toolbar);
  const context = 60;
  let selection, pending, documentText, unsaved = false;

  function article() {
    documentText ??= textBlocks().map(b => b.text).join('\n');
    return documentText;
  }
  function sectionPath(node) {
    return [...node.path, node].map(n => n.title).join(' › ');
  }

  // Сохраняем цитату и контекст, а не номера DOM-узлов. Привязка не зависит
  // от разбиения фразы ссылками, жирным шрифтом или подсветкой кода.
  function capture(range) {
    if (!main.contains(range.commonAncestorContainer)) return;
    let start, end;
    for (const block of textBlocks()) {
      if (!range.intersectsNode(block.parent)) continue;
      // В DOM выделение между двумя видимыми строками может захватить
      // скрытый код или отфильтрованные строки. Не включаем их в цитату.
      if (block.parent.closest('tr[hidden],details:not([open])')) return;
      for (const {text, start:offset} of block.spans) {
        if (!range.intersectsNode(text)) continue;
        const a = text === range.startContainer ? range.startOffset : 0;
        const b = text === range.endContainer ? range.endOffset : text.length;
        if (b <= a) continue;
        start ??= block.start + offset + a;
        end = block.start + offset + b;
      }
    }
    if (start === undefined) return;
    const full = article();
    const raw = full.slice(start, end);
    const quote = raw.trim();
    if (!quote) return;
    start += raw.length - raw.trimStart().length;
    end = start + quote.length;
    const section = textBlocks().findLast(b => b.start <= start).section;
    const savedQuote = {
      section:section.key, path:sectionPath(section), quote,
      before:full.slice(Math.max(0, start - context), start), after:full.slice(end, end + context)
    };
    savedQuote.repeated = occurrences(savedQuote).length > 1;
    return savedQuote;
  }

  function occurrences(note) {
    const full = article();
    const blocks = textBlocks();
    const candidates = [];
    if (!note.quote) return candidates;
    let first = blocks.find(b => b.section.key === note.section);
    if (!first) return candidates;
    let pos = full.indexOf(note.quote, first.start);
    while (pos !== -1) {
      while (blocks[first.index+1]?.start <= pos) first = blocks[first.index+1];
      if (first.section.key !== note.section) break;
      const end = pos + note.quote.length;
      const exact = full.startsWith(note.after, end) && full.slice(Math.max(0, pos - context), pos) === note.before;
      candidates.push({pos, end, first, exact});
      pos = full.indexOf(note.quote, pos + 1);
    }
    return candidates;
  }

  function locate(note) {
    // Даже единственное оставшееся совпадение может быть чужим, если
    // пользователь отметил один из двух одинаковых фрагментов до правки.
    const candidates = occurrences(note);
    const options = note.repeated || candidates.length > 1 ? candidates.filter(c => c.exact) : candidates;
    if (options.length !== 1) return;
    const {pos:start, end, first:block} = options[0];
    const last = textBlocks().findLast(b => b.start < end);
    return {first:block, range:textRange(block, start - block.start, end - last.start, last)};
  }

  function palette(select) {
    const group = element('div', 'palette');
    for (const [name, label] of Object.entries(colors)) {
      const swatch = button(label, '', () => select(name), 'swatch');
      swatch.dataset.color = name;
      group.append(swatch);
    }
    return group;
  }
  function persist() {
    CSS.highlights?.delete('found');
    unsaved = !save(key, notes);
    refresh();
    if (unsaved) {
      showTab(tab);
      if (root.classList.contains('reading')) focusMode(false);
      drawer(true);
    }
  }
  function editor(note) {
    const exists = notes.includes(note);
    const box = dialog(tr('Заметка', 'Note'), 'note-editor');
    let color = note.color;
    const chips = palette(setColor);
    function setColor(value) {
      color = value;
      box.dataset.color = value;
      for (const swatch of chips.children)
        swatch.setAttribute('aria-pressed', String(swatch.dataset.color === value));
    }
    setColor(color);
    const field = element('textarea');
    field.placeholder = tr('Ваш комментарий', 'Your comment');
    field.setAttribute('aria-label', field.placeholder);
    field.value = note.comment;
    field.autofocus = true;
    const submit = tr('Сохранить', 'Save');
    function commit() {
      note.color = color;
      note.comment = field.value.trim();
      if (!exists) notes.push(note);
      box.close();
      persist();
    }
    const bar = element('div', 'editor-actions');
    if (exists) {
      const remove = tr('Удалить', 'Delete');
      bar.append(button(remove, remove, () => {
        if (!confirm(tr('Удалить заметку и выделение?', 'Delete note and highlight?'))) return;
        notes.splice(notes.indexOf(note), 1);
        box.close();
        persist();
      }, 'plain'));
    }
    bar.append(button(submit, submit, commit, 'primary'));
    field.onkeydown = e => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') commit();
    };
    box.append(element('blockquote', '', note.quote), chips, field, bar);
    box.onclose = () => box.remove();
    box.showModal();
  }
  function exportNotes() {
    // Введённые Markdown и HTML остаются цитатами даже при повторном
    // преобразовании выгрузки в HTML.
    const literal = s => s.replace(/[\\`*_{}[\]()<>#!|~&]/g, '\\$&');
    const lines = ['# ' + title + ' · ' + literal(document.title), ''];
    notes.forEach((note, i) => {
      const anchor = anchors.get(note);
      const path = anchor ? sectionPath(anchor.first.section) : note.path;
      lines.push('## ' + (i+1) + '. ' + literal(path), '', colors[note.color]);
      if (!anchor) lines.push(tr('Фрагмент не найден в этой версии', 'Passage not found in this version'));
      lines.push('', '> ' + literal(note.quote).replaceAll('\n', '\n> '), '');
      if (note.comment) lines.push('**' + tr('Комментарий', 'Comment') + '**', '', literal(note.comment), '');
    });
    const url = URL.createObjectURL(new Blob([lines.join('\n')], {type:'text/markdown;charset=utf-8'}));
    download('notes.md', url);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function refresh() {
    tabCount(tab, notes.length);
    panel.replaceChildren();
    anchors.clear();
    for (const color of Object.keys(colors)) CSS.highlights?.delete(color);
    if (unsaved) panel.append(element('p', 'storage-error',
      tr('Браузер не сохранил изменения. Выгрузите заметки до закрытия страницы.',
         'Changes were not saved. Export your notes before closing this page.')));
    if (!notes.length) {
      panel.append(element('p', '', tr('Выделите фразу в тексте и выберите цвет или добавьте комментарий.',
        'Select text and choose a color or add a comment.')));
      return;
    }
    const label = tr('Выгрузить Markdown', 'Export Markdown');
    panel.append(button(label, label, exportNotes, 'primary'));
    for (const note of notes) {
      const anchor = locate(note);
      const entry = element('article', 'note-card');
      entry.dataset.color = note.color;
      const path = anchor ? sectionPath(anchor.first.section) : note.path;
      entry.append(element('small', '', path));
      if (anchor) {
        anchors.set(note, anchor);
        if (CSS.highlights) {
          if (!CSS.highlights.has(note.color)) CSS.highlights.set(note.color, new Highlight());
          CSS.highlights.get(note.color).add(anchor.range);
        }
        entry.append(button(tr('К цитате', 'Go to quote'), note.quote, () => {
          closeDrawer();
          showRange(anchor.first, anchor.range);
        }, 'quote'));
      } else {
        entry.append(element('div', 'quote', note.quote), element('small', 'lost',
          tr('Фрагмент не найден однозначно', 'No unique match')));
      }
      if (note.comment) entry.append(element('p', '', note.comment));
      const edit = tr('Изменить', 'Edit');
      entry.append(button(edit, edit, () => editor(note), 'plain'));
      if (!anchor) {
        entry.append(button(attach, attach, () => {
          closeDrawer();
          pending = note;
          hint.hidden = false;
        }, 'plain'));
      }
      panel.append(entry);
    }
  }

  const hint = element('div', 'attach-hint', tr('Выделите новую цитату', 'Select the new quote'));
  hint.hidden = true;
  hint.append(button(tr('Отмена', 'Cancel'), icon('x'), cancel));
  document.body.append(hint);
  function cancel() {
    pending = null;
    hint.hidden = toolbar.hidden = true;
  }
  function clearSelection() {
    toolbar.hidden = true;
    getSelection().removeAllRanges();
  }
  function makeNote(color, edit) {
    const note = {...selection, color, comment:''};
    clearSelection();
    if (edit) editor(note);
    else {
      notes.push(note);
      persist();
    }
  }
  const add = tr('Заметка', 'Note');
  const attach = tr('Привязать', 'Reattach');
  const attachButton = button(attach, attach, () => {
    Object.assign(pending, selection);
    clearSelection();
    cancel();
    persist();
  }, 'plain');
  toolbar.append(attachButton, palette(color => makeNote(color, false)),
    button(add, add, () => makeNote('honey', true), 'plain'),
    button(tr('В закладки', 'Bookmark section'), icon('bookmark'), () => {
      const section = nodes.find(n => n.key === selection.section);
      if (!saved.has(section.key)) changeBookmark(section);
      clearSelection();
    }), button(tr('Копировать', 'Copy'), icon('copy'), async () => {
      try {
        await navigator.clipboard.writeText(selection.quote);
        clearSelection();
      } catch {
        window.prompt(tr('Копировать', 'Copy'), selection.quote);
      }
    }));
  toolbar.onmousedown = e => e.preventDefault();
  function position() {
    const current = getSelection();
    if (!current.rangeCount || current.isCollapsed || document.querySelector('dialog[open]')) {
      toolbar.hidden = true;
      return;
    }
    const range = current.getRangeAt(0);
    selection = capture(range);
    toolbar.hidden = !selection;
    if (!selection) return;
    attachButton.hidden = !pending;
    toolbar.classList.toggle('attaching', !!pending);
    const bounds = range.getBoundingClientRect();
    const top = bounds.top - toolbar.offsetHeight - 8;
    const x = (bounds.left + bounds.right - toolbar.offsetWidth)/2;
    toolbar.style.left = Math.max(4, Math.min(innerWidth-toolbar.offsetWidth-4, x)) + 'px';
    toolbar.style.top = (top > 62 ? top : Math.min(bounds.bottom+8, innerHeight-toolbar.offsetHeight-8)) + 'px';
  }
  let timer;
  document.addEventListener('selectionchange', () => {
    clearTimeout(timer);
    timer = setTimeout(position, 100);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !document.querySelector('dialog[open]')) cancel();
  });
  addEventListener('scroll', () => toolbar.hidden = true, {passive:true});
  main.addEventListener('click', e => {
    if (!getSelection().isCollapsed || e.target.closest('a,button,input,summary')) return;
    for (const [note, anchor] of anchors) {
      if ([...anchor.range.getClientRects()].some(r => e.clientX >= r.left && e.clientX <= r.right &&
          e.clientY >= r.top && e.clientY <= r.bottom)) {
        editor(note);
        return;
      }
    }
  });
  refresh();
}
setupNotes();

function setupChanges(report) {
  const title = tr('Изменения', 'Changes');
  const box = dialog(title, 'changes');
  const labels = {
    added:tr('Добавлено', 'Added'), changed:tr('Изменено', 'Changed'), removed:tr('Удалено', 'Removed')
  };
  const rows = [...report.content.children];
  const summary = element('div', 'changes-summary');
  if (rows.length) {
    for (const [kind, label] of Object.entries(labels)) {
      const count = rows.filter(row => row.className === kind).length;
      summary.append(element('span', kind, label + ' · ' + count));
    }
  } else summary.textContent = tr('В тексте разделов нет изменений.', 'No section text changes.');
  box.append(summary);
  const list = element('div', 'changes-list');
  for (const row of rows) {
    row.querySelector('summary').prepend(element('small', '', labels[row.className]));
    if (row.dataset.target) {
      const link = element('a', '', tr('Перейти к разделу →', 'Go to section →'));
      link.href = '#' + row.dataset.target;
      link.onclick = () => box.close();
      row.append(link);
    }
    list.append(row);
  }
  box.append(list);
  const trigger = button(title, icon('changes'), () => {
    closeDrawer();
    box.showModal();
  }, 'changes-trigger');
  trigger.append(title, element('strong', '', String(rows.length)));
  toc.querySelector('.search-trigger').after(trigger);
}
if (byId('changes')) setupChanges(byId('changes'));
