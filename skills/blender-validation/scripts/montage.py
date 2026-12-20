"""Проверка выбранных пар по монтажной карте проекта без рендера."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contact
import scene_check


def read_map(path):
    segments = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(segments, list) or not segments:
        raise ValueError("Нужен непустой список монтажных отрезков")
    previous = -1
    for index, item in enumerate(segments, 1):
        if not isinstance(item, dict) or item.keys() - {"start", "end", "blend", "scene", "pairs", "cuts"}:
            raise ValueError(f"Отрезок {index}: проверьте поля карты")
        start, end = item.get("start"), item.get("end")
        if type(start) is not int or type(end) is not int or not previous < start <= end:
            raise ValueError(f"Отрезок {index}: нужны целые кадры от нуля по порядку без перекрытий")
        previous = end
        for key in ("blend", "scene"):
            if not isinstance(item.get(key), str) or not item[key]:
                raise ValueError(f"Отрезок {index}: укажите {key}")
        cuts = item.setdefault("cuts", [])
        if not isinstance(cuts, list) or not all(type(c) is int and start <= c <= end for c in cuts):
            raise ValueError(f"Отрезок {index}: склейки должны быть внутри отрезка")
        pairs = item.get("pairs")
        if not isinstance(pairs, list) or not pairs:
            raise ValueError(f"Отрезок {index}: укажите пары объектов")
        seen = set()
        for pair in pairs:
            if (not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]
                    or not all(isinstance(name, str) and name for name in pair)
                    or frozenset(pair) in seen):
                raise ValueError(f"Отрезок {index}: неверная или повторная пара {pair!r}")
            seen.add(frozenset(pair))
    return segments


def intervals(path, names, rows):
    spans = []
    for row in rows:
        last = spans[-1] if spans else None
        # Пропуски не имеют номера плана. Не объединяем их даже при одинаковой причине.
        if (last and last["end"] + 1 == row["frame"] and last["status"] == row["status"]
                and row["status"] != "skipped" and last["example"]["shot_start"] == row["shot_start"]):
            last["end"] = row["frame"]
        else:
            spans.append(dict(start=row["frame"], end=row["frame"], status=row["status"], example=row))
    for span in spans:
        span["repeat"] = scene_check.repeat_command(
            __file__, path, "--only", span["start"], span["end"], *names)
    return spans


def scan(path, item):
    frames = range(item["start"], item["end"] + 1)
    file = path.parent / item["blend"]
    result = dict(file=str(file), scene=item["scene"], start=frames.start, end=frames[-1],
                  cuts=item["cuts"], pairs=[dict(objects=p) for p in item["pairs"]])
    try:
        _, scene = scene_check.open_scene(file)
        if scene.name != item["scene"]:
            raise ValueError(f"В файле активна другая сцена {scene.name!r}")
        if frames.start < scene.frame_start or frames[-1] > scene.frame_end:
            raise ValueError(f"Отрезок вне границ сцены {scene.frame_start}–{scene.frame_end}")
    except (OSError, ValueError, RuntimeError) as error:
        result["reason"] = str(error)
        return result

    result.update(unit_system=scene.unit_settings.system, scale_length=scene.unit_settings.scale_length)
    for pair in result["pairs"]:
        names = pair["objects"]
        try:
            objects = scene_check.select_objects(scene, names, ("MESH", "CURVE"))
        except ValueError as error:
            pair["reason"] = str(error)
            continue
        rows = contact.measure(scene, objects, frames, cuts=item["cuts"])
        pair.update(results=rows, intervals=intervals(path, names, rows))
    return result


def validate(args):
    path = args.file.resolve(strict=True)
    segments = read_map(path)
    options = []
    if args.only:
        a, b, *names = args.only
        start, end = int(a), int(b)
        segments = [dict(item, start=start, end=end, pairs=[names],
                         cuts=[c for c in item["cuts"] if start <= c <= end])
                    for item in segments if item["start"] <= start <= end <= item["end"]
                    and names in item["pairs"]]
        if not segments:
            raise ValueError("Такого интервала и пары нет в карте")
        options = ["--only", *args.only]

    results = [scan(path, item) for item in segments]
    counts = Counter()
    for segment in results:
        for pair in segment["pairs"]:
            if "results" in pair:
                counts.update(row["status"] for row in pair["results"])
            else:
                counts["skipped"] += segment["end"] - segment["start"] + 1
    mapped = sum(item["end"] - item["start"] + 1 for item in segments)
    requested = sum(len(item["pairs"]) * (item["end"] - item["start"] + 1) for item in segments)
    return dict(file=str(path), blender=bpy.app.version_string, units="BU", epsilon=contact.EPS,
                mapped_frames=mapped, requested=requested, checked=requested - counts["skipped"], counts=counts,
                segments=results, limitations=contact.LIMITS,
                repeat=scene_check.repeat_command(__file__, path, *options),
                exit_code=3 if counts["skipped"] else 0)


def display(report):
    print(f"Blender {report['blender']} · {report['file']} · допуск {contact.EPS:g} BU")
    for segment in report["segments"]:
        print(f"{segment['start']}–{segment['end']} · {segment['file']} · {segment['scene']}")
        for pair in segment["pairs"]:
            print(" ↔ ".join(pair["objects"]))
            if "results" not in pair:
                print("Пропуск всего отрезка", segment.get("reason") or pair["reason"])
                continue
            for span in pair["intervals"]:
                row = span["example"]
                print(f"{span['start']}–{span['end']} · {contact.LABELS[span['status']]} ·",
                      f"пример {row['frame']}", contact.description(row))
                print("Повтор:", span["repeat"])
    print(f"Кадров по карте {report['mapped_frames']} · проверено пар по кадрам {report['checked']}/{report['requested']}")
    print(", ".join(f"{contact.LABELS[key]} — {n}" for key, n in report["counts"].items()))
    print(report["limitations"])
    print("Повтор:", report["repeat"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog=Path(__file__).name)
    parser.add_argument("file", type=Path, help="монтажная карта JSON")
    parser.add_argument("--only", nargs=4, metavar=("ОТ", "ДО", "ПЕРВЫЙ", "ВТОРОЙ"))
    parser.add_argument("--json", type=Path, help="новый файл отчёта")
    scene_check.run(parser, validate, display)
