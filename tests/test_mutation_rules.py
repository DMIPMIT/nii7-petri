import random
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from nii7.mutations import MUTATIONS, effect, birth_mutation, stress_tick


class MutationRulesTests(unittest.TestCase):
    def test_tradeoffs_are_bounded_and_baseline_explicit(self):
        self.assertEqual(effect('NONE','damage_in'),1)
        self.assertLess(effect('SHELL','damage_in'),1)
        self.assertLess(effect('SHELL','movement'),1)
        self.assertGreater(effect('FANGS','damage_out'),1)
        self.assertGreater(effect('FANGS','metabolism'),1)
        self.assertGreater(effect('CHLORO','forage'),1)
        self.assertLess(effect('CHLORO','damage_out'),1)
        self.assertGreater(effect('REGEN','heal'),effect('NONE','heal'))
        self.assertGreater(effect('REGEN','heal_cost'),effect('NONE','heal_cost'))
        with self.assertRaises(ValueError):effect('UNKNOWN','forage')

    def test_inheritance_and_mutation_use_supplied_rng(self):
        rng=Mock();rng.choice.side_effect=lambda values:values[0];rng.random.return_value=.5
        self.assertEqual(birth_mutation(rng,'SHELL'),'SHELL')
        rng.random.return_value=0
        self.assertNotEqual(birth_mutation(rng,'SHELL'),'SHELL')
        a,b=random.Random(2),random.Random(2)
        self.assertEqual([birth_mutation(a,'SHELL','REGEN',True) for _ in range(40)],
                         [birth_mutation(b,'SHELL','REGEN',True) for _ in range(40)])

    def test_stress_mutation_has_cost_cooldown_and_single_record(self):
        rng=Mock();rng.random.return_value=0;rng.choice.side_effect=lambda values:values[0]
        w=SimpleNamespace(tick=180,width=96,height=54,epoch_name='MUTATION',active_event=None,
            random=rng,record=Mock(),log=Mock(),set_state=Mock(),focus_id=0,focus_until=0)
        a=SimpleNamespace(id=3,x=10,y=10,age=200,energy=30.,health=80.,stress=120,
                          mutation='NONE',last_mutation=-1200)
        self.assertTrue(stress_tick(w,a))
        self.assertIn(a.mutation,MUTATIONS[1:]);self.assertEqual(a.energy,26);self.assertEqual(a.health,76)
        self.assertEqual(a.stress,0);self.assertEqual(a.last_mutation,180)
        w.record.assert_called_once_with('mutation',a)
        a.stress=200;w.tick=360
        self.assertFalse(stress_tick(w,a));self.assertEqual(w.record.call_count,1)

    def test_harmful_event_stress_is_regional_and_wraps(self):
        w=SimpleNamespace(tick=1,width=96,height=54,epoch_name='STABLE',
            active_event=dict(kind='DROUGHT',x=95,y=10,radius=3))
        a=SimpleNamespace(id=3,x=0,y=10,age=200,energy=50,health=90,stress=5,mutation='NONE',last_mutation=-1200)
        self.assertFalse(stress_tick(w,a));self.assertEqual(a.stress,6)
        a.x=40
        self.assertFalse(stress_tick(w,a));self.assertEqual(a.stress,5)

    def test_lethal_health_cannot_mutate_or_recover(self):
        w=SimpleNamespace(tick=180,width=96,height=54,epoch_name='MUTATION',active_event=None)
        a=SimpleNamespace(id=3,x=0,y=0,age=200,energy=50,health=0,stress=240,mutation='NONE',last_mutation=-1200)
        self.assertFalse(stress_tick(w,a));self.assertEqual(a.health,0)
