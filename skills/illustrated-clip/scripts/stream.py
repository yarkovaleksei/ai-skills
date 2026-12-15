"""Потоковый рендер непрозрачных кадров BGRA по монтажному листу."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory, TemporaryFile

from clip import FPS, selection, verify


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def dependencies(shots, renderer, sheet, manifest, encoding):
    """Для повторного использования нужны явно перечисленные внешние входы каждого плана."""
    deps = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(deps, dict) or any(
        not isinstance(v, list) or not all(isinstance(s, str) for s in v) for v in deps.values()
    ):
        raise ValueError("В зависимостях нужны списки файлов по ID плана")
    common = [digest(renderer), str(renderer), encoding, digest(Path(__file__)),
              sp.check_output(["ffmpeg", "-version"], text=True).splitlines()[0]]
    files, keys = {}, {}
    for shot in shots:
        name = str(shot.number)
        if name not in deps:
            raise ValueError(f"Нет списка входов плана {name}")
        inputs = [shot.sheet, *(sheet.parent / p for p in deps.get("*", []) + deps[name])]
        for path in inputs:
            if path not in files:
                files[path] = digest(path)
        key = [common, name, shot.start, shot.end, shot.panel, [(str(p), files[p]) for p in inputs]]
        keys[shot.number] = hashlib.sha256(json.dumps(key).encode()).hexdigest()
    return keys


def encode(shot, renderer, size, encoding, target):
    # Файл с номерами исключает взаимную блокировку stdin и stdout на длинных планах.
    with TemporaryFile("w+") as times:
        for i in range(shot.start, shot.end):
            print(shot.number, i, file=times)
        times.seek(0)
        with sp.Popen([renderer, "--stream", *map(str, size)], stdin=times, stdout=sp.PIPE) as draw:
            try:
                sp.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-n", *encoding, target],
                       stdin=draw.stdout, check=True)
            finally:
                draw.stdout.close()
            if draw.wait():
                raise ValueError(f"Ошибка рендера плана {shot.number}")
    count = sp.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                             "stream=nb_frames", "-of", "csv=p=0", target], text=True)
    if int(count) != shot.end-shot.start:
        raise ValueError(f"Неверное число кадров в плане {shot.number}")


def render(args):
    shots = selection(args.sheet, args.shots)
    if args.jobs < 1 or args.output.exists() or args.output.suffix.lower() != ".mp4":
        raise ValueError("Нужны новый MP4 и положительное число процессов")
    if bool(args.cache) != bool(args.deps):
        raise ValueError("Для кэша планов укажите вместе --cache и --deps")
    renderer = args.renderer.resolve(strict=True)
    size = args.height*16//9, args.height
    encoding = ["-f", "rawvideo", "-s", f"{size[0]}x{size[1]}", "-pix_fmt", "bgra", "-r", str(FPS),
                "-i", "-", "-filter_threads", "1", "-vf",
                "scale=out_color_matrix=bt709:flags=bicubic+accurate_rnd,format=yuv420p",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-color_range", "tv", "-c:v", "libx264", "-preset", "veryfast", "-crf", "13",
                "-threads", "3", "-x264-params", "rc-lookahead=8", "-an"]
    if args.cache:
        keys = dependencies(shots, renderer, args.sheet, args.deps, encoding)
        args.cache.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        folder = Path(temp).resolve()

        def plan(shot):
            target = folder / f"s{shot.number}.mp4"
            if args.cache:
                saved = args.cache / keys[shot.number]
                if saved.is_dir():
                    video = saved / "video.mp4"
                    if video.is_file() and (saved/"check").is_file() and digest(video) == (saved/"check").read_text():
                        target.symlink_to(video.resolve())
                        print(f"Кэш плана {shot.number}")
                        return
                    raise ValueError(f"Повреждён кэш плана {shot.number}. Уберите каталог {saved}")
                # Публикуем каталог целиком только после проверки. Готовые планы не перезаписываем.
                with TemporaryDirectory(dir=args.cache) as staging:
                    package = Path(staging) / "ready"
                    package.mkdir()
                    video = package / "video.mp4"
                    encode(shot, renderer, size, encoding, video)
                    (package/"check").write_text(digest(video))
                    package.rename(saved)
                target.symlink_to((saved/"video.mp4").resolve())
            else:
                encode(shot, renderer, size, encoding, target)

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(plan, shots))
        listing = folder / "plans.ffconcat"
        listing.write_text("".join(f"file s{s.number}.mp4\nduration {(s.end-s.start)/FPS:.2f}\n"
                                   for s in shots), encoding="utf-8")
        frames = shots[-1].end - shots[0].start
        result = folder / "result.mp4"
        sp.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-n", "-f", "concat",
                "-safe", "0", "-i", listing, "-ss", f"{shots[0].start/FPS:.2f}", "-t", f"{frames/FPS:.2f}",
                "-i", args.audio, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                "-ar", "48000", "-ac", "2", "-b:a", "320k", "-movflags", "+faststart", result], check=True)
        verify(result, size, frames)
        os.link(result, args.output)
        print(f"Проверен файл {args.output} — {frames/FPS:.2f} с")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", type=Path)
    parser.add_argument("audio", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--renderer", type=Path, required=True, help="Доверенный исполняемый файл проекта")
    parser.add_argument("--shots", type=int, nargs=2, metavar=("ОТ", "ДО"))
    parser.add_argument("--height", type=int, choices=[720, 1080, 2160], default=720)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--cache", type=Path, help="Кэш закодированных планов")
    parser.add_argument("--deps", type=Path, help="JSON со списками файлов по ID")
    try:
        render(parser.parse_args())
    except (ValueError, OSError, sp.CalledProcessError) as error:
        parser.error(str(error))
