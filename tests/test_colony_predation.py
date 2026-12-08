import unittest

from nii7 import ecology, predation
from nii7.colony_session import reset_observations
from tests.test_ecology_extra import fresh_pair


def colony_pair():
    world, hunter, prey = fresh_pair()
    world.colonies = {}
    reset_observations(world)
    return world, hunter, prey


class ColonyPredationTests(unittest.TestCase):
    def test_omnivore_hunts_on_a_poor_patch_until_it_has_reserves(self):
        world, hunter, prey = colony_pair()
        hunter.diet = 'OMNI'
        hunter.energy = 68
        world.resources[hunter.y, hunter.x] = .8
        self.assertEqual(world._purpose(hunter), (None, None))
        world.resources[hunter.y, hunter.x] = .17
        self.assertEqual(world._purpose(hunter), ('HUNT', prey))
        health_before = prey.health
        ecology.social_phase(world)
        self.assertLess(prey.health, health_before)
        hunter.energy = hunter.max_energy
        self.assertIsNone(predation.pursuit(world, hunter))
        hunter.diet = 'GRAZER'
        hunter.energy = 20
        self.assertIsNone(predation.pursuit(world, hunter))

    def test_hunt_reuses_its_quarry_and_protects_groupmates(self):
        world, hunter, wounded = colony_pair()
        hunter.diet = 'HUNTER'
        wounded.x = 13
        wounded.health = 66
        wounded.enemy_id = hunter.id
        wounded.fear_until = world.tick + 50
        other = world._new_agent(9, 10, hunter.keys)
        world._reindex()
        self.assertEqual(predation.pursuit(world, hunter), ('HUNT', wounded))
        hunter.group_id = wounded.group_id = 3
        self.assertEqual(predation.pursuit(world, hunter), ('HUNT', other))

    def test_chooses_lower_risk_prey_but_an_injured_rival_remains_edible(self):
        world, hunter, rival = colony_pair()
        hunter.diet = rival.diet = 'HUNTER'
        grazer = world._new_agent(12, 10, hunter.keys)
        grazer.diet = 'GRAZER'
        grazer.stance = 'DOVE'
        world._reindex()
        self.assertEqual(predation.pursuit(world, hunter), ('HUNT', grazer))
        rival.health = 20
        self.assertEqual(predation.pursuit(world, hunter), ('HUNT', rival))

    def test_successful_hunter_can_bank_a_meal_from_actual_carrion(self):
        world, hunter, prey = colony_pair()
        hunter.diet = 'HUNTER'
        hunter.energy = 32
        prey.energy = 70
        prey.health = 5
        initial = hunter.energy + prey.energy
        self.assertTrue(ecology.attack(world, hunter, prey))
        self.assertGreaterEqual(hunter.energy, 82)
        self.assertLessEqual(hunter.energy + float(world.carrion[prey.y, prey.x]), initial)
        self.assertNotIn(prey.id, world.agents)
        self.assertEqual(world.activity[-1], [world.tick, 'kill', hunter.id, prey.id])
        self.assertFalse(ecology.attack(world, hunter, prey))
        self.assertEqual(world.metrics['kill'], 1)
        hunter.last_birth = world.tick - 180
        child = world.reproduce(hunter)
        self.assertIsNotNone(child)
        self.assertEqual([(e['kind'], e['id'], e['other']) for e in world.colony_events],
                         [('kill', hunter.id, prey.id), ('birth', hunter.id, child.id)])

    def test_fleeing_defender_can_escape_a_wounded_pursuit(self):
        world, hunter, prey = colony_pair()
        hunter.diet = 'HUNTER'
        self.assertTrue(ecology.attack(world, hunter, prey))
        self.assertIn(prey.id, world.agents)
        prey.x += 10
        world.tick += 12
        world._reindex()
        self.assertFalse(ecology.attack(world, hunter, prey))
        self.assertEqual(predation.pursuit(world, hunter), ('PATROL', None))
        self.assertEqual(world.metrics.get('kill', 0), 0)


if __name__ == '__main__':
    unittest.main()
