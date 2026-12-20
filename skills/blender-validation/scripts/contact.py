"""Покадровая проверка двух поверхностей без рендера и сохранения сцены."""
import argparse
from collections import Counter
import json
from math import isfinite
from pathlib import Path
import shlex
import sys

import bpy
from mathutils.bvhtree import BVHTree


EPS = 1e-5
LABELS = {
    "crossing": "пересечение",
    "possible_touch": "возможное касание",
    "uncertain": "неясно",
    "not_found": "пересечение не найдено",
    "skipped": "пропуск",
}
LIMITS = (
    "Проверены поверхности в графе зависимостей вьюпорта на целых кадрах. "
    "Видимость, вложенность и глубина проникновения не определяются. "
    "Касания, совпадения границ и малые углы требуют осмотра."
)


class Surface:
    def __init__(self, obj, graph):
        evaluated = obj.evaluated_get(graph)
        if not evaluated.is_evaluated or obj.name not in graph.objects:
            raise ValueError(f"{obj.name} отсутствует в вычисленном слое")
        data = evaluated.data
        matrix = evaluated.matrix_world
        self.name = obj.name
        self.points = [matrix @ vertex.co for vertex in data.vertices]
        if not all(isfinite(x) for point in self.points for x in point):
            raise ValueError(f"{obj.name} содержит некорректные координаты")
        self.faces = [tuple(face.vertices) for face in data.loop_triangles]
        # При нулевом масштабе топология остаётся, но измерять уже нечего.
        if not any((self.points[j] - self.points[i]).cross(
                self.points[k] - self.points[i]).length_squared for i, j, k in self.faces):
            raise ValueError(f"{obj.name} не содержит треугольников ненулевой площади")
        self.tree = BVHTree.FromPolygons(self.points, self.faces, all_triangles=True)

    def triangle(self, index):
        return [self.points[i] for i in self.faces[index]]


def crossing(edge_points, face):
    """Исключаем концы рёбер и полосу шириной EPS вдоль сторон треугольника."""
    a, b, c = face
    normal = (b - a).cross(c - a).normalized()
    heights = [(p - a).dot(normal) for p in edge_points]
    for i, height in enumerate(heights):
        previous = heights[i - 1]
        if abs(previous) <= EPS or abs(height) <= EPS or previous * height >= 0:
            continue
        p = edge_points[i - 1].lerp(edge_points[i], previous / (previous - height))
        for j, vertex in enumerate(face):
            inward = normal.cross(vertex - face[j - 1]).normalized()
            if (p - vertex).dot(inward) <= EPS:
                break
        else:
            return tuple(p)


def observe(first, second):
    # Две ориентации нужны даже при единственной паре кандидатов BVH.
    candidates = first.tree.overlap(second.tree)
    for i, j in sorted(candidates):
        a, b = first.triangle(i), second.triangle(j)
        for edges, face, source, target, u, v in (
            (a, b, first, second, i, j), (b, a, second, first, j, i)
        ):
            point = crossing(edges, face)
            if point is not None:
                return dict(status="crossing", point_world=point,
                            edge_object=source.name, edge_triangle=u,
                            face_object=target.name, face_triangle=v)

    # Разделение проекций доказывает зазор. Близость вершины даёт лишь
    # верхнюю оценку расстояния, а свободные вершины не принадлежат поверхности.
    for axis, label in enumerate("XYZ"):
        a = [p[axis] for p in first.points]
        b = [p[axis] for p in second.points]
        gap = max(min(a) - max(b), min(b) - max(a))
        if gap > EPS:
            return dict(status="not_found", gap_axis=label, gap_lower_bound=gap)
    for source, target in ((first, second), (second, first)):
        for index in {i for face in source.faces for i in face}:
            if target.tree.find_nearest(source.points[index], EPS)[0] is not None:
                return dict(status="possible_touch")
    return dict(status="uncertain" if candidates else "not_found")


def measure(scene, objects, frames):
    # Канонический порядок делает выбор примера независимым от порядка аргументов.
    ordered = sorted(objects, key=lambda obj: obj.name)
    results = []
    for frame in frames:
        try:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            result = observe(*(Surface(obj, graph) for obj in ordered))
        except (ValueError, RuntimeError) as error:
            result = dict(status="skipped", reason=str(error))
        results.append(dict(frame=frame, **result))
    return results


def validate(args):
    path = args.file.resolve(strict=True)
    if path.suffix.lower() != ".blend" or not path.is_file():
        raise ValueError("Нужен сохранённый файл .blend")
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False):
        raise ValueError(f"Не удалось открыть {path}")
    scene = bpy.context.scene
    left, sep, right = args.frames.partition("-")
    if not left.isdecimal() or (sep and not right.isdecimal()):
        raise ValueError("Задайте кадр или диапазон вида 0-12")
    start, end = int(left), int(right if sep else left)
    if not scene.frame_start <= start <= end <= scene.frame_end:
        raise ValueError(f"Допустимые кадры {scene.frame_start}–{scene.frame_end} по возрастанию")
    if args.names[0] == args.names[1]:
        raise ValueError("Нужны два разных объекта")
    objects = []
    for name in args.names:
        obj = scene.objects.get(name)
        if obj is None:
            raise ValueError(f"В сцене нет объекта {name!r}")
        if obj.type != "MESH":
            raise ValueError(f"{name!r} имеет тип {obj.type}, требуется MESH")
        objects.append(obj)

    frames = range(start, end + 1)
    rows = measure(scene, objects, frames)
    counts = Counter(row["status"] for row in rows)
    violations = counts["crossing"] if args.forbid_crossing else None
    code = 3 if counts["skipped"] else 4 if violations else 0
    command = ["blender", "-b", "--factory-startup", "--disable-autoexec",
               "--python-exit-code", "2", "-P", str(Path(__file__).resolve()),
               "--", str(path), args.frames, *args.names]
    if args.forbid_crossing:
        command.append("--forbid-crossing")
    return dict(file=str(path), scene=scene.name, blender=bpy.app.version_string,
                objects=args.names, units="BU", unit_system=scene.unit_settings.system,
                scale_length=scene.unit_settings.scale_length, epsilon=EPS,
                start=start, end=end, requested=len(frames), checked=len(frames) - counts["skipped"],
                counts=counts, forbid_crossing=args.forbid_crossing, violations=violations,
                results=rows, limitations=LIMITS, repeat=shlex.join(command), exit_code=code)


def display(report):
    print(f"Blender {report['blender']} · {report['file']} · {report['scene']}")
    print(" ↔ ".join(report["objects"]), f"· допуск {EPS:g} BU")
    for row in report["results"]:
        detail = row.get("reason", "")
        if "point_world" in row:
            detail = "XYZ " + ", ".join(f"{x:.7g}" for x in row["point_world"]) + " BU"
        if "gap_axis" in row:
            detail = f"зазор по {row['gap_axis']} ≥ {row['gap_lower_bound']:.7g} BU"
        print(row["frame"], LABELS[row["status"]], detail)
    print(f"Кадры {report['start']}–{report['end']} · проверено {report['checked']}/{report['requested']}")
    print(", ".join(f"{LABELS[key]} — {n}" for key, n in report["counts"].items()))
    if report["forbid_crossing"]:
        print("Нарушений запрета пересечения на проверенных кадрах —", report["violations"])
    print(LIMITS)
    print("Повтор:", report["repeat"])


def main():
    parser = argparse.ArgumentParser(prog="contact.py")
    parser.add_argument("file", type=Path)
    parser.add_argument("frames", help="кадр или диапазон включительно")
    parser.add_argument("names", nargs=2, help="имена объектов MESH")
    parser.add_argument("--forbid-crossing", action="store_true", help="считать пересечение нарушением")
    parser.add_argument("--json", type=Path, help="новый файл отчёта")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    try:
        report = validate(args)
        display(report)
        if args.json:
            with args.json.open("x", encoding="utf-8") as output:
                json.dump(report, output, ensure_ascii=False, indent=2, allow_nan=False)
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    if report["exit_code"]:
        sys.exit(report["exit_code"])


if __name__ == "__main__":
    main()
