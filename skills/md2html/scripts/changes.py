"""Сравнение текста двух выпусков без хранения копии исходного Markdown."""
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from html import escape
from html.parser import HTMLParser


@dataclass
class Section:
    anchor: str
    path: str
    lines: list[str] = field(default_factory=list)


class Article(HTMLParser):
    """Читаем только оглавление и статью, исключая интерфейс, дату и прошлый отчёт."""

    def __init__(self, page):
        super().__init__()
        self.toc = {}
        self.sections = {}
        self.part = None
        self.source = None
        self.parents = []
        self.line = []
        self.pre = False
        self.callout = False
        self.feed(page.partition("</main>")[0])
        self.flush()
        if not self.sections or len(self.sections) != len(self.toc):
            raise ValueError("Не удалось сопоставить разделы предыдущего HTML с оглавлением")

    def flush(self):
        if self.part:
            text = "".join(self.line)
            if self.pre:
                self.part.lines.extend(text.splitlines())
            elif text.strip():
                self.part.lines.append(" ".join(text.split()).removesuffix(" │"))
        self.line.clear()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        ident = attrs.get("id")
        if tag == "a" and attrs.get("class", "").startswith("lvl-"):
            if "data-source" in attrs:
                self.source = attrs["data-source"]
            if not self.source:
                raise ValueError("Предыдущий HTML не содержит идентификаторов глав для сравнения")
            anchor = attrs["href"][1:]
            # Номер файла меняется при вставке новой главы.
            key = self.source, anchor.partition("-")[2]
            # Как в оглавлении, вложенные главы идут перед уровнями h2 и h3.
            level = int(attrs["data-depth"]) if "data-depth" in attrs else int(attrs["class"][-1]) + 3
            self.toc[anchor] = (key, level)
        if ident in self.toc:
            self.flush()
            key, level = self.toc[ident]
            while self.parents and self.parents[-1][0] >= level:
                self.parents.pop()
            path = " › ".join(title for _, title in self.parents)
            self.part = Section(ident, path)
            self.sections[key] = self.part
            self.level = level
        if tag == "h1" and attrs.get("class") == "doc-title":
            self.line.clear()  # Тип документа на обложке не входит в заголовок.
        if attrs.get("class") == "callout-title":
            self.callout = True
        if tag == "footer" or attrs.get("class") == "doc-meta":
            self.flush()
            self.part = None
        if tag == "pre":
            self.flush()
            self.pre = True
        if tag == "input" and attrs.get("type") == "checkbox":
            self.line.append("[x] " if "checked" in attrs else "[ ] ")
        if tag == "br":
            self.line.append(" ")

    def handle_data(self, data):
        if self.part:
            self.line.append(data)

    def handle_endtag(self, tag):
        if tag == "header" and self.sections:
            self.part = next(iter(self.sections.values()))
        if not self.part:
            return
        if tag in ("h1", "h2", "h3"):
            title = " ".join("".join(self.line).split())
            self.parents.append((self.level, title))
            self.part.path = " › ".join(x for _, x in self.parents)
            self.line.clear()
        elif tag in ("p", "li", "tr", "h4", "h5", "h6", "pre", "figcaption", "summary", "div"):
            self.flush()
            self.pre = False
        elif tag in ("td", "th"):
            self.line.append(" │ ")
        elif tag == "strong" and self.callout:
            self.callout = False
            self.line.append(" — ")


def comparison(old, new):
    before = Article(old).sections
    after = Article(new).sections
    rows = []
    for key in [*after, *(k for k in before if k not in after)]:
        previous, current = before.get(key), after.get(key)
        section = current or previous
        left = previous.lines if previous else []
        right = current.lines if current else []
        kind = "added" if not previous else "removed" if not current else "changed"
        if previous and current and left == right and previous.path == current.path:
            continue
        target = f' data-target="{escape(current.anchor)}"' if current else ""
        parts = [f'<details class="{kind}"{target}><summary>{escape(section.path)}</summary>']
        if previous and current and previous.path != current.path:
            parts.extend([f"<del>{escape(previous.path)}</del>", f"<ins>{escape(current.path)}</ins>"])
        for op, a, b, c, d in SequenceMatcher(None, left, right).get_opcodes():
            if op != "equal":
                parts.extend(f"<del>{escape(line)}</del>" for line in left[a:b])
                parts.extend(f"<ins>{escape(line)}</ins>" for line in right[c:d])
        parts.append("</details>")
        rows.extend(parts)
    return '<template id="changes">' + "".join(rows) + "</template>"
