# /// script
# requires-python = ">=3.11"
# dependencies = ["markdown-it-py==4.4.0"]
# ///
"""Собирает автономную страницу только из явно перечисленных документов."""
import argparse
import gzip
from datetime import date
from hashlib import blake2b
from html import escape
import os
from pathlib import Path
import re
import secrets
import tempfile
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
LABELS = {
    "ru": ("Содержание", "Печать", "Сменить тему", "Закрыть", "К тексту",
           "Документация", "мин чтения", "Источники", "Схема", "Код"),
    "en": ("Contents", "Print", "Toggle theme", "Close", "Skip to text",
           "Documentation", "min read", "Sources", "Diagram", "Code"),
}


def slug(value):
    return re.sub(r"[^\w -]", "", value.lower().strip()).replace(" ", "-") or "section"


def diagram(source, label, overview=False):
    # Директивы конфигурации и интерактивные узлы из входных данных не применяем.
    if (len(source) > 16000 or not re.match(
            r"(flowchart|graph|sequenceDiagram|erDiagram|stateDiagram-v2|gantt)\b", source.strip())
            or re.search(r"%%\s*\{|\b(click|href|callback|links?|call)\b|<\s*/?\w+\s*[^\n]*?>|https?://",
                         source, re.I)):
        return '<pre><code>' + escape(source) + '</code></pre>'
    kind = "diagram overview" if overview else "diagram"
    return (f'<figure class="{kind}"><figcaption>{escape(label)}</figcaption>'
            f'<pre class="mermaid">{escape(source)}</pre></figure>')


def safe_link(href, path, anchors):
    # Ссылки служат для переходов. Файлы по ним конвертер никогда не открывает.
    try:
        url = urlsplit(href)
        if url.scheme in ("https", "http") and url.hostname:
            return href
        if url.scheme or url.netloc or url.query:
            return None
        name = os.path.normpath(path.parent / unquote(url.path)) if url.path else str(path)
        key = (name, unquote(url.fragment))
        return "#" + anchors[key] if key in anchors else None
    except ValueError:
        return None


def render(paths, *, lang="ru", label="", subtitle="", overview="", caption=""):
    toc, printing, theme, close, skip, brand, minutes, sources, diagram_title, code = LABELS[lang]
    md = MarkdownIt("commonmark", {"html": False, "maxNesting": 40}).enable(["table", "strikethrough"])
    docs, anchors, headings = [], {}, []
    words = 0
    for i, path in enumerate(paths):
        path = Path(path).resolve()
        if path.suffix.lower() not in (".md", ".markdown") or not path.is_file():
            raise ValueError(f"Нужен файл Markdown: {path.name}")
        if (str(path), "") in anchors:
            raise ValueError(f"Повторный вход: {path.name}")
        content = path.read_text(encoding="utf-8-sig")
        words += len(content.split())
        tokens = md.parse(content)
        if not tokens or tokens[0].type != "heading_open" or tokens[0].tag != "h1":
            tokens = md.parse("# " + re.sub(r"[^\w -]", " ", path.stem) + "\n") + tokens
        docs.append((path, tokens))
        for j, t in enumerate(tokens):
            if t.type != "heading_open":
                continue
            title = "".join(c.content for c in tokens[j + 1].children
                            if c.type in ("text", "code_inline", "image")).strip()
            key = slug(title)
            base, k = key, 0
            while (str(path), key) in anchors:
                k += 1
                key = f"{base}-{k}"
            ident = f"doc{i+1}-{key}"
            if j == 0:
                anchors[str(path), ""] = ident
            anchors[str(path), key] = ident
            t.attrSet("id", ident)
            level = int(t.tag[1])
            if level <= 3:
                headings.append(f'<a href="#{ident}" class="lvl-{level}">{escape(title)}</a>')
            if i and level == 1:
                t.attrSet("class", "chapter")
            if i == 0 and j == 0:
                main_title = title or path.stem
                cover = ident

    def fence(renderer, tokens, index, options, env):
        t = tokens[index]
        if t.info.strip().lower() == "mermaid":
            return diagram(t.content, diagram_title)
        block = original_fence(tokens, index, options, env)
        if t.content.count("\n") > 30:
            return f"<details><summary>{code}</summary>{block}</details>"
        return block

    original_fence = md.renderer.rules["fence"]
    md.add_render_rule("fence", fence)
    md.add_render_rule("image", lambda self, ts, n, opts, env:
                       '<span class="image-alt">[' + escape(ts[n].content or "img") + ']</span>')
    md.add_render_rule("table_open", lambda *_: '<div class="table-wrap" tabindex="0"><table>')
    md.add_render_rule("table_close", lambda *_: '</table></div>')
    bodies = []
    for i, (path, tokens) in enumerate(docs):
        for t in tokens:
            if t.type == "inline":
                for child in t.children:
                    if child.type == "link_open":
                        dest = safe_link(child.attrGet("href"), path, anchors)
                        if dest:
                            child.attrSet("href", dest)
                            child.attrSet("rel", "noreferrer noopener")
                        else:
                            child.attrs.pop("href", None)
        if i == 0:
            cover_html = md.renderer.renderInline(tokens[1].children, md.options, {}) or escape(main_title)
        # Заголовок первой главы уже есть на обложке.
        bodies.append(md.renderer.render(tokens[3:] if i == 0 else tokens, md.options, {}))

    body = "\n".join(bodies)
    intro = diagram(overview, caption or diagram_title, overview=True) if overview else ""
    nonce = secrets.token_urlsafe(24)
    library = ""
    licenses = ["md2html · https://github.com/haidang1810/md2html",
                (ROOT / "UPSTREAM-LICENSE").read_text(), (ROOT / "LICENSE").read_text()]
    if 'class="mermaid"' in intro + body:
        bundle = gzip.decompress((ASSETS / "mermaid-11.17.2.min.js.gz").read_bytes()).decode()
        if "</script" in bundle.lower():
            raise ValueError("Проверьте границы встроенного скрипта Mermaid")
        library = f'<script nonce="{nonce}">{bundle}</script>'
        licenses.extend(["Mermaid 11.17.2", (ASSETS / "MERMAID-LICENSE").read_text()])
    # У одноимённых глав указываем папку, не раскрывая абсолютных путей.
    names = [p.name for p, _ in docs]
    names = ", ".join(f"{p.parent.name}/{p.name}" if names.count(p.name) > 1 else p.name
                      for p, _ in docs)
    values = dict(LANG=lang, NONCE=nonce, TITLE=escape(main_title), HEADING=cover_html, COVER=cover,
                  DOC_TYPE=escape(label or brand), SUBTITLE=escape(subtitle), BRAND_LABEL=brand,
                  TOC_TITLE=toc, PRINT_TOOLTIP=printing, THEME_TOOLTIP=theme,
                  SKIP_LINK_LABEL=skip, CLOSE_LABEL=close, DATE=date.today().strftime("%d.%m.%Y"),
                  READ_TIME=f"{max(1, round(words / 250))} {minutes}",
                  SOURCE_FILE=escape(paths[0].name) if len(docs) == 1 else f"Markdown × {len(docs)}",
                  FOOTER_NOTE=f"{sources} · {escape(names)}", TOC="\n".join(headings),
                  BODY=body, DIAGRAM=intro, LIBRARY=library, LICENSE="\n".join(licenses),
                  SCRIPT=(ASSETS / "reader.js").read_text())
    # Одна подстановка исключает повторную обработку фигурных скобок в документе.
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m[1]],
                  (ASSETS / "template.html").read_text())


def digest(data):
    return blake2b(data, digest_size=32).hexdigest()


def save(target, page, refresh):
    target = target.parent.resolve() / target.name
    if target.suffix.lower() != ".html" or target.is_symlink():
        raise ValueError("Выберите обычный файл .html без символической ссылки")
    # Состояние генератора хранится у пользователя, отдельно от пересылаемого HTML.
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "md2html"
    record = state / digest(os.fsencode(target))
    data = page.encode()
    state.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(data)
    try:
        if refresh and target.exists():
            if (not record.is_file() or record.is_symlink() or not target.is_file()
                    or record.read_text() != digest(target.read_bytes())):
                raise ValueError("HTML изменён вручную или создан вне скилла. Выберите новый путь.")
            os.replace(temp, target)
        else:
            os.link(temp, target)
        with tempfile.NamedTemporaryFile(dir=state, mode="w", delete=False) as stamp:
            stamp.write(digest(data))
        os.replace(stamp.name, record)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("-o", "--out", type=Path)
    parser.add_argument("--lang", choices=LABELS, default="ru")
    for option in ("label", "subtitle", "overview", "caption"):
        parser.add_argument("--" + option, default="")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    output = args.out or args.files[0].with_suffix(".html")
    try:
        page = render(args.files, lang=args.lang, label=args.label, subtitle=args.subtitle,
                      overview=args.overview, caption=args.caption)
        save(output, page, args.refresh)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(output.resolve())


if __name__ == "__main__":
    main()
