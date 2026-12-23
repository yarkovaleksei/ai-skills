"""Проверки сборки через CLI, включая запуск из другого каталога."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
import shutil
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render import main


class PlanConfig(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = self.root / "plan"
        self.plan.mkdir()
        self.config = self.plan / "md2html.yaml"
        self.guide = self.plan / "README.md"
        self.guide.write_text("# Guide\n\n[Lesson](../course/lesson.md#steps)")
        self.target = self.plan / "index.html"
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state"))
        env.start()
        self.addCleanup(env.stop)

    def cli(self, *args):
        with patch.object(sys, "argv", ["render.py", *map(str, args)]), redirect_stdout(StringIO()):
            main()

    def rejected(self, *args):
        error = StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as result:
            self.cli(*args)
        self.assertEqual(result.exception.code, 2)
        return error.getvalue()

    def test_same_document_as_explicit_arguments(self):
        course = self.root / "course"
        course.mkdir()
        chapter, lesson = course / "README.md", course / "lesson.md"
        chapter.write_text("# Course")
        lesson.write_text("# Lesson\n\n## Steps")
        self.config.write_text("""output: handbook.html
lang: en
label: Training
subtitle: >-
  Learn in
  three steps
overview:
  caption: Schedule
  mermaid: |
    flowchart LR
      A --> B
chapters:
  - README.md
  - file: ../course/README.md
    children:
      - file: ../course/lesson.md
        children:
          - appendix.md
""")
        appendix = self.plan / "appendix.md"
        appendix.write_text("# Appendix")
        direct = self.root / "direct.html"
        # Сравниваем всю страницу с тем же одноразовым значением CSP.
        with patch("render.secrets.token_urlsafe", return_value="test-nonce"):
            self.cli(self.guide, chapter, lesson, appendix, "--chapter-levels", "1,1,2,3",
                     "--label", "Training", "--lang", "en", "--subtitle", "Learn in three steps",
                     "--overview", "flowchart LR\n  A --> B", "--caption", "Schedule", "-o", direct)
            self.cli("--config", self.config)
        self.assertEqual(direct.read_bytes(), (self.plan / "handbook.html").read_bytes())
        self.assertIn('href="#doc3-steps"', direct.read_text())

    def test_config_rebuilds_after_move_without_state(self):
        self.config.write_text("chapters: [README.md]")
        self.cli("--config", self.config)
        moved = self.root / "clone"
        shutil.copytree(self.plan, moved)
        target = moved / "index.html"
        (moved / "README.md").write_text("# Guide\n\nNew paragraph")
        with patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "fresh-state")):
            self.cli("--config", moved / self.config.name, "--changes")
            self.assertIn("<ins>New paragraph</ins>", target.read_text())
            target.write_text("Ручная правка")
            self.cli("--config", moved / self.config.name)
            self.assertIn("New paragraph", target.read_text())
            self.assertNotIn('<template id="changes">', target.read_text())
        self.assertFalse((self.root / "state").exists())
        self.assertFalse((self.root / "fresh-state").exists())

    def test_config_only_replaces_its_own_output_automatically(self):
        self.config.write_text("output: guide.html\nchapters: [README.md]")
        target = self.plan / "guide.html"
        target.write_text("Старый выпуск")
        self.cli("--config", self.config)
        self.assertIn("<title>Guide</title>", target.read_text())
        copy = self.root / "copy.html"
        copy.write_text("Отдельный файл")
        self.rejected("--config", self.config, "-o", copy)
        self.assertEqual(copy.read_text(), "Отдельный файл")
        self.cli("--config", self.config, "-o", copy, "--refresh")
        self.assertIn("<title>Guide</title>", copy.read_text())

    def test_config_does_not_follow_output_symlink(self):
        self.config.write_text("chapters: [README.md]")
        other = self.root / "other.html"
        other.write_text("Исходный файл")
        self.target.symlink_to(other)
        self.rejected("--config", self.config)
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(other.read_text(), "Исходный файл")

    def test_invalid_input_never_writes_output(self):
        for config in [
            "", "chapters: [", "chapters: []", "chapters: README.md",
            "chapters: [README.md, ./README.md]", "chapters: [missing.md]",
            "chapters: [{file: README.md, child: []}]", "chapters: [{children: [README.md]}]",
            "chapters: [{file: a.md, children: [{file: b.md, children: [{file: c.md, children: [d.md]}]}]}]",
            "chapters: [README.md]\nchapters: [README.md]",
            "chapters: [README.md]\nlang: de", "chapters: [README.md]\nlabel: 1",
            "chapters: [README.md]\noverview: {caption: Missing}",
            "chapters: [README.md]\nimages: all", "chapters: [README.md]\nrefresh: true",
            "chapters: [README.md]\noutput: /absolute.html", "chapters: [C:/guide.md]",
            "chapters: [README.md]\nlabel: !!python/tuple [a]",
        ]:
            with self.subTest(config=config):
                self.config.write_text(config)
                self.rejected("--config", self.config)
                self.assertFalse(self.target.exists())

    def test_mutually_exclusive_sources(self):
        self.config.write_text("chapters: [README.md]")
        self.rejected()
        for args in [(self.guide,), ("--label", "Guide"), ("--chapter-levels", "1")]:
            with self.subTest(args=args):
                self.assertIn("--config", self.rejected("--config", self.config, *args))
                self.assertFalse(self.target.exists())
