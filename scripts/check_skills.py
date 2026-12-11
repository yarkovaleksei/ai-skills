# /// script
# requires-python = ">=3.11"
# dependencies = ["PyYAML>=6,<7"]
# ///
"""Проверка структуры скиллов и локальных Markdown-ссылок перед публикацией."""

from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

import yaml


ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\[[^\]\n]*\]\(([^\s)]+)\)")
LOCAL_HOME = re.compile(r"/(?:home|Users)/[\w.-]+/|[A-Za-z]:\\Users\\[^\\\s]+\\")


def check(root: Path) -> list[str]:
    """Проверяем публикуемые файлы; игнорируем локальные окружения по правилам Git."""
    errors = []
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root, check=True, capture_output=True,
    )
    files = [root / name.decode() for name in result.stdout.split(b"\0") if name]
    skills = root / "skills"
    folders = sorted(path for path in skills.iterdir() if path.is_dir()) if skills.is_dir() else []
    if not folders:
        errors.append("В skills/ нет скиллов.")
    for folder in folders:
        entry = folder / "SKILL.md"
        label = entry.relative_to(root)
        if not entry.is_file():
            errors.append(f"{label}: нет точки входа.")
            continue
        text = entry.read_text(encoding="utf-8")
        match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", text, re.S)
        try:
            metadata = yaml.safe_load(match[1]) if match else None
        except yaml.YAMLError:
            metadata = None
        if not isinstance(metadata, dict):
            errors.append(f"{label}: нужен корректный YAML frontmatter.")
            continue
        name, description = metadata.get("name"), metadata.get("description")
        if (not isinstance(name, str) or name != folder.name or len(name) > 64
                or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)):
            errors.append(f"{label}: name должен совпадать с именем папки и иметь формат skill-name.")
        if not isinstance(description, str) or not description.strip() or len(description) > 1024:
            errors.append(f"{label}: description должен содержать от 1 до 1024 символов.")
        if not (folder / "README.md").is_file():
            errors.append(f"{folder.relative_to(root)}: нет README с установкой и зависимостями.")

    for path in files:
        label = path.relative_to(root)
        if path.is_symlink():
            errors.append(f"{label}: символическая ссылка может сломать выборочную установку.")
            continue
        if path.suffix != ".md":
            continue
        text = path.read_text(encoding="utf-8")
        if LOCAL_HOME.search(text):
            errors.append(f"{label}: найден абсолютный путь к пользовательскому каталогу.")
        # У скилла своя граница переносимости: ссылка в соседнюю папку сломается после установки.
        boundary = skills / label.parts[1] if label.parts[0] == "skills" else root
        for target in LINK.findall(text):
            link = urlsplit(target.strip("<>"))
            if link.scheme or link.netloc or not link.path:
                continue
            destination = (path.parent / unquote(link.path)).resolve()
            if not destination.is_relative_to(boundary.resolve()):
                errors.append(f"{label}: ссылка выходит за границы набора или скилла: {target}")
            elif not destination.exists():
                errors.append(f"{label}: отсутствует цель ссылки: {target}")
    return errors


def main() -> int:
    errors = check(ROOT)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("Структура скиллов, метаданные, переносимость и локальные ссылки: OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
