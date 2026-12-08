import unittest
from unittest.mock import patch
from nii7.simulation import World
from nii7.render import render_frame

class HintCounterTests(unittest.TestCase):
    def test_counter_defaults_and_survives_save_reload(self):
        w=World(seed=1)
        self.assertEqual(w.jev_hints,0)
        w.jev_hints=17;data=w.to_dict()
        self.assertEqual(World.from_dict(data).jev_hints,17)
        data.pop('jev_hints')
        self.assertEqual(World.from_dict(data).jev_hints,0)
        data['jev_hints']=-1
        with self.assertRaises(ValueError):World.from_dict(data)

    def test_counter_is_drawn_with_requested_label(self):
        w=World(seed=1);w.jev_hints=17
        with patch('nii7.render.draw_text') as text:
            render_frame(w,{},800,480)
        self.assertTrue(any('JEV-HINT 17' in str(call[0][2]) for call in text.call_args_list))
