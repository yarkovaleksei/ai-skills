"""Общий запуск проверок сохранённой сцены в фоновом Blender."""
import argparse
from collections import Counter
import json
from math import isfinite
from pathlib import Path
import shlex
import sys

import bpy


def world_mesh(obj, graph):
    evaluated = obj.evaluated_get(graph)
    if not evaluated.is_evaluated or obj.name not in graph.objects:
        raise ValueError(f"{obj.name} отсутствует в вычисленном слое")
    data = evaluated.data
    matrix = evaluated.matrix_world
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


def inputs(args):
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
    if len(set(args.names)) != len(args.names):
        raise ValueError("Нужны два разных объекта")
    objects = []
    for name in args.names:
        obj = scene.objects.get(name)
        if obj is None:
            raise ValueError(f"В сцене нет объекта {name!r}")
        if obj.type != "MESH":
            raise ValueError(f"{name!r} имеет тип {obj.type}, требуется MESH")
        objects.append(obj)

    return path, scene, objects, range(start, end + 1)


def report(args, script, path, scene, frames, rows, limits, options=()):
    counts = Counter(row["status"] for row in rows)
    command = ["blender", "-b", "--factory-startup", "--disable-autoexec",
               "--python-exit-code", "2", "-P", str(Path(script).resolve()),
               "--", str(path), args.frames, *args.names, *options]
    return dict(file=str(path), scene=scene.name, blender=bpy.app.version_string,
                objects=args.names, units="BU", unit_system=scene.unit_settings.system,
                scale_length=scene.unit_settings.scale_length,
                start=frames.start, end=frames[-1], requested=len(frames),
                checked=len(frames) - counts["skipped"], counts=counts, results=rows,
                limitations=limits, repeat=shlex.join(command), exit_code=3 if counts["skipped"] else 0)


def summary(report, labels):
    print(f"Кадры {report['start']}–{report['end']} · проверено {report['checked']}/{report['requested']}")
    print(", ".join(f"{labels[key]} — {n}" for key, n in report["counts"].items()))
    print(report["limitations"])
    print("Повтор:", report["repeat"])


def parser_for(script, count):
    parser = argparse.ArgumentParser(prog=Path(script).name)
    parser.add_argument("file", type=Path)
    parser.add_argument("frames", help="кадр или диапазон включительно")
    parser.add_argument("names", nargs=count, help="имена объектов MESH")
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
