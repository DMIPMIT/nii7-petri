import unittest
from datetime import datetime,timezone

NOW=datetime(2026,11,13,17,45,tzinfo=timezone.utc).timestamp()

def sample():
    return {'properties':{'meta':{'updated_at':'2026-11-13T17:20:38Z',
                'units':{'air_temperature':'celsius','wind_speed':'m/s','precipitation_amount':'mm'}},
        'timeseries':[{'time':'2026-11-13T17:00:00Z','data':{
            'instant':{'details':{'air_temperature':3.8,'wind_speed':6.3}},
            'next_1_hours':{'details':{'precipitation_amount':1.1},'summary':{'symbol_code':'heavyrain'}}}}]}}

class MetTests(unittest.TestCase):
    def test_primary_moscow_model_units_and_timestamp(self):
        from nii7.met_weather import convert_met
        data=convert_met(sample(),NOW)
        self.assertAlmostEqual(data['current']['wind_speed_10m'],22.68)
        self.assertEqual(data['current']['temperature_2m'],3.8)
        self.assertEqual(data['current']['precipitation'],1.1)
        self.assertEqual(data['current']['is_day'],0)

    def test_stale_future_unknown_units_rejected(self):
        from nii7.met_weather import convert_met
        for field,value in [('updated_at','2026-11-10T17:20:38Z'),('updated_at','2026-11-16T17:20:38Z')]:
            d=sample();d['properties']['meta'][field]=value
            with self.assertRaises(ValueError):convert_met(d,NOW)
        d=sample();d['properties']['meta']['units']['wind_speed']='mph'
        with self.assertRaises(ValueError):convert_met(d,NOW)
        d=sample();d['properties']['timeseries'][0]['time']='2026-11-14T17:00:00Z'
        with self.assertRaises(ValueError):convert_met(d,NOW)
