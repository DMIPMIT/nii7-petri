import unittest
from nii7.simulation import World
from nii7.ecology import GROUP_LIMIT, attack, encounter, social_phase, maintain_groups


def fresh_pair(seed=31):
    w = World(seed=seed)
    a, b = list(w.agents.values())[:2]
    w.agents = {a.id: a, b.id: b}
    a.x, a.y, b.x, b.y = 10, 10, 11, 10
    for agent in (a, b):
        agent.energy = 50; agent.age = 100; agent.health = 100
        agent.strategy = 'COOP'; agent.stance = 'DOVE'
        agent.diet = 'GRAZER'
        agent.group_id = 0; agent.sociability = 0
    w._reindex()
    return w, a, b


class EcologyExtraTests(unittest.TestCase):
    def test_payoffs_funded_by_patches(self):
        w, a, b = fresh_pair()
        w.resources.fill(1.0)
        before = float(w.resources.sum(dtype='float64'))
        encounter(w, a, b)
        self.assertAlmostEqual(before - float(w.resources.sum(dtype='float64')), 6 * 0.012, places=6)
        self.assertAlmostEqual(a.energy, 50 - 0.2 + 3)
        self.assertAlmostEqual(b.energy, 50 - 0.2 + 3)

    def test_defector_expelled_but_not_on_mutual_defection(self):
        w, a, b = fresh_pair()
        a.group_id = b.group_id = 3
        a.strategy = 'DEFECT'
        encounter(w, a, b)
        self.assertEqual(a.group_id, 0)
        self.assertEqual(b.group_id, 3)
        a.group_id = b.group_id = 4
        b.strategy = 'DEFECT'
        encounter(w, a, b)
        self.assertEqual(a.group_id, 4)
        self.assertEqual(b.group_id, 4)

    def test_attack_cooldown_blocks_immediate_repeat(self):
        w, a, b = fresh_pair()
        a.diet = 'HUNTER'; a.strength = 1
        self.assertTrue(attack(w, a, b))
        self.assertIn(b.id, w.agents)
        self.assertFalse(attack(w, a, b))
        self.assertEqual(a.energy, 48)
        self.assertEqual(b.health, 100 - 42)

    def test_memory_capped_at_eight(self):
        w = World(seed=7)
        agents = list(w.agents.values())[:10]
        if len(agents) < 10:
            self.skipTest('world spawned fewer than 10 agents')
        for agent in agents:
            agent.x, agent.y = 10, 10
            agent.energy = 50; agent.health = 100
            agent.strategy = 'DEFECT'; agent.stance = 'DOVE'
            agent.group_id = 0; agent.sociability = 0
        a = agents[0]
        w._reindex()
        for other in agents[1:]:
            encounter(w, a, other)
        self.assertEqual(len(a.memory), 8)

    def test_full_group_cannot_grow(self):
        w = World(seed=9)
        agents = list(w.agents.values())[:9]
        if len(agents) < 9:
            self.skipTest('world spawned fewer than 9 agents')
        a, b = agents[0], agents[1]
        for agent in agents:
            agent.x, agent.y = 10, 10
            agent.energy = 50; agent.health = 100
            agent.strategy = 'COOP'; agent.stance = 'DOVE'; agent.sociability = 1
            agent.group_id = 1
        b.group_id = 0
        w._reindex()
        for _ in range(3):
            encounter(w, a, b)
        self.assertEqual(b.group_id, 0)
        self.assertEqual(len(w.groups()[1]), GROUP_LIMIT)

    def test_wealthy_ally_shares_conservatively(self):
        w, a, b = fresh_pair()
        a.group_id = b.group_id = 5
        a.energy = 90; b.energy = 20
        w.resources.fill(0)
        maintain_groups(w)
        self.assertAlmostEqual(a.energy, 90 - 2)
        self.assertAlmostEqual(b.energy, 20 + 2)

    def test_allies_cannot_share_food_across_the_world(self):
        w,a,b=fresh_pair();a.group_id=b.group_id=1
        a.energy=90;b.energy=20;b.x=50;b.y=30;w._reindex()
        maintain_groups(w)
        self.assertEqual((a.energy,b.energy),(90,20))

    def test_social_phase_keeps_state_legal(self):
        w = World(seed=11)
        for _ in range(3):
            w.tick += 12
            social_phase(w)
        for agent in w.agents.values():
            self.assertGreaterEqual(agent.energy, 0)
            self.assertGreaterEqual(agent.health, 0)
            self.assertLessEqual(agent.health, 100)

    def test_hunters_do_not_get_grazer_nutrition_from_plants(self):
        w,a,b=fresh_pair();a.diet='HUNTER'
        encounter(w,a,b)
        self.assertLess(a.energy,b.energy)

    def test_a_weak_predator_is_not_immune_to_predation(self):
        w,a,b=fresh_pair();a.diet=b.diet='HUNTER';a.energy=50;b.health=1
        b.last_attack=w.tick
        social_phase(w)
        self.assertNotIn(b.id,w.agents)

    def test_hunter_can_build_reserves_for_reproduction(self):
        w,a,b=fresh_pair();a.diet='HUNTER';a.energy=85;b.health=1
        b.last_attack=w.tick
        social_phase(w)
        self.assertNotIn(b.id,w.agents)
        self.assertGreaterEqual(a.energy,90)


if __name__ == '__main__':
    unittest.main()
