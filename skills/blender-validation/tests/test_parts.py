"""Иерархия конкретной модели не зависит от того, что попало в камеру."""
from test_contact import SceneTests


class PartsTests(SceneTests):
    script = "parts.py"

    def test_scoped_counts_and_absence(self):
        found = self.report("0", "--expect", "Тележка", "MESH", "Стопа", "1",
                            "--expect", "Тележка", "EMPTY", "Прицеп", "1",
                            "--expect", "Прицеп", "MESH", "Клин", "0")
        row, = found["results"]
        self.assertEqual(row["status"], "match")
        self.assertEqual([p["found"] for p in row["parts"]], [["Стопа.001"], ["Прицеп"], []])
        missing = self.report("0", "--expect", "Прицеп", "MESH", "Клин", "1",
                              "--expect", "Тележка", "MESH", "Прицеп", "1", code=4)
        self.assertEqual(missing["violations"], 1)
        self.assertEqual([p["found"] for p in missing["results"][0]["parts"]], [[], []])

    def test_invalid_parent_and_rule(self):
        self.assertIn("нет родителя", self.run_cli("0", "--expect", "Нет", "MESH", "Клин", "0", code=2))
        rule = ("--expect", "Ось", "MESH", "Клин", "1")
        self.run_cli("0", *rule, *rule, code=2)
