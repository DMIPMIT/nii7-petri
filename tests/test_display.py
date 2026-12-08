import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from nii7.display import PNGDisplay, WaveshareDisplay


class DisplayTests(unittest.TestCase):
    def test_png_display_writes_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "frame.png"
            display = PNGDisplay(path)
            display.show(Image.new("1", (400, 240), 1))
            with Image.open(path) as image:
                self.assertEqual(image.size, (400, 240))

    def test_waveshare_adapter_uses_lazy_driver(self):
        driver = MagicMock(spec=["width", "height", "getbuffer", "init", "display"])
        driver.width = 800
        driver.height = 480
        driver.getbuffer.side_effect = lambda image: b"frame"
        with patch("nii7.display.importlib.import_module", return_value=driver) as loader:
            display = WaveshareDisplay("epd7in5_V2")
            loader.assert_not_called()
            display.show(Image.new("L", (800, 480), 255))
            loader.assert_called_once_with("waveshare_epd.epd7in5_V2")
            driver.init.assert_called_once()
            driver.display.assert_called_once_with(b"frame")

    def test_waveshare_adapter_supports_epd_object_and_vertical_flip(self):
        module = MagicMock()
        driver = MagicMock()
        driver.width = 400
        driver.height = 300
        module.EPD.return_value = driver

        def check_rotation(image):
            self.assertEqual(image.getpixel((399, 299)), 0)
            return b"frame"

        driver.getbuffer.side_effect = check_rotation
        with patch("nii7.display.importlib.import_module", return_value=module):
            display = WaveshareDisplay("epd4in2", rotate_180=True)
            image = Image.new("1", (400, 300), 1)
            image.putpixel((0, 0), 0)
            display.show(image)
            module.EPD.assert_called_once_with()
            driver.display.assert_called_once_with(b"frame")

    def test_waveshare_adapter_rejects_failed_initialization(self):
        driver = MagicMock(spec=["width", "height", "getbuffer", "init", "display", "Clear"])
        driver.width = 640
        driver.height = 384
        driver.init.return_value = -1
        driver.getbuffer.return_value = b"frame"
        with patch("nii7.display.importlib.import_module", return_value=driver):
            display = WaveshareDisplay("epd7in5")
            with self.assertRaisesRegex(RuntimeError, "initialization"):
                display.show(Image.new("1", (640, 384), 1))
        driver.display.assert_not_called()

    def test_black_prime_restores_black_before_game_frame(self):
        driver = MagicMock(spec=["width", "height", "getbuffer", "init", "display", "Clear"])
        driver.width = 800
        driver.height = 480
        driver.getbuffer.side_effect = lambda image: (
            b"black" if image.getextrema() == (0, 0) else b"frame"
        )
        with patch("nii7.display.importlib.import_module", return_value=driver):
            display = WaveshareDisplay("epd7in5_V2")
            display.black_prime = True
            display.show(Image.new("1", (800, 480), 255))
        self.assertEqual(driver.init.call_count, 2)
        self.assertEqual(driver.display.call_args_list[0][0][0], b"black")
        self.assertEqual(driver.display.call_args_list[1][0][0], b"frame")
        driver.Clear.assert_not_called()

    def test_fast_black_prime_uses_fast_init_for_game_frame(self):
        driver = MagicMock(spec=[
            "width", "height", "getbuffer", "init", "init_fast", "display", "Clear"
        ])
        driver.width = 800
        driver.height = 480
        driver.getbuffer.side_effect = lambda image: (
            b"black" if image.getextrema() == (0, 0) else b"frame"
        )
        with patch("nii7.display.importlib.import_module", return_value=driver):
            display = WaveshareDisplay("epd7in5_V2", refresh_mode="fast", black_prime=True)
            display.show(Image.new("1", (800, 480), 255))
        driver.init.assert_called_once_with()
        driver.init_fast.assert_called_once_with()
        self.assertEqual(driver.display.call_args_list[0][0][0], b"black")
        self.assertEqual(driver.display.call_args_list[1][0][0], b"frame")
        driver.Clear.assert_not_called()


if __name__ == "__main__":
    unittest.main()
