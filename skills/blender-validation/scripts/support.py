"""Смещение подошвы вдоль заданной плоскости на соседних кадрах."""
from math import isfinite
from pathlib import Path
import sys

from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene_check


LABELS = {
    "away": "вне допуска по высоте", "start": "начало отсчёта",
    "measured": "смещение", "exceeded": "превышение", "skipped": "пропуск",
}
LIMITS = ("Опора — бесконечная плоскость XY. Измеряется сдвиг центра вершин "
          "между двумя отсчётами у плоскости. Непрерывный контакт, границы "
          "площадки и намеренность движения не проверены.")


def sample(obj, graph, support, band):
    points, _ = scene_check.world_mesh(obj, graph)
    matrix = (scene_check.evaluated_object(support, graph).matrix_world.copy()
              if support else Matrix.Identity(4))
    try:
        inverse = matrix.inverted()
    except ValueError:
        raise ValueError(f"Вырожденная матрица опоры {support.name}") from None
    # Строка Z обратной матрицы задаёт нормаль даже при неодинаковом масштабе.
    normal = inverse[2].xyz.normalized()
    bottom = min((p - matrix.translation).dot(normal) for p in points)
    center = sum(points, Vector()) / len(points)
    projected = center - normal * (center - matrix.translation).dot(normal)
    xy = tuple((inverse @ projected).xy)
    if not all(isfinite(x) for x in (bottom, *xy)):
        raise ValueError("Некорректные координаты относительно опоры")
    return dict(status="start" if abs(bottom) <= band else "away",
                support=support.name if support else None, bottom=bottom,
                center_xy=xy, matrix=matrix.to_3x3())


def compare(rows, limit):
    previous = None
    for row in rows:
        matrix = row.pop("matrix", None)
        if row["status"] != "start":
            previous = None
            continue
        if (previous and row["frame"] != row["shot_start"]
                and previous["support"] == row["support"]):
            # В обеих точках используем масштаб текущей опоры, чтобы получить BU.
            delta = Vector(row["center_xy"]) - Vector(previous["center_xy"])
            shift = (matrix @ delta.to_3d()).length
            row.update(shift=shift, status="exceeded" if limit is not None and shift > limit else "measured")
        previous = row


def validate(args):
    path, scene, (obj,), frames = scene_check.inputs(args)
    for value in (args.band, args.max_shift):
        if value is not None and (not isfinite(value) or value < 0):
            raise ValueError("Допуски должны быть конечными и неотрицательными")
    options = ["--band", str(args.band), *scene_check.cut_options(args.cuts)]
    if args.max_shift is not None:
        options.extend(["--max-shift", str(args.max_shift)])
    changes = {}
    for first, name in args.support:
        frame = int(first)
        if frame not in frames or frame in changes:
            raise ValueError("Для каждой опоры нужен отдельный первый кадр внутри диапазона")
        if name not in scene.objects or name == obj.name:
            raise ValueError(f"Укажите существующую опору, отличную от детали: {name!r}")
        changes[frame] = scene.objects[name]
        options.extend(["--support", first, name])
    if changes and frames.start not in changes:
        raise ValueError("Задайте опору с первого проверяемого кадра")

    def observe(graph):
        # Даже если первый кадр новой опоры пропущен, назначение остаётся в силе.
        first = max((f for f in changes if f <= scene.frame_current), default=None)
        support = changes.get(first)
        return sample(obj, graph, support, args.band)

    rows = scene_check.measure_shots(scene, frames, observe, args.cuts)
    compare(rows, args.max_shift)
    report = scene_check.report(args, __file__, path, scene, frames, rows, LIMITS, options)
    report.update(cuts=args.cuts, band=args.band, max_shift=args.max_shift,
                  compared=sum("shift" in r for r in rows))
    scene_check.set_violations(report, "exceeded" if args.max_shift is not None else None)
    return report


def display(report):
    print(f"Blender {report['blender']} · {report['file']} · {report['scene']} · {report['objects'][0]}")
    for row in report["results"]:
        if row["status"] == "skipped":
            print(row["frame"], LABELS["skipped"], row["reason"])
            continue
        if row["frame"] == row["shot_start"]:
            print("План с", row["frame"], "·", row["camera"] or "без камеры")
        print(row["frame"], row["support"] or "мир", f"· низ {row['bottom']:.7g} BU ·",
              LABELS[row["status"]], f"{row['shift']:.7g} BU" if "shift" in row else "")
    print("Сравнено переходов —", report["compared"])
    scene_check.summary(report, LABELS)


if __name__ == "__main__":
    parser = scene_check.parser_for(__file__, 1, shots=True)
    parser.add_argument("--support", nargs=2, action="append", default=[], metavar=("КАДР", "ОПОРА"))
    parser.add_argument("--band", type=float, required=True, help="допуск по высоте в BU")
    parser.add_argument("--max-shift", type=float, help="предельный сдвиг за кадр в BU")
    scene_check.run(parser, validate, display)
