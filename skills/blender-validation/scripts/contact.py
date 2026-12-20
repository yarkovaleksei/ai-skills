"""Покадровая проверка двух поверхностей без рендера и сохранения сцены."""
from pathlib import Path
import sys

from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene_check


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
        self.name = obj.name
        self.points, self.faces = scene_check.world_mesh(obj, graph)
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
    return scene_check.measure_frames(
        scene, frames, lambda graph: observe(*(Surface(obj, graph) for obj in ordered))
    )


def validate(args):
    path, scene, objects, frames = scene_check.inputs(args)
    rows = measure(scene, objects, frames)
    options = ["--forbid-crossing"] if args.forbid_crossing else []
    report = scene_check.report(args, __file__, path, scene, frames, rows, LIMITS, options)
    violations = report["counts"]["crossing"] if args.forbid_crossing else None
    report.update(epsilon=EPS, forbid_crossing=args.forbid_crossing, violations=violations)
    if violations and not report["exit_code"]:
        report["exit_code"] = 4
    return report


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
    if report["forbid_crossing"]:
        print("Нарушений запрета пересечения на проверенных кадрах —", report["violations"])
    scene_check.summary(report, LABELS)


def main():
    parser = scene_check.parser_for(__file__, 2)
    parser.add_argument("--forbid-crossing", action="store_true", help="считать пересечение нарушением")
    scene_check.run(parser, validate, display)


if __name__ == "__main__":
    main()
