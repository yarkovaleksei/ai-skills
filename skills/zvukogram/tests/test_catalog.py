"""Проверки каталога без сети на небольших вымышленных HTML-страницах."""

import json
from unittest import TestCase
from unittest.mock import Mock

from zvukogram_ai.catalog import BASE, Catalog, Http, MissingFormat, SiteError, _url, parse_categories, parse_sounds


INDEX = """<a href="/category/shagi/"><span class="lbl">Шаги</span></a>
<a href="/category/zvuki-stuka-v-dver/"><span class="lbl">Стук в дверь</span></a>
<a href="/category/zvuk-stuka/"><span class="lbl">Стук</span></a>
<a href="/?r=search&amp;s=x">Нет</a><a href="https://else.invalid/category/doors/">Нет</a>""".encode()


def card(id: str, title: str, url: str = "/mp3/01/sample.mp3") -> bytes:
    return f"""<div class="onetrack accordion" data-id="{id}" data-duration="2" data-track="{url}">
<div class="waveTitle" data-full="{title}">Сокр.</div><button class="zgcat-formats-toggle"></button>
</div>""".encode()


class CatalogTests(TestCase):
    def test_allowed_urls_exclude_disallowed_search_and_hosts(self):
        for url in (
            "https://zvukogram.com.evil.example/category/",
            "https://else.invalid/category/",
            "https://user@zvukogram.com/category/",
            "http://zvukogram.com/category/",
            "https://zvukogram.com:4200/category/",
            "/category/%2e%2e/",
            "/?r=search&s=dog",
            "/search/?q=dog",
            "/index.php?r=site/download&id=123&type=wav",
            "/index.php?r=site/download&id=123&type=m4r&zg_sound_limit=1",
        ):
            with self.subTest(url=url), self.assertRaises(SiteError):
                _url(url)
        self.assertEqual(_url("/index.php?r=site/download&id=123&type=wav&zg_sound_limit=1&access_check=1"),
                         BASE + "/index.php?r=site/download&id=123&type=wav&zg_sound_limit=1&access_check=1")

    def test_redirect_cannot_bypass_download_gate(self):
        redirects = Http().opener.handlers
        handler = next(h for h in redirects if type(h).__name__ == "_SafeRedirect")
        req = Mock(full_url=BASE + "/index.php?r=site/download&id=7&type=wav&zg_sound_limit=1")
        with self.assertRaisesRegex(SiteError, "перенаправление"):
            handler.redirect_request(req, None, 302, "", {}, BASE + "/mp3/01/sample.mp3")
        with self.assertRaises(SiteError):
            handler.redirect_request(req, None, 302, "", {}, "https://unrelated.example/file")

    def test_only_valid_categories_and_assets(self):
        self.assertEqual(len(parse_categories(INDEX)), 3)
        html = card("101", "Ненавязчивый стук в дверь") + card("101", "Дубликат") + card("102", "Лишний", "https://bad.example/x.mp3")
        (sound,) = parse_sounds(html, BASE + "/category/zvuki-stuka-v-dver/")
        self.assertEqual(sound.title, "Ненавязчивый стук в дверь")
        self.assertEqual(sound.duration_seconds, 2)
        self.assertEqual(sound.page_url, BASE + "/zvuk/101/")
        self.assertEqual(sound.preview_url, BASE + "/mp3/01/sample.mp3")
        self.assertEqual(sound.formats, ("mp3", "wav", "ogg"))

    def test_search_orders_specific_category_and_uses_cache(self):
        http = Mock()
        hits = {
            BASE + "/category/": INDEX,
            BASE + "/category/zvuki-stuka-v-dver/": card("101", "Стук в дверь"),
            BASE + "/category/zvuk-stuka/": card("102", "Стук по дереву") + card("101", "Стук в дверь"),
        }
        http.get.side_effect = lambda url, *_a, **_kw: hits[url]
        c = Catalog(http)
        got = c.search("стук в дверь", 5)
        self.assertEqual(got["results"][0]["sound_id"], "101")
        self.assertEqual(len(got["results"]), 1)
        self.assertEqual(http.get.call_count, 3)
        c.search("стук в двери")
        self.assertEqual(http.get.call_count, 3)
        self.assertEqual(c.search("инопланетный")["results"], [])

    def test_specific_surface_beats_generic_title_and_marks_group(self):
        http = Mock()
        scoped = (card("71", "Шаги по снегу") + card("72", "Шаги в комнате")
                  + card("73", "Быстрая ходьба по бетону")
                  + '<section data-v3-group-section><h2>По бетону и асфальту<span>13 звуков</span></h2>'.encode()
                  + card("73", "Быстрая ходьба по бетону") + card("74", "Медленная ходьба")
                  + b"</section>")
        http.get.side_effect = lambda url, *_a, **_kw: INDEX if url.endswith("/category/") else scoped
        catalog = Catalog(http)
        got = catalog.search("шаги по бетону", 5)["results"]
        self.assertEqual([(x["sound_id"], x["match"]) for x in got], [("73", "title"), ("74", "context")])
        self.assertEqual(got[1]["context_terms"], ["бетону"])
        self.assertEqual(got[1]["group_title"], "По бетону и асфальту")
        rough = catalog.search("шаги по мху", 2)["results"]
        self.assertTrue(all(x["match"] == "partial" and "мху" in x["unmatched_terms"] for x in rough))

    def test_formats_follow_site_permission_and_cookie_chain(self):
        sound = parse_sounds(card("101", "Дверь"))[0]
        http = Mock()
        c = Catalog(http)
        for response in (b"<html>form</html>", b"[]", b'{"allowed":0,"reason":"limit"}'):
            with self.subTest(response=response):
                http.reset_mock()
                http.get.side_effect = None
                http.get.return_value = response
                with self.assertRaises(SiteError):
                    c.download_bytes(sound, "wav")
                self.assertEqual(http.get.call_count, 1)
        http.reset_mock()
        http.get.side_effect = [json.dumps({"allowed": 1}).encode(), b"fake bytes"]
        self.assertEqual(c.download_bytes(sound, "wav"), b"fake bytes")
        checked, fetched = [call.args[0] for call in http.get.call_args_list]
        self.assertEqual(checked, fetched + "&access_check=1")
        self.assertIn("zg_sound_limit=1", fetched)
        self.assertNotEqual(sound.preview_url, fetched)

    def test_explicit_missing_format(self):
        sound = parse_sounds(card("101", "Дверь"))[0]
        http = Mock()
        http.get.return_value = b'{"allowed":false,"reason":"unsupported_format"}'
        with self.assertRaises(MissingFormat):
            Catalog(http).download_bytes(sound, "wav")
        self.assertEqual(http.get.call_count, 1)
