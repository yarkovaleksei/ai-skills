"""Скачивание разрешённого исходника и согласованная локальная конвертация формата."""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unicodedata

from .catalog import AUDIO_FORMATS, Catalog, MissingFormat, SiteError


MAX_CONVERTED_BYTES = 128 * 1024 * 1024
_ENCODERS = {"mp3": ("libmp3lame", "mp3"), "wav": ("pcm_s16le", "wav"), "ogg": ("libvorbis", "ogg")}


def output_directory() -> Path:
    configured = os.environ.get("ZVUKOGRAM_OUTPUT_DIR", "")
    if configured:
        path = Path(configured).expanduser()
        if not path.is_absolute():
            raise SiteError("ZVUKOGRAM_OUTPUT_DIR должен быть абсолютным путём.")
        return path
    home = Path.home()
    if tool := shutil.which("xdg-user-dir"):
        try:
            output = subprocess.run([tool, "DOWNLOAD"], check=True, capture_output=True,
                                    text=True, timeout=2).stdout.strip()
            if output and Path(output).is_absolute():
                return Path(output) / "zvukogram"
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return home / "Downloads" / "zvukogram"


def audio_format(chunk: bytes) -> str:
    if chunk[:4] in (b"RIFF", b"RF64") and chunk[8:12] == b"WAVE":
        return "wav"
    if chunk.startswith(b"OggS") and (b"\x01vorbis" in chunk[:4096] or b"OpusHead" in chunk[:4096]):
        return "ogg"
    if chunk.startswith(b"ID3") and len(chunk) >= 10:
        return "mp3"
    if len(chunk) >= 4:
        a, b, c = chunk[:3]
        if (a == 0xFF and (b & 0xE0) == 0xE0 and ((b >> 3) & 3) != 1
                and ((b >> 1) & 3) == 1 and (c >> 4) not in (0, 15) and ((c >> 2) & 3) != 3):
            return "mp3"
    raise SiteError("Ответ не распознан как MP3, WAV или OGG; файл не сохранён.")


def target_name(filename: str | None, title: str, sound_id: str, fmt: str) -> str:
    if filename is not None:
        if (not filename or filename != filename.strip() or filename.startswith(".")
                or re.search(r'[<>:"/\\|?*]', filename)
                or any(unicodedata.category(c).startswith("C") for c in filename)
                or len(filename.encode("utf-8", errors="replace")) > 180):
            raise SiteError("filename должно быть простым именем файла, без пути и служебных символов.")
        ext = Path(filename).suffix
        if ext and ext.lower() != "." + fmt:
            raise SiteError(f"Расширение имени не соответствует {fmt.upper()}.")
        return filename if ext else f"{filename}.{fmt}"
    safe_title = re.sub(r"[^\w-]+", "-", title.casefold(), flags=re.UNICODE).strip("-_")[:48]
    return f"{sound_id}-{safe_title or 'sound'}.{fmt}"


def _check_destination(path: Path) -> None:
    if os.path.lexists(path):
        raise SiteError(f"Файл уже существует: {path.name}. Укажите другое имя.")


def _convert(orig: Path, dest: Path, fmt: str) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SiteError("Для локального преобразования нужен FFmpeg в PATH.")
    codec, container = _ENCODERS[fmt]
    args = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
            "-protocol_whitelist", "file", "-f", orig.suffix[1:], "-i", str(orig), "-map", "0:a:0", "-vn",
            "-map_metadata", "-1", "-threads", "1", "-c:a", codec]
    if fmt == "wav":
        args += ["-ar", "48000"]
    args += ["-fs", str(MAX_CONVERTED_BYTES), "-f", container, str(dest)]
    try:
        completed = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
    except (OSError, subprocess.SubprocessError):
        raise SiteError("FFmpeg не смог завершить преобразование.") from None
    if completed.returncode or not dest.is_file() or dest.stat().st_size >= MAX_CONVERTED_BYTES:
        raise SiteError("FFmpeg не создал полный аудиофайл нужного формата.")


def download(catalog: Catalog, sound_id: str, fmt: str = "original",
             filename: str | None = None, allow_conversion: bool = False) -> dict:
    if fmt != "original" and fmt not in AUDIO_FORMATS:
        raise SiteError("Доступные форматы: original, mp3, wav, ogg.")
    sound = catalog.sound(sound_id)
    wanted = sound.source_format if fmt == "original" else fmt
    name = target_name(filename, sound.title, sound_id, wanted)
    root = output_directory()
    try:
        root.mkdir(parents=True, exist_ok=True)
        root = root.resolve(strict=True)
        target = root / name
        _check_destination(target)
        converted = False
        with TemporaryDirectory(prefix=".zvukogram-", dir=root) as scratch:
            tmp = Path(scratch)
            try:
                payload = catalog.download_bytes(sound, wanted)
                origin = audio_format(payload)
                if origin != wanted:
                    raise SiteError(f"Сайт вернул {origin.upper()} вместо {wanted.upper()}; файл не сохранён.")
            except MissingFormat:
                if not allow_conversion or wanted == sound.source_format:
                    raise
                if not shutil.which("ffmpeg"):
                    raise SiteError("Для преобразования нужен FFmpeg в PATH; исходник не скачан.")
                payload = catalog.download_bytes(sound, sound.source_format)
                origin = audio_format(payload)
                if origin != sound.source_format:
                    raise SiteError("Формат исходника не совпал с объявленным на странице.")
                original = tmp / f"source.{origin}"
                original.write_bytes(payload)
                converted = True
            staged = tmp / f"result.{wanted}"
            if converted:
                _convert(original, staged, wanted)
            else:
                staged.write_bytes(payload)
            with staged.open("rb") as stream:
                if audio_format(stream.read(4096)) != wanted:
                    raise SiteError("Сохранённый файл не соответствует выбранному формату.")
                os.fsync(stream.fileno())
            # Жёсткая ссылка публикует готовый файл в той же файловой системе.
            # Существующий файл или символическая ссылка при этом не заменяются.
            os.chmod(staged, 0o600)
            os.link(staged, target)
    except FileExistsError:
        raise SiteError("Имя файла уже занято. Укажите другое имя.") from None
    except OSError as exc:
        raise SiteError(f"Не удалось сохранить аудио в выбранную папку: {exc.strerror or type(exc).__name__}.") from None
    return {
        **sound.payload(), "path": str(target), "output_format": wanted,
        "source_format": origin, "converted": converted, "size_bytes": target.stat().st_size,
    }
