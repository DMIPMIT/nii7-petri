"""Regression for spidev 3.x: open() twice leaks the first descriptor."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, patch


class SPI:
    def __init__(self):
        self.current = None
        self.open_handles = set()
        self.serial = 0

    def open(self, bus, device):
        self.serial += 1
        self.current = self.serial
        self.open_handles.add(self.current)

    def close(self):
        self.open_handles.discard(self.current)
        self.current = None


class SPILifecycleTests(unittest.TestCase):
    def test_black_prime_reinitialization_does_not_leak_spi_handles(self):
        spi = SPI()
        gpio = MagicMock()
        rpi = types.ModuleType("RPi")
        rpi.GPIO = gpio
        spidev = types.ModuleType("spidev")
        spidev.SpiDev = lambda: spi
        path = Path(__file__).resolve().parents[1] / "vendor/waveshare_epd/epdconfig.py"
        spec = importlib.util.spec_from_file_location("epdconfig_under_test", str(path))
        module = importlib.util.module_from_spec(spec)
        modules = {"RPi": rpi, "RPi.GPIO": gpio, "spidev": spidev,
                   spec.name: module}
        with patch.dict(sys.modules, modules), patch("os.path.exists", return_value=True):
            spec.loader.exec_module(module)
        for _ in range(3):
            module.module_init()  # full black frame
            module.module_init()  # fast initialization for game frame
            module.module_exit()
            self.assertEqual(spi.open_handles, set())
        self.assertEqual(spi.serial, 6)
