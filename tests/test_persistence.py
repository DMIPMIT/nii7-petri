import tempfile
import unittest
from pathlib import Path

from nii7.persistence import load_world, save_world
from nii7.simulation import World


class PersistenceTests(unittest.TestCase):
    def test_round_trip(self):
        world = World(seed=5)
        for _ in range(25):
            world.step()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "world.json"
            save_world(world, path)
            loaded = load_world(path)
            self.assertEqual(loaded.to_dict(), world.to_dict())
            loaded.step()
            world.step()
            self.assertEqual(loaded.to_dict(), world.to_dict())

    def test_corrupt_save_is_preserved_and_new_world_starts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "world.json"
            path.write_text("{bad json", encoding="utf-8")
            world = load_world(path, seed=19)
            self.assertGreater(len(world.agents), 0)
            self.assertTrue(path.with_suffix(".corrupt").exists())

    def test_missing_save_starts_seeded_world(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"
            world = load_world(path, seed=23)
            self.assertEqual(world.seed, 23)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
