import tempfile
import unittest
from pathlib import Path

from nii7.colony_session import advance_round
from nii7.persistence import load_world, save_world
from nii7.simulation import World


class ColonySessionTests(unittest.TestCase):
    def test_migration_preserves_all_previous_fields_and_rng(self):
        w = World(seed=19)
        for _ in range(100):
            w.step()
        old = w.to_dict()
        self.assertTrue(advance_round(w, 1795554000))
        enriched = w.to_dict()
        self.assertEqual(enriched['version'], 3)
        for k in set(old) - {'version'}:
            self.assertEqual(enriched[k], old[k], k)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'world.json'
            save_world(w, path)
            self.assertEqual(load_world(path, strict=True).to_dict(), enriched)

    def test_kill_remains_visible_after_births_and_natural_deaths(self):
        w = World(seed=9)
        advance_round(w, 1795554000)
        a, prey, other = list(w.agents.values())[:3]
        w.kill_agent(prey, 'attack', killer=a)
        w.kill_agent(other, 'natural')
        for subject in list(w.agents.values())[1:20]:
            w.record('birth', a, subject)
        self.assertEqual(w.metrics['kill'], 1)
        kills = [e for e in w.colony_events if e['kind'] == 'kill']
        self.assertEqual(kills, [dict(tick=0, kind='kill', x=prey.x, y=prey.y,
                                      id=a.id, other=prey.id)])
        self.assertEqual(len(w.colony_events), 9)
        self.assertEqual(World.from_dict(w.to_dict()).colony_events, w.colony_events)

    def test_round_resets_score_but_preserves_world_metrics_and_calendar(self):
        w = World(seed=8)
        start = 1795554000
        advance_round(w,start)
        w.metrics.update(birth=20,kill=4)
        ids = set(w.agents)
        self.assertTrue(advance_round(w,start+14*86400))
        self.assertEqual(w.colonies.round,2)
        self.assertEqual(w.colony_baseline,{'birth':20,'kill':4})
        self.assertEqual(set(w.agents),ids)
        self.assertFalse(advance_round(w,start+14*86400))
