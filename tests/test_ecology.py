import unittest
from nii7.simulation import World
from nii7.strategies import choose_action, escalates
from nii7.ecology import encounter, attack, maintain_groups


class EcologyTests(unittest.TestCase):
    def pair(self):
        w = World(seed=31)
        a, b = list(w.agents.values())[:2]
        w.agents = {a.id: a, b.id: b}
        a.x, a.y, b.x, b.y = 10, 10, 11, 10
        for agent in (a, b):
            agent.energy = 50; agent.age = 100; agent.health = 100
            agent.strategy = 'COOP'; agent.stance = 'DOVE'
            agent.group_id = 0; agent.sociability = 1
        w._reindex()
        return w, a, b

    def test_policy_truth_tables(self):
        for pair, expected in [(('C','C'),'C'),(('C','D'),'D'),(('D','C'),'D'),(('D','D'),'C')]:
            self.assertEqual(choose_action('PAVLOV',pair),expected)
            self.assertEqual(choose_action('RECIP',pair),pair[1])
        self.assertEqual(choose_action('RECIP'), 'C')
        self.assertEqual(choose_action('DEFECT'), 'D')
        self.assertFalse(escalates('GUARD'))
        self.assertTrue(escalates('GUARD', True))
        self.assertFalse(escalates('DOVE', True))

    def test_reciprocity_remembers_each_opponent(self):
        w,a,b = self.pair(); a.strategy='RECIP'; b.strategy='DEFECT'
        encounter(w,a,b)
        self.assertEqual(a.memory[str(b.id)][:2], ['C','D'])
        encounter(w,a,b)
        self.assertEqual(a.memory[str(b.id)][:2], ['D','D'])

    def test_no_free_payoff_when_resources_empty(self):
        w,a,b=self.pair(); w.resources.fill(0)
        before=a.energy+b.energy
        encounter(w,a,b)
        self.assertLessEqual(a.energy+b.energy,before)

    def test_cooperation_forms_bounded_groups(self):
        w,a,b=self.pair()
        for _ in range(20):
            w.tick+=12; encounter(w,a,b)
        self.assertGreater(a.group_id,0)
        self.assertEqual(a.group_id,b.group_id)
        self.assertEqual(len(w.groups()[a.group_id]),2)

    def test_hunt_can_kill_and_spends_energy(self):
        w,a,b=self.pair(); a.diet='HUNTER'; a.strength=1; b.health=1
        before=a.energy+b.energy
        self.assertTrue(attack(w,a,b))
        self.assertNotIn(b.id,w.agents)
        self.assertEqual(a.kills,1)
        self.assertLessEqual(a.energy+float(w.carrion.sum()),before)

    def test_allies_cannot_be_hunted(self):
        w,a,b=self.pair(); a.group_id=b.group_id=1; b.health=1
        self.assertFalse(attack(w,a,b))
        self.assertIn(b.id,w.agents)

    def test_lonely_group_and_stale_memories_expire(self):
        w,a,b=self.pair(); a.group_id=7
        a.memory={'999':['C','D',0]}; w.tick=2000
        maintain_groups(w)
        self.assertEqual(a.group_id,0)
        self.assertEqual(a.memory,{})

    def test_toroidal_locality(self):
        w,a,b=self.pair(); a.x=0; b.x=w.width-1; w._reindex()
        self.assertIn(b,w.nearby(a,2))

if __name__ == '__main__': unittest.main()
