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


def crossings(edge_points, face):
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
            yield p


def region(surface, triangle, point, obj):
    index = min(surface.faces[triangle], key=lambda i: (surface.points[i] - point).length_squared)
    weights = obj.data.vertices[index].groups
    best = max(weights, key=lambda g: g.weight, default=None)
    return obj.vertex_groups[best.group].name if best and best.weight > 0 else None


def observe(first, second, detailed=None):
    # Две ориентации нужны даже при единственной паре кандидатов BVH.
    candidates = first.tree.overlap(second.tree)
    hit = None
    groups = {}
    for i, j in sorted(candidates):
        a, b = first.triangle(i), second.triangle(j)
        for edges, face, source, target, u, v in (
            (a, b, first, second, i, j), (b, a, second, first, j, i)
        ):
            for point in crossings(edges, face):
                if hit is None:
                    hit = dict(status="crossing", point_world=tuple(point),
                               edge_object=source.name, edge_triangle=u,
                               face_object=target.name, face_triangle=v)
                if detailed is None:
                    return hit
                # Область определяет первая сетка из команды при обоих направлениях прохода.
                surface, index = (first, i) if first.name == detailed.name else (second, j)
                group = region(surface, index, point, detailed)
                groups.setdefault(group, dict(group=group, point_world=tuple(point)))
    if hit:
        return dict(hit, regions=list(groups.values()))

    # Разделение проекций доказывает зазор. Близость вершины даёт лишь
    # верхнюю оценку расстояния, а свободные вершины не принадлежат поверхности.
    for axis, label in enumerate("XYZ"):
        a = [p[axis] for p in first.points]
        b = [p[axis] for p in second.points]
        gap = max(min(a) - max(b), min(b) - max(a))
        if gap > EPS:
            return dict(status="not_found", gap_axis=label, gap_lower_bound=gap)
    if any(distance is not None for distance in distances(first, second, EPS)):
        return dict(status="possible_touch")
    return dict(status="uncertain" if candidates else "not_found")


def distances(first, second, *limit):
    for source, target in ((first, second), (second, first)):
        for index in {i for face in source.faces for i in face}:
            yield target.tree.find_nearest(source.points[index], *limit)[3]


def measure(scene, objects, frames, details=False, *, cuts=None):
    # Канонический порядок делает выбор примера независимым от порядка аргументов.
    ordered = sorted(objects, key=lambda obj: obj.name)

    def sample(graph):
        a, b = (Surface(obj, graph) for obj in ordered)
        body = scene_check.evaluated_object(objects[0], graph) if details else None
        row = observe(a, b, body)
        if details and row["status"] != "crossing":
            # Минимум на рёбрах может быть меньше любой из этих проб.
            row["distance_upper_bound"] = min(distances(a, b))
        return row

    if cuts is not None:
        return scene_check.measure_shots(scene, frames, sample, cuts)
    return scene_check.measure_frames(scene, frames, sample)


def validate(args):
    path, scene, objects, frames = scene_check.inputs(args)
    rows = measure(scene, objects, frames, args.details)
    options = ["--forbid-crossing"] if args.forbid_crossing else []
    if args.details:
        options.append("--details")
    report = scene_check.report(args, __file__, path, scene, frames, rows, LIMITS, options)
    report.update(epsilon=EPS, forbid_crossing=args.forbid_crossing)
    if args.details:
        report["region_object"] = args.names[0]
        report["limitations"] += (" Группы ближайших вершин дают ориентир. "
                                  "Расстояние по вершинам — верхняя оценка минимума.")
    scene_check.set_violations(report, "crossing" if args.forbid_crossing else None)
    return report


def description(row):
    detail = row.get("reason", "")
    if "point_world" in row:
        detail = "XYZ " + ", ".join(f"{x:.7g}" for x in row["point_world"]) + " BU"
    if "gap_axis" in row:
        detail = f"зазор по {row['gap_axis']} ≥ {row['gap_lower_bound']:.7g} BU"
    if "regions" in row:
        detail += " · группы " + ", ".join(r["group"] or "?" for r in row["regions"])
    if "distance_upper_bound" in row:
        detail += f" · расстояние ≤ {row['distance_upper_bound']:.7g} BU"
    return detail


def display(report):
    scene_check.pair_header(report)
    print(f"Допуск {EPS:g} BU")
    for row in report["results"]:
        print(row["frame"], LABELS[row["status"]], description(row))
    if report["forbid_crossing"]:
        print("Нарушений запрета пересечения на проверенных кадрах —", report["violations"])
    scene_check.summary(report, LABELS)


def main():
    parser = scene_check.parser_for(__file__, 2)
    parser.add_argument("--details", action="store_true", help="группы первой сетки или оценка расстояния")
    parser.add_argument("--forbid-crossing", action="store_true", help="считать пересечение нарушением")
    scene_check.run(parser, validate, display)


if __name__ == "__main__":
    main()
