"""Начало нового клипа. Отправная точка для следующей сессии хранится в проекте."""
from pathlib import Path
import argparse

PLAN = """# {title} · план клипа

Цель и ограничения — уточнить по заданию автора.
Исходники и мастер — указать пути относительно папки клипа.

- [ ] 1. Сверить песню, мастер, замысел и формат показа. Записать ограничения.
- [ ] 2. Выбрать стиль и проверить узнаваемость героев на ключевом рисунке.
- [ ] 3. Разметить музыку и планы. Определить повторно используемые рисунки.
- [ ] 4. Проверить сложное действие под музыку. Зафиксировать принятые опоры.
- [ ] 5. Подготовить недостающие слои и собрать сцены по монтажному листу.
- [ ] 6. Просмотреть черновик, проверить склейки и связанные планы после правок.
- [ ] 7. Сравнить контрольные кадры, собрать и проверить согласованный выпуск.

## Сборка

Записать рабочую команду, параметры и зависимости по мере выбора.
"""
START = """{title}
Шаг 1 · Сверить задачу и исходники по plan.md.
Принято — пока нет решений.
Проверено — создана структура проекта.
Дальше — уточнить план по песне и заданию автора.
"""
INVENTORY = """# Персонажи, позы и слои

| ID | Герой или предмет | Планы | Ракурс и действие | Что есть | Что подготовить | Файл |
|---|---|---|---|---|---|---|
"""


def init(root, title, inventory=False):
    if not title.strip() or len(title.strip().splitlines()) != 1:
        raise ValueError("Нужно название в одну строку")
    if root.is_symlink() or (root.exists() and (not root.is_dir() or any(root.iterdir()))):
        raise ValueError("Для нового клипа нужна пустая папка. Существующий проект продолжайте по START.txt")
    root.mkdir(parents=True, exist_ok=True)
    for name in ("risunki/listy", "risunki/pozy", "risunki/sloi", "src", "proby", "cache", "docs"):
        (root / name).mkdir(parents=True)
    files = {"plan.md": PLAN, "START.txt": START,
             ".gitignore": "/cache/\n/proby/\n/final/\n"}
    if inventory:
        files["docs/grafika.md"] = INVENTORY
    for name, template in files.items():
        with (root / name).open("x", encoding="utf-8") as file:
            file.write(template.format(title=title.strip()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Новая папка клипа, обычно klip")
    parser.add_argument("title", help="Название клипа")
    parser.add_argument("--inventory", action="store_true", help="Добавить ведомость рисунков")
    args = parser.parse_args()
    try:
        init(args.root, args.title, args.inventory)
        start = args.root.resolve() / "START.txt"
        workspace = next((p for p in start.parents if (p/".git").exists()), None)
        if workspace:
            start = start.relative_to(workspace)
        elif not args.root.is_absolute():
            start = args.root / "START.txt"
        print(f"$illustrated-clip Прочитай {start} и продолжай.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
