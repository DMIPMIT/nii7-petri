import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from nii7.display import WaveshareDisplay


class FastDisplayTests(unittest.TestCase):
    def _images(self):
        first = Image.new("1", (800, 480), 1)
        second = first.copy()
        second.putpixel((10, 12), 0)
        return first, second

    def _module(self, driver):
        module = MagicMock()
        module.EPD.return_value = driver
        driver.width = 800
        driver.height = 480
        driver.getbuffer.return_value = bytes(800 * 480 // 8)
        return module

    def test_fast_mode_restores_settings_and_uses_fast_after_initial_clean(self):
        driver = MagicMock(spec=[
            "width", "height", "getbuffer", "init", "init_fast", "display", "Clear", "sleep"
        ])
        first, second = self._images()
        with patch("nii7.display.importlib.import_module", return_value=self._module(driver)):
            display = WaveshareDisplay("epd7in5_V2", refresh_mode="fast")
            display.show(first)
            display.show(second)
        self.assertEqual(driver.init.call_count, 2)
        driver.init_fast.assert_called_once_with()
        driver.Clear.assert_called_once_with()
        self.assertEqual(driver.display.call_count, 2)

    def test_fast_refresh_falls_back_to_standard_init(self):
        driver = MagicMock(spec=["width", "height", "getbuffer", "init", "display", "Clear", "sleep"])
        first, second = self._images()
        with patch("nii7.display.importlib.import_module", return_value=self._module(driver)):
            display = WaveshareDisplay("epd7in5_V2", refresh_mode="fast")
            display.show(first)
            display.show(second)
        self.assertEqual(driver.init.call_count, 2)


if __name__ == "__main__":
    unittest.main()
