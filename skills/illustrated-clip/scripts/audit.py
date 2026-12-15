"""Сверка склеек и синхронности музыки с мастером, включая отрывки."""
import argparse
from pathlib import Path
import subprocess

from clip import FPS, PREVIEW, SIZE, selection, verify


def sound(path, start, frames):
    import numpy as np
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-nostdin",
                                    "-ss", f"{start/FPS:.2f}", "-i", path, "-t", f"{frames/FPS:.2f}",
                                    "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-f", "s16le", "-"])
    if len(data) != frames * (48000 // FPS) * 4:
        raise ValueError(f"Недостаточно аудио в {path}")
    return np.frombuffer(data, dtype="<i2").reshape(-1, 2)


def correlation(audio, master):
    import numpy as np
    a, b = audio.astype(float), master.astype(float)
    if max(np.abs(a).max(), np.abs(b).max()) < 16:
        return None
    norm = np.sqrt((a*a).sum() * (b*b).sum())
    return (a*b).sum()/norm if norm else 0.


def compare(audio, master):
    # Задержку не подбираем. Тишина в двух дорожках не даёт информации
    # о синхронности, а тишина лишь в одной указывает на пропуск.
    scores = []
    for i in range(0, len(master), 48000):
        score = correlation(audio[i:i+48000], master[i:i+48000])
        if score is not None:
            scores.append((score, i//48000))
    if not scores:
        raise ValueError("Весь отрывок тихий, синхронность проверить нельзя")
    score, second = min(scores)
    print(f"Минимальная корреляция {score:.4f}, секунда от начала отрывка {second}")
    if score < .94:
        raise ValueError("Сверьте звук и границу отрывка с исходным мастером")


def cuts(movie, shots):
    import numpy as np
    # По уменьшенной яркости ищем места для просмотра. Склейка с тем
    # же рисунком под новыми титрами может быть намеренно незаметной.
    boundaries = {s.start - shots[0].start: s.number for s in shots[1:]}
    cmd = ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", movie, "-map", "0:v:0",
           "-vf", "scale=160:90", "-pix_fmt", "gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    weak = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as stream:
        index, prev = 0, None
        while raw := stream.stdout.read(160 * 90):
            frame = np.frombuffer(raw, np.uint8)
            if index in boundaries and np.abs(frame.astype(float)-prev).mean() < 2:
                weak.append(boundaries[index])
            index, prev = index+1, frame
        if stream.wait() or index != shots[-1].end - shots[0].start:
            raise ValueError("Ошибка при разборе видеоряда")
    print(f"Проверено границ {len(boundaries)}. Малозаметные переходы к планам {weak}")


def packets(path, count):
    from fractions import Fraction
    import json
    report = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_packets", "-show_streams",
        "-show_entries", "stream=time_base:packet=pts,duration,data_hash",
        "-show_data_hash", "sha256", "-of", "json", path]))
    if not report.get("streams") or not report.get("packets"):
        raise ValueError(f"Нет видеопакетов в {path}")
    if any(not {"pts", "duration", "data_hash"} <= p.keys() for p in report["packets"]):
        raise ValueError(f"Недостаточно данных о времени или содержимом пакетов в {path}")
    ordered = sorted(report["packets"], key=lambda p: int(p["pts"]))
    tick = Fraction(report["streams"][0]["time_base"]) * FPS
    if len(ordered) != count:
        raise ValueError(f"Не совпадает число видеопакетов в {path}")
    for i, packet in enumerate(ordered):
        if int(packet["pts"])*tick != i or int(packet["duration"])*tick != 1:
            raise ValueError(f"Проверьте время кадра {i} в {path}")
    return [p["data_hash"] for p in ordered]


def compare_cuts(audio, master, shots):
    # Четверть секунды вокруг каждой склейки, без поиска смещения.
    for shot in shots[1:]:
        i = (shot.start - shots[0].start) * 48000 // FPS
        part = slice(max(0, i-6000), i+6000)
        score = correlation(audio[part], master[part])
        if score is not None and score < .94:
            raise ValueError(f"Проверьте звук перед планом {shot.number} ({score:.4f})")


def compare_frames(movie, other, shots, ignored, limit):
    import numpy as np
    # Сравниваем в порядке показа. Для копий разных размеров берём одинаковую сетку.
    cmd = ["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-threads", "4", "-i"]
    opts = ["-map", "0:v:0", "-filter_threads", "1", "-vf", "scale=192:108:flags=area",
            "-pix_fmt", "rgb24", "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    size = 192*108*3
    maximum = (-1, 0)
    with subprocess.Popen([*cmd, movie, *opts], stdout=subprocess.PIPE) as a, \
         subprocess.Popen([*cmd, other, *opts], stdout=subprocess.PIPE) as b:
        try:
            for shot in shots:
                for i in range(shot.start, shot.end):
                    x, y = a.stdout.read(size), b.stdout.read(size)
                    if len(x) != size or len(y) != size:
                        raise ValueError(f"Нет кадра {i} в одной из копий")
                    if shot.number in ignored:
                        continue
                    err = np.abs(np.frombuffer(x, np.uint8).astype(np.int16) - np.frombuffer(y, np.uint8)).mean()
                    maximum = max(maximum, (err, i))
            if a.stdout.read(1) or b.stdout.read(1) or a.wait() or b.wait():
                raise ValueError("Проверьте длину и декодирование копий")
        finally:
            for process in (a, b):
                if process.poll() is None:
                    process.kill()
    print(f"Максимальная средняя разница RGB на сетке 192 × 108 — {maximum[0]:.4f}, кадр {maximum[1]}")
    if limit is not None and maximum[0] > limit:
        raise ValueError("Превышено допустимое отклонение копий")


def audit(args, shots):
    import numpy as np
    count = shots[-1].end - shots[0].start
    ignored = set(args.except_shots)
    if ignored and (not (args.same_video or args.compare) or
                    not ignored < {s.number for s in shots}):
        raise ValueError("Исключите только изменённые ID из сравнения видео, оставив хотя бы один план")
    if args.max_error is not None and (not args.compare or not 0 <= args.max_error <= 255):
        raise ValueError("Для --compare задайте допустимую разницу от 0 до 255")
    verify(args.movie, args.size, count, audio_codec="pcm_s16le" if args.pcm else "aac",
           strict=args.strict)
    if args.strict or args.same_video or args.compare:
        data = packets(args.movie, count)
        if args.same_video or args.compare:
            ref = packets(args.same_video or args.compare, count)
            if args.same_video:
                for s in shots:
                    interval = slice(s.start-shots[0].start, s.end-shots[0].start)
                    if s.number not in ignored and data[interval] != ref[interval]:
                        raise ValueError(f"Различаются видеопакеты плана {s.number}")
            else:
                compare_frames(args.movie, args.compare, shots, ignored, args.max_error)
    audio = sound(args.movie, 0, count)
    master = sound(args.master, shots[0].start, count)
    if args.pcm:
        if not np.array_equal(audio, master):
            raise ValueError("Отсчёты PCM отличаются от мастера")
    else:
        compare(audio, master)
    if args.same_audio:
        duration = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a:0",
                                            "-show_entries", "stream=duration", "-of", "csv=p=0",
                                            args.same_audio], text=True)
        if abs(float(duration) - count/FPS) > .001 or not np.array_equal(audio, sound(args.same_audio, 0, count)):
            raise ValueError("Звук копий отличается")
    if args.strict:
        compare_cuts(audio, master, shots)
    cuts(args.movie, shots)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", type=Path, help="Монтажный лист")
    parser.add_argument("master", type=Path, help="Исходный звук")
    parser.add_argument("movie", type=Path, help="Проверяемый MP4 или MOV")
    parser.add_argument("--shots", type=int, nargs=2, help="Первый и последний ID пробы")
    sizes = parser.add_mutually_exclusive_group()
    sizes.add_argument("--4k", dest="size", action="store_const", const=SIZE)
    sizes.add_argument("--1080p", dest="size", action="store_const", const=(1920, 1080))
    parser.set_defaults(size=PREVIEW)
    parser.add_argument("--pcm", action="store_true", help="Проверить мастер PCM 16 бит вместо AAC")
    parser.add_argument("--strict", action="store_true", help="Проверить время каждого кадра и звук на склейках")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--same-video", type=Path, help="Сверить H.264 по видеопакетам")
    modes.add_argument("--compare", type=Path, help="Сопоставить декодированные кадры двух размеров")
    parser.add_argument("--max-error", type=float, help="Порог разницы RGB при --compare")
    parser.add_argument("--except-shots", type=int, nargs="+", default=[], help="Исключить ID только из сверки картинки")
    parser.add_argument("--same-audio", type=Path, help="Сверить декодированный звук копий")
    args = parser.parse_args()
    try:
        audit(args, selection(args.sheet, args.shots))
    except ImportError:
        parser.error("Нужен NumPy. Запустите sh scripts/check.sh audit")
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
