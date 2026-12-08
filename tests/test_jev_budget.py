import unittest
from nii7.jev_budget import quote_catalog, settle_usage

def catalog(rate=0.00000453072438):
    return {'data':[{'id':'typesafe/jev-1.14','context_length':262144,
        'pricing':{'prompt':rate,'completion':0},
        'pricing_units':{'prompt':'token','completion':'token'}}]}

class JevBudgetTests(unittest.TestCase):
    def test_whole_context_reserved_with_double_margin(self):
        reserve,rate,context=quote_catalog(catalog())
        self.assertEqual(context,262144)
        self.assertGreater(reserve,2375000);self.assertLess(reserve,2376000)
        charge=settle_usage({'input_tokens':515,'output_tokens':0},rate,context)
        self.assertGreater(charge,4600);self.assertLess(charge,4700)
        self.assertLess(charge,reserve)

    def test_unknown_or_changed_billing_rejected(self):
        for field,value in [('prompt',float('nan')),('prompt',-1),('completion',1),('request',.01)]:
            data=catalog();data['data'][0]['pricing'][field]=value
            with self.assertRaises(ValueError):quote_catalog(data)
        data=catalog();data['data'][0]['pricing_units']['prompt']='request'
        with self.assertRaises(ValueError):quote_catalog(data)
        with self.assertRaises(ValueError):quote_catalog({'data':[]})

    def test_unknown_usage_keeps_reserve(self):
        _,rate,context=quote_catalog(catalog())
        for usage in ({},{'input_tokens':-1},{'input_tokens':True},{'input_tokens':context+1}):
            self.assertIsNone(settle_usage(usage,rate,context))
