"""Проверка рабочего каталога, рисованных деталей, потоковой сборки и сверки копий."""
import json
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from importlib.util import find_spec

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
CAIRO = shutil.which("g++") and shutil.which("pkg-config") and sp.run(
    ["pkg-config", "--exists", "cairo"]).returncode == 0


class ProjectTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def cli(self, name, *args, ok=True):
        result = sp.run([sys.executable, "-B", SCRIPTS / (name+".py"), *args], cwd=self.root,
                        capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout.strip() if ok else result.stderr

    def test_project(self):
        (self.root/".git").mkdir()
        prompt = self.cli("project", "klip", "Городские часы", "--inventory")
        folder = self.root / "klip"
        self.assertEqual(prompt, "$illustrated-clip Прочитай klip/START.txt и продолжай.")
        nested = self.cli("project", self.root/"song/klip", "Осень")
        self.assertEqual(nested, "$illustrated-clip Прочитай song/klip/START.txt и продолжай.")
        self.assertFalse((self.root/"song/klip/docs/grafika.md").exists())
        self.assertTrue((folder/"docs/grafika.md").is_file())
        self.assertFalse((folder/"final").exists())
        (folder/"START.txt").write_text("Шаг 4")
        self.cli("project", "klip", "Другое", ok=False)
        self.assertEqual((folder/"START.txt").read_text(), "Шаг 4")

    def test_layer(self):
        src = Image.new("RGBA", (16, 5), (30, 60, 120, 0))
        src.paste((50, 80, 120, 255), (8, 0, 16, 5))
        args = ("clip", "layer", "поза.png", "--cache", "cache", "--scale", "3", "--method", "lanczos")
        src.save(self.root/"поза.png")
        first = self.cli(*args)
        self.assertEqual(self.cli(*args), first)
        with Image.open(self.root/first) as out:
            self.assertEqual(out.size, (48, 15))
            self.assertEqual(out.mode, "RGBA")
            self.assertEqual(out.getpixel((0, 0))[3], 0)
            self.assertEqual(out.getpixel((47, 0))[3], 255)
        src.putpixel((0, 0), (30, 60, 120, 255))
        src.save(self.root/"поза.png")
        self.assertNotEqual(first, self.cli(*args))
        self.cli(*args[:-1], "anime", ok=False)

    def compile(self, source, target):
        flags = shlex.split(sp.check_output(["pkg-config", "--cflags", "--libs", "cairo"], text=True))
        sp.run(["g++", "-std=c++17", "-I", SCRIPTS, source, *flags, "-o", target],
               cwd=self.root, check=True)

    @unittest.skipUnless(CAIRO, "Нужны C++17 и Cairo")
    def test_cutouts(self):
        self.compile(SCRIPTS.parent/"tests/cutout.cpp", "check")
        sp.run(["./check"], cwd=self.root, check=True)

    @unittest.skipUnless(CAIRO and shutil.which("ffmpeg") and shutil.which("ffprobe")
                         and find_spec("numpy"), "Нужны Cairo, FFmpeg и NumPy")
    def test_stream(self):
        self.compile(SCRIPTS/"transfer.cpp", "draw")
        def ff(*args):
            sp.run(["ffmpeg", "-nostdin", "-v", "error", *args], cwd=self.root, check=True)
        for freq in (443, 660):
            ff("-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration=1",
               "-ac", "2", f"{freq}.wav")
        Image.new("RGB", (16, 9)).save(self.root/"фон.png")
        sheet = self.root/"kadry.txt"
        sheet.write_text("8 0 5 - фон.png\n4 5 10 - фон.png\n")
        deps = self.root/"deps.json"
        dep = self.root/"рука.txt"
        dep.write_text("A")
        deps.write_text(json.dumps({"8": [], "4": ["рука.txt"]}))
        opts = ("--renderer", "./draw", "--cache", "cache", "--deps", deps, "--jobs", "2")
        def render(name, *extra, wav="443.wav", ok=True):
            return self.cli("stream", sheet, wav, name, *opts, *extra, ok=ok)
        render("first.mp4")
        render("first.mp4", ok=False)
        self.assertEqual(render("sound.mp4", wav="660.wav").count("Кэш плана"), 2)
        dep.write_text("B")
        log = render("next.mp4")
        self.assertIn("Кэш плана 8", log)
        self.assertNotIn("Кэш плана 4", log)
        self.cli("audit", sheet, "443.wav", "next.mp4", "--strict", "--same-video", "first.mp4",
                 "--same-audio", "first.mp4")
        self.cli("audit", sheet, "443.wav", "first.mp4", "--same-audio", "sound.mp4", ok=False)
        # Другая версия второй сцены. Первая совпадает с допуском на сжатие.
        ff("-i", "first.mp4", "-vf", "drawbox=color=black:t=fill:enable='gte(n,5)'",
           "-c:a", "copy", "changed.mp4")
        diff = ("audit", sheet, "443.wav", "changed.mp4", "--compare", "first.mp4", "--max-error", "5")
        self.assertIn("Превышено", self.cli(*diff, ok=False))
        self.cli(*diff, "--except-shots", "4")
        self.cli(*diff, "--except-shots", "4", "8", ok=False)
        render("short.mp4", "--shots", "4", "4")
        self.cli("audit", sheet, "443.wav", "short.mp4", "--shots", "4", "4", "--strict")
        render("probe.mp4", "--height", "2160", "--shots", "8", "8")
        self.cli("audit", sheet, "443.wav", "probe.mp4", "--shots", "8", "8", "--4k", "--strict")
        render("hd.mp4", "--height", "1080")
        self.cli("audit", sheet, "443.wav", "hd.mp4", "--1080p", "--compare", "first.mp4",
                 "--max-error", "5")
        ff("-i", "first.mp4", "-i", "443.wav", "-map", "0:v", "-map", "1:a", "-t", "0.4",
           "-c:v", "copy", "-c:a", "pcm_s16le", "master.mov")
        self.cli("audit", sheet, "443.wav", "master.mov", "--pcm", "--strict",
                 "--same-video", "first.mp4")
        self.cli("audit", sheet, "660.wav", "master.mov", "--pcm", ok=False)
        sheet.write_text("8 0 4 - фон.png\n4 4 10 - фон.png\n")
        self.assertNotIn("Кэш плана", render("time.mp4"))
        with (self.root/"draw").open("ab") as binary:
            binary.write(b"v2")
        self.assertNotIn("Кэш плана", render("other.mp4"))
        for video in (self.root/"cache").glob("*/video.mp4"):
            video.write_bytes(b"broken")
        self.assertIn("Повреждён", render("bad.mp4", ok=False))
        deps.write_text('{"8":[]}')
        self.assertIn("плана 4", render("error.mp4", ok=False))
        self.assertFalse((self.root/"error.mp4").exists())
