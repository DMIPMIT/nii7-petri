import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from nii7.main import main
from nii7.simulation import World


class MainTests(unittest.TestCase):
    def test_corrupt_director_ledger_does_not_stop_game_or_erase_counter(self):
        with tempfile.TemporaryDirectory() as directory:
            state=Path(directory)/'world.json'
            ledger=Path(directory)/'jev-ledger.json';ledger.write_text('{}')
            key=Path(directory)/'fake-key';key.write_text('fake-test-key');key.chmod(0o600)
            world=World(seed=1);world.jev_hints=17
            with patch('nii7.main.WaveshareDisplay') as display, \
                    patch('nii7.main.load_world',return_value=world), \
                    patch('nii7.main.save_world'), \
                    patch.dict('nii7.main.os.environ',{'NII7_JEV_ENABLED':'1','NII7_JEV_KEY_FILE':str(key)}):
                display.return_value.width=800;display.return_value.height=480
                self.assertEqual(main(['--hardware','--once','--state',str(state)]),0)
                display.return_value.show.assert_called_once()
            self.assertEqual(world.jev_hints,17)
            self.assertEqual(ledger.read_text(),'{}')

    def test_hardware_applies_director_choice_and_saves_existing_world(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "world.json"
            world = World(seed=7)
            world.tick = 178
            with patch("nii7.main.WaveshareDisplay") as display_class, \
                    patch("nii7.main.load_world", return_value=world) as load, \
                    patch("nii7.main.save_world") as save, \
                    patch("nii7.main.EventDirector") as director_class:
                display_class.return_value.width = 800
                display_class.return_value.height = 480
                director = director_class.from_environment.return_value
                director.poll.return_value = "RAIN"
                director.hint_count=1
                director.last_choice='RAIN'
                director.status='ready'
                main(["--hardware", "--once", "--state", str(state)])
            load.assert_called_once_with(state, seed=7, strict=True)
            director.poll.assert_called_once_with(world)
            director.close.assert_called_once_with()
            self.assertEqual(save.call_count,2)  # calendar reservation + final world
            save.assert_called_with(world, state)
            self.assertEqual(world.tick, 179)
            self.assertEqual(world.active_event["kind"], "RAIN")
            self.assertEqual(world.active_event["source"], "JEV")
            self.assertEqual(world.jev_hints,1)

    def test_png_cli_advances_world_and_writes_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preview.png"
            output = io.StringIO()
            with redirect_stdout(output):
                result = main(["--png", str(path), "--steps", "5", "--seed", "17"])
            self.assertEqual(result, 0)
            with Image.open(path) as image:
                self.assertEqual(image.size, (800, 600))
            self.assertIn("CYCLE 000005", output.getvalue())

    def test_hardware_cli_passes_refresh_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("nii7.main.WaveshareDisplay") as display_class:
                display_class.return_value.width = 400
                display_class.return_value.height = 300
                with patch("nii7.main.load_world", return_value=World(seed=1)):
                    with patch("nii7.main.save_world"):
                        with patch.dict("nii7.main.os.environ", {"NII7_VFLIP": "1"}):
                            result = main([
                                "--hardware", "--once",
                                "--state", str(Path(directory) / "world.json"),
                                "--full-refresh-seconds", "123",
                            ])
            self.assertEqual(result, 0)
            display_class.assert_called_once_with(
                "epd4in2", rotate_180=True, full_refresh_seconds=123, refresh_mode="full"
            )

    def test_hardware_cli_accepts_fast_refresh_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("nii7.main.WaveshareDisplay") as display_class:
                display_class.return_value.width = 800
                display_class.return_value.height = 480
                with patch("nii7.main.load_world", return_value=World(seed=1)):
                    with patch("nii7.main.save_world"):
                        result = main([
                            "--hardware", "--once",
                            "--state", str(Path(directory) / "world.json"),
                            "--epd-module", "epd7in5_V2",
                            "--refresh-mode", "fast",
                        ])
            self.assertEqual(result, 0)
            display_class.assert_called_once_with(
                "epd7in5_V2",
                rotate_180=False,
                full_refresh_seconds=21600,
                refresh_mode="fast",
            )

    def test_hardware_once_draws_immediately_at_non_frame_tick(self):
        with tempfile.TemporaryDirectory() as directory:
            world = World(seed=1)
            world.tick = 178
            with patch("nii7.main.WaveshareDisplay") as display_class:
                display_class.return_value.width = 640
                display_class.return_value.height = 384
                with patch("nii7.main.load_world", return_value=world):
                    with patch("nii7.main.save_world"):
                        result = main([
                            "--hardware", "--once",
                            "--state", str(Path(directory) / "world.json"),
                            "--epd-module", "epd7in5",
                            "--frame-seconds", "180",
                        ])
            self.assertEqual(result, 0)
            display_class.return_value.show.assert_called_once()

    def test_hardware_success_is_logged_with_driver_and_resolution(self):
        with tempfile.TemporaryDirectory() as directory:
            output = io.StringIO()
            with patch("nii7.main.WaveshareDisplay") as display_class:
                display_class.return_value.width = 640
                display_class.return_value.height = 384
                display_class.return_value.module_name = "epd7in5"
                with patch("nii7.main.load_world", return_value=World(seed=1)):
                    with patch("nii7.main.save_world"):
                        with redirect_stdout(output):
                            result = main([
                                "--hardware", "--once",
                                "--state", str(Path(directory) / "world.json"),
                                "--epd-module", "epd7in5",
                            ])
            self.assertEqual(result, 0)
            self.assertIn("DISPLAY_OK", output.getvalue())
            self.assertIn("driver=epd7in5", output.getvalue())
            self.assertIn("640x384", output.getvalue())

    def test_hardware_cli_enables_black_prime_from_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("nii7.main.WaveshareDisplay") as display_class:
                display_class.return_value.width = 800
                display_class.return_value.height = 480
                with patch("nii7.main.load_world", return_value=World(seed=1)):
                    with patch("nii7.main.save_world"):
                        with patch.dict("nii7.main.os.environ", {"NII7_BLACK_PRIME": "1"}):
                            result = main([
                                "--hardware", "--once",
                                "--state", str(Path(directory) / "world.json"),
                                "--epd-module", "epd7in5_V2",
                            ])
            self.assertEqual(result, 0)
            display_class.assert_called_once_with(
                "epd7in5_V2",
                rotate_180=False,
                full_refresh_seconds=21600,
                refresh_mode="full",
                black_prime=True,
            )


if __name__ == "__main__":
    unittest.main()
