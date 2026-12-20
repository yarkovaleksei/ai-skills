"""Проверка монтажных границ, неполного охвата и повтора из отчёта."""
import json
import shlex
import subprocess

from test_contact import SceneTests


class MontageTests(SceneTests):
    script = "montage.py"

    def setUp(self):
        self.input_file = self.scene.with_name("Планы проекта.json")

    def segment(self, start, end, **options):
        return {"start": start, "end": end, "blend": self.scene.name, "scene": "Scene",
                "pairs": [["Клин", "Плита"]], **options}

    def write_map(self, *segments):
        self.input_file.write_text(json.dumps(segments, ensure_ascii=False), encoding="utf-8")

    def test_intervals_and_replay(self):
        self.write_map(self.segment(0, 6, cuts=[4], pairs=[["Клин", "Плита"], ["Шнур", "Плита"]]))
        data = self.report()
        self.assertEqual((data["mapped_frames"], data["requested"], data["checked"]), (7, 14, 14))
        wedge, cord = data["segments"][0]["pairs"]
        for pair, expected in [(wedge, [(0, 0), (1, 1), (2, 3), (4, 5), (6, 6)]),
                               (cord, [(0, 1), (2, 3), (4, 5), (6, 6)])]:
            self.assertEqual([(i["start"], i["end"]) for i in pair["intervals"]], expected)
            expanded = []
            for span in pair["intervals"]:
                self.assertEqual(span["example"], pair["results"][span["start"]])
                expanded.extend((f, span["status"]) for f in range(span["start"], span["end"] + 1))
            self.assertEqual(expanded, [(r["frame"], r["status"]) for r in pair["results"]])
        self.assertTrue(all(r["status"] == "crossing" for r in cord["results"]))
        self.assertAlmostEqual(cord["results"][0]["point_world"][1], 4, places=5)
        path = self.input_file.with_name("повтор.json")
        replay = shlex.split(wedge["intervals"][3]["repeat"])
        subprocess.run([*replay, "--json", path], check=True, capture_output=True)
        segment, = json.loads(path.read_text(encoding="utf-8"))["segments"]
        pair, = segment["pairs"]
        self.assertEqual(pair["results"], wedge["results"][4:6])

    def test_insert_and_return(self):
        insert = self.scene.with_name("Вставка.blend")
        insert.write_bytes(self.original)
        self.write_map(self.segment(2, 2), self.segment(3, 3, blend=insert.name), self.segment(4, 5))
        data = self.report()
        self.assertEqual(data["counts"], {"crossing": 4})
        spans = [i for s in data["segments"] for i in s["pairs"][0]["intervals"]]
        self.assertEqual([(i["start"], i["end"]) for i in spans], [(2, 2), (3, 3), (4, 5)])
        self.assertEqual(insert.read_bytes(), self.original)

    def test_partial_coverage(self):
        self.write_map(self.segment(0, 0, blend="Нет.blend"), self.segment(1, 1, scene="Другая"),
                       self.segment(2, 5, pairs=[["Нет", "Плита"], ["Секция", "Оболочка"]]))
        data = self.report(code=3)
        self.assertEqual((data["requested"], data["checked"]), (10, 3))
        missing, wrong, valid = data["segments"]
        self.assertIn("Нет.blend", missing["reason"])
        self.assertIn("Scene", wrong["reason"])
        absent, measured = valid["pairs"]
        self.assertIn("нет объекта", absent["reason"])
        first, skip, last = measured["intervals"]
        self.assertEqual((first["end"], skip["start"], last["start"], last["end"]), (2, 3, 4, 5))
        self.assertIn("Секция", skip["example"]["reason"])

    def test_invalid_map_and_range(self):
        self.write_map(self.segment(0, 2), self.segment(2, 3))
        self.assertIn("перекрытий", self.run_cli(code=2))
        self.write_map(self.segment(0, 1, cuts=[2]))
        self.assertIn("склейки", self.run_cli(code=2))
        self.write_map(self.segment(0, 1), self.segment(2, 3))
        self.assertIn("нет в карте", self.run_cli("--only", "1", "3", "Клин", "Плита", code=2))
