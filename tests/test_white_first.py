import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from nii7.display import WaveshareDisplay
from nii7.epd75_white_first import build_white_first_lut, show_white_first


class WhiteFirstLutTests(unittest.TestCase):
    def test_white_phase_replaces_first_group_and_preserves_remaining_groups(self):
        stock = [0x10] * 42
        result = build_white_first_lut(stock)
        self.assertEqual(result[:6], [0x20, 30, 0, 0, 0, 1])
        self.assertEqual(result[6:], stock[6:])
        self.assertEqual(len(result), 42)

    def test_stock_table_must_have_seven_groups(self):
        with self.assertRaises(ValueError):
            build_white_first_lut([0] * 36)

    def test_show_applies_white_first_tables_and_restores_standard_init(self):
        driver = MagicMock()
        driver.LUT_VCOM_7IN5_V2 = [0] * 42
        driver.LUT_WW_7IN5_V2 = [0] * 42
        driver.LUT_BW_7IN5_V2 = [0] * 42
        driver.LUT_WB_7IN5_V2 = [0] * 42
        driver.LUT_BB_7IN5_V2 = [0] * 42
        buffer = bytes(48000)
        show_white_first(driver, buffer)
        driver.init.assert_called_once_with()
        driver.SetLut.assert_called_once()
        driver.display.assert_called_once_with(buffer)
        tables = driver.SetLut.call_args[0]
        self.assertEqual(tables[1][:6], [0] * 6)
        self.assertEqual(tables[2][:6], [0x20, 30, 0, 0, 0, 1])
        self.assertEqual(tables[3][:6], [0x20, 30, 0, 0, 0, 1])

    def test_white_first_request_uses_safe_stock_refresh(self):
        driver = MagicMock()
        driver.width = 800
        driver.height = 480
        driver.getbuffer.return_value = bytes(48000)
        for name in ("VCOM", "WW", "BW", "WB", "BB"):
            setattr(driver, f"LUT_{name}_7IN5_V2", [0] * 42)
        module = MagicMock()
        module.EPD.return_value = driver
        with patch("nii7.display.importlib.import_module", return_value=module):
            display = WaveshareDisplay("epd7in5_V2", refresh_mode="white-first")
            display.show(Image.new("1", (800, 480), 1))
        driver.SetLut.assert_not_called()
        driver.init.assert_called_once_with()
        driver.Clear.assert_called_once_with()
        driver.display.assert_called_once_with(bytes(48000))


if __name__ == "__main__":
    unittest.main()
