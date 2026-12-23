"""Подготовка автономных иллюстраций только из узлов image в Markdown."""
import base64
from http.client import HTTPConnection, HTTPException
from io import BytesIO
from ipaddress import ip_address
from pathlib import Path
import re
import socket
import ssl
import sys
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

from defusedxml.ElementTree import fromstring
from PIL import Image, ImageOps

FILE_LIMIT = 16 * 1024 * 1024
TOTAL_LIMIT = 64 * 1024 * 1024


class Skipped(ValueError):
    """Сообщение без путей, параметров адреса и данных из ответа сервера."""


def read_limited(stream):
    data = stream.read(FILE_LIMIT + 1)
    if len(data) > FILE_LIMIT:
        raise Skipped("размер превышает 16 МиБ")
    return data


def public_address(host, port):
    addresses = []
    for _, _, _, _, addr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ip_address(addr[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise Skipped("разрешены только публичные адреса")
        addresses.append(ip)
    # Предпочитаем IPv4, в том числе в окружениях без маршрута IPv6.
    return str(min(addresses, key=lambda a: a.version))


def download(url):
    for _ in range(5):
        parts = urlsplit(url)
        port = {"https": 443, "http": 80}.get(parts.scheme)
        host = parts.hostname
        if (not port or not host or parts.username is not None or "%" in host
                or parts.port not in (port, None) or "\\" in parts.netloc):
            raise Skipped("нужен публичный HTTP(S) без авторизации на стандартном порту")
        # После проверки подключаемся к этому же IP без повторного разрешения
        # имени. Для сертификата и Host сохраняем исходное имя сервера.
        address = public_address(host, port)
        conn = HTTPConnection(host, port, timeout=10)
        try:
            conn.sock = socket.create_connection((address, port), timeout=10)
            if parts.scheme == "https":
                conn.sock = ssl.create_default_context().wrap_socket(conn.sock, server_hostname=host)
            target = parts.path or "/"
            if parts.query:
                target += "?" + parts.query
            conn.request("GET", target, headers={"Accept": "image/*", "User-Agent": "md2html"})
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                    url = urljoin(url, response.getheader("Location"))
                    continue
                if response.status != 200:
                    raise Skipped(f"сервер вернул HTTP {response.status}")
                return read_limited(response)
        finally:
            conn.close()
    raise Skipped("слишком много перенаправлений")


def static_svg(data):
    # В документ попадают только статические примитивы. Отказываемся от
    # внешних ресурсов, стилей и скриптов, даже если браузер их не исполняет.
    ns = "http://www.w3.org/2000/svg"
    root = fromstring(data, forbid_dtd=True)
    if root.tag != f"{{{ns}}}svg":
        raise Skipped("ожидалось изображение")
    tags = set("svg g title desc path circle ellipse rect line polyline polygon text tspan defs "
               "linearGradient radialGradient stop clipPath mask marker".split())
    for item in root.iter():
        if item.tag.removeprefix(f"{{{ns}}}") not in tags:
            raise Skipped("неподдерживаемый элемент SVG")
        for key, value in item.attrib.items():
            name = key.split("}")[-1].lower()
            if (name.startswith("on") or name in ("style", "href", "src", "base")
                    or "\\" in value or "/*" in value
                    or ("url" in value.lower() and not re.fullmatch(r"url\(#[\w.-]+\)", value))):
                raise Skipped("неподдерживаемый атрибут SVG")
    ElementTree.register_namespace("", ns)
    return "image/svg+xml", ElementTree.tostring(root, encoding="utf-8")


def encode_image(data, max_side):
    if data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):
        return static_svg(data)
    # Декодирование и повторная запись не переносят EXIF и произвольные
    # данные, дописанные после изображения, в пересылаемый HTML.
    formats = ("PNG", "JPEG", "WEBP", "GIF")
    with Image.open(BytesIO(data), formats=formats) as image:
        if image.width * image.height > 32_000_000 or getattr(image, "is_animated", False):
            raise Skipped("поддерживаются статические иллюстрации до 32 Мп")
        fmt = image.format
        image.load()
        image = ImageOps.exif_transpose(image)
        alpha = "A" in image.getbands() or "transparency" in image.info
        image = image.convert("RGBA" if alpha else "RGB")
        image.info.clear()
        if max_side:
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        out = BytesIO()
        if max_side or fmt in ("JPEG", "WEBP"):
            image.save(out, "WEBP", quality=92, lossless=not max_side)
            return "image/webp", out.getvalue()
        image.save(out, "PNG")
        return "image/png", out.getvalue()


class Illustrations:
    def __init__(self, mode, roots, max_side):
        self.mode = mode
        self.roots = [Path(p).resolve() for p in roots]
        self.max_side = max_side
        self.remaining = TOTAL_LIMIT
        self.cache = {}
        self.number = 0

    def get(self, src, document):
        self.number += 1
        if self.mode == "off":
            return None
        try:
            url = urlsplit(src)
            if url.scheme in ("http", "https"):
                if self.mode != "all":
                    raise Skipped("загрузка из сети отключена")
                key = src
            else:
                path = Path(unquote(url.path))
                if url.scheme or url.netloc or path.is_absolute():
                    raise Skipped("нужен относительный путь")
                key = (document.parent / path).resolve()
                if not any(key.is_relative_to(r) for r in (document.parent, *self.roots)):
                    raise Skipped("путь за границей разрешённых каталогов")
            if key in self.cache:
                size, uri = self.cache[key]
            else:
                if isinstance(key, Path):
                    if not key.is_file():
                        raise Skipped("файл не найден")
                    with key.open("rb") as stream:
                        data = read_limited(stream)
                else:
                    data = download(key)
                mime, image = encode_image(data, self.max_side)
                size = len(image)
                uri = None
            if size > self.remaining:
                raise Skipped("превышен общий лимит иллюстраций 64 МиБ")
            if uri is None:
                uri = f"data:{mime};base64," + base64.b64encode(image).decode()
                self.cache[key] = (size, uri)
            self.remaining -= size
            return uri
        except Skipped as exc:
            reason = str(exc)
        except (OSError, ValueError, RuntimeError, HTTPException, ElementTree.ParseError,
                Image.DecompressionBombError, SyntaxError):
            reason = "не удалось получить или распознать изображение"
        print(f"Иллюстрация {self.number} пропущена — {reason}.", file=sys.stderr)
        return None
