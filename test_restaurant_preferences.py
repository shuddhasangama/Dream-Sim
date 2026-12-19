import unittest
from restaurant_preferences import matches, provider_values, per_person_minor, CUISINES


class PreferenceTests(unittest.TestCase):
    def test_any_for_manual_venues_and_places(self):
        import manual_restaurants as manual
        import places_search as places
        rules = {key:'required' for key in manual.FIELDS}
        option = dict(diets=['Vegan'], cuisines=['thai'], neighbourhood='here', estimate_minor=150000)
        flexible = dict(diet='Vegan', cuisine=['Any'], budget=['Any'], neighbourhoods=['here'])
        specific = dict(flexible, diet='Everything', cuisine=['Thai'], budget=places.BANDS[1:3])
        def filters(*prefs):
            return places.preferences({'city_code':'BLR','preferences':prefs})[1:]
        for pair in ([flexible,specific], [specific,flexible]):
            self.assertEqual(filters(*pair), ([1,2],['thai'],['vegan']))
            self.assertIsNotNone(manual.compare(option,pair,rules))
            self.assertIsNone(manual.compare(dict(option,cuisines=['italian']),pair,rules))
            self.assertIsNone(manual.compare(dict(option,estimate_minor=50000),pair,rules))
            self.assertIsNone(manual.compare(dict(option,diets=[]),pair,rules))
        self.assertEqual(filters(flexible,flexible), ([0,1,2,3],[],['vegan']))
        self.assertIsNotNone(manual.compare(option,[flexible,flexible],rules))
        self.assertIsNone(manual.compare(option,[flexible,dict(specific,budget=[])],rules))

    def test_unrestricted_does_not_require_a_restaurant_tag(self):
        self.assertTrue(matches(['Thai'], ['Everything'], ['thai'], []))
        self.assertTrue(matches(['Thai'], ['Everything', 'Vegetarian'], ['thai'], ['vegetarian']))
        self.assertFalse(matches(['Thai'], ['Vegetarian'], ['Thai'], ['Everything']))

    def test_restrictions_require_explicit_suitability(self):
        for diet in ['Jain', 'Halal', 'Vegan', 'No red meat', 'Eggetarian']:
            self.assertFalse(matches(['Thai'], [diet], ['Thai'], ['Vegetarian']))
            self.assertTrue(matches(['Thai'], [diet], ['Thai'], [diet]))
        with self.assertRaises(ValueError):
            matches(['Thai'], ['unknown restriction'], ['Thai'], [])

    def test_explicit_mapping_and_missing_mapping(self):
        self.assertEqual(provider_values(['North Indian'], CUISINES, {'north_indian': 42}), [42])
        with self.assertRaises(ValueError):
            provider_values(['Levantine'], CUISINES, {'north_indian': 42})

    def test_price_basis(self):
        self.assertEqual(per_person_minor(100001, 'party_total'), 50001)
        self.assertEqual(per_person_minor(100001, 'per_person'), 100001)
        with self.assertRaises(ValueError):
            per_person_minor(100, 'unknown')
