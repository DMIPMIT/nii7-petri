import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from nii7 import colonies


START = 1780000000.25


def world(seed=7, width=96, height=54):
    actor = SimpleNamespace(id=1, x=width // 2, y=height // 2, lineage=5)
    return SimpleNamespace(width=width, height=height, seed=seed,
                           agents={actor.id: actor}, archive=[{'lineage': 3}],
                           resources=np.full((height, width), .75, dtype=np.float32))


class RuleTests(unittest.TestCase):
    def test_every_neighbour_count_and_torus_seam(self):
        rng = np.random.RandomState(12)
        for rule, births, survives in (
                (colonies.ASSIMILATION, {3, 4, 5}, {4, 5, 6, 7}),
                (colonies.COAGULATION, {3, 7, 8}, {2, 3, 5, 6, 7, 8})):
            for count in range(9):
                for alive in (False, True):
                    field = np.zeros((7, 7), dtype=bool)
                    neighbours = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy]
                    rng.shuffle(neighbours)
                    for dy, dx in neighbours[:count]:
                        field[dy, dx] = True
                    field[0, 0] = alive
                    original = field.copy()
                    result = colonies.life_step(field, rule)
                    self.assertEqual(bool(result[0, 0]), count in (survives if alive else births))
                    np.testing.assert_array_equal(field, original)
                    np.testing.assert_array_equal(np.roll(result, 1, axis=1),
                                                  colonies.life_step(np.roll(field, 1, axis=1), rule))


class ColonyTests(unittest.TestCase):
    def test_full_fortnight_stays_alive_with_white_space_and_changes_each_day(self):
        w = world()
        c = colonies.ColonyMap.create(w, START)
        self.assertEqual((c.round, c.day, c.generation), (1, 1, 0))
        self.assertIsNone(c.last_result)
        self.assertEqual(c.cells.shape, (w.height * 2, w.width * 2))
        initial = c.cells.copy()
        densities, daily_changes = [], []
        previous = c.cells.copy()
        for step in range(1, colonies.ROUND_STEPS):
            self.assertFalse(c.advance(w, START + step * colonies.STEP_SECONDS))
            density = float(c.cells.mean())
            densities.append(density)
            if step % (86400 // colonies.STEP_SECONDS) == 0:
                daily_changes.append(float(np.mean(previous != c.cells)))
                previous = c.cells.copy()
            self.assertEqual(c.day, 1 + step * colonies.STEP_SECONDS // 86400)
        self.assertGreater(min(densities), .045)
        self.assertLess(max(densities), .52)
        self.assertGreater(min(daily_changes), .055)
        self.assertGreater(max(densities) - initial.mean(), .09)
        roster, archive = w.agents.copy(), list(w.archive)
        self.assertTrue(c.advance(w, START + colonies.ROUND_SECONDS))
        self.assertEqual((c.round, c.day, c.generation), (2, 1, 0))
        self.assertRegex(c.last_result, r'^R1 (BLOOM|HOLDS|FADED) [0-9]+%$')
        self.assertGreater(np.mean(c.cells != initial), .075)
        self.assertEqual(w.agents, roster)
        self.assertEqual(w.archive, archive)
        self.assertFalse(c.advance(w, START + colonies.ROUND_SECONDS))

    def test_save_resume_and_clock_steps(self):
        w = world(width=31, height=19)
        c = colonies.ColonyMap.create(w, START)
        for step in range(20):
            c.advance(w, START + step * colonies.STEP_SECONDS)
        saved = json.loads(json.dumps(c.to_dict()))
        copy = colonies.ColonyMap.restore(w, saved)
        self.assertEqual(copy.to_dict(), saved)
        for now in (START - 3600, START + 19 * colonies.STEP_SECONDS + 180):
            self.assertFalse(c.advance(w, now))
            self.assertEqual(c.to_dict(), saved)
        for step in range(20, 100):
            c.advance(w, START + step * colonies.STEP_SECONDS)
            copy.advance(w, START + step * colonies.STEP_SECONDS)
            self.assertEqual(copy.to_dict(), c.to_dict())
        with self.assertRaises(ValueError):
            colonies.ColonyMap.restore(w, dict(saved, cells=saved['cells'][:-4]))
        with self.assertRaises(ValueError):
            colonies.ColonyMap.restore(w, dict(saved, generation=colonies.ROUND_STEPS))
        with self.assertRaises(ValueError):
            colonies.ColonyMap.restore(world(width=19, height=31), saved)

    def test_offline_catchup_is_bounded_and_counts_calendar_rounds(self):
        w = world()
        c = colonies.ColonyMap.create(w, START)
        with patch.object(colonies, 'life_step', wraps=colonies.life_step) as rule:
            self.assertTrue(c.advance(w, START + 93 * colonies.ROUND_SECONDS + 9 * 86400))
            self.assertLessEqual(rule.call_count, colonies.MAX_CATCHUP)
        self.assertEqual((c.round, c.day), (94, 10))
        self.assertRegex(c.last_result, r'^R1 SEEN [0-9]+%$')
        self.assertGreater(c.cells.mean(), .045)
        observed = c.to_dict()
        self.assertFalse(c.advance(w, START))
        self.assertEqual(c.to_dict(), observed)

    def test_spores_depend_on_local_resources_and_animal_position(self):
        w = world()
        c = colonies.ColonyMap.create(w, START)
        # Focus on spore dispersal; all cells remain suitable for this comparison.
        c.cells[:] = False
        c._fertility[:] = 255
        dry_world = world()
        dry_world.resources[:] = 0.
        dry = colonies.ColonyMap.create(dry_world, START)
        dry.cells[:] = False
        dry._fertility[:] = 255
        for step in range(1, 9):
            c.advance(w, START + step * colonies.STEP_SECONDS)
            dry.advance(dry_world, START + step * colonies.STEP_SECONDS)
        self.assertFalse(dry.cells.any())
        self.assertTrue(c.cells.any())
        ys, xs = np.where(c.cells)
        actor = w.agents[1]
        self.assertTrue(np.all(abs(xs - 2 * actor.x) <= 4))
        self.assertTrue(np.all(abs(ys - 2 * actor.y) <= 4))
        c.cells[:2, :2] = [[0, 1], [1, 0]]
        self.assertEqual(c.cover_at(0, 0), .5)
        self.assertEqual(c.cover_at(w.width, w.height), .5)
