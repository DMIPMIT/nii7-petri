import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from nii7.mutations import MUTATIONS, effect, birth_mutation, stress_tick


def make_world(rng, tick=180, epoch='MUTATION', event=None):
    return SimpleNamespace(tick=tick, width=96, height=54, epoch_name=epoch,
                           active_event=event, random=rng, record=Mock(),
                           log=Mock(), set_state=Mock(), focus_id=0, focus_until=0)


def make_agent(**kw):
    base = dict(id=1, x=0, y=0, age=200, energy=50., health=90., stress=200,
                mutation='NONE', last_mutation=-1200)
    base.update(kw)
    return SimpleNamespace(**base)


class MutationEdgeTests(unittest.TestCase):
    def test_effect_exact_overrides_and_unknown_key(self):
        self.assertEqual(effect('NONE', 'heal'), 0.10)
        self.assertEqual(effect('NONE', 'heal_cost'), 0.035)
        self.assertEqual(effect('REGEN', 'heal'), 0.35)
        self.assertEqual(effect('REGEN', 'heal_cost'), 0.14)
        self.assertEqual(effect('REGEN', 'damage_in'), 1.15)
        self.assertEqual(effect('CHLORO', 'movement'), 0.80)
        self.assertEqual(effect('FANGS', 'damage_in'), 1)  # baseline fallback
        with self.assertRaises(ValueError):
            effect('SHELL', 'unknown_key')

    def test_mutations_table_is_immutable(self):
        self.assertIsInstance(MUTATIONS, tuple)
        with self.assertRaises(AttributeError):
            MUTATIONS.append('X')

    def test_birth_mutation_validates_tags(self):
        rng = Mock()
        with self.assertRaises(ValueError):
            birth_mutation(rng, 'BOGUS')
        with self.assertRaises(ValueError):
            birth_mutation(rng, 'NONE', 'BOGUS')
        rng.random.assert_not_called()  # invalid input consumes no RNG

    def test_birth_replacement_pool_excludes_donor_but_not_none(self):
        rng = Mock(); rng.random.return_value = 0
        seen = []
        rng.choice.side_effect = lambda values: (seen.append(list(values)), values[0])[1]
        # donor picked from (parent, mate) is values[0] == 'SHELL'
        self.assertEqual(birth_mutation(rng, 'SHELL', 'REGEN'), seen[1][0])
        self.assertNotIn('SHELL', seen[1])
        self.assertIn('NONE', seen[1])
        self.assertEqual(sorted(seen[1]), sorted(t for t in MUTATIONS if t != 'SHELL'))

    def test_rain_event_is_not_stressful(self):
        rng = Mock()
        w = make_world(rng, tick=1, epoch='STABLE',
                       event=dict(kind='RAIN', x=0, y=0, radius=50))
        a = make_agent(stress=5)
        self.assertFalse(stress_tick(w, a))
        self.assertEqual(a.stress, 4)  # decays despite being inside the event

    def test_dead_agent_stress_is_untouched(self):
        w = make_world(Mock())
        a = make_agent(health=0, stress=100)
        self.assertFalse(stress_tick(w, a))
        self.assertEqual(a.stress, 100)
        w.record.assert_not_called()

    def test_low_energy_alone_is_stressful(self):
        w = make_world(Mock(), tick=1, epoch='STABLE')
        a = make_agent(energy=10, stress=7)
        self.assertFalse(stress_tick(w, a))
        self.assertEqual(a.stress, 8)

    def test_cooldown_boundary_is_allowed(self):
        rng = Mock(); rng.random.return_value = 0
        rng.choice.side_effect = lambda values: values[0]
        w = make_world(rng, tick=1260)  # 1260 % 180 == 0
        a = make_agent(last_mutation=60)  # exactly 1200 ticks ago
        self.assertTrue(stress_tick(w, a))
        self.assertEqual(a.last_mutation, 1260)

    def test_underage_agent_never_attempts(self):
        rng = Mock(); rng.random.return_value = 0
        w = make_world(rng)
        a = make_agent(age=79)
        self.assertFalse(stress_tick(w, a))
        rng.random.assert_not_called()
        w.record.assert_not_called()

    def test_epoch_changes_success_chance(self):
        # roll .05 fails the .04 stable chance but passes the .08 MUTATION chance
        stable_rng = Mock(); stable_rng.random.return_value = 0.05
        w = make_world(stable_rng, epoch='STABLE')
        a = make_agent()
        self.assertFalse(stress_tick(w, a))
        self.assertEqual(a.energy, 50)  # no cost spent on a failed roll
        mut_rng = Mock(); mut_rng.random.return_value = 0.05
        mut_rng.choice.side_effect = lambda values: values[0]
        w2 = make_world(mut_rng, epoch='MUTATION')
        self.assertTrue(stress_tick(w2, a))

    def test_success_excludes_none_and_current_tag_and_sets_focus(self):
        rng = Mock(); rng.random.return_value = 0
        seen = []
        rng.choice.side_effect = lambda values: (seen.append(list(values)), values[0])[1]
        w = make_world(rng)
        a = make_agent(mutation='SHELL', stress=130)
        self.assertTrue(stress_tick(w, a))
        self.assertNotIn('NONE', seen[0])
        self.assertNotIn('SHELL', seen[0])
        self.assertEqual(a.mutation, seen[0][0])
        self.assertEqual(w.focus_id, a.id)
        self.assertEqual(w.focus_until, 360)
        w.log.assert_called_once_with('MUTATION {} SHELL>{}'.format(a.id, a.mutation))
        w.set_state.assert_called_once_with(a, 'MUTATE')


if __name__ == '__main__':
    unittest.main()
