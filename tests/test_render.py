import unittest
from datetime import datetime

from nii7.pixel_font import text_size
from nii7.render import (
    format_disk_status,
    format_free_space,
    format_status_time,
    logical_size_for_output,
    render_frame,
)
from nii7.simulation import World
from nii7.sprites import sprite_for


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.stats = {"cpu": 12, "temp": 47.5, "ram": 30, "uptime": 400}

    def test_frame_has_requested_mode_and_size(self):
        world = World(seed=4)
        for _ in range(50):
            world.step()
        image = render_frame(world, self.stats)
        self.assertEqual(image.size, (800, 600))
        self.assertEqual(image.mode, "1")

    def test_white_pixels_use_driver_compatible_255(self):
        image = render_frame(World(seed=2), self.stats, width=400, height=300)
        self.assertEqual(image.getpixel((399, 299)), 255)
        self.assertLessEqual(set(image.getdata()), {0, 255})

    def test_wide_panel_uses_compact_fullscreen_layout(self):
        self.assertEqual(logical_size_for_output(800, 480), (400, 240))
        self.assertEqual(logical_size_for_output(400, 300), (400, 300))
        image = render_frame(World(seed=4), self.stats, width=800, height=480)
        self.assertEqual(image.size, (800, 480))
        self.assertEqual(image.getpixel((0, 0)), 0)
        self.assertEqual(image.getpixel((400, 478)), 0)

    def test_states_and_lineages_have_visible_sprites(self):
        world = World(seed=4)
        agent = next(iter(world.agents.values()))
        for state in ("FORAGE", "FEED", "MIGRATE", "REST", "MITOSIS", "MUTATE"):
            agent.state = state
            sprite = sprite_for(agent)
            self.assertGreaterEqual(len(sprite), 12)
            self.assertTrue(any("X" in row for row in sprite))
            self.assertTrue(all(len(row) == len(sprite[0]) for row in sprite))

    def test_small_output_is_supported(self):
        image = render_frame(World(seed=2), {}, width=400, height=300)
        self.assertEqual(image.size, (400, 300))

    def test_free_disk_space_has_compact_units(self):
        self.assertEqual(format_free_space(850 * 1024**2), "850M")
        self.assertEqual(format_free_space(1200000000), "1.1G")
        self.assertEqual(format_free_space(12 * 1024**3), "12G")

    def test_disk_status_has_used_percent_and_free_gb(self):
        stats = {"disk": 57.2, "disk_free": int(5.8 * 1024**3)}
        self.assertEqual(format_disk_status(stats), "D 57% 5.8G")

    def test_status_time_is_hours_and_minutes(self):
        self.assertEqual(format_status_time(datetime(2026, 11, 7, 22, 2)), "22:02")

    def test_sprites_have_solid_high_contrast_bodies(self):
        agent = next(iter(World(seed=4).agents.values()))
        sprite = sprite_for(agent)
        black = sum(row.count("X") for row in sprite)
        white = sum(row.count("O") for row in sprite)
        self.assertGreater(black, white * 4)

    def test_resource_texture_leaves_most_of_world_white(self):
        world = World(seed=2)
        world.agents.clear()
        world.resources.fill(1.0)
        image = render_frame(world, self.stats, width=400, height=300)
        world_pixels = image.crop((5, 45, 291, 259))
        black = sum(pixel == 0 for pixel in world_pixels.getdata())
        self.assertLess(black / (world_pixels.width * world_pixels.height), 0.2)

    def test_font_is_pixel_aligned(self):
        self.assertEqual(text_size("ABC", scale=2), (22, 10))
        self.assertEqual(text_size("?", scale=1), (3, 5))

    def test_simulation_changes_the_frame(self):
        world = World(seed=8)
        first = render_frame(world, self.stats)
        for _ in range(100):
            world.step()
        second = render_frame(world, self.stats)
        self.assertNotEqual(first.tobytes(), second.tobytes())

    def test_genome_bar_has_filled_interior(self):
        world = World(seed=8)
        agent = next(iter(world.agents.values()))
        world.agents = {agent.id: agent}
        agent.keys = (255, 255, 255)
        image = render_frame(world, self.stats, width=400, height=300)
        self.assertEqual(image.getpixel((330, 219)), 0)


if __name__ == "__main__":
    unittest.main()
