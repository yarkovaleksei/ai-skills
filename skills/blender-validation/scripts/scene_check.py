"""Общий запуск проверок сохранённой сцены в фоновом Blender."""
import argparse
from collections import Counter
import json
from math import isfinite
from pathlib import Path
import shlex
import sys

import bpy


def evaluated_object(obj, graph):
    evaluated = obj.evaluated_get(graph)
    if not evaluated.is_evaluated or obj.name not in graph.objects:
        raise ValueError(f"{obj.name} отсутствует в вычисленном слое")
    return evaluated


def normal_matrix(evaluated):
    # Для нормалей при неравномерном масштабе нужна обратная транспонированная матрица.
    try:
        return evaluated.matrix_world.to_3x3().inverted().transposed()
    except ValueError:
        raise ValueError(f"Вырожденная матрица объекта {evaluated.name}") from None


def world_mesh(obj, graph):
    evaluated = evaluated_object(obj, graph)
    if evaluated.type == "CURVE":
        # У кривой измеряем поверхность с толщиной после модификаторов.
        data = evaluated.to_mesh()
        if data is None:
            raise ValueError(f"{obj.name} не удалось преобразовать в сетку")
        try:
            return mesh_geometry(evaluated, data)
        finally:
            evaluated.to_mesh_clear()
    return mesh_geometry(evaluated, evaluated.data)


def mesh_geometry(obj, data):
    matrix = obj.matrix_world
    points = [matrix @ vertex.co for vertex in data.vertices]
    if not all(isfinite(x) for point in points for x in point):
        raise ValueError(f"{obj.name} содержит некорректные координаты")
    faces = [tuple(face.vertices) for face in data.loop_triangles]
    # При нулевом масштабе топология остаётся, но измерять уже нечего.
    if not any((points[j] - points[i]).cross(
            points[k] - points[i]).length_squared for i, j, k in faces):
        raise ValueError(f"{obj.name} не содержит треугольников ненулевой площади")
    return points, faces


def measure_frames(scene, frames, observe):
    results = []
    for frame in frames:
        try:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            result = observe(graph)
        except (ValueError, RuntimeError) as error:
            result = dict(status="skipped", reason=str(error))
        results.append(dict(frame=frame, **result))
    return results


def measure_shots(scene, frames, observe, cuts):
    if not all(frame in frames for frame in cuts):
        raise ValueError("Укажите первые кадры планов внутри диапазона проверки")
    boundaries = set(cuts)
    boundaries.update(m.frame for m in scene.timeline_markers if m.camera)

    def sample(graph):
        row = observe(graph)
        row["camera"] = scene.camera.name if scene.camera else None
        return row

    rows = measure_frames(scene, frames, sample)
    previous = None
    for row in rows:
        # Без камеры опору всё равно можно измерить. Пропуск прерывает план.
        if row["status"] == "skipped":
            row["shot_start"] = previous = None
            continue
        if previous is None or previous["camera"] != row["camera"] or row["frame"] in boundaries:
            row["shot_start"] = row["frame"]
        else:
            row["shot_start"] = previous["shot_start"]
        previous = row
    return rows


def cut_options(cuts):
    return ["--cuts", *map(str, cuts)] if cuts else []


def open_scene(file):
    path = file.resolve(strict=True)
    if path.suffix.lower() != ".blend" or not path.is_file():
        raise ValueError("Нужен сохранённый файл .blend")
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False):
        raise ValueError(f"Не удалось открыть {path}")
    return path, bpy.context.scene


def select_objects(scene, names, types=("MESH",)):
    if len(set(names)) != len(names):
        raise ValueError("Нужны два разных объекта")
    objects = []
    for name in names:
        obj = scene.objects.get(name)
        if obj is None:
            raise ValueError(f"В сцене нет объекта {name!r}")
        if obj.type not in types:
            raise ValueError(f"{name!r} имеет тип {obj.type}, требуется {' или '.join(types)}")
        objects.append(obj)

    return objects


def inputs(args):
    path, scene = open_scene(args.file)
    left, sep, right = args.frames.partition("-")
    if not left.isdecimal() or (sep and not right.isdecimal()):
        raise ValueError("Задайте кадр или диапазон вида 0-12")
    start, end = int(left), int(right if sep else left)
    if not scene.frame_start <= start <= end <= scene.frame_end:
        raise ValueError(f"Допустимые кадры {scene.frame_start}–{scene.frame_end} по возрастанию")
    return path, scene, select_objects(scene, args.names), range(start, end + 1)


def repeat_command(script, *arguments):
    return shlex.join(["blender", "-b", "--factory-startup", "--disable-autoexec",
                       "--python-exit-code", "2", "-P", str(Path(script).resolve()),
                       "--", *map(str, arguments)])


def report(args, script, path, scene, frames, rows, limits, options=()):
    counts = Counter(row["status"] for row in rows)
    command = repeat_command(script, path, args.frames, *args.names, *options)
    return dict(file=str(path), scene=scene.name, blender=bpy.app.version_string,
                objects=args.names, units="BU", unit_system=scene.unit_settings.system,
                scale_length=scene.unit_settings.scale_length,
                start=frames.start, end=frames[-1], requested=len(frames),
                checked=len(frames) - counts["skipped"], counts=counts, results=rows,
                limitations=limits, repeat=command, exit_code=3 if counts["skipped"] else 0)


def set_violations(report, status):
    report["violations"] = report["counts"][status] if status else None
    if report["violations"] and not report["exit_code"]:
        report["exit_code"] = 4


def pair_header(report):
    print(f"Blender {report['blender']} · {report['file']} · {report['scene']}")
    print(" ↔ ".join(report["objects"]), f"· {report['unit_system']} · scale_length {report['scale_length']:.7g}")


def summary(report, labels):
    print(f"Кадры {report['start']}–{report['end']} · проверено {report['checked']}/{report['requested']}")
    print(", ".join(f"{labels[key]} — {n}" for key, n in report["counts"].items()))
    print(report["limitations"])
    print("Повтор:", report["repeat"])


def parser_for(script, count, *, shots=False):
    parser = argparse.ArgumentParser(prog=Path(script).name)
    parser.add_argument("file", type=Path)
    parser.add_argument("frames", help="кадр или диапазон включительно")
    if count:
        parser.add_argument("names", nargs=count, help="имена объектов MESH")
    else:
        parser.set_defaults(names=[])
    if shots:
        parser.add_argument("--cuts", type=int, nargs="+", default=[], help="первые кадры новых планов")
    parser.add_argument("--json", type=Path, help="новый файл отчёта")
    return parser


def run(parser, validate, display):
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
