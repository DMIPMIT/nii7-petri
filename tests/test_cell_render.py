import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

from nii7.pixel_font import draw_text, text_size
from nii7.render import render_frame
from nii7.simulation import World


class CellRenderTests(unittest.TestCase):
    def setUp(self):
        self.world = World(seed=7)
        self.world.tick = 1200
        self.world.colonies = SimpleNamespace(
            cells=np.zeros((108, 192), dtype=np.uint8), round=2, day=4,
            generation=28, last_result='R1 BLOOM 31%')
        self.world.colony_events = []
        self.world.colony_baseline = {'birth': 110, 'kill': 15}
        self.world.metrics.update(birth=117, kill=32)
        self.world.shelters = []

    def render(self, size=(800, 480)):
        return render_frame(self.world, {}, *size)

    def assert_label(self, picture, label, xy, scale=1):
        glyphs = Image.new('1', text_size(label, scale), 255)
        draw_text(ImageDraw.Draw(glyphs), (0, 0), label, scale)
        glyphs = glyphs.resize((glyphs.width * 2, glyphs.height * 2),
                               Image.Resampling.NEAREST if hasattr(Image, 'Resampling') else Image.NEAREST)
        x, y = (value * 2 for value in xy)
        crop = picture.crop((x, y, x + glyphs.width, y + glyphs.height))
        self.assertEqual(crop.tobytes(), glyphs.tobytes(), label)

    def test_complete_map_uses_square_native_cells_without_grid_or_dithering(self):
        cells = self.world.colonies.cells
        cells[1::2, ::2] = 1
        cells[:, 65:141] = 1
        expected = np.repeat(np.repeat(cells == 0, 3, axis=0), 3, axis=1)
        field = self.render().crop((8, 72, 584, 396))
        np.testing.assert_array_equal(np.asarray(field.convert('L')), expected.astype(np.uint8) * 255)

    def test_two_latest_events_remain_independently_readable_and_round_scoped(self):
        self.world.colony_events = [
            dict(kind='kill', tick=20, x=0, y=0, id=77, other=88),
            dict(kind='birth', tick=1199, x=19, y=17, id=23, other=32)]
        frame = self.render()
        self.assert_label(frame, 'BIRTHS 7', (25, 205), 2)
        self.assert_label(frame, 'KILLS 17', (220, 205), 2)
        self.assert_label(frame, '#23 BRED #32  T1199  X19 Y17', (9, 217))
        self.assert_label(frame, '#77 KILLED #88  T20  X0 Y0', (204, 217))
        self.assert_label(frame, 'ROUND 2  DAY 4/14  GEN 28', (163, 21))
        self.assert_label(frame, 'PREV R1 BLOOM 31%', (163, 29))

    def test_only_actual_recent_birth_and_kill_get_different_map_markers(self):
        self.world.metrics['death'] = 20000
        self.world.activity = [[1199, 'attack', 10, 20], [1200, 'death', 20, 0]]
        area = (8, 72, 584, 396)
        blank = self.render().crop(area)
        self.assertEqual(blank.getextrema(), (255, 255))
        self.world.colony_events = [
            dict(kind='kill', tick=1199, x=19, y=14, id=81, other=52),
            dict(kind='birth', tick=1200, x=79, y=44, id=61, other=98)]
        marked = self.render().crop(area)
        kill = marked.crop((103, 73, 131, 101))
        birth = marked.crop((463, 253, 491, 281))
        self.assertEqual(kill.getextrema(), (0, 255))
        self.assertEqual(birth.getextrema(), (0, 255))
        self.assertNotEqual(kill.tobytes(), birth.tobytes())
        self.world.tick += 600
        self.assertEqual(self.render().crop(area).tobytes(), blank.tobytes())

    def test_older_formats_show_full_board_and_keep_sidebar(self):
        self.world.colonies.cells[:] = 1
        for size in ((400, 300), (800, 600)):
            with self.subTest(size=size):
                picture = self.render(size)
                self.assertEqual(picture.mode, '1')
                self.assertEqual(picture.size, size)
                scale = size[0] // 400
                self.assertEqual(picture.getpixel((145 * scale, 150 * scale)), 0)
                self.assertEqual(picture.getpixel((296 * scale, 130 * scale)), 0)
                self.assertEqual(picture.getpixel((295 * scale, 130 * scale)), 255)
