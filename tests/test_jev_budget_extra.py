import unittest
from nii7.jev_budget import quote_catalog, settle_usage


def catalog(rate=0.00000453072438):
    return {'data': [{'id': 'typesafe/jev-1.14', 'context_length': 262144,
            'pricing': {'prompt': rate, 'completion': 0},
            'pricing_units': {'prompt': 'token', 'completion': 'token'}}]}


class JevBudgetCornerTests(unittest.TestCase):
    def test_zero_input_tokens_is_zero_charge(self):
        _, rate, context = quote_catalog(catalog())
        self.assertEqual(settle_usage({'input_tokens': 0}, rate, context), 0)

    def test_malformed_output_tokens_keeps_reserve(self):
        _, rate, context = quote_catalog(catalog())
        for bad in (-1, True, context + 1, '5'):
            self.assertIsNone(settle_usage(
                {'input_tokens': 1, 'output_tokens': bad}, rate, context))
        self.assertIsNotNone(settle_usage(
            {'input_tokens': 1, 'output_tokens': context}, rate, context))

    def test_duplicate_model_rejected(self):
        data = catalog()
        data['data'].append(dict(data['data'][0]))
        with self.assertRaises(ValueError):
            quote_catalog(data)

    def test_bool_and_out_of_range_context_rejected(self):
        for bad in (True, 0, -5, 1048577, '262144'):
            data = catalog()
            data['data'][0]['context_length'] = bad
            with self.assertRaises(ValueError):
                quote_catalog(data)
        data = catalog()
        data['data'][0]['context_length'] = 1048576
        self.assertEqual(quote_catalog(data)[2], 1048576)

    def test_infinite_price_rejected(self):
        data = catalog(float('inf'))
        with self.assertRaises(ValueError):
            quote_catalog(data)

    def test_unknown_zero_fee_tolerated_nonzero_rejected(self):
        data = catalog()
        data['data'][0]['pricing']['image'] = 0
        quote_catalog(data)  # zero unknown fee is harmless
        data['data'][0]['pricing']['image'] = '0.0001'
        with self.assertRaises(ValueError):
            quote_catalog(data)

    def test_rate_is_canonical_plain_string(self):
        _, rate, _ = quote_catalog(catalog(1e-6))
        self.assertEqual(rate, '0.000001')
        self.assertNotIn('e', rate.lower())

    def test_missing_fields_raise_value_error(self):
        for mutation in (
                lambda d: d['data'][0].pop('pricing'),
                lambda d: d['data'][0].pop('context_length'),
                lambda d: d['data'][0]['pricing'].pop('prompt'),
                lambda d: d['data'][0].pop('pricing_units')):
            data = catalog()
            mutation(data)
            with self.assertRaises(ValueError):
                quote_catalog(data)


if __name__ == '__main__':
    unittest.main()
