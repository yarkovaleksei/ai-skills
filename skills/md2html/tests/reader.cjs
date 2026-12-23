// Проверяем готовый файл без сервера в отдельном профиле браузера.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { mkdtempSync, rmSync, readFileSync, writeFileSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { pathToFileURL } = require('node:url');
const test = require('node:test');

async function offlinePage(t) {
  const browser = await chromium.launch({channel:'chrome'});
  t.after(() => browser.close());
  const page = await browser.newPage({offline:true, reducedMotion:'reduce'});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  return {page, errors};
}

test('Поиск, дерево, чтение и схемы в автономном HTML', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'md2html-'));
  t.after(() => rmSync(dir, {recursive:true, force:true}));
  const files = ['index', 'part', 'lesson'].map(name => join(dir, name + '.md'));
  writeFileSync(files[0], '# Справочник\n\n## Задание\n\nПервый пример.');
  writeFileSync(files[1], '# Курс\n\n## Вводная\n\n| Поле | Код |\n|---|---|\n| Ключ | [a.b] + * |');
  writeFileSync(files[2], '# Урок\n\n## Задание\n\nСъёмка **нового** [кадра](#задание).\n\n~~~\n'
    + 'строка\n'.repeat(40) + 'needle42\n~~~\n\n' + 'Текст для прокрутки.\n\n'.repeat(60));
  const html = join(dir, 'index.html');
  execFileSync('python', ['-B', join(__dirname, '../scripts/render.py'), ...files,
    '--chapter-levels', '1,1,2', '--overview', 'flowchart LR\nA-->B\nB-->C', '-o', html],
    {env:{...process.env, XDG_STATE_HOME:dir}});

  const {page, errors} = await offlinePage(t);
  const open = async () => {
    await page.goto(pathToFileURL(html).href);
    await page.locator('.plot img').waitFor();
  };
  await open();
  const key = name => page.keyboard.press(name);
  const search = async text => {
    await key('Control+k');
    await page.getByRole('combobox').fill(text);
    await key('Enter');
    assert.equal(await page.locator('dialog[open]').count(), 0);
    return page.evaluate(() => CSS.highlights.get('found').values().next().value.toString());
  };
  await page.getByText('Свернуть всё').click();
  assert.equal(await page.locator('#toc-nav a:visible').count(), 2);
  assert.equal(await search('[a.b] + *'), '[a.b] + *');
  assert.equal(await search('СЪЕМКА НОВОГО КАДРА'), 'Съёмка нового кадра');
  assert.equal(await search('needle42'), 'needle42');
  assert.equal(await page.locator('details[open]').count(), 1);
  await key('/');
  await page.getByRole('combobox').fill('задание');
  const hits = page.getByRole('option');
  assert.equal(await hits.count(), 2);
  assert.match(await hits.last().innerText(), /Курс.*Урок/);
  await key('ArrowDown');
  await key('Enter');
  await page.locator('#toc-nav .active[href="#doc3-задание"]').waitFor();
  // Клик по видимой кнопке без автопрокрутки браузера к закреплённой шапке.
  const settings = await page.getByTitle('Настройки чтения').boundingBox();
  await page.mouse.click(settings.x + 10, settings.y + 10);
  await page.getByLabel('Размер текста').selectOption('22');
  await page.getByRole('button', {name:'Режим чтения', exact:true}).click();
  assert.equal(await page.locator('.topbar').isVisible(), false);
  await key('Escape');
  await page.goto('about:blank');
  await open();
  await page.getByRole('button', {name:'Продолжить чтение'}).click();
  await page.locator('#toc-nav .active[href="#doc3-задание"]').waitFor();
  assert.equal(await page.locator('main').evaluate(el => getComputedStyle(el).fontSize), '22px');

  await page.setViewportSize({width:390,height:844});
  await page.waitForFunction(() => {
    const img = document.querySelector('.plot img');
    return img && img.naturalHeight > img.naturalWidth;
  });
  const image = await page.locator('.plot img').elementHandle();
  await page.getByTitle('Сменить тему').click();
  await image.waitForElementState('hidden');
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
  await page.getByTitle('Открыть схему').click();
  await page.getByTitle('Увеличить').click();
  await page.getByTitle('Исходник').click();
  assert.match(await page.locator('.source').innerText(), /flowchart TD/);
  await key('Escape');
  await page.getByTitle('Содержание').click();
  await page.locator('.search-trigger').click();
  await page.getByRole('combobox').fill('нет совпадений');
  assert.equal(await hits.count(), 0);
  await key('Escape');
  assert.equal(await page.locator('dialog[open]').count(), 0);
  assert.deepEqual(errors, []);
});

test('Закладки, отметки, сравнение, таблица и подсветка без сети', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'md2html-'));
  t.after(() => rmSync(dir, {recursive:true, force:true}));
  const source = join(dir, 'guide.md');
  const html = join(dir, 'guide.html');
  for (const color of ['red','blue']) {
    writeFileSync(join(dir, color + '.svg'), '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="180">'
      + '<rect width="300" height="180" fill="' + color + '"/></svg>');
  }
  writeFileSync(source, '# Палитра\n\n## Проверка\n\n- [ ] Выбрать цвет\n\n> [!TIP]\n> Сравните цвета.\n\n'
    + '![Красный](red.svg)\n\n![Синий](blue.svg)\n\n'
    + '| Цвет | Код |\n|---|---|\n| Алый | =1+1 |\n| Синий | "A,B" |\n\n'
    + '~~~python\ndef value():\n    return 12\n~~~');
  execFileSync('python', ['-B', join(__dirname, '../scripts/render.py'), source],
    {env:{...process.env, XDG_STATE_HOME:dir}});
  const {page, errors} = await offlinePage(t);
  await page.goto(pathToFileURL(html).href);
  const click = title => page.getByTitle(title, {exact:true}).click();
  const key = name => page.keyboard.press(name);
  await click('Закладка · Проверка');
  await page.getByRole('checkbox').check();
  await page.reload();
  assert.equal(await page.getByRole('checkbox').isChecked(), true);
  await click('Закладки');
  assert.match(await page.locator('.bookmarks').innerText(), /Проверка/);
  await click('Удалить закладку · Проверка');
  assert.equal(await page.locator('.saved-entry').count(), 0);
  await click('Закладки');
  assert.equal(await page.locator('.callout-title').innerText(), 'Совет');
  assert.equal(await page.locator('code .hl-k').first().textContent(), 'def');
  assert.equal(await page.locator('code').textContent(), 'def value():\n    return 12\n');
  await click('Увеличить изображение · Красный');
  await key('ArrowRight');
  assert.match(await page.getByRole('dialog').innerText(), /Синий/);
  await click('Сравнить');
  await page.getByRole('slider').fill('70');
  assert.equal(await page.locator('.comparison img').getAttribute('alt'), 'Красный');
  assert.equal(await page.locator('.stage').evaluate(e => e.style.getPropertyValue('--split')), '70%');
  await key('Escape');
  await page.getByPlaceholder('Фильтр строк').fill('синий');
  // При запрете записи в буфер браузер должен показать те же данные для ручного копирования.
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {value:undefined});
  });
  await click('Копировать таблицу');
  assert.equal(await page.locator('.manual-copy textarea').inputValue(), 'Цвет\tКод\nСиний\t"A,B"');
  await key('Escape');
  await click('Развернуть таблицу');
  assert.equal(await page.locator('dialog tbody tr:visible').count(), 1);
  const csv = async () => {
    const [download] = await Promise.all([page.waitForEvent('download'), click('Скачать CSV')]);
    return readFileSync(await download.path(), 'utf8');
  };
  assert.equal(await csv(), '\ufeff"Цвет","Код"\r\n"Синий","""A,B"""');
  await key('Escape');
  await page.locator('main table').waitFor();
  await key('Control+k');
  await page.getByRole('combobox').fill('Алый');
  await key('Enter');
  assert.equal(await page.locator('main tbody tr:visible').count(), 2);
  assert.match(await csv(), /"'=1\+1"/);
  await page.setViewportSize({width:360,height:720});
  await click('Развернуть таблицу');
  assert.equal(await page.getByRole('dialog').evaluate(el => el.scrollWidth <= el.clientWidth), true);
  assert.deepEqual(errors, []);
});

test('Заметка переживает обновление, экспорт и ручную привязку после удаления цитаты', async t => {
  const dir = mkdtempSync(join(tmpdir(), 'md2html-'));
  t.after(() => rmSync(dir, {recursive:true, force:true}));
  const source = join(dir, 'plan.md');
  const html = join(dir, 'plan.html');
  function generate(body, ...args) {
    writeFileSync(source, '# План\n\n## Сцена\n\n' + body + '\n\n## Финал\n\n' + 'Текст.\n\n'.repeat(30));
    execFileSync('python', ['-B', join(__dirname, '../scripts/render.py'), source, ...args],
      {env:{...process.env, XDG_STATE_HOME:dir}});
  }
  const passage = 'Проверить **длину** паузы.';
  generate(passage);
  const {page, errors} = await offlinePage(t);
  await page.goto(pathToFileURL(html).href);
  const click = title => page.getByTitle(title, {exact:true}).click();
  async function selectLine(text) {
    const line = page.locator('main > p').filter({hasText:text}).first();
    const rect = await line.boundingBox();
    await page.mouse.move(rect.x + 1, rect.y + 10);
    await page.mouse.down();
    await page.mouse.move(rect.x + rect.width - 3, rect.y + 10, {steps:6});
    await page.mouse.up();
    await page.locator('.selection-tools').waitFor();
  }
  await selectLine('Проверить');
  await click('Заметка');
  await page.locator('.note-editor textarea').fill('Сократить паузу до двух секунд.');
  await page.locator('.note-editor [title="Зелёный"]').click();
  await click('Сохранить');
  await click('Заметки');
  assert.equal(await page.locator('.note-card .quote').innerText(), 'Проверить длину паузы.');
  const highlighted = () => page.evaluate(() => CSS.highlights.get('mint')?.values().next().value.toString());
  assert.equal(await highlighted(), 'Проверить длину паузы.');
  generate('Вставка перед цитатой.\n\n' + passage, '--refresh', '--changes');
  await page.reload();
  assert.equal(await highlighted(), 'Проверить длину паузы.');
  await click('Изменения');
  await page.locator('.changes summary').click();
  assert.equal(await page.locator('.changes ins').innerText(), 'Вставка перед цитатой.');
  await page.locator('.changes a').click();
  await click('Заметки');
  await click('Изменить');
  await page.locator('.note-editor textarea').fill('Проверить на слух.');
  await page.keyboard.press('Control+Enter');
  const [file] = await Promise.all([page.waitForEvent('download'), click('Выгрузить Markdown')]);
  const md = readFileSync(await file.path(), 'utf8');
  assert.match(md, /План › Сцена/);
  assert.match(md, /> Проверить длину паузы\./);
  assert.match(md, /Проверить на слух\./);
  assert.doesNotMatch(readFileSync(html, 'utf8'), /Проверить на слух/);

  for (const body of [passage + '\n\n' + passage, 'Уточнить длительность.']) {
    generate(body, '--refresh');
    await page.reload();
    await click('Заметки');
    assert.equal(await highlighted(), undefined);
    assert.equal(await page.locator('.note-card .lost').count(), 1);
    assert.match(await page.locator('.note-card').innerText(), /Проверить на слух/);
  }
  await page.locator('.note-card [title="Привязать"]').click();
  await selectLine('Уточнить');
  await page.locator('.selection-tools [title="Привязать"]').click();
  assert.equal(await highlighted(), 'Уточнить длительность.');
  await click('Изменить');
  page.once('dialog', d => d.accept());
  await click('Удалить');
  assert.equal(await page.locator('.note-card').count(), 0);
  generate(passage + '\n\n' + passage, '--refresh');
  await page.reload();
  await selectLine('Проверить');
  await page.locator('.selection-tools [title="Голубой"]').click();
  await page.waitForFunction(() => CSS.highlights.has('sky'));
  generate(passage, '--refresh');
  await page.reload();
  await click('Заметки');
  assert.equal(await page.locator('.note-card .lost').count(), 1);
  assert.deepEqual(errors, []);
});
