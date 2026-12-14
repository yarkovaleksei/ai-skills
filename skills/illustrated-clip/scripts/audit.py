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


def compare(audio, master):
    import numpy as np
    # Задержку не подбираем. Тишина в двух дорожках не даёт информации
    # о синхронности, а тишина лишь в одной указывает на пропуск.
    scores = []
    for i in range(0, len(master), 48000):
        a, b = audio[i:i+48000].astype(float), master[i:i+48000].astype(float)
        if max(np.abs(a).max(), np.abs(b).max()) < 16:
            continue
        norm = np.sqrt((a*a).sum() * (b*b).sum())
        scores.append(((a*b).sum()/norm if norm else 0., i//48000))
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", type=Path, help="Монтажный лист")
    parser.add_argument("master", type=Path, help="Исходный звук")
    parser.add_argument("movie", type=Path, help="Проверяемый MP4")
    parser.add_argument("--shots", type=int, nargs=2, help="Первый и последний ID пробы")
    parser.add_argument("--4k", dest="uhd", action="store_true", help="Проверить версию 3840 × 2160")
    args = parser.parse_args()
    try:
        shots = selection(args.sheet, args.shots)
        count = shots[-1].end - shots[0].start
        verify(args.movie, SIZE if args.uhd else PREVIEW, count)
        compare(sound(args.movie, 0, count), sound(args.master, shots[0].start, count))
        cuts(args.movie, shots)
    except ImportError:
        parser.error("Нужен NumPy. Запустите sh scripts/check.sh audit")
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
