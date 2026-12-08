import unittest

from nii7.simulation import World


class SimulationTests(unittest.TestCase):
    def test_same_seed_produces_same_world(self):
        a, b = World(seed=42), World(seed=42)
        for _ in range(100):
            a.step()
            b.step()
        self.assertEqual(a.to_dict(), b.to_dict())

    def test_positions_are_unique_and_bounded(self):
        world = World(seed=3)
        for _ in range(500):
            world.step()
            positions = {(a.x, a.y) for a in world.agents.values()}
            self.assertEqual(len(positions), len(world.agents))
            self.assertLessEqual(len(world.agents), world.max_agents)
            for agent in world.agents.values():
                self.assertGreaterEqual(agent.energy, 0.0)
                self.assertLessEqual(agent.energy, agent.max_energy)
                self.assertTrue(0 <= agent.x < world.width)
                self.assertTrue(0 <= agent.y < world.height)

    def test_extinction_reseeds_from_archive_or_new_lineages(self):
        world = World(seed=9)
        world.agents.clear()
        world.step()
        self.assertGreaterEqual(len(world.agents), 8)

    def test_low_population_recovers_without_clearing_survivors(self):
        world = World(seed=11)
        survivor = next(iter(world.agents.values()))
        world.agents = {survivor.id: survivor}
        for _ in range(40):
            world.step()
        self.assertIn(survivor.id, world.agents)
        self.assertGreaterEqual(len(world.agents), 8)

    def test_reproduction_preserves_lineage_and_limits_mutation(self):
        world = World(seed=15)
        parent = next(iter(world.agents.values()))
        parent.energy = parent.max_energy
        parent.age = 200
        parent.last_birth = -1000
        parent.fertility = 1.0
        world.random.seed(4)
        before = len(world.agents)
        child = world.reproduce(parent)
        self.assertIsNotNone(child)
        self.assertEqual(len(world.agents), before + 1)
        self.assertEqual(child.lineage, parent.lineage)
        self.assertEqual(child.generation, parent.generation + 1)
        self.assertEqual(len(child.keys), 3)
        for parent_key, child_key in zip(parent.keys, child.keys):
            self.assertLessEqual(abs(parent_key - child_key), 12)

    def test_environment_and_epochs_change(self):
        world = World(seed=21)
        initial_locks = world.locks.copy()
        initial_epoch = world.epoch_name
        for _ in range(900):
            world.step()
        self.assertNotEqual(initial_epoch, world.epoch_name)
        self.assertFalse((initial_locks == world.locks).all())


if __name__ == "__main__":
    unittest.main()
