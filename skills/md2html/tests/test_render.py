"""Проверки генерации без сети и доступа к пользовательским материалам."""
from html.parser import HTMLParser
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render import render, save


class Tags(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.tags = []
        self.feed(page)

    def handle_starttag(self, name, attrs):
        self.tags.append((name, dict(attrs)))


class Document(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        state = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / "state"))
        state.start()
        self.addCleanup(state.stop)
        self.source = self.root / "plan.md"
        self.source.write_text("# План\n\nТекст\n")
        self.target = self.root / "plan.html"

    def test_inert_html_and_links(self):
        self.source.write_text("""# Тест <img onerror=alert()>

<script>bad()</script>

{{SCRIPT}} ![Alt](https://example.org/i) [файл](file:///etc/hosts)
[ссылка](https://example.org/) [сеть](//example.org/)
[текст](javascript:alert)

~~~mermaid
%%{init: bad}%%
graph LR
A --> B
~~~
""")
        page = render([self.source], subtitle='</p><img src="bad">')
        tags = Tags(page).tags
        self.assertIn("{{SCRIPT}}", page)
        self.assertIn("&lt;script&gt;bad()", page)
        self.assertFalse(any("src" in a or any(k.startswith("on") for k in a) for _, a in tags))
        self.assertEqual(len([1 for n, a in tags if n == "script"]), 1)
        links = [a["href"] for n, a in tags if "href" in a and not a["href"].startswith("#")]
        self.assertEqual(links, ["https://example.org/"])

    def test_chapters(self):
        second = self.root / "part.md"
        self.source.write_text("# План\n\n[к шагу](part.md#мой-шаг)\n\n## Мой шаг")
        second.write_text("## Мой шаг\n\n## Мой шаг\n\n~~~py\nprint('<ok>')\n~~~\n")
        page = render([self.source, second])
        tags = Tags(page).tags
        ids = [a["id"] for _, a in tags if "id" in a]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("doc2-мой-шаг-1", ids)
        self.assertEqual(page.count('href="#doc2-мой-шаг"'), 2)
        self.assertIn("&lt;ok&gt;", page)

    def test_mermaid_only_when_needed(self):
        page = render([self.source], overview="flowchart LR\nA-->B")
        tags = Tags(page).tags
        scripts = [a for n, a in tags if n == "script"]
        self.assertEqual(len(scripts), 2)
        self.assertTrue(all("nonce" in a and "src" not in a for a in scripts))
        self.assertIn("class=\"mermaid\"", page)

    def test_manual_changes_survive(self):
        save(self.target, "первый", False)
        with self.assertRaises(FileExistsError):
            save(self.target, "второй", False)
        save(self.target, "второй", True)
        self.target.write_text("правка")
        with self.assertRaises(ValueError):
            save(self.target, "третий", True)
        self.assertEqual(self.target.read_text(), "правка")

    def test_foreign_file_and_symlink(self):
        self.target.write_text("чужой")
        link = self.root / "link.html"
        link.symlink_to(self.target)
        for file in (self.target, link, self.source):
            with self.assertRaises(ValueError):
                save(file, "другой", True)
        self.assertEqual(self.target.read_text(), "чужой")
