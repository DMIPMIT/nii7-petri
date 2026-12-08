"""Refresh decisions exercised at the physical driver boundary."""
import unittest
from unittest.mock import patch
from PIL import Image
from nii7.display import WaveshareDisplay

class Clock:
    now = 100.0
    def __call__(self): return self.now

class Panel:
    width, height = 8, 2
    def __init__(self, clock):
        self.clock=clock; self.powered=False; self.mode=None; self.frames=[]; self.fail=None
    def init(self): self.powered=True; self.mode='full'; return 0
    def init_fast(self):
        if self.fail=='init_fast': self.fail=None; raise RuntimeError('fast init failed')
        self.mode='fast'; return 0
    def getbuffer(self, image): return image.tobytes()
    def Clear(self): self.display(bytes([255,255]))
    def display(self, data):
        if not self.powered: raise RuntimeError('panel asleep')
        if self.fail=='display': self.fail=None; raise RuntimeError('write failed')
        self.frames.append((self.mode, data)); self.clock.now+=2
    def sleep(self):
        if self.fail=='sleep': self.fail=None; raise RuntimeError('sleep failed')
        self.powered=False; self.clock.now+=1

class RefreshCadenceTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock();self.panel=Panel(self.clock)
        self.loader=patch('nii7.display.importlib.import_module',return_value=self.panel)
        self.timer=patch('nii7.display.time.monotonic',self.clock)
        self.loader.start();self.timer.start()
        self.addCleanup(self.loader.stop);self.addCleanup(self.timer.stop)
        self.first=Image.new('1',(8,2),255);self.first.putpixel((0,0),0)
        self.second=self.first.copy();self.second.putpixel((7,1),0)
        self.display=WaveshareDisplay('epd7in5_V2',refresh_mode='fast',black_prime=True,full_refresh_seconds=900)

    def test_ordinary_fast_frame_sends_only_game_after_initial_clean(self):
        self.display.show(self.first);self.display.show(self.second)
        self.assertEqual(self.panel.frames,[('full',b'\0\0'),('fast',b'\x7f\xff'),('fast',b'\x7f\xfe')])
        self.assertFalse(self.panel.powered)

    def test_clean_deadline_uses_completion_and_is_not_reset_by_fast_frames(self):
        self.display.show(self.first)  # complete at105, next clean due1005
        self.clock.now=1001
        self.display.show(self.second) # complete1004; must not postpone cleaning
        self.clock.now=1005
        self.display.show(self.first)
        self.assertEqual([mode for mode,_ in self.panel.frames],['full','fast','fast','full','fast'])

    def test_no_more_than_five_fast_frames_between_clean_frames(self):
        self.display.full_refresh_seconds=999999
        self.display.show(self.first)
        for _ in range(5):self.display.show(self.second)
        self.assertEqual(len(self.panel.frames),7)
        self.display.show(self.first)
        self.assertEqual(self.panel.frames[-2:],[('full',b'\0\0'),('fast',b'\x7f\xff')])

    def test_failure_forces_clean_recovery_and_releases_power(self):
        for phase in ['init_fast','display','sleep']:
            with self.subTest(phase=phase):
                self.display.show(self.first)
                self.panel.fail=phase
                with self.assertRaises(RuntimeError):self.display.show(self.second)
                self.display.show(self.first)
                self.assertEqual(self.panel.frames[-2:],[('full',b'\0\0'),('fast',b'\x7f\xff')])
                self.assertFalse(self.panel.powered)

    def test_missing_fast_support_keeps_full_fallback(self):
        self.panel.init_fast=None
        self.display.show(self.first);self.display.show(self.second)
        self.assertEqual([mode for mode,_ in self.panel.frames],['full','full','full','full'])

    def test_legacy_full_mode_keeps_cleaning_every_frame(self):
        self.display.refresh_mode='full'
        self.display.show(self.first);self.display.show(self.second)
        self.assertEqual([mode for mode,_ in self.panel.frames],['full','full','full','full'])

    def test_invalid_image_does_not_touch_hardware(self):
        with self.assertRaises(ValueError):self.display.show(Image.new('1',(9,2),255))
        self.assertEqual(self.panel.frames,[])
        self.assertFalse(self.panel.powered)

if __name__=='__main__':unittest.main()
