import unittest
import numpy as np
from nii7.simulation import World
from nii7.events import start_event, update_environment


class WorldEventTests(unittest.TestCase):
    def test_external_event_can_only_select_bounded_effect(self):
        w=World(seed=5)
        for proposal in ('DELETE_WORLD','os.system','__import__','RAIN;shutdown'):
            with self.assertRaises(ValueError):start_event(w,proposal,source='JEV')
        for intensity in (float('nan'),float('inf'),-1,1000):
            with self.assertRaises(ValueError):start_event(w,'RAIN',intensity=intensity)
        self.assertIsNone(w.active_event)

    def test_none_and_overlapping_events_do_not_change_world(self):
        w=World(seed=5); state=w.random.getstate()
        self.assertFalse(start_event(w,'NONE',source='JEV'))
        self.assertEqual(w.random.getstate(),state)
        self.assertTrue(start_event(w,'RAIN',x=10,y=10))
        event=dict(w.active_event)
        self.assertFalse(start_event(w,'PLAGUE'))
        self.assertEqual(w.active_event,event)

    def test_rain_is_regional_expires_and_persists(self):
        w=World(seed=5);w.resources.fill(.4);w.tick=1
        start_event(w,'RAIN',x=10,y=10,radius=3,duration=120)
        before=w.resources.copy();update_environment(w)
        self.assertGreater(w.resources[10,10],before[10,10])
        self.assertEqual(w.resources[30,30],before[30,30])
        loaded=World.from_dict(w.to_dict())
        self.assertEqual(loaded.active_event,w.active_event)
        loaded.tick=121;update_environment(loaded)
        self.assertIsNone(loaded.active_event)

    def test_lethal_event_is_not_undone_by_healing(self):
        w=World(seed=5);a=next(iter(w.agents.values()))
        w.agents={a.id:a};a.x=a.y=10;a.health=.01;a.energy=50
        start_event(w,'PLAGUE',x=10,y=10,intensity=1)
        w.step()
        self.assertNotIn(a.id,w.agents)
        self.assertEqual(w.metrics['death'],1)

if __name__=='__main__':unittest.main()
