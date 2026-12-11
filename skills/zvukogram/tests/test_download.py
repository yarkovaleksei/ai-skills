"""Проверки формата и границ сохранения без сети. Тестовое аудио создаётся в памяти."""

import io
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import wave

from zvukogram_ai.catalog import BASE, MissingFormat, SiteError, Sound
from zvukogram_ai.download import audio_format, download, target_name


def wave_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        w.writeframes(b"\0\0" * 800)
    return buf.getvalue()


class DownloadTests(TestCase):
    def setUp(self):
        self.f = TemporaryDirectory()
        self.addCleanup(self.f.cleanup)
        self.root = Path(self.f.name)
        env = patch.dict(os.environ, {"ZVUKOGRAM_OUTPUT_DIR": self.f.name})
        env.start()
        self.addCleanup(env.stop)
        self.catalog = Mock()
        self.catalog.sound.return_value = Sound("7", "Стук в дверь", BASE+"/zvuk/7/",
                                              BASE+"/mp3/01/sound.mp3", 1, None, "mp3", ("mp3", "wav", "ogg"))

    def test_native_save_and_no_overwrite(self):
        self.catalog.download_bytes.return_value = wave_bytes()
        result = download(self.catalog, "7", "wav", "щелчок")
        self.assertEqual(result["path"], str(self.root / "щелчок.wav"))
        self.assertEqual(result["output_format"], "wav")
        self.assertFalse(result["converted"])
        self.assertEqual(result["source_format"], "wav")
        self.assertEqual(Path(result["path"]).read_bytes(), wave_bytes())
        with self.assertRaisesRegex(SiteError, "существует"):
            download(self.catalog, "7", "wav", "щелчок")
        self.catalog.download_bytes.assert_called_once()

    def test_path_escape_wrong_format_and_preexisting_symlink_blocked(self):
        for name in ("../done", "/tmp/file", "file\x00.mp3", "a\\b", "x.wav"):
            with self.subTest(name=name), self.assertRaises(SiteError):
                target_name(name, "A", "1", "mp3")
        (self.root / "out.wav").symlink_to(self.root / "unwritten.wav")
        with self.assertRaisesRegex(SiteError, "существует"):
            download(self.catalog, "7", "wav", "out")
        self.catalog.download_bytes.assert_not_called()

    def test_denial_never_uses_conversion_or_preview(self):
        self.catalog.download_bytes.side_effect = SiteError("Лимит площадки")
        with self.assertRaisesRegex(SiteError, "Лимит"):
            download(self.catalog, "7", "wav", allow_conversion=True)
        self.catalog.download_bytes.assert_called_once()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_audio_leaves_no_file(self):
        self.catalog.download_bytes.return_value = b"<html>Not audio</html>"
        with self.assertRaises(SiteError):
            download(self.catalog, "7", "wav")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_ffmpeg_conversion_is_opt_in_for_explicit_missing(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg unavailable")
        self.catalog.sound.return_value = Sound("7", "Клик", BASE+"/zvuk/7/", BASE+"/wav/01/sound.wav",
                                              1, None, "wav", ("wav", "ogg"))
        self.catalog.download_bytes.side_effect = [MissingFormat("Нет OGG"), MissingFormat("Нет OGG"), wave_bytes()]
        with self.assertRaises(MissingFormat):
            download(self.catalog, "7", "ogg")
        r = download(self.catalog, "7", "ogg", allow_conversion=True)
        self.assertTrue(r["converted"])
        self.assertEqual(r["source_format"], "wav")
        self.assertEqual(audio_format(Path(r["path"]).read_bytes()), "ogg")
