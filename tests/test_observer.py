import json
import unittest
from nii7.simulation import World
from nii7.render import render_frame
from nii7.director import EventDirector

class ObserverTests(unittest.TestCase):
    def test_chronicle_exists(self):
        self.assertTrue(hasattr(World(),'chronicle'))

    def test_bounded_chronicle_roundtrip(self):
        w=World()
        for i in range(80):w.remember('ERA','entry '+str(i))
        self.assertEqual(len(w.chronicle),32)
        self.assertEqual(w.chronicle[-1]['text'],'entry 79')
        self.assertEqual(World.from_dict(w.to_dict()).chronicle,w.chronicle)
        data=w.to_dict();data['chronicle'][0]['tick']=-2
        with self.assertRaises(ValueError):World.from_dict(data)

    def test_refuge_priority_and_toroidal_single_step(self):
        from nii7.disasters import start_disaster,in_region
        w=World();a=next(iter(w.agents.values()));w.agents={a.id:a}
        a.x=0;a.y=10;a.diet='HUNTER';a.energy=10.;w._reindex()
        start_disaster(w,'FIRE',0,10)
        w.shelters=[dict(x=82,y=10,group=1,strength=100.)]
        mode,target=w._purpose(a)
        self.assertEqual(mode,'REFUGE');self.assertEqual(target.x,82)
        before=(a.x,a.y);w._move(a,{before})
        dx,dy=abs(a.x-before[0]),abs(a.y-before[1])
        self.assertLessEqual(max(min(dx,96-dx),min(dy,54-dy)),1)
        self.assertEqual(a.x,95)
        w.shelters[0]['x']=1
        mode,target=w._purpose(a);self.assertEqual(mode,'EVAC')

    def test_disaster_pauses_ai_and_adds_only_bounded_context(self):
        from nii7.disasters import start_disaster
        w=World();payload=json.loads(EventDirector._payload(w))
        self.assertIn('moscow_climate',payload['state'])
        self.assertIn('shelters',payload['state'])
        start_disaster(w,'FIRE',10,10)
        self.assertFalse(EventDirector._ecology_safe(w))
        self.assertLess(len(EventDirector._payload(w)),4096)

    def test_observer_labels_and_frame_are_binary_and_fit(self):
        from nii7.observer import weather_label,world_label
        from nii7.pixel_font import text_size
        w=World();w.jev_hints=12345
        self.assertIn('MSK',weather_label(w))
        self.assertIn('OFF',weather_label(w))
        self.assertLessEqual(text_size(weather_label(w))[0],76)
        self.assertLessEqual(text_size(world_label(w))[0],376)
        image=render_frame(w,{},800,480)
        self.assertEqual(image.size,(800,480));self.assertLessEqual(set(image.getdata()),{0,255})
