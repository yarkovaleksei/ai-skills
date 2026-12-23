"""Оформление типовых блоков после разбора Markdown."""
from hashlib import blake2b
from html import escape
import re

from markdown_it.token import Token
from pygments import format as format_tokens
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

ALERTS = {
    "NOTE": ("Примечание", "Note", "info"),
    "TIP": ("Совет", "Tip", "tip"),
    "IMPORTANT": ("Важно", "Important", "decision"),
    "WARNING": ("Предупреждение", "Warning", "warn"),
    "CAUTION": ("Осторожно", "Caution", "danger"),
}


def highlight_code(text, language, _attrs):
    if not language:
        return ""
    try:
        lexer = get_lexer_by_name(language, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return ""
    # Некоторые лексеры преобразуют текст. Копирование должно возвращать
    # исходный код, даже если для этого придётся оставить блок без подсветки.
    tokens = list(lexer.get_tokens(text))
    if "".join(value for _, value in tokens) != text:
        return ""
    html = format_tokens(tokens, HtmlFormatter(nowrap=True, classprefix="hl-"))
    return html if text.endswith("\n") else html.removesuffix("\n")


def decorate(tokens, lang, source):
    section = ""
    counts = {}
    for i, t in enumerate(tokens):
        if t.type == "heading_open":
            section = t.attrGet("id").partition("-")[2]
        if (t.type not in ("blockquote_open", "list_item_open")
                or tokens[i + 1].type != "paragraph_open"):
            continue
        inline = tokens[i + 2]
        children = inline.children
        if not children or children[0].type != "text":
            continue
        if t.type == "blockquote_open":
            marker = re.fullmatch(r"\[!(\w+)\][ \t]*", inline.content.partition("\n")[0])
            if not marker or marker[1] not in ALERTS:
                continue
            ru, en, icon = ALERTS[marker[1]]
            label = ru if lang == "ru" else en
            t.attrSet("class", "callout " + marker[1].lower())
            # Вставляем только фиксированную подпись. Пользовательский текст
            # и вложенные ссылки по-прежнему обрабатывает штатный рендерер.
            children[0] = Token("html_inline", "", 0, content=(
                f'<strong class="callout-title"><svg class="icon" aria-hidden="true">'
                f'<use href="#i-{icon}"/></svg>{label}</strong>'))
            if len(children) > 1 and children[1].type in ("softbreak", "hardbreak"):
                children.pop(1)
        elif re.match(r"^\[[ xX]\][ \t]+", inline.content):
            first = children[0]
            checked = ' checked' if first.content[1].lower() == "x" else ""
            first.content = first.content[3:].lstrip()
            t.attrSet("class", "task")
            # Правка текста или исходной отметки сбрасывает только этот пункт.
            key = blake2b((source + section + "\n" + inline.content).encode(), digest_size=10).hexdigest()
            counts[key] = counts.get(key, 0) + 1
            label = escape("".join(c.content for c in children
                                   if c.type in ("text", "code_inline", "image")).strip())
            children.insert(0, Token("html_inline", "", 0, content=(
                f'<input type="checkbox" data-task="{key}-{counts[key]}" aria-label="{label}"{checked}>')))
