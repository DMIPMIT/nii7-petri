import unittest
from datetime import datetime,timezone,timedelta
from nii7.simulation import World

MSK=timezone(timedelta(hours=3))
def stamp(s):return datetime.fromisoformat(s).replace(tzinfo=MSK).timestamp()

class DisasterTests(unittest.TestCase):
    def test_calendar_state_exists(self):
        self.assertTrue(hasattr(World(),'calendar'))

    def test_first_schedule_next_monday_then_exactly_once_and_restart(self):
        from nii7.disasters import advance_calendar
        w=World();friday=stamp('2026-11-13T20:00:00');due=stamp('2026-11-16T18:00:00')
        self.assertTrue(advance_calendar(w,friday));self.assertIsNone(w.disaster)
        self.assertEqual(w.calendar['next_at'],due)
        self.assertFalse(advance_calendar(w,due-1))
        self.assertTrue(advance_calendar(w,due));self.assertEqual(w.calendar['count'],1)
        d=dict(w.disaster)
        clone=World.from_dict(w.to_dict())
        self.assertFalse(advance_calendar(clone,due+10));self.assertEqual(clone.disaster,d)
        self.assertFalse(advance_calendar(clone,friday));self.assertEqual(clone.calendar['count'],1)

    def test_long_offline_gap_does_not_replay_backlog(self):
        from nii7.disasters import advance_calendar
        w=World();advance_calendar(w,stamp('2026-11-13T20:00:00'))
        later=stamp('2027-02-10T20:00:00')
        self.assertTrue(advance_calendar(w,later));self.assertEqual(w.calendar['count'],1)
        self.assertGreater(w.calendar['next_at'],later)
        self.assertFalse(advance_calendar(w,later+1))

    def test_disaster_regional_damage_shelter_and_recovery(self):
        from nii7.disasters import start_disaster,update_disaster
        w=World();agents=list(w.agents.values())[:3]
        for i,a in enumerate(agents):a.x=10+i*10;a.y=10;a.health=100.;a.energy=80.
        w.shelters=[dict(x=10,y=10,group=1,strength=100.)]
        self.assertTrue(start_disaster(w,'FROST',10,10))
        w.tick=w.disaster['start']
        update_disaster(w)
        # one protected and one exposed creature within radius12; third outside.
        self.assertGreater(agents[0].energy,agents[1].energy)
        self.assertEqual(agents[2].energy,80.)
        w.tick=w.disaster['end'];w.resources[:]=.1;update_disaster(w)
        self.assertEqual(w.disaster['phase'],'RECOVERY')
        self.assertGreater(w.resources[10,10],w.resources[40,70])
        w.tick=w.disaster['recovery_end'];update_disaster(w)
        self.assertIsNone(w.disaster)

    def test_bounded_validation_and_active_disaster_not_replaced(self):
        from nii7.disasters import start_disaster
        w=World();self.assertTrue(start_disaster(w,'FIRE',10,10))
        self.assertFalse(start_disaster(w,'IMPACT',30,30))
        data=w.to_dict();data['disaster']['radius']=10000
        with self.assertRaises(ValueError):World.from_dict(data)
        data=w.to_dict();data['calendar']['next_at']=float('nan')
        with self.assertRaises(ValueError):World.from_dict(data)

class DurableCalendarTests(unittest.TestCase):
    def test_hardware_saves_calendar_before_first_effect(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from nii7.main import main
        w=World();w.tick=100
        w.calendar={'next_at':stamp('2026-11-16T18:00:00'),'last_at':0.,'count':0}
        saved=[]
        with tempfile.TemporaryDirectory() as d:
            with patch('nii7.main.load_world',return_value=w), \
                    patch('nii7.main.time.time',return_value=stamp('2026-11-16T18:00:01')), \
                    patch('nii7.main.save_world',side_effect=lambda world,path:saved.append(world.to_dict())), \
                    patch('nii7.main.WaveshareDisplay') as display:
                display.return_value.width=800;display.return_value.height=480
                main(['--hardware','--once','--state',str(Path(d)/'world.json')])
        self.assertEqual(saved[0]['tick'],100)
        self.assertEqual(saved[0]['calendar']['count'],1)
        self.assertEqual(saved[0]['disaster']['phase'],'WARNING')
        self.assertEqual(saved[-1]['tick'],101)
