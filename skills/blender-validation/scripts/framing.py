"""Проекция одной детали в активную камеру и локальные пробы перекрытия."""
from math import isfinite
from operator import itemgetter
from pathlib import Path
import sys

from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene_check


LABELS = {
    "inside": "целиком в кадре", "partial": "частично в кадре",
    "outside": "за границами кадра", "behind": "за камерой",
    "clipped": "отсечено по глубине", "skipped": "пропуск",
}
LIMITS = (
    "Полный кадр, геометрия вьюпорта. Лучи показывают только первые попадания "
    "в отдельных точках. Материалы, отражения и размытие не проверены. "
    "Склейки без смены камеры и привязки маркера нужно указать явно."
)


def clip(polygon, axis, bound, sign):
    """Отсечение выпуклого многоугольника одной плоскостью с сохранением границы."""
    result = []
    for i, point in enumerate(polygon):
        prev = polygon[i - 1]
        a, b = prev[axis] - bound, point[axis] - bound
        if a * b < 0:
            t = a / (a - b)
            result.append(tuple(x + (y - x) * t for x, y in zip(prev, point)))
        if sign * b >= 0:
            result.append(point)
    return result


def bounds(points):
    left = bottom = float("inf")
    right = top = -float("inf")
    for x, y, _ in points:
        left, right = min(left, x), max(right, x)
        bottom, top = min(bottom, y), max(top, y)
    return left, bottom, right, top


def samples(polygons):
    # Центр габаритов может попасть в отверстие. Берём внутренние точки
    # отсечённых граней вблизи центра и четырёх краёв проекции.
    centers = [tuple(sum(axis) / len(poly) for axis in zip(*poly)) for poly in polygons]
    left, bottom, right, top = bounds(centers)
    x, y = (left + right) / 2, (bottom + top) / 2
    yield min(centers, key=lambda p: (p[0] - x)**2 + (p[1] - y)**2)
    for axis in (0, 1):
        yield min(centers, key=itemgetter(axis))
        yield max(centers, key=itemgetter(axis))


def first_hit(scene, graph, obj, cam, x, y, depth):
    matrix = cam.matrix_world.normalized()
    near, far = cam.data.clip_start, cam.data.clip_end
    perspective = cam.data.type == "PERSP"
    # На силуэте короткий луч до вычисленного центра грани может оборваться
    # раньше попадания из-за округления. Проверяем весь диапазон камеры,
    # но посторонний объект учитываем только перед выбранной точкой.
    origin = (x * near, y * near, -near) if perspective else (x, y, -near)
    direction = Vector((x, y, -1) if perspective else (0, 0, -1))
    start = matrix @ Vector(origin)
    ray = matrix.to_3x3() @ direction
    ok, location, _, _, other, _ = scene.ray_cast(
        graph, start, ray.normalized(), distance=(far - near) * ray.length)
    if ok and (other == obj or (location - start).length < (depth - near) * ray.length - 1e-5):
        return other.name


def project(scene, graph, obj, cam):
    data = cam.data
    if data.type not in {"PERSP", "ORTHO"}:
        raise ValueError(f"Проекция {data.type} не поддерживается")
    near, far = data.clip_start, data.clip_end
    if not 0 < near < far:
        raise ValueError("Некорректные плоскости отсечения")
    perspective = data.type == "PERSP"
    view = cam.matrix_world.normalized().inverted()
    # view_frame учитывает сдвиг объектива, формат кадра и пикселя.
    window = [v / -v.z if perspective else v for v in data.view_frame(scene=scene)]
    left, bottom, right, top = bounds(window)
    width, height = right - left, top - bottom
    if not (width > 0 and height > 0):
        raise ValueError("Вырожденное окно камеры")

    world, faces = scene_check.world_mesh(obj, graph)
    points = [(x, y, -z) for x, y, z in (view @ p for p in world)]
    if not all(isfinite(x) for p in points for x in p):
        raise ValueError("Некорректные координаты камеры")
    depths = [points[i][2] for face in faces for i in face]
    low, high = min(depths), max(depths)
    issues = []
    if low <= 0:
        issues.append("behind")
    if low < near and high > 0:
        issues.append("near_clip")
    if high > far:
        issues.append("far_clip")
    row = dict(camera=cam.name, projection=data.type, depth=(low, high),
               clip=(near, far), issues=issues, bounds=None, rays=[],
               hide_render=obj.evaluated_get(graph).hide_render)
    if high <= 0:
        return dict(row, status="behind")

    # Сначала отсекаем по глубине. Делить на Z до этого нельзя, особенно
    # когда одна из вершин за камерой. Учитываем и новые вершины на срезе.
    polygons = [[points[i] for i in face] for face in faces]
    for bound, sign, needed in ((near, 1, low < near), (far, -1, high > far)):
        if needed:
            polygons = [part for poly in polygons if (part := clip(poly, 2, bound, sign))]
    if not polygons:
        return dict(row, status="clipped")

    def uv(x, y, depth):
        # В перспективе линейна обратная глубина в экранных координатах.
        if perspective:
            x, y, depth = x / depth, y / depth, 1 / depth
        return (x - left) / width, (y - bottom) / height, depth

    polygons = [[uv(*p) for p in poly] for poly in polygons]
    box = bounds(p for poly in polygons for p in poly)
    row["bounds"] = box
    # Одних габаритов недостаточно у разнесённых частей и у грани,
    # пересекающей весь кадр без единой вершины внутри.
    sides = (("left", 0, 0, 1), ("bottom", 1, 0, 1), ("right", 0, 1, -1), ("top", 1, 1, -1))
    for value, (side, axis, bound, sign) in zip(box, sides):
        if sign * (value - bound) < 0:
            issues.append(side)
            polygons = [part for poly in polygons if (part := clip(poly, axis, bound, sign))]
    if not polygons:
        return dict(row, status="outside")

    for u, v, z in dict.fromkeys(samples(polygons)):
        x, y = left + u * width, bottom + v * height
        depth = 1 / z if perspective else z
        hit = first_hit(scene, graph, obj, cam, x, y, depth)
        row["rays"].append(dict(uv=(u, v), first=hit))
    return dict(row, status="partial" if issues else "inside")


def validate(args):
    path, scene, (obj,), frames = scene_check.inputs(args)
    if not all(frame in frames for frame in args.cuts):
        raise ValueError("Укажите первые кадры планов внутри диапазона проверки")

    def observe(graph):
        if not scene.camera or scene.camera.type != "CAMERA":
            raise ValueError("Нет активной камеры")
        return project(scene, graph, obj, scene.camera.evaluated_get(graph))

    rows = scene_check.measure_frames(scene, frames, observe)
    cuts = set(args.cuts)
    cuts.update(m.frame for m in scene.timeline_markers if m.camera)
    start = previous = None
    for row in rows:
        camera = row.get("camera")
        if not previous or previous != camera or row["frame"] in cuts:
            start = row["frame"]
        row["shot_start"] = start if camera else None
        previous = camera
    options = ["--cuts", *map(str, args.cuts)] if args.cuts else []
    report = scene_check.report(args, __file__, path, scene, frames, rows, LIMITS, options)
    report.update(cuts=args.cuts, render_border=scene.render.use_border)
    return report


def display(report):
    name, = report["objects"]
    print(f"Blender {report['blender']} · {report['file']} · {report['scene']} · {name}")
    if report["render_border"]:
        print("Включена область рендера. Измерена полная рамка камеры.")
    for row in report["results"]:
        if row["frame"] == row["shot_start"]:
            print("План с", row["frame"], "·", row["camera"])
        info = row["reason"] if "reason" in row else ", ".join(row["issues"])
        if row.get("hide_render"):
            info += " · скрыто для рендера"
        if row.get("rays"):
            info += " · первые попадания " + ", ".join(r["first"] or "?" for r in row["rays"])
        print(row["frame"], LABELS[row["status"]], info)
    scene_check.summary(report, LABELS)


if __name__ == "__main__":
    parser = scene_check.parser_for(__file__, 1)
    parser.add_argument("--cuts", type=int, nargs="+", default=[], help="первые кадры новых планов")
    scene_check.run(parser, validate, display)
