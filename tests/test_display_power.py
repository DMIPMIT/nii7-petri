import unittest
from unittest.mock import patch

from PIL import Image
from nii7.display import WaveshareDisplay


class Panel:
    width = 800
    height = 480

    def __init__(self):
        self.powered = False
        self.fail = False
        self.frames = []

    def init(self):
        self.powered = True
        return 0

    def getbuffer(self, image):
        return image.tobytes()

    def display(self, frame):
        if not self.powered:
            raise RuntimeError("panel asleep")
        if self.fail:
            raise RuntimeError("SPI write failed")
        self.frames.append(frame)

    def sleep(self):
        if not self.powered:
            raise RuntimeError("GPIO already released")
        self.powered = False


class DisplayPowerTests(unittest.TestCase):
    def test_panel_is_off_between_frames_and_can_wake_again(self):
        panel = Panel()
        with patch("nii7.display.importlib.import_module", return_value=panel):
            display = WaveshareDisplay("epd7in5_V2")
            display.show(Image.new("1", (800, 480), 255))
            self.assertFalse(panel.powered)
            display.show(Image.new("1", (800, 480), 0))
            self.assertFalse(panel.powered)
            self.assertEqual(panel.frames, [bytes([255]) * 48000, bytes(48000)])
            display.sleep()  # normal application shutdown must be harmless

    def test_failed_write_does_not_leave_panel_powered(self):
        panel = Panel()
        panel.fail = True
        with patch("nii7.display.importlib.import_module", return_value=panel):
            display = WaveshareDisplay("epd7in5_V2")
            with self.assertRaisesRegex(RuntimeError, "SPI write failed"):
                display.show(Image.new("1", (800, 480), 255))
            self.assertFalse(panel.powered)
            display.sleep()
