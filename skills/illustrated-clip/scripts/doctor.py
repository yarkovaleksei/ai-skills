"""Проверка выбранных возможностей без установки пакетов и без доступа к сети."""
import argparse
from ctypes import CDLL
from pathlib import Path
import re
import shlex
import subprocess
from tempfile import TemporaryDirectory

from upscale import FILTERS, METHODS, MODELS, engine_path, imagemagick, model_path, enlarge

TASKS = {
    "plan": ("Монтажный лист", ("Pillow",)),
    "render": ("Монтаж 720p и 4K из кэша", ("Pillow", "FFmpeg", "ffprobe")),
    "titles": ("Монтаж с титрами", ("Pillow", "FFmpeg", "ffprobe", "ASS")),
    "audit": ("Проверка ролика", ("NumPy", "FFmpeg", "ffprobe")),
    "stream": ("Потоковый пример", ("FFmpeg", "ffprobe", "g++", "pkg-config", "Cairo")),
    "actor": ("Персонаж", ("g++", "pkg-config", "Cairo")),
    "upscale": ("Увеличение", ("Pillow",)),
}


def run(*cmd):
    result = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=30)
    if result.returncode:
        raise ValueError(result.stdout.strip()[-300:] or f"Ошибка запуска {cmd[0]}")
    return result.stdout.strip()


def pillow():
    from PIL import Image
    if int(Image.__version__.split(".")[0]) < 10:
        raise ValueError("Нужен Pillow 10+")
    return Image.__version__


def numpy():
    import numpy as np
    return np.__version__


def ffmpeg():
    version = run("ffmpeg", "-version").splitlines()[0]
    major = re.search(r"version (?:n)?(\d+)\.", version)
    if major and int(major[1]) < 6:
        raise ValueError("Нужен FFmpeg 6+")
    encoders = run("ffmpeg", "-hide_banner", "-encoders")
    for name in ("libx264", "aac"):
        if not re.search(rf"^\s*\S+\s+{name}\s", encoders, re.M):
            raise ValueError(f"Нет кодировщика {name}")
    return version.split(" Copyright")[0] + ", libx264 и AAC"


def titles():
    if " ass " not in run("ffmpeg", "-hide_banner", "-filters"):
        raise ValueError("В FFmpeg нет фильтра ass")
    return "фильтр ass"


def actor(name="actor"):
    # Наличие системной библиотеки не гарантирует, что установлены заголовки.
    flags = shlex.split(run("pkg-config", "--cflags", "--libs", "cairo"))
    with TemporaryDirectory() as temp:
        binary = Path(temp) / name
        run("g++", "-std=c++17", Path(__file__).with_name(name+".cpp"), *flags, "-o", binary)
        if name == "transfer":
            frame = subprocess.check_output([binary, "--stream", "1280", "720"],
                                            input=b"1 24\n", timeout=30)
            if len(frame) != 1280*720*4:
                raise ValueError("Неполный кадр BGRA")
        else:
            run(binary, "rest", "1", "720", Path(temp) / "layer")
    return "C++17 и Cairo, пробный кадр готов"


def library(name):
    CDLL(name)
    return name


def engine():
    binary = engine_path()
    # Официальный выпуск возвращает 255 при -h даже при успешном выводе справки.
    help_text = subprocess.run([binary, "-h"], timeout=10, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT).stdout
    if "-m model-path" not in help_text or "-n model-name" not in help_text:
        raise ValueError(f"{binary} — проверьте запуск и библиотеки libgomp1 и libvulkan1")
    return binary


def probe(method):
    from PIL import Image
    # Не берём фотографии пользователя. Некоторые драйверы выдают чёрный PNG
    # нужного размера, поэтому проверяем и контраст двух половин.
    with TemporaryDirectory() as temp:
        image = Image.new("RGB", (64, 36), "black")
        image.paste("white", (32, 0, 64, 36))
        path = Path(temp) / "test.png"
        enlarge(image, path, (320, 180), method=method, probe=True)
        with Image.open(path) as output:
            gray = output.convert("L")
            if gray.getpixel((260, 90)) - gray.getpixel((60, 90)) < 100:
                raise ValueError("Проба потеряла контраст")
    return "размер и контраст проверены"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", nargs="?", choices=TASKS, help="По умолчанию проверяется всё")
    parser.add_argument("--probe", action="store_true", help="Проверить увеличение на тестовом рисунке")
    parser.add_argument("--method", choices=METHODS, help="Проверить конкретный способ увеличения")
    args = parser.parse_args()
    tasks = [args.task] if args.task else list(TASKS)
    if (args.probe or args.method) and "upscale" not in tasks:
        parser.error("--method и --probe относятся к увеличению")
    needed = {key for name in tasks for key in TASKS[name][1]}
    neural = {"ImageMagick", "Vulkan", "OpenMP", "NCNN"}
    methods = []
    if "upscale" in tasks:
        methods = [args.method] if args.method else list(METHODS)
        if any(m in MODELS for m in methods):
            needed.update(neural)
    missing, packages = set(), set()

    def check(key, test, package=""):
        try:
            print(f"[OK] {key} — {test()}")
        except (ImportError, ValueError, OSError, subprocess.SubprocessError) as error:
            missing.add(key)
            packages.update(package.split())
            if isinstance(error, FileNotFoundError):
                error = f"не найдена команда {error.filename}"
            elif isinstance(error, ImportError):
                error = f"модуль недоступен для текущего Python ({error})"
            print(f"[!] {key} — {error}")

    # При общей проверке различаем базовые фильтры и необязательные
    # нейросети. Проверка одного способа не требует установки остальных.
    checks = {
        "Pillow": (pillow, "python3-pil"),
        "NumPy": (numpy, "python3-numpy"),
        "FFmpeg": (ffmpeg, "ffmpeg"),
        "ffprobe": (lambda: run("ffprobe", "-version").splitlines()[0].split(" Copyright")[0], "ffmpeg"),
        "ASS": (titles, "ffmpeg"),
        "g++": (lambda: run("g++", "-dumpversion"), "g++"),
        "pkg-config": (lambda: run("pkg-config", "--version"), "pkg-config"),
        "Cairo": (lambda: run("pkg-config", "--modversion", "cairo"), "libcairo2-dev"),
        "ImageMagick": (lambda: run(imagemagick(), "-version").splitlines()[0], "imagemagick"),
        "Vulkan": (lambda: library("libvulkan.so.1"), "libvulkan1"),
        "OpenMP": (lambda: library("libgomp.so.1"), "libgomp1"),
        "NCNN": (engine, ""),
    }
    for key, (test, package) in checks.items():
        if key in needed:
            check(key, test, package)

    for name in tasks:
        if name == "upscale":
            continue
        label, requirements = TASKS[name]
        if name in ("actor", "stream") and not missing.intersection(requirements):
            check(name, actor if name == "actor" else lambda: actor("transfer"))
        blocked = missing.intersection((*requirements, name))
        status = "проверьте " + ", ".join(sorted(blocked)) if blocked else "готово"
        print(f"{label} — {status}")

    for method in methods:
        blocked = missing.intersection({"Pillow"})
        if method in MODELS:
            check(method, lambda: model_path(method, None if "NCNN" in missing else engine_path()))
            blocked.update(missing.intersection(neural | {method}))
        if blocked:
            print(f"{method} — проверьте " + ", ".join(sorted(blocked)))
        elif args.probe:
            check(f"Проба {method}", lambda: probe(method))
        elif method in FILTERS:
            print(f"{method} — доступен без модели")
        else:
            print(f"{method} — файлы найдены, для проверки запуска добавьте --probe")
    if packages:
        print("Ubuntu 24.04, системный Python — sudo apt install " + " ".join(sorted(packages)))
    if missing & ({"NCNN"} | MODELS.keys()):
        print("Комплект для Linux x86-64 с моделями — https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0")
    if any(m in MODELS for m in methods) and missing:
        print("Пути, установка и проверка драйвера — references/dependencies.md")
    if methods and not args.method:
        # Без выбора метода отсутствие дополнительных весов не блокирует
        # обычный монтаж. Ошибки реально запущенных проб сохраняем.
        missing.difference_update(neural, MODELS)
    return int(bool(missing))


if __name__ == "__main__":
    raise SystemExit(main())
