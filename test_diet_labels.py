"""next-fixes item 8 (owner, 2 Dec): the diet stored as "Everything" is shown as "Non-vegetarian" everywhere.
The stored value, matching, REACH and restaurant rules are unchanged; only words and display order change."""
import unittest

import diet_labels
import locale_defaults
import matching
import onboarding
import restaurant_preferences
import stats_edit
from generate_users import DIETS


class DietLabelTests(unittest.TestCase):
    def test_label_maps_both_ways(self):
        self.assertEqual(diet_labels.label('Everything'), 'Non-vegetarian')
        self.assertEqual(diet_labels.value('Non-vegetarian'), 'Everything')
        self.assertEqual(diet_labels.value(' non-vegetarian '), 'Everything')
        for other in ('Vegetarian', 'Vegan', 'Jain', 'Halal', 'Eggetarian', 'No red meat'):
            self.assertEqual(diet_labels.label(other), other)
            self.assertEqual(diet_labels.value(other), other)
        self.assertIsNone(diet_labels.label(None))

    def test_stored_values_are_unchanged(self):
        self.assertIn('Everything', DIETS)                                   # no data migration
        self.assertEqual(restaurant_preferences.DIETS['Everything'], 'unrestricted')
        self.assertNotIn('Non-vegetarian', DIETS)

    def test_display_order(self):
        self.assertEqual(diet_labels.ordered(DIETS), ['Vegetarian', 'Everything', 'Eggetarian', 'Vegan', 'Jain', 'Halal', 'No red meat'])
        self.assertEqual([diet_labels.label(v) for v in onboarding.STAT_OPTIONS['diet']],
                         ['Vegetarian', 'Non-vegetarian', 'Eggetarian', 'Vegan', 'Jain', 'Halal', 'No red meat'])

    def test_city_shortlist_keeps_its_own_order_then_display_order(self):
        for city, entry in locale_defaults.CITY_LOCALE.items():
            diets = locale_defaults.diets_for(city)
            self.assertEqual(diets[:len(entry['diets'])], entry['diets'], city)       # the shortlist first, as it was
            rest = diets[len(entry['diets']):]
            self.assertEqual(rest, [d for d in diet_labels.ordered(DIETS) if d not in entry['diets']], city)
            self.assertEqual(sorted(diets), sorted(DIETS), city)                       # nothing dropped

    def test_a_saved_everything_shows_as_non_vegetarian_on_the_web(self):
        import app as web
        with web.app.app_context():
            env = web.app.jinja_env
            self.assertEqual(env.from_string('{{ v | diet }}').render(v='Everything'), 'Non-vegetarian')
            self.assertEqual(env.from_string("{{ v | diet | join(', ') }}").render(v=['Vegan', 'Everything']), 'Vegan, Non-vegetarian')

    def test_the_words_are_stored_as_everything(self):
        self.assertEqual(stats_edit.coerce('diet', 'Non-vegetarian', {})['value'], 'Everything')
        self.assertEqual(stats_edit.coerce('diet', 'Vegan', {})['value'], 'Vegan')

    def test_reach_veg_only_filter_is_unchanged(self):
        meat = {'stats': {'diet': 'Everything'}}
        veg = {'stats': {'diet': 'Vegetarian'}}
        self.assertFalse(matching._dealbreaker_satisfied('veg_only', meat))
        self.assertTrue(matching._dealbreaker_satisfied('veg_only', veg))
        self.assertEqual(matching._VEG_COMPATIBLE_DIETS, {'Vegetarian', 'Vegan', 'Jain'})


if __name__ == '__main__':
    unittest.main()
