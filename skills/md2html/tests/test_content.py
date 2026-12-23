"""Иллюстрации и расширения Markdown. Сетевые ответы в тестах не требуются."""
from base64 import b64decode
from contextlib import redirect_stderr
from html import unescape
from io import BytesIO, StringIO
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from illustrations import download, encode_image
from render import render


def sample(fmt="PNG"):
    stream = BytesIO()
    Image.new("RGB", (40, 20), "#202b34").save(stream, fmt)
    return stream.getvalue()


class Content(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.docs = self.root / "docs"
        self.docs.mkdir()
        self.src = self.docs / "test.md"

    def page(self, text, **kwargs):
        self.src.write_text("# Пример\n\n" + text)
        self.log = StringIO()
        with redirect_stderr(self.log):
            return render([self.src], **kwargs).split("<main ")[1].split("</main>")[0]

    def test_local_formats(self):
        for fmt in ("PNG", "WEBP", "JPEG", "GIF"):
            with self.subTest(fmt=fmt):
                (self.docs / "кадр 1.bin").write_bytes(sample(fmt) + b"hidden metadata")
                page = self.page('![Текст](<кадр 1.bin> "Подпись")', image_max_side=12)
                data = b64decode(re.search('base64,([^"]+)', page)[1])
                self.assertNotIn(b"hidden metadata", data)
                with Image.open(BytesIO(data)) as decoded:
                    self.assertEqual(decoded.size, (12, 6))
                self.assertIn('alt="Текст"', page)
                self.assertIn('class="caption">Подпись', page)

    def test_boundaries(self):
        pic = self.root / "hidden.png"
        pic.write_bytes(sample())
        (self.docs / "link.png").symlink_to(pic)
        (self.docs / "fake.png").write_bytes(b"private file contents")
        for path in ["../hidden.png", "%2e%2e/hidden.png", pic, "link.png", "fake.png", "missing"]:
            with self.subTest(path=path):
                page = self.page(f"![Замена]({path})")
                self.assertNotIn("<img", page)
                self.assertIn("[Замена]", page)
                self.assertNotIn("private file contents", page)
                self.assertIn("пропущена", self.log.getvalue())
        page = self.page("![A](../hidden.png)", image_roots=[self.root])
        self.assertIn("data:image/png;base64,", page)
        self.assertNotIn("<img", self.page("![A](../hidden.png)", image_roots=[self.root], images="off"))

    def test_static_svg(self):
        def svg(body):
            return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20">{body}</svg>'.encode()
        self.assertEqual(encode_image(svg('<rect width="20" height="20"/>'), None)[0], "image/svg+xml")
        for body in ['<script/>', '<rect onclick="x"/>', '<image href="file:///x"/>',
                     '<path fill="url(https://example.org/a)"/>']:
            with self.subTest(body=body), self.assertRaises(ValueError):
                encode_image(svg(body), None)

    def test_external_only_when_enabled(self):
        text = "![Пример](https://example.org/image?private=example)"
        with patch("illustrations.download", return_value=sample()) as request:
            self.assertNotIn("<img", self.page(text))
            request.assert_not_called()
            page = self.page(text + "\n\n" + text, images="all")
            request.assert_called_once()
            self.assertEqual(page.count("data:image/png;base64,"), 2)
            self.assertNotIn("private=example", page)
            request.return_value = b"not an image"
            self.assertNotIn("<img", self.page(text, images="all"))
            self.assertNotIn("private=example", self.log.getvalue())

    @patch("illustrations.socket.create_connection")
    def test_non_public_destinations(self, connect):
        for dest in ["127.0.0.1", "10.1.1.2", "[::1]", "[::ffff:127.0.0.1]", "name:pass@example.org"]:
            with self.subTest(dest=dest), self.assertRaises(ValueError):
                download("https://" + dest + "/image")
        connect.assert_not_called()

    @patch("illustrations.HTTPConnection")
    @patch("illustrations.socket.create_connection")
    def test_redirect_is_checked_again(self, connect, connection):
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        response.status = 302
        response.getheader.return_value = "http://127.0.0.1/internal"
        with self.assertRaises(ValueError):
            download("http://1.1.1.1/public.png")
        connect.assert_called_once()

    def test_blocks_and_code(self):
        page = self.page('> [!WARNING]\n> **Сначала** прочитайте.\n\n> Цитата\n\n'
                         '- [x] Готово\n- [ ] Проверить\n\n~~~py\nprint("<script>")\n~~~\n\n'
                         '~~~unknown-language\n<a>\n~~~', lang="en")
        self.assertIn('class="callout warning"', page)
        self.assertIn('Warning</strong>', page)
        self.assertIn('<strong>Сначала</strong>', page)
        self.assertIn('<blockquote>\n<p>Цитата</p>', page)
        self.assertEqual(page.count('type="checkbox"'), 2)
        self.assertIn('aria-label="Готово" checked', page)
        self.assertIn('class="hl-', page)
        code = re.search('<code class="language-py">(.*?)</code>', page, re.S)[1]
        self.assertEqual(unescape(re.sub("<[^>]+>", "", code)), 'print("<script>")\n')
        self.assertIn('&lt;a&gt;', page)
