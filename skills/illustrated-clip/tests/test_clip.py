"""Локальные проверки на искусственном листе и тоне, без сети и нейросети."""
from pathlib import Path
import shutil
import subprocess
import sys
from importlib.util import find_spec
import tempfile
import unittest

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class ClipTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        sheet = Image.new("RGB", (1672, 941), "black")
        sheet.paste("red", (18, 10, 818, 460))
        sheet.paste("blue", (854, 480, 1654, 930))
        sheet.save(self.root / "лист 1.png")
        self.edit = self.root / "cuts.txt"
        self.edit.write_text("8 0 3 0 лист 1.png\n4 3 7 3 лист 1.png\n"
                             "9 7 10 0 лист 1.png\n", encoding="utf-8")

    def cli(self, operation, *args, ok=True):
        result = subprocess.run([sys.executable, "-B", SCRIPTS / "clip.py", operation,
                                 self.edit, *args], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def tone(self):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:sample_rate=48000:duration=1", "tone.wav"],
                       check=True, cwd=self.root)

    def test_edit_list(self):
        self.assertIn("Планов 3, рисунков 2, кадров 10", self.cli("plan"))
        self.assertIn("кадров 7", self.cli("plan", "--shots", "8", "4"))
        for row in ("1 10 11 800x450+900+0", "7 11 12 0", "8 10 11 0", "1 10 10 0"):
            with self.subTest(row=row):
                original = self.edit.read_text()
                self.edit.write_text(original + row + " лист 1.png\n")
                self.cli("plan", ok=False)
                self.edit.write_text(original)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Нужен FFmpeg")
    def test_music_and_cuts(self):
        self.tone()
        self.cli("render", "tone.wav", "test.mp4", "--cache", "absent", ok=False)
        self.assertFalse((self.root / "test.mp4").exists())
        self.cli("render", "tone.wav", "test.mp4")
        # По цвету проверяем обе границы и длину последней выдержки после кодирования.
        raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", "test.mp4",
                                       "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt",
                                       "rgb24", "-"], cwd=self.root)
        self.assertEqual([r > b for r, b in zip(raw[::3], raw[2::3])],
                         [True]*3 + [False]*4 + [True]*3)
        movie = self.root / "test.mp4"
        before = movie.read_bytes()
        self.cli("render", "tone.wav", "test.mp4", "--shots", "4", "9", ok=False)
        self.assertEqual(movie.read_bytes(), before)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe")
                         and find_spec("numpy"), "Нужны FFmpeg и NumPy")
    def test_audit_with_chapters(self):
        (self.root / "chapters.txt").write_text(
            ";FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/1000\nSTART=0\nEND=400\ntitle=Начало\n")
        self.tone()
        self.cli("render", "tone.wav", "test.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-i", "test.mp4", "-i", "chapters.txt",
                        "-map", "0", "-map_chapters", "1", "-c", "copy", "chapters.mp4"],
                       check=True, cwd=self.root)
        subprocess.run([sys.executable, "-B", SCRIPTS / "audit.py", self.edit, "tone.wav",
                        "chapters.mp4"], check=True, cwd=self.root)

    def test_cache_tracks_pixels(self):
        # Имитируем готовые панели на диске. Проверяем поведение команды
        # без Vulkan, в том числе правку под тем же именем исходного листа.
        from unittest.mock import patch
        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            import clip
        cache = self.root / "kit"

        def ready(image, path, *, method):
            path.parent.mkdir(exist_ok=True)
            image.resize(clip.SIZE).save(path)

        with patch.object(clip, "enlarge", side_effect=ready) as engine:
            clip.panels(clip.timeline(self.edit), cache, True, method="x4plus")
            self.assertEqual(engine.call_count, 2)
            self.edit.write_text(self.edit.read_text().replace("9 7 10", "9 7 12"))
            clip.panels(clip.timeline(self.edit), cache, True, method="x4plus")
            self.assertEqual(engine.call_count, 2)
            file = self.root / "лист 1.png"
            with Image.open(file) as original:
                sheet = original.copy()
            sheet.putpixel((860, 500), (30, 40, 50))
            sheet.save(file)
            clip.panels(clip.timeline(self.edit), cache, True, method="x4plus")
            self.assertEqual(engine.call_count, 3)

            # Прежнее имя x4plus остаётся пригодным для сборки без весов.
            cached = clip.panels(clip.timeline(self.edit), cache, False)
            self.assertTrue(all(p.name.startswith("realesrgan-x4plus-lanczos-") for p in cached.values()))
            clip.panels(clip.timeline(self.edit), cache, True, method="anime")
            self.assertEqual(engine.call_count, 5)
            self.assertEqual(engine.call_args.kwargs["method"], "anime")
            with self.assertRaises(ValueError):
                clip.panels(clip.timeline(self.edit), cache, False)
            self.assertEqual(clip.panels(clip.timeline(self.edit), cache, False, method="x4plus"), cached)

    def test_pixel_grid(self):
        image = Image.new("RGB", (32, 18), "red")
        image.putpixel((1, 1), (0, 0, 255))
        image.save(self.root / "pixel.png")
        command = [sys.executable, "-B", SCRIPTS / "upscale.py", "pixel.png", "result.png",
                   "--method", "nearest", "--size"]
        # Нецелое увеличение разрушило бы равномерную сетку.
        result = subprocess.run([*command, "48x27"], cwd=self.root, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "result.png").exists())
        subprocess.run([*command, "96x54"], cwd=self.root, check=True)
        with Image.open(self.root / "result.png") as output:
            self.assertEqual(output.size, (96, 54))
            self.assertEqual(output.crop((3, 3, 6, 6)).getcolors(), [(9, (0, 0, 255))])
            self.assertEqual(len(output.getcolors()), 2)
