"""Локальное увеличение рисунка с сохранением пропорций и фактуры."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

SIZE = (3840, 2160)
# Имена методов совпадают с привычными названиями моделей в локальной команде.
MODELS = {"x4plus": "realesrgan-x4plus", "anime": "realesrgan-x4plus-anime",
          "animevideo": "realesr-animevideov3"}
FILTERS = ("lanczos", "nearest")
METHODS = (*FILTERS, *MODELS)
ENGINE = "realesrgan-ncnn-vulkan"


def locations():
    data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return [Path(data) / "realesrgan", Path("/usr/local/share/realesrgan"),
            Path("/usr/share/realesrgan")]


def engine_path():
    explicit = os.environ.get("REALESRGAN_BIN")
    candidates = ([Path(explicit).expanduser().absolute()] if explicit else
                  [ENGINE, *(root / ENGINE for root in locations())])
    for name in candidates:
        found = shutil.which(str(name))
        if found:
            return Path(found).absolute()
    raise ValueError(f"Нет исполняемого {explicit or ENGINE}. Укажите REALESRGAN_BIN")


def weights(method):
    # NCNN добавляет суффикс масштаба только к именам весов AnimeVideo.
    return MODELS[method] + ("-x4" if method == "animevideo" else "")


def model_path(method, engine=None):
    # Явная настройка приоритетна. Неполную пару файлов нельзя тихо
    # дополнить из другой установки или подменить другой моделью.
    stem = weights(method)
    explicit = os.environ.get("REALESRGAN_MODELS")
    if explicit:
        choices = [Path(explicit).expanduser().absolute()]
    else:
        roots = [engine.parent, engine.resolve().parent] if engine else []
        choices = [root / "models" for root in roots + locations()]
    for folder in dict.fromkeys(choices):
        files = [folder / f"{stem}.{suffix}" for suffix in ("param", "bin")]
        if all(f.is_file() and os.access(f, os.R_OK) and f.stat().st_size for f in files):
            return folder.resolve()
    target = ", ".join(map(str, dict.fromkeys(choices)))
    raise ValueError(f"Нужны {stem}.param и {stem}.bin в одной папке. "
                     f"Проверены {target}. Укажите REALESRGAN_MODELS")


def imagemagick():
    for name in ("magick", "convert"):
        if shutil.which(name):
            return name
    raise ValueError("Нужен ImageMagick с командой magick или convert")


def check_png(path, size):
    from PIL import Image

    # NCNN иногда завершает работу без пригодного файла. Проверяем и после
    # увеличения, и при повторном использовании готовой панели.
    with Image.open(path) as image:
        if image.format != "PNG" or image.size != size:
            raise ValueError(f"{path} — нужен PNG {size}, получено {image.format} {image.size}")
        image.load()


def resize(image, size, method):
    from PIL import Image, ImageOps

    if method == "nearest":
        # У пиксельной графики один исходный пиксель должен занимать целый
        # квадрат. Дробное увеличение приводит к чередованию ширины штрихов.
        factor = size[0] // image.width
        if not factor or size != (image.width * factor, image.height * factor):
            raise ValueError(f"Для nearest нужен целый масштаб. Исходник {image.size}, цель {size}")
        return image.resize(size, Image.Resampling.NEAREST)
    if method == "lanczos":
        return ImageOps.fit(image, size, Image.Resampling.LANCZOS)
    raise ValueError(f"Неизвестный фильтр {method}")


def neural(image, result, size, method, probe):
    timeout = 90 if probe else None
    engine = engine_path()
    models = model_path(method, engine)
    convert = imagemagick()
    temp = result.parent
    source, x4 = temp / "source.png", temp / "x4.png"
    image.save(source)
    # NCNN 20220424 отвергает путь без слова models. Временная ссылка
    # даёт движку привычное имя даже для папки с пробелами и кириллицей.
    (temp / "models").symlink_to(models, target_is_directory=True)
    process = subprocess.run(
        [engine, "-m", "models", "-g", "0", "-t", "0", "-s", "4", "-j", "1:2:2",
         "-n", MODELS[method], "-i", source.name, "-o", x4.name, "-f", "png"],
        cwd=temp, timeout=timeout, stderr=subprocess.PIPE, text=True,
    )
    if process.returncode or not x4.is_file():
        errors = process.stderr.strip()
        if "vkCreateInstance failed" in errors or "invalid gpu device" in errors:
            raise ValueError("Нет доступного устройства Vulkan. Проверьте драйвер и доступ к GPU")
        raise ValueError(f"NCNN не создал изображение. {errors[-300:]}")
    if probe:
        device = next((line.split("]")[0] for line in process.stderr.splitlines()
                       if line.startswith("[0 ")), "")
        if device:
            print(f"Устройство Vulkan — {device[3:]}")
        if "llvmpipe" in device:
            print("Программный Vulkan, обработка может быть медленной")
    check_png(x4, (4 * image.width, 4 * image.height))
    # У постера возможна лишняя строка пикселей. Заполняем прямоугольник
    # с обрезкой от центра, без растяжения лиц или дорисовки полей.
    geometry = "%dx%d" % size
    subprocess.run([convert, x4, "-filter", "Lanczos", "-resize", geometry + "^",
                    "-gravity", "center", "-extent", geometry, "-depth", "8", result],
                   check=True, timeout=timeout, env={**os.environ, "MAGICK_THREAD_LIMIT": "8"})


def enlarge(image, output, size=SIZE, *, method, probe=False):
    if output.suffix.lower() != ".png" or output.exists():
        raise ValueError(f"Укажите новый PNG для результата — {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        result = Path(temp) / "ready.png"
        if method in MODELS:
            neural(image, result, size, method, probe)
        else:
            resize(image, size, method).save(result)
        check_png(result, size)
        os.link(result, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Непрозрачный рисунок или постер")
    parser.add_argument("output", type=Path, help="Новый PNG")
    parser.add_argument("--method", choices=METHODS, required=True, help="Согласованный способ увеличения")
    parser.add_argument("--size", default="3840x2160", help="Ширина x высота, например 2160x3840")
    args = parser.parse_args()
    try:
        from PIL import Image, ImageOps
        width, height = map(int, args.size.lower().split("x"))
        with Image.open(args.source) as original:
            picture = ImageOps.exif_transpose(original)
            if min(width, height) <= 0 or abs(picture.width * height / (picture.height * width) - 1) > .01:
                parser.error("Сначала кадрируйте рисунок под нужные пропорции")
            enlarge(picture.convert("RGB"), args.output, (width, height), method=args.method)
        print(args.output)
    except ImportError:
        parser.error("Нужен Pillow. Запустите sh scripts/check.sh upscale")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
