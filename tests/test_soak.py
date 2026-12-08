import unittest

from nii7.simulation import World


class SoakTests(unittest.TestCase):
    def test_world_survives_100000_steps(self):
        world = World(seed=2026)
        for index in range(100000):
            world.step()
            self.assertLessEqual(len(world.agents), 160)
            if index % 1000 == 0:
                self.assertGreaterEqual(len(world.agents), 1)
                positions = {(agent.x, agent.y) for agent in world.agents.values()}
                self.assertEqual(len(positions), len(world.agents))
                for agent in world.agents.values():
                    self.assertGreaterEqual(agent.energy, 0.0)
                    self.assertLessEqual(agent.energy, agent.max_energy)
        self.assertGreater(world.total_births, 0)
        self.assertGreater(len(world.archive), 0)


if __name__ == "__main__":
    unittest.main()
