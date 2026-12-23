"""Чтение параметров сборки из md2html.yaml."""
from pathlib import PureWindowsPath

import yaml


class PlanLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        # Иначе повторный ключ chapters молча заменит весь предыдущий список.
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError(f"Повторный ключ в YAML, блок со строки {node.start_mark.line + 1}")
        return result


def fields(value, name, allowed):
    if not isinstance(value, dict):
        raise ValueError(f"{name} должен быть набором полей")
    for key in value:
        if key not in allowed:
            raise ValueError(f"Неизвестное поле {name}.{key}")
    return value


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} должен быть непустой строкой")
    return value


def load_config(path):
    try:
        data = yaml.load(path.read_text(encoding="utf-8-sig"), Loader=PlanLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        line = f", строка {mark.line + 1}" if mark else ""
        raise ValueError(f"Ошибка YAML в {path.name}{line}") from exc

    fields(data, path.name, {"output", "lang", "label", "subtitle", "overview", "chapters"})
    options = {k: text(data[k], k) for k in ("lang", "label", "subtitle") if k in data}
    if "overview" in data:
        overview = fields(data["overview"], "overview", {"mermaid", "caption"})
        options["overview"] = text(overview.get("mermaid"), "overview.mermaid").rstrip("\n")
        if "caption" in overview:
            options["caption"] = text(overview["caption"], "overview.caption")

    def relative(value, name):
        value = text(value, name)
        if PureWindowsPath(value).anchor:
            raise ValueError(f"{name} должен быть относительным путём")
        # Конечную ссылку результата проверяет save. Нельзя разрешать её здесь.
        return path.parent / value

    files, levels = [], []

    def chapters(items, level, name):
        if not isinstance(items, list) or not items:
            raise ValueError(f"{name} должен быть непустым списком")
        if level > 3:
            raise ValueError("Поддерживаются только три уровня глав")
        for i, item in enumerate(items):
            field = f"{name}[{i}]"
            chapter = {"file": item} if isinstance(item, str) else fields(item, field, {"file", "children"})
            files.append(relative(chapter.get("file"), field + ".file"))
            levels.append(str(level))
            if "children" in chapter:
                chapters(chapter["children"], level + 1, field + ".children")

    chapters(data.get("chapters"), 1, "chapters")
    options["chapter_levels"] = ",".join(levels)
    return files, relative(data.get("output", "index.html"), "output"), options
