"""Проверки данных панели без сети и без запуска воспроизведения."""

from unittest import TestCase
from unittest.mock import patch

from zvukogram_ai.catalog import BASE, Sound
from zvukogram_ai.server import show_player


class PlayerTests(TestCase):
    def test_selected_sounds_keep_metadata_and_skip_duplicates(self):
        sound = Sound("7", "Короткий стук", BASE + "/zvuk/7/", BASE + "/mp3/01/sample.mp3",
                      2, None, "mp3", ("mp3",))
        with patch("zvukogram_ai.server._catalog") as catalog:
            catalog.sound.return_value = sound
            result = show_player(["7", "7"])
            catalog.sound.assert_called_once_with("7")
        self.assertEqual(result["sounds"], [sound.payload()])
