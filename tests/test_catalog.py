"""Catalog visibility, dependency retention, classification and localization."""
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


def setUpModule():
    # Even importing common.py creates directories and opens a log file.
    sandbox = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(sandbox.cleanup)
    home = patch.dict(os.environ, {"CHAMELEON_HOME": sandbox.name})
    home.start()
    unittest.addModuleCleanup(home.stop)

    def close_log():
        root = logging.getLogger()
        for handler in root.handlers[:]:
            if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).parent == Path(sandbox.name):
                root.removeHandler(handler)
                handler.close()
    unittest.addModuleCleanup(close_log)


class CatalogPolicyTests(unittest.TestCase):
    def test_only_positively_identified_ambient_helpers_are_hidden(self):
        from chameleon.catalog import hidden_reason
        from chameleon.models import SkinItem, StyleDefinition
        from chameleon.slots import DynamicSlotResolver

        slots = DynamicSlotResolver()
        slots.read_slot_text({"a": {"ItemSlots": {"0": {
            "SlotName": "Ambient_Effects", "DisplayInLoadout": "0"}}}})
        item = SkinItem(1, "New helper", prefab="wearable", used_by_hero="a",
                        item_slot="ambient_effects", icon_path="econ/testitem_slot_empty",
                        raw_item_data={"hide_in_store": "1", "visuals": {"m": {"type": "particle"}}})
        self.assertEqual(hidden_reason(item, slots.hidden_slots), "hidden_ambient")
        # A missing picture, name, or a store flag must not erase a selectable effect.
        self.assertFalse(hidden_reason(item, set()))
        item.used_by_heroes_all = ["a", "b"]
        self.assertFalse(hidden_reason(item, slots.hidden_slots))
        item.used_by_heroes_all = ["a"]
        item.styles = [StyleDefinition()]
        self.assertFalse(hidden_reason(item, slots.hidden_slots))
        item.styles.clear()
        item.raw_item_data["player_loadout"] = "1"
        self.assertFalse(hidden_reason(item, slots.hidden_slots))

    def test_loading_screen_equivalence_requires_the_entire_payload(self):
        from chameleon.catalog import loading_screen_key, loading_screen_rank
        from chameleon.models import SkinItem, StyleDefinition

        mod = {"type": "loading_screen", "asset": "a", "modifier": "b"}
        old = SkinItem(1, "technical", item_slot="head", used_by_hero="hero",
                       raw_item_data={"visuals": {"m": mod}})
        main = SkinItem(2, "screen", item_slot="loading_screen",
                        raw_item_data={"visuals": {"m": dict(reversed(list(mod.items())))}})
        self.assertEqual(loading_screen_key(old), loading_screen_key(main))
        self.assertLess(loading_screen_rank(main), loading_screen_rank(old))
        mod["asset"] = "c"
        self.assertNotEqual(loading_screen_key(old), loading_screen_key(main))
        main.styles = [StyleDefinition()]
        self.assertIsNone(loading_screen_key(main))
        old.raw_item_data["visuals"]["extra"] = {"type": "particle"}
        self.assertIsNone(loading_screen_key(old))

    def test_localization_and_bindings_do_not_depend_on_dictionary_order(self):
        from chameleon.catalog import display_label, enabled_heroes, hidden_reason
        from chameleon.models import SkinItem

        self.assertEqual(enabled_heroes({"used_by_heroes": {"off": "0", "meta": {}, "a": "1", "b": 1}}),
                         ["a", "b"])
        self.assertFalse(enabled_heroes({"used_by_heroes": "bad"}))
        self.assertEqual(display_label("#missing", "  useful_item_name "), "Useful item name")
        self.assertEqual(display_label("NS_ART", "fallback"), "NS_ART")
        item = SkinItem(3, "Test of the Basilisk Lord", prefab="wearable", used_by_hero="a")
        self.assertFalse(hidden_reason(item, set()))
        item.raw_item_data["developer_only"] = "1"
        self.assertEqual(hidden_reason(item, set()), "internal_flag")


@unittest.skipUnless(os.environ.get("CHAMELEON_TEST_DOTA"), "set CHAMELEON_TEST_DOTA for real VPK data")
class InstalledCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from chameleon.database import SkinDatabase
        from chameleon.diagnose import catalog_listing
        cls.db = SkinDatabase(Path(os.environ["CHAMELEON_TEST_DOTA"]))
        cls.db.item_language = "russian"
        if not cls.db.initialize():
            raise RuntimeError("Cannot initialize the installed Dota database")
        cls.ids = {it.item_id: it for it in cls.db.items.values()}
        cls.visible = catalog_listing(cls.db)

    def test_hidden_definitions_remain_available_to_the_builder(self):
        by_reason = {
            "hidden_ambient": [19007],
            "socket_component": [3038],
            "presentation_model": [675, 676, 9210],
            "event_prop": [27470, 27471, 29650, 29675],
            "empty_visuals": [6044, 9961, 12835],
        }
        showcase = {it.name for it in self.db.showcase_items()}
        for reason, ids in by_reason.items():
            for number in ids:
                with self.subTest(number=number):
                    item = self.ids[number]
                    self.assertTrue(item.raw_item_data)
                    self.assertEqual(self.db.filter_reasons[item.name], reason)
                    self.assertNotIn(item.name, self.visible)
                    self.assertNotIn(item.name, showcase)
        arc = self.ids[19007]
        self.assertIn((arc.used_by_hero, arc.item_slot), self.db.slot_resolver.hidden_slots)
        self.assertEqual(arc.raw_item_data["visuals"]["asset_modifier"]["type"], "particle")
        self.assertIn(self.ids[3038].name, self.db.gems)

    def test_screen_aliases_and_returned_cosmetics(self):
        for duplicate, primary in ((11098, 11088), (12611, 11940), (22558, 22074), (27299, 27301)):
            alias, name = self.ids[duplicate].name, self.ids[primary].name
            self.assertEqual(self.db.catalog_aliases[alias], name)
            self.assertIn(alias, self.db.catalog_search_aliases[name])
            self.assertNotIn(alias, self.visible)
            self.assertEqual(self.visible[name], ["loadings"])
        self.assertEqual(self.visible[self.ids[23238].name], ["emblems"])
        for number in (34018, 35854, 35858, 36116, 36117, 36118):
            self.assertEqual(self.visible[self.ids[number].name], ["pets"])
        self.assertIn("Test of the Basilisk Lord - Arms", self.visible)
        self.assertIn("Winter Season Teleport effect 2016", self.visible)

    def test_counters_slots_and_localization_survive_a_cache_reload(self):
        from chameleon.database import SkinDatabase
        from chameleon.diagnose import catalog_listing

        self.assertEqual(self.db.visible_count, len(self.visible))
        self.assertFalse(set(self.db.filter_reasons).intersection(self.visible))
        companion = self.db.items["Almond the Frondillo"]
        self.assertEqual({key.split(":")[0] for key in self.visible[companion.name]},
                         set(companion.used_by_heroes_all))
        self.assertIn("Красный", companion.styles[1].name)
        self.assertIn("Комментатор", self.ids[10061].localized_name)
        self.assertTrue(any(a.icon.endswith("mirana_arrow") for a in self.ids[27078].ability_overrides))
        cached = SkinDatabase(Path(os.environ["CHAMELEON_TEST_DOTA"]))
        cached.item_language = self.db.item_language
        with patch.object(cached, "_parse_from_vpk", side_effect=AssertionError("cache was not reused")):
            self.assertTrue(cached.initialize())
        self.assertEqual(catalog_listing(cached), self.visible)
        self.assertEqual(cached.filter_reasons, self.db.filter_reasons)
        self.assertEqual(cached.catalog_aliases, self.db.catalog_aliases)
        self.assertEqual(cached.items[companion.name].styles[1].name, companion.styles[1].name)
