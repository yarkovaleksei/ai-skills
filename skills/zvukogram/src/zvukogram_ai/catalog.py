"""Поиск по открытым рубрикам Звукограма с ограничением числа запросов."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import asdict, dataclass
from http.cookiejar import CookieJar
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import (
    HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener,
)

from bs4 import BeautifulSoup


BASE = "https://zvukogram.com"
RIGHTS_URL = BASE + "/node/dmca/"
RIGHTS_NOTE = (
    "Звукограм не выдаёт лицензию: перед публичным или коммерческим "
    "использованием проверьте права на конкретную запись."
)
_HOSTS = {"zvukogram.com", "www.zvukogram.com"}
_CATEGORY = re.compile(r"/category/(?:[a-z0-9][a-z0-9_-]*/)?")
_DETAIL = re.compile(r"/zvuk/([1-9][0-9]{0,11})/")
_MEDIA = re.compile(r"/(?:mp3|wav|ogg)/[a-zA-Z0-9_./%-]+\.(?:mp3|wav|ogg)", re.I)
_NUM_ID = re.compile(r"[1-9][0-9]{0,11}")
MAX_HTML = 8 * 1024 * 1024
MAX_AUDIO = 24 * 1024 * 1024
SEARCH_PAGES = 4
AUDIO_FORMATS = frozenset({"mp3", "wav", "ogg"})
_STOP = frozenset({"звук", "звуки", "звука", "для", "над", "под", "в", "на", "со", "по", "и", "с", "от", "из", "у"})
_ENDINGS = ("иями", "ами", "ями", "ение", "ения", "ами", "ого", "ему", "ыми", "ими", "ий", "ый", "ая", "ое", "ую", "ов", "ев", "ей", "ам", "ям", "ах", "ях", "а", "я", "ы", "и", "е", "у", "о")


class SiteError(Exception):
    """Ошибка сервера или входных данных, которую можно показать пользователю."""


class MissingFormat(SiteError):
    """Сайт явно сообщил об отсутствии формата после проверки доступа."""


def _url(value: str, base: str = BASE) -> str:
    u = urlsplit(urljoin(base, value))
    if (u.scheme != "https" or u.netloc.lower() not in _HOSTS or u.fragment
            or ".." in u.path.split("/") or "%" in u.path
            or len(u.path) > 400):
        raise SiteError("Разрешены только публичные HTTPS-адреса Звукограма.")
    if not u.query and (_CATEGORY.fullmatch(u.path) or _DETAIL.fullmatch(u.path) or _MEDIA.fullmatch(u.path)):
        return u.geturl()
    if u.path == "/index.php":
        args = parse_qs(u.query)
        if (set(args) <= {"r", "id", "type", "zg_sound_limit", "access_check"}
                and args.get("r") == ["site/download"]
                and args.get("zg_sound_limit") == ["1"]
                and args.get("type", [None])[0] in AUDIO_FORMATS
                and _NUM_ID.fullmatch(args.get("id", [""])[0])
                and ("access_check" not in args or args["access_check"] == ["1"])
                and all(len(values) == 1 for values in args.values())):
            return u.geturl()
    raise SiteError("Этот маршрут не относится к публичному каталогу, плееру или кнопке скачивания.")


class _SafeRedirect(HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe = _url(newurl, req.full_url)
        if urlsplit(req.full_url).query:
            before, after = urlsplit(req.full_url), urlsplit(safe)
            if not (after.path == before.path and parse_qs(after.query) == parse_qs(before.query)):
                # Перенаправление не должно обходить проверку разрешения на скачивание.
                raise SiteError("Неожиданное перенаправление кнопки скачивания. Откройте страницу записи вручную.")
        return super().redirect_request(req, fp, code, msg, headers, safe)


class Http:
    def __init__(self) -> None:
        self.opener = build_opener(_SafeRedirect(), HTTPCookieProcessor(CookieJar()))
        self.last = 0.0

    def get(self, url: str, max_bytes: int, *, referer: str | None = None,
            accept: str = "*/*") -> bytes:
        url = _url(url)
        # Выдерживаем паузу между запросами, даже если клиент быстро вызывает инструменты подряд.
        elapsed = time.monotonic() - self.last
        if elapsed < 0.35:
            time.sleep(0.35 - elapsed)
        self.last = time.monotonic()
        headers = {"User-Agent": "ZvukogramAI/0.1 (local sound-effects editor assistant)",
                   "Accept": accept}
        if referer:
            headers["Referer"] = _url(referer)
        if accept == "application/json":
            headers["X-Requested-With"] = "XMLHttpRequest"
        try:
            with self.opener.open(Request(url, headers=headers), timeout=12) as res:
                _url(res.geturl())
                length = res.headers.get("Content-Length", "")
                if length.isdigit() and int(length) > max_bytes:
                    raise SiteError("Ответ сайта превышает допустимый размер.")
                expires = time.monotonic() + 25
                data = bytearray()
                while True:
                    if time.monotonic() >= expires:
                        raise SiteError("Сайт слишком долго передаёт ответ.")
                    piece = res.read(min(65536, max_bytes + 1 - len(data)))
                    if not piece:
                        return bytes(data)
                    data.extend(piece)
                    if len(data) > max_bytes:
                        raise SiteError("Ответ сайта превышает допустимый размер.")
        except HTTPError as exc:
            with exc:
                if exc.code in (401, 403, 429):
                    raise SiteError(f"Сайт отклонил запрос (HTTP {exc.code}). "
                                    "Лимиты, вход и защиту сайта MCP не обходит.") from None
                if exc.code == 404 and parse_qs(urlsplit(url).query).get("r") == ["site/download"] and accept != "application/json":
                    raise MissingFormat("Кнопка скачивания не нашла запрошенный формат (HTTP 404).") from None
                raise SiteError(f"Звукограм ответил HTTP {exc.code}.") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise SiteError(f"Не удалось получить ответ от Звукограма: {type(exc).__name__}.") from None


@dataclass(frozen=True)
class Sound:
    sound_id: str
    title: str
    page_url: str
    preview_url: str
    duration_seconds: int | None
    category_url: str | None
    source_format: str
    formats: tuple[str, ...]
    group_title: str | None = None

    def payload(self) -> dict:
        return {**asdict(self), "rights_url": RIGHTS_URL, "rights_note": RIGHTS_NOTE}


def parse_categories(html: bytes) -> list[tuple[str, str]]:
    result: dict[str, str] = {}
    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.select("a[href]"):
        target = anchor.get("href", "")
        if not isinstance(target, str) or not target.startswith("/category/"):
            continue
        try:
            full = _url(target)
        except SiteError:
            continue
        if not _CATEGORY.fullmatch(urlsplit(full).path) or urlsplit(full).path == "/category/":
            continue
        label = anchor.select_one(".lbl") or anchor
        title = label.get_text(" ", strip=True)
        if title:
            result.setdefault(full, title[:150])
    return list(result.items())


def parse_sounds(html: bytes, category_url: str | None = None) -> list[Sound]:
    soup = BeautifulSoup(html, "html.parser")
    records: dict[str, Sound] = {}
    for card in soup.select(".onetrack[data-id][data-track]"):
        sound_id = str(card.get("data-id", ""))
        header = card.select_one(".waveTitle")
        if not _NUM_ID.fullmatch(sound_id) or not header:
            continue
        title = str(header.get("data-full") or header.get_text(" ", strip=True)).strip()
        if not title:
            continue
        try:
            preview = _url(str(card.get("data-track", "")))
        except SiteError:
            continue
        path = urlsplit(preview).path
        if not _MEDIA.fullmatch(path):
            continue
        ext = path.rsplit(".", 1)[-1].lower()
        duration = str(card.get("data-duration", ""))
        # Меню форматов предлагает WAV и OGG в дополнение к MP3.
        # Это предложение сайта, а не подтверждение доступности конкретного файла.
        formats = ("mp3", "wav", "ogg") if card.select_one(".zgcat-formats-toggle") else (ext,)
        group = card.find_parent("section", attrs={"data-v3-group-section": True})
        heading = group.find("h2") if group else None
        group_title = " ".join(heading.find_all(string=True, recursive=False)).strip() if heading else None
        if group_title and group_title.casefold().startswith("лучшие"):
            group_title = None
        if sound_id not in records or (group_title and not records[sound_id].group_title):
            records[sound_id] = Sound(
                sound_id, title[:240], f"{BASE}/zvuk/{sound_id}/", preview,
                int(duration) if re.fullmatch(r"[0-9]{1,6}", duration) else None,
                category_url, ext, formats, group_title,
            )
    return list(records.values())


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-zа-я0-9]+", text.lower().replace("ё", "е")) if w not in _STOP]


def _stem(w: str) -> str:
    for suffix in _ENDINGS:
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            return w[:-len(suffix)]
    return w


def _equivalent(stem: str) -> str:
    if stem in {"шаг", "ходьб"} or stem in {"шаги", "ходьба"}:
        return "шаг"
    return stem


def _match(a: str, b: str) -> int:
    if a == b:
        return 12
    x, y = _equivalent(_stem(a)), _equivalent(_stem(b))
    if x == y:
        return 10
    if len(x) >= 3 and len(y) >= 3 and (x.startswith(y) or y.startswith(x)):
        return 5
    if len(x) >= 4 and len(y) >= 4 and x[:4] == y[:4]:
        return 3
    return 0


def _score(query: list[str], title: str, *, concise: bool = False) -> int:
    words = _words(title)
    scores = [max((_match(q, w) for w in words), default=0) for q in query]
    total = sum(scores)
    if total and all(scores):
        total += 15
    if total and query == words:
        total += 12
    if concise and total:
        total -= min(max(len(words) - len(query), 0), 5)
    return total


def _validate_id(value: str) -> str:
    if isinstance(value, str) and _NUM_ID.fullmatch(value):
        return value
    raise SiteError("Передайте цифровой sound_id из результатов поиска.")


class Catalog:
    def __init__(self, http: Http | None = None) -> None:
        self.http = http or Http()
        self.pages: OrderedDict[str, tuple[float, bytes]] = OrderedDict()

    def _page(self, url: str) -> bytes:
        cached = self.pages.get(url)
        if cached and time.monotonic() < cached[0]:
            self.pages.move_to_end(url)
            return cached[1]
        data = self.http.get(url, MAX_HTML, accept="text/html")
        self.pages[url] = (time.monotonic() + 600, data)
        if len(self.pages) > 12:
            self.pages.popitem(last=False)
        return data

    def search(self, query: str, limit: int = 8, category_url: str | None = None) -> dict:
        if not isinstance(query, str) or len(query) > 160 or not (words := _words(query)):
            raise SiteError("Введите запрос до 160 символов: например, «стук в дверь».")
        if not 1 <= limit <= 20:
            raise SiteError("Лимит результатов должен быть от 1 до 20.")
        selected: list[tuple[int, str, str]]
        if category_url:
            u = _url(category_url)
            if not _CATEGORY.fullmatch(urlsplit(u).path) or urlsplit(u).path == "/category/":
                raise SiteError("category_url должна указывать на конкретную страницу /category/…/.")
            selected = [(1, u, "")]
        else:
            index = parse_categories(self._page(BASE + "/category/"))
            if not index:
                raise SiteError("На странице каталога не нашлись категории: возможно, сайт изменил разметку.")
            selected = sorted(((_score(words, name, concise=True), url, name) for url, name in index),
                              key=lambda c: -c[0])[:SEARCH_PAGES]
            selected = [c for c in selected if c[0] > 0]
        ranked: dict[str, tuple[tuple[int, int, int], dict]] = {}
        words = list(dict.fromkeys(words))
        for category_score, url, name in selected:
            for sound in parse_sounds(self._page(url), url):
                title_words = _words(sound.title)
                group_words = _words(sound.group_title or "")
                category_words = _words(name)
                title_scores = [max((_match(q, w) for w in title_words), default=0) for q in words]
                group_scores = [max((_match(q, w) for w in group_words), default=0) for q in words]
                cat_scores = [max((_match(q, w) for w in category_words), default=0) for q in words]
                title_hits = [q for q, score in zip(words, title_scores) if score >= 5]
                context_hits = [q for q, t, g, c in zip(words, title_scores, group_scores, cat_scores)
                                if t < 5 and max(g, c) >= 5]
                missing = [q for q in words if q not in (*title_hits, *context_hits)]
                if not title_hits and not context_hits:
                    continue
                # Название группы даёт контекст, но не гарантирует материал конкретной записи.
                # Полнота совпадения запроса важнее сходства отдельных слов.
                tier = 1 if missing else 2 if context_hits else 3
                rank = (tier, -len(missing), 4 * sum(title_scores) + sum(group_scores) + category_score)
                prior = ranked.get(sound.sound_id)
                if prior is None or rank > prior[0]:
                    ranked[sound.sound_id] = (rank, {
                        **sound.payload(), "match": ("partial", "context", "title")[tier - 1],
                        "title_terms": title_hits, "context_terms": context_hits, "unmatched_terms": missing,
                    })
        rows = sorted(ranked.values(), key=lambda row: row[0], reverse=True)
        if rows and rows[0][0][0] > 1:
            rows = [row for row in rows if row[0][0] > 1]
        return {
            "query": query, "searched_categories": [{"title": name or None, "url": url} for _, url, name in selected],
            "results": [result for _, result in rows[:limit]],
            "scope": "По названиям до четырёх страниц публичного каталога, не по всей базе.",
            "rights_url": RIGHTS_URL,
        }

    def sound(self, sound_id: str) -> Sound:
        sound_id = _validate_id(sound_id)
        for sound in parse_sounds(self._page(f"{BASE}/zvuk/{sound_id}/")):
            if sound.sound_id == sound_id:
                return sound
        raise SiteError("На публичной странице не найден плеер этого звука.")

    def download_bytes(self, sound: Sound, fmt: str) -> bytes:
        if fmt not in sound.formats:
            raise MissingFormat(f"На странице звука не объявлен формат {fmt.upper()}.")
        endpoint = BASE + "/index.php?" + urlencode({
            "r": "site/download", "id": sound.sound_id, "type": fmt, "zg_sound_limit": 1,
        })
        try:
            gate = json.loads(self.http.get(endpoint + "&access_check=1", 16384,
                                            referer=sound.page_url, accept="application/json"))
        except (UnicodeError, ValueError):
            raise SiteError("Сайт не подтвердил разрешение на скачивание.") from None
        if not isinstance(gate, dict) or gate.get("allowed") not in (True, 1):
            reason = gate.get("reason") if isinstance(gate, dict) else None
            if reason in ("format_not_found", "unsupported_format"):
                raise MissingFormat("Сайт сообщил, что этот формат отсутствует.")
            raise SiteError("Звукограм не разрешил скачивание. Проверьте лимит или вход на странице звука; "
                            "MCP не использует предпрослушивание вместо скачивания.")
        return self.http.get(endpoint, MAX_AUDIO, referer=sound.page_url, accept="audio/*, application/octet-stream")
