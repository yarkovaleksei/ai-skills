"""Сравнение с последним сгенерированным выпуском и защита данных."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from changes import comparison
from render import render, save


class Changes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        state = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state"))
        state.start()
        self.addCleanup(state.stop)
        self.src = self.root / "chapter.md"
        self.target = self.root / "chapter.html"

    def page(self, text):
        self.src.write_text("# План\n\n" + text)
        return render([self.src])

    def test_only_explicit_last_revision(self):
        old = self.page("## Правка\n\nСтарая строка.\n\n## Удалено\n\nТолько в прошлом.")
        save(self.target, old, False)
        new = self.page("## Правка\n\nНовая строка.\n\n## Вставка\n\nТолько сейчас.")
        save(self.target, new, True, changes=True)
        page = self.target.read_text()
        report = page.split('<template id="changes">')[1].split('</template>')[0]
        self.assertIn('<del>Старая строка.</del><ins>Новая строка.</ins>', report)
        self.assertIn('class="changed" data-target="doc1-правка"', report)
        self.assertIn('class="added" data-target="doc1-вставка"', report)
        self.assertIn('class="removed"><summary>', report)
        self.assertIn('Только в прошлом.', report)
        save(self.target, new, True, changes=True)
        self.assertIn('<template id="changes"></template>', self.target.read_text())
        self.assertNotIn('Только в прошлом.', self.target.read_text())
        save(self.target, self.page("Публикация"), True)
        self.assertNotIn('Новая строка.', self.target.read_text())
        self.assertNotIn('<template id="changes">', self.target.read_text())
        for record in (self.root / 'state/md2html').iterdir():
            self.assertNotIn('строка', record.read_text())

    def test_missing_and_modified_target(self):
        page = self.page("Пример")
        with self.assertRaises(ValueError):
            save(self.target, page, True, changes=True)
        save(self.target, page, False)
        with self.assertRaises(ValueError):
            save(self.target, page, False, changes=True)
        self.target.write_text("Ручная правка")
        with self.assertRaises(ValueError):
            save(self.target, page, True, changes=True)
        self.assertEqual(self.target.read_text(), "Ручная правка")

    def test_nested_and_reordered_chapters(self):
        files = [self.root / f"{n}.md" for n in range(3)]
        for n, file in enumerate(files):
            file.write_text(f"# Глава {n}\n\n## Задание\n\nТекст {n}")
        old = render(files, chapter_levels='1,2,2')
        files[2].write_text('# Глава 2\n\n## Задание\n\nНовый текст')
        new = render([files[0], files[2], files[1]], chapter_levels='1,2,2')
        report = comparison(old, new)
        self.assertEqual(report.count('<details'), 1)
        self.assertIn("Глава 0 › Глава 2 › Задание", report)
        self.assertIn('data-target="doc2-задание"', report)

    def test_text_safety_and_structure(self):
        old = self.page('> [!TIP]\n> Подсказка\n\n- [ ] Шаг\n\n~~~html\n</template><script>alert()</script>\n~~~')
        new = self.page('> [!TIP]\n> Изменение\n\n- [x] Шаг')
        report = comparison(old, new)
        self.assertIn('Совет — Подсказка', report)
        self.assertIn('<del>[ ] Шаг</del>', report)
        self.assertIn('<ins>[x] Шаг</ins>', report)
        self.assertIn('&lt;/template&gt;&lt;script&gt;', report)
        self.assertNotIn('<script>', report)
