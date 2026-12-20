"""Выборочная проверка ожидаемого покрытия по нормалям указанной области тела."""
from collections import Counter
from math import isfinite
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene_check
from contact import Surface


LABELS = {"match": "пробы в допуске", "mismatch": "расхождение", "skipped": "пропуск"}
PROBES = {"outward": "снаружи", "inward": "изнутри", "close": "слишком близко", "miss": "промах"}
LIMITS = ("Проверены лучи из вершин заданной группы. Промах возможен у края или складки. "
          "Ближняя поверхность со стороны тела сама по себе не доказывает пересечение.")


def sample(body, garment, graph, group, reach, clearance):
    skin = scene_check.evaluated_object(body, graph)
    if group not in skin.vertex_groups:
        raise ValueError(f"Нет группы {group} у {body.name}")
    index = skin.vertex_groups[group].index
    matrix = scene_check.normal_matrix(skin)
    tree = Surface(garment, graph).tree
    counts = Counter()
    examples = {}
    for vertex in skin.data.vertices:
        if not any(g.group == index and g.weight > 0 for g in vertex.groups):
            continue
        p = skin.matrix_world @ vertex.co
        n = (matrix @ vertex.normal).normalized()
        if not n.length or not all(isfinite(x) for x in (*p, *n)):
            raise ValueError(f"Некорректная вершина или нормаль {vertex.index}")
        # Длины обоих лучей задаются в мире, в том числе у растянутой одежды.
        outer = tree.ray_cast(p, n, reach)[3]
        inner = tree.ray_cast(p, -n, reach)[3]
        if inner is not None and (outer is None or inner < outer):
            result = "inward"
        elif outer is None:
            result = "miss"
        elif outer < clearance:
            result = "close"
        else:
            result = "outward"
        counts[result] += 1
        if result not in examples:
            examples[result] = dict(vertex=vertex.index, point_world=tuple(p), outer=outer, inner=inner)
    if not counts:
        raise ValueError(f"Нет вершин с положительным весом в группе {group}")
    return dict(status="match" if counts["outward"] == counts.total() else "mismatch",
                samples=counts.total(), probes=counts, examples=examples)


def validate(args):
    path, scene, (body, garment), frames = scene_check.inputs(args)
    if not (0 <= args.clearance <= args.reach and 0 < args.reach and isfinite(args.reach)):
        raise ValueError("Нужны конечная положительная длина луча и отступ от нуля до этой длины")
    options = ["--group", args.group, "--reach", str(args.reach), "--clearance", str(args.clearance)]
    rows = scene_check.measure_frames(scene, frames, lambda graph: sample(
        body, garment, graph, args.group, args.reach, args.clearance))
    report = scene_check.report(args, __file__, path, scene, frames, rows, LIMITS, options)
    report.update(group=args.group, reach=args.reach, clearance=args.clearance)
    scene_check.set_violations(report, "mismatch")
    return report


def display(report):
    scene_check.pair_header(report)
    print("Группа", report["group"], f"· длина луча {report['reach']:g} BU · отступ {report['clearance']:g} BU")
    for row in report["results"]:
        probes = ", ".join(f"{PROBES[key]} — {n}" for key, n in row.get("probes", {}).items())
        print(row["frame"], LABELS[row["status"]], row.get("reason", probes))
    scene_check.summary(report, LABELS)


if __name__ == "__main__":
    parser = scene_check.parser_for(__file__, 2)
    parser.add_argument("--group", required=True, help="группа вершин тела под одеждой")
    parser.add_argument("--reach", type=float, required=True, help="длина луча в BU")
    parser.add_argument("--clearance", type=float, required=True, help="минимальный отступ в BU")
    scene_check.run(parser, validate, display)
