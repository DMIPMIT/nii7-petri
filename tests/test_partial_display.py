import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from nii7.display import WaveshareDisplay


class PartialDisplayTests(unittest.TestCase):
    def setUp(self):
        self.module = MagicMock()
        self.driver = MagicMock()
        self.driver.width = 400
        self.driver.height = 300
        self.driver.getbuffer.return_value = [255] * (400 * 300 // 8)
        self.module.EPD.return_value = self.driver
        self.first = Image.new("1", (400, 300), 1)
        self.second = self.first.copy()
        self.second.putpixel((10, 12), 0)

    def _display(self, **kwargs):
        return WaveshareDisplay("epd4in2", **kwargs)

    def test_every_frame_uses_full_refresh_and_clear(self):
        with patch("nii7.display.importlib.import_module", return_value=self.module):
            display = self._display()
            display.show(self.first)
            display.show(self.second)
        self.assertEqual(self.driver.Clear.call_count, 2)
        self.assertEqual(self.driver.init.call_count, 2)
        self.assertEqual(self.driver.display.call_count, 2)
        self.driver.EPD_4IN2_PartialDisplay.assert_not_called()

    def test_identical_frames_still_refresh_to_prevent_stale_panel(self):
        with patch("nii7.display.importlib.import_module", return_value=self.module):
            display = self._display()
            display.show(self.first)
            display.show(self.first.copy())
        self.assertEqual(self.driver.display.call_count, 2)
        self.driver.EPD_4IN2_PartialDisplay.assert_not_called()

    def test_periodic_full_refresh_clears_accumulated_ghosting(self):
        with patch("nii7.display.time.monotonic", return_value=0.0) as clock:
            with patch("nii7.display.importlib.import_module", return_value=self.module):
                display = self._display(full_refresh_seconds=10)
                display.show(self.first)
                clock.return_value = 20.0
                display.show(self.second)
        self.assertEqual(self.driver.display.call_count, 2)
        self.driver.EPD_4IN2_PartialDisplay.assert_not_called()

    def test_partial_failure_setting_cannot_disable_full_refresh(self):
        self.driver.EPD_4IN2_PartialDisplay.side_effect = RuntimeError("unsupported")
        with patch("nii7.display.importlib.import_module", return_value=self.module):
            display = self._display()
            display.show(self.first)
            display.show(self.second)
        self.assertEqual(self.driver.display.call_count, 2)
        self.assertEqual(self.driver.init.call_count, 2)


if __name__ == "__main__":
    unittest.main()
