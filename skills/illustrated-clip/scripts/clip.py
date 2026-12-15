"""Проверка монтажного листа, подготовка рисунков и сборка рисованного клипа."""
import argparse
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from upscale import FILTERS, METHODS, MODELS, SIZE, check_png, enlarge, resize, weights

FPS = 25
PREVIEW = (1280, 720)


@dataclass(frozen=True)
class Shot:
    number: int
    start: int
    end: int
    panel: str
    sheet: Path


def timeline(path):
    shots, seen = [], set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        number, start, end, panel, name = line.split(maxsplit=4)
        shot = Shot(int(number), int(start), int(end), panel, path.parent / name)
        expected = shots[-1].end if shots else 0
        if shot.number in seen or shot.start != expected or shot.end <= shot.start:
            raise ValueError(f"Проверьте ID и границы плана, ожидается начало {expected} — {line}")
        shots.append(shot)
        seen.add(shot.number)
    if not shots:
        raise ValueError("Пустой монтажный лист")
    return shots


def crop(shot):
    from PIL import Image, ImageOps
    with Image.open(shot.sheet) as source:
        image = ImageOps.exif_transpose(source)
        if shot.panel == "-":
            return image.convert("RGB")
        # Координаты относятся к исходному листу до любого масштабирования.
        if shot.panel in ("0", "1", "2", "3"):
            n = int(shot.panel)
            w, h, x, y = 800, 450, (854 if n % 2 else 18), (480 if n >= 2 else 10)
        else:
            match = re.fullmatch(r"(\d+)x(\d+)\+(\d+)\+(\d+)", shot.panel)
            if not match:
                raise ValueError(f"Неизвестная область — {shot.panel}")
            w, h, x, y = map(int, match.groups())
        if min(w, h) <= 0 or x+w > image.width or y+h > image.height:
            raise ValueError(f"Область {shot.panel} выходит за границы {shot.sheet}")
        return image.crop((x, y, x+w, y+h)).convert("RGB")


def cache_prefix(method):
    # У прежних комплектов x4plus такое же имя. Для чтения кэша
    # не требуются ни установленные веса, ни сама программа NCNN.
    name = weights(method) + "-lanczos" if method in MODELS else method
    return f"{name}-{SIZE[0]}x{SIZE[1]}-"


def pixel_key(image):
    return hashlib.sha256(str(image.size).encode() + image.tobytes()).hexdigest()


def layer(source, scale, method, cache):
    from PIL import Image, ImageOps
    if scale < 1:
        raise ValueError("Нужен целый положительный масштаб")
    with Image.open(source) as src:
        image = ImageOps.exif_transpose(src).convert("RGBA")
    size = image.width * scale, image.height * scale
    target = cache / f"rgba-{method}-{scale}-{pixel_key(image)}.png"
    if not target.exists():
        enlarge(image, target, size, method=method)
    else:
        check_png(target, size)
        with Image.open(target) as ready:
            if ready.mode != "RGBA":
                raise ValueError(f"В кэше потеряна прозрачность слоя {target}")
    return target


def panels(shots, cache, prepare, temp=None, *, method=None):
    if cache and not prepare and method is None:
        # Старые команды render обходились без метода. После сравнительных
        # проб нельзя выбирать первую попавшуюся версию рисунка.
        found = [m for m in METHODS if any(cache.glob(cache_prefix(m) + "*.png"))]
        if not found:
            raise ValueError("В кэше нет панелей 4K. Сначала выполните prepare с выбранным --method")
        if len(found) != 1:
            raise ValueError("Укажите --method для нужного варианта 4K. Найдены " + ", ".join(found))
        method, = found
    files, unique = {}, {}
    for shot in shots:
        key = shot.sheet, shot.panel
        if key in files:
            continue
        image = crop(shot)
        if abs(image.width * 9 / (image.height * 16) - 1) > .01:
            raise ValueError(f"План {shot.number} — нужна область 16:9")
        # Любая правка соседнего квадранта или монтажного времени сохраняет
        # кэш этой панели. Замена рисунка под старым именем меняет ключ.
        digest = pixel_key(image)
        if digest not in unique:
            if cache:
                path = cache / f"{cache_prefix(method)}{digest}.png"
                if path.exists():
                    check_png(path, SIZE)
                elif prepare:
                    print(f"Увеличение плана {shot.number}", flush=True)
                    enlarge(image, path, method=method)
                else:
                    raise ValueError(f"Для плана {shot.number} нет рисунка 4K. Запустите prepare --method {method}")
                if prepare:
                    print(f"План {shot.number}, {method} — {path}")
            elif temp:
                path = temp / f"panel-{len(unique)}.png"
                resize(image, PREVIEW, method or "lanczos").save(path)
            else:
                path = None
            unique[digest] = path
        files[key] = unique[digest]
    print(f"Планов {len(shots)}, рисунков {len(unique)}, кадров {shots[-1].end - shots[0].start}")
    return files


def sequence(shots, panels_by_key, layers, folder):
    from PIL import Image
    # В списке FFmpeg статичный рисунок хранится один раз. Повтор последней
    # строки задаёт дальнюю границу, лишний кадр отсекается фильтром trim.
    lines = ["ffconcat version 1.0"]
    for shot in shots:
        source = panels_by_key[shot.sheet, shot.panel]
        base = folder / f"s{shot.number}.png"
        if source.parent == folder:
            os.link(source, base)
        else:
            base.symlink_to(source.resolve())
        length = shot.end - shot.start
        layer = layers / str(shot.number) if layers else None
        if layer and layer.is_dir():
            with Image.open(base) as original:
                background = original.convert("RGBA")
            if len(list(layer.glob("*.png"))) != length:
                raise ValueError(f"План {shot.number} — нужно {length} кадров слоя")
            previous = None
            for i in range(length):
                overlay = layer / f"{i}.png"
                # Cairo повторяет позу жёсткой ссылкой. Сохраняем один
                # композит даже в 4K, длительность меняем в списке FFmpeg.
                if previous and overlay.samefile(previous):
                    hold += 1
                    lines[-1] = f"duration {hold/FPS:.2f}"
                    continue
                previous, hold = overlay, 1
                frame = folder / f"f{shot.start+i}.png"
                with Image.open(overlay) as sprite:
                    if sprite.size != background.size or sprite.mode != "RGBA":
                        raise ValueError(f"План {shot.number} — нужен слой RGBA {background.size}")
                    Image.alpha_composite(background, sprite).convert("RGB").save(frame, compress_level=1)
                lines.extend([f"file {frame.name}", f"option framerate {FPS}", f"duration {1/FPS:.2f}"])
        else:
            lines.extend([f"file {base.name}", f"option framerate {FPS}", f"duration {length/FPS:.2f}"])
    lines.extend(lines[-3:-1])
    (folder / "frames.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def verify(movie, size, frames, *, audio_codec="aac", strict=False):
    report = subprocess.check_output(["ffprobe", "-v", "error", "-count_frames",
                                      "-show_streams", "-of", "json", movie])
    streams = json.loads(report)["streams"]
    # MP4 с главами содержит дополнительный служебный поток bin_data.
    # Порядок дорожек тоже зависит от сборщика.
    video, = [s for s in streams if s["codec_type"] == "video"]
    audio, = [s for s in streams if s["codec_type"] == "audio"]
    if strict:
        for track in (video, audio):
            if (float(track.get("start_time", -1)) != 0
                    or abs(float(track.get("duration", -1)) - frames/FPS) > .001):
                raise ValueError(f"Проверьте начало и конец дорожки {track['codec_type']}")
    if (video["codec_name"] != "h264" or (video["width"], video["height"]) != size
            or Fraction(video["avg_frame_rate"]) != FPS or int(video["nb_read_frames"]) != frames
            or audio["codec_name"] != audio_codec or int(audio["sample_rate"]) != 48000
            or audio["channels"] != 2 or abs(float(audio["duration"]) - frames / FPS) > .001):
        raise ValueError("Проверьте разрешение, число кадров, параметры и длину звука")


def render(args, shots):
    if args.output.exists() or args.output.suffix.lower() != ".mp4":
        raise ValueError("Укажите новый файл MP4")
    if args.layers and not any((args.layers / str(s.number)).is_dir() for s in shots):
        raise ValueError("Для выбранных планов нет каталогов слоёв")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        folder = Path(temp).resolve()
        images = panels(shots, args.cache, False, folder, method=args.method)
        sequence(shots, images, args.layers, folder)
        start = shots[0].start
        frames = shots[-1].end - start
        filters = [f"fps={FPS}", f"trim=end_frame={frames}"]
        if args.titles:
            # Время ASS отсчитывается от начала песни даже для короткой пробы.
            shutil.copyfile(args.titles, folder / "titles.ass")
            filters.extend([f"setpts=PTS+{start}", "ass=titles.ass", f"setpts=PTS-{start}"])
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-xerror",
                        "-f", "concat", "-safe", "0", "-i", "frames.txt",
                        "-ss", f"{start/FPS:.2f}", "-t", f"{frames/FPS:.2f}",
                        "-i", args.audio.resolve(), "-map", "0:v:0", "-map", "1:a:0",
                        "-vf", ",".join(filters), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "16", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                        "-ac", "2", "-movflags", "+faststart", "movie.mp4"], cwd=folder, check=True)
        result = folder / "movie.mp4"
        verify(result, SIZE if args.cache else PREVIEW, frames)
        os.link(result, args.output)
        print(f"Проверен файл {args.output} — {frames/FPS:.2f} с")


def selection(sheet, bounds):
    shots = timeline(sheet)
    if not bounds:
        return shots
    ids = [s.number for s in shots]
    if not all(n in ids for n in bounds):
        raise ValueError("ID границы отрывка отсутствует в монтажном листе")
    first, last = (ids.index(n) for n in bounds)
    if first > last:
        raise ValueError("Конец отрывка раньше начала")
    return shots[first:last+1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in [("plan", "Проверить лист без записи"),
                              ("prepare", "Увеличить недостающие панели в 4K"),
                              ("render", "Собрать и проверить видео со звуком")]:
        cmd = commands.add_parser(name, help=description)
        cmd.add_argument("sheet", type=Path, help="Монтажный лист")
        cmd.add_argument("--shots", type=int, nargs=2, metavar=("ОТ", "ДО"), help="Диапазон ID включительно")
        if name != "plan":
            cmd.add_argument("--method", choices=METHODS, required=name == "prepare",
                             help="Метод подготовки или вариант кэша. В 720p доступны lanczos и nearest")
            cmd.add_argument("--cache", type=Path, required=name == "prepare", help="Каталог панелей 4K")
        if name == "render":
            cmd.add_argument("audio", type=Path, help="Мастер песни")
            cmd.add_argument("output", type=Path, help="Новый MP4")
            cmd.add_argument("--layers", type=Path, help="Папка прозрачных слоёв")
            cmd.add_argument("--titles", type=Path, help="Титры ASS с абсолютным временем")
    cmd = commands.add_parser("layer", help="Подготовить прозрачный слой без кадрирования")
    cmd.add_argument("source", type=Path)
    cmd.add_argument("--scale", type=int, required=True)
    cmd.add_argument("--method", choices=FILTERS, required=True)
    cmd.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "layer":
            print(layer(args.source, args.scale, args.method, args.cache))
            return
        shots = selection(args.sheet, args.shots)
        if args.command == "render":
            if not args.cache and args.method and args.method not in FILTERS:
                parser.error("Для нейросетевого метода подготовьте панели 4K и укажите --cache")
            render(args, shots)
        elif args.command == "prepare":
            panels(shots, args.cache, True, method=args.method)
        else:
            panels(shots, None, False)
    except ImportError:
        parser.error("Нужен Pillow. Запустите sh scripts/check.sh plan")
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
