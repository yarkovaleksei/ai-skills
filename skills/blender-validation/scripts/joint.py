"""Знаковый зазор между двумя выбранными гранями вычисленных сеток."""
from math import isfinite
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene_check


EPS = 1e-5
LABELS = {"measured": "измерено", "misaligned": "нет встречной ориентации",
          "apart": "нет перекрытия", "mismatch": "нарушение", "skipped": "пропуск"}
LIMITS = ("Проверены выбранные грани при стабильной нумерации. "
          "Знак задан нормалью первой грани. Глубина пересечения тел не измеряется.")


def patch(obj, graph, index):
    evaluated = scene_check.evaluated_object(obj, graph)
    mesh = evaluated.data
    if index >= len(mesh.polygons):
        raise ValueError(f"{obj.name} не содержит грани {index}")
    polygon = mesh.polygons[index]
    matrix = evaluated.matrix_world
    normal = (scene_check.normal_matrix(evaluated) @ polygon.normal).normalized()
    points = {i: matrix @ mesh.vertices[i].co for i in polygon.vertices}
    origin = next(iter(points.values()))
    if not normal.length or not all(isfinite(x) for p in (*points.values(), normal) for x in p):
        raise ValueError(f"Некорректная геометрия грани {index} у {obj.name}")
    if any(abs((p - origin).dot(normal)) > EPS for p in points.values()):
        raise ValueError(f"Грань {index} у {obj.name} не плоская")
    triangles = [[points[i] for i in t.vertices] for t in mesh.loop_triangles
                 if t.polygon_index == index]
    if not any((b - a).cross(c - a).length_squared for a, b, c in triangles):
        raise ValueError(f"Грань {index} у {obj.name} вырождена")
    return normal, triangles


def overlap(a, b, normal):
    # Разделяющие оси в плоскости грани. Проверка обеих троек рёбер
    # учитывает и пересечение полос без единой общей вершины.
    for triangle in (a, b):
        for i, p in enumerate(triangle):
            axis = normal.cross(p - triangle[i - 1]).normalized()
            left = [(q - p).dot(axis) for q in a]
            right = [(q - p).dot(axis) for q in b]
            if min(max(left), max(right)) - max(min(left), min(right)) <= EPS:
                return False
    return True


def observe(first, second, allowed):
    normal, a = first
    other, b = second
    row = dict(normals=[tuple(normal), tuple(other)])
    heights = [(p - a[0][0]).dot(normal) for tri in b for p in tri]
    if (normal + other).length > EPS or max(heights) - min(heights) > EPS:
        status = "misaligned"
    elif not any(overlap(u, v, normal) for u in a for v in b):
        status = "apart"
    else:
        status = "measured"
        row["gap"] = (min(heights) + max(heights)) / 2
    if allowed and (status != "measured" or not allowed[0] - EPS <= row["gap"] <= allowed[1] + EPS):
        row["reason"] = LABELS[status] if status != "measured" else "зазор вне допуска"
        status = "mismatch"
    return dict(row, status=status)


def validate(args):
    path, scene, objects, frames = scene_check.inputs(args)
    if min(args.faces) < 0:
        raise ValueError("Номера граней начинаются с нуля")
    options = ["--faces", *map(str, args.faces)]
    if args.allow:
        low, high = args.allow
        if not (isfinite(low) and isfinite(high) and low <= high):
            raise ValueError("Нужны конечные границы зазора по возрастанию")
        options.extend(["--allow", str(low), str(high)])

    def sample(graph):
        a, b = (patch(obj, graph, index) for obj, index in zip(objects, args.faces))
        return observe(a, b, args.allow)

    rows = scene_check.measure_frames(scene, frames, sample)
    report = scene_check.report(args, __file__, path, scene, frames, rows, LIMITS, options)
    report.update(faces=args.faces, allow=args.allow, epsilon=EPS)
    scene_check.set_violations(report, "mismatch" if args.allow else None)
    return report


def display(report):
    scene_check.pair_header(report)
    print("Грани", *report["faces"], f"· допуск {EPS:g} BU")
    for row in report["results"]:
        gap = ""
        if "gap" in row:
            gap = "≈ 0 BU" if abs(row["gap"]) <= EPS else f"{row['gap']:+.7g} BU"
        print(row["frame"], LABELS[row["status"]], gap, row.get("reason", ""))
    scene_check.summary(report, LABELS)


if __name__ == "__main__":
    parser = scene_check.parser_for(__file__, 2)
    parser.add_argument("--faces", nargs=2, type=int, required=True, help="индексы граней с нуля")
    parser.add_argument("--allow", nargs=2, type=float, metavar=("МИН", "МАКС"), help="допустимый стык в BU")
    scene_check.run(parser, validate, display)
