"""Проверка состава по прямым связям родителя и деталей в активной сцене."""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene_check


LABELS = {"match": "состав совпал", "mismatch": "расхождение", "skipped": "пропуск"}
LIMITS = ("Проверены только имена, типы и прямые связи объектов сцены. "
          "Форма, видимость и экземпляры коллекций не проверены.")


def validate(args):
    path, scene, _, frames = scene_check.inputs(args)
    rules = {}
    options = []
    for parent, kind, name, count in args.expect:
        if parent not in scene.objects:
            raise ValueError(f"В сцене нет родителя {parent!r}")
        if kind not in {"MESH", "EMPTY"} or not name or not count.isdecimal():
            raise ValueError("Укажите MESH или EMPTY, имя детали и целое число от нуля")
        key = parent, kind, name
        if key in rules:
            raise ValueError(f"Повтор правила для {parent} и {name}")
        # При переносе между сценами Blender может добавить числовой суффикс.
        pattern = re.compile(re.escape(name) + r"(?:\.[0-9]{3,})?")
        rules[key] = pattern, int(count)
        options.extend(["--expect", parent, kind, name, count])

    # У объекта могут быть дети в других сценах файла. Учитываем только эту сцену.
    children = {parent: [] for parent, _, _ in rules}
    for obj in scene.objects:
        if obj.parent and obj.parent.name in children:
            children[obj.parent.name].append(obj)

    def observe(graph):
        parts = []
        for (parent, kind, name), (pattern, count) in rules.items():
            found = sorted(child.name for child in children[parent]
                           if child.type == kind and pattern.fullmatch(child.name))
            parts.append(dict(parent=parent, type=kind, name=name, expected=count,
                              found=found, match=len(found) == count))
        return dict(status="match" if all(p["match"] for p in parts) else "mismatch", parts=parts)

    rows = scene_check.measure_frames(scene, frames, observe)
    report = scene_check.report(args, __file__, path, scene, frames, rows, LIMITS, options)
    report["objects"] = list(children)
    scene_check.set_violations(report, "mismatch")
    return report


def display(report):
    print(f"Blender {report['blender']} · {report['file']} · {report['scene']}")
    for row in report["results"]:
        print(row["frame"], LABELS[row["status"]], row.get("reason", ""))
        for part in row.get("parts", []):
            print(" ", part["parent"], "→", part["type"], part["name"],
                  "· ожидалось", part["expected"], "· найдено", len(part["found"]),
                  ", ".join(part["found"]))
    scene_check.summary(report, LABELS)


if __name__ == "__main__":
    parser = scene_check.parser_for(__file__, 0)
    parser.add_argument("--expect", action="append", nargs=4, required=True,
                        metavar=("РОДИТЕЛЬ", "ТИП", "ДЕТАЛЬ", "КОЛИЧЕСТВО"))
    scene_check.run(parser, validate, display)
