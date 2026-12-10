"""
Parser tests for the real data shapes current Dota uses.

Every case here is a REAL data shape:
  * arcanas ship as prefab "arcana" (resolved to wearable + item_rarity arcana) or as a plain
    wearable with "item_rarity" "arcana" (the 2015 blocks in Valve's items_game read exactly so),
  * the picture of an item can live in image_browser / image_large ... (not only image_inventory),
  * the game has real multi-hero wearables (shared mounts: used_by_heroes lists nine heroes),
  * the current heroes' ItemSlots (npc_heroes.txt) declare
    "ability_effects_1" ... "ability_effects_9", "ambient_effects" and "hero_effigy" slots - items
    in those slots are hero cosmetics and belong on the hero page.
"""
import os, sys, tempfile, unittest
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cham_modern_")
os.environ["CHAMELEON_HOME"] = str(Path(_TMP) / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chameleon.database import SkinDatabase
from chameleon.itemdef import looks_like_loadout_slot
from chameleon.common import CACHE_DIR

H = "npc_dota_hero_sparrow"
H2 = "npc_dota_hero_finch"


def _items_game():
    return """
"items_game"
{
  "prefabs"
  {
    "default_item" { "item_class" "wearable" "baseitem" "1" }
    "wearable" { "item_class" "wearable" }
    "arcana" { "prefab" "wearable" "item_rarity" "arcana" }
  }
  "items"
  {
    "1001" { "name" "default_weapon" "prefab" "default_item" "item_slot" "weapon" "used_by_heroes" { "%(h)s" "1" } }
    "1002" { "name" "default_head"   "prefab" "default_item" "item_slot" "head"   "used_by_heroes" { "%(h)s" "1" } }
    "1010" { "name" "default_ability_effect_1" "prefab" "default_item" "item_slot" "ability_effects_1" "used_by_heroes" { "%(h)s" "1" } }
    "1011" { "name" "default_hero_effigy" "prefab" "default_item" "item_slot" "hero_effigy" "used_by_heroes" { "%(h)s" "1" } }

    "2001" { "name" "arcana_prefab_style" "item_name" "#DOTA_Item_Arcana_Prefab" "prefab" "arcana" "item_slot" "weapon"
             "image_inventory" "econ/items/sparrow/arcana/icon" "used_by_heroes" { "%(h)s" "1" }
             "visuals" { "asset_modifier" { "type" "particle_create" "modifier" "particles/econ/items/sparrow/arcana/a.vpcf" } } }
    "2002" { "name" "arcana_rarity_style" "item_name" "#DOTA_Item_Arcana_Rarity" "prefab" "wearable" "item_slot" "weapon"
             "item_rarity" "arcana" "image_inventory" "econ/items/sparrow/arcana2/icon" "used_by_heroes" { "%(h)s" "1" } }
    "2003" { "name" "arcana_wide_picture_only" "item_name" "#DOTA_Item_Arcana_Wide" "prefab" "arcana" "item_slot" "head"
             "image_browser" "econ/items/sparrow/arcana3/browser" "image_large" "econ/items/sparrow/arcana3/large"
             "used_by_heroes" { "%(h)s" "1" } }
    "2004" { "name" "arcana_no_picture" "item_name" "#DOTA_Item_Arcana_Naked" "prefab" "arcana" "item_slot" "weapon"
             "model_player" "models/items/sparrow/naked_arcana.vmdl" "used_by_heroes" { "%(h)s" "1" } }
    "2005" { "name" "leftover_arcana_entry" "prefab" "arcana" "used_by_heroes" { "%(h)s" "1" } }

    "2101" { "name" "shared_mount" "item_name" "#DOTA_Item_Shared_Mount" "prefab" "wearable" "item_slot" "mount"
             "item_rarity" "immortal" "image_inventory" "econ/items/shared/mount"
             "used_by_heroes" { "%(h)s" "1" "%(h2)s" "1" } }
    "2102" { "name" "ability_effect_cosmetic" "item_name" "#DOTA_Item_Ability_Effect" "prefab" "wearable"
             "item_slot" "ability_effects_1" "item_rarity" "immortal" "image_inventory" "econ/items/sparrow/abfx"
             "used_by_heroes" { "%(h)s" "1" }
             "visuals" { "asset_modifier" { "type" "particle" "asset" "sparrow_strike" "modifier" "particles/econ/items/sparrow/strike_new.vpcf" } } }
    "2103" { "name" "second_ability_effect" "item_name" "#DOTA_Item_Ability_Effect_2" "prefab" "wearable"
             "item_slot" "ability_effects_2" "item_rarity" "immortal" "image_inventory" "econ/items/sparrow/abfx2"
             "used_by_heroes" { "%(h)s" "1" } }
    "2104" { "name" "hero_effigy_cosmetic" "item_name" "#DOTA_Item_Hero_Effigy" "prefab" "wearable"
             "item_slot" "hero_effigy" "item_rarity" "immortal" "image_inventory" "econ/items/sparrow/effigy"
             "used_by_heroes" { "%(h)s" "1" } }
    "2105" { "name" "ambient_effect_cosmetic" "item_name" "#DOTA_Item_Ambient" "prefab" "wearable"
             "item_slot" "ambient_effects" "item_rarity" "immortal" "image_inventory" "econ/items/sparrow/ambient"
             "used_by_heroes" { "%(h)s" "1" } }
    "2106" { "name" "persona_part_gauntlet" "item_name" "#DOTA_Item_Persona_Gauntlet" "prefab" "wearable"
             "item_slot" "weapon_persona_1" "item_rarity" "immortal" "image_inventory" "econ/items/sparrow/p_gauntlet"
             "used_by_heroes" { "%(h)s" "1" } }

    "2107" { "name" "still_not_a_skin" "item_name" "#DOTA_Item_Treasure_Chest" "prefab" "wearable"
             "item_slot" "weapon" "item_rarity" "arcana" "image_inventory" "econ/chest"
             "used_by_heroes" { "%(h)s" "1" } "item_type_name" "#DOTA_WearableType_Treasure" }
    "2108" { "name" "hud_thing" "item_name" "#DOTA_Item_Hud_Thing" "prefab" "wearable"
             "item_slot" "hud_skin" "image_inventory" "econ/hud" "used_by_heroes" { "%(h)s" "1" } }
  }
}
""" % {"h": H, "h2": H2}


NPC_HEROES = """
"DOTAHeroes"
{
    "%(h)s"
    {
        "workshop_guide_name"    "Sparrow"
        "AttributePrimary"       "DOTA_ATTRIBUTE_INTELLECT"
        "Model"                  "models/heroes/sparrow/sparrow.vmdl"
    }
    "%(h2)s"
    {
        "workshop_guide_name"    "Finch"
        "AttributePrimary"       "DOTA_ATTRIBUTE_STRENGTH"
        "Model"                  "models/heroes/finch/finch.vmdl"
    }
}
""" % {"h": H, "h2": H2}


def _tokens():
    return {
        "DOTA_Item_Arcana_Prefab": "Arcana Prefab",
        "DOTA_Item_Arcana_Rarity": "Arcana Rarity",
        "DOTA_Item_Arcana_Wide": "Arcana Wide Picture",
        "DOTA_Item_Arcana_Naked": "Arcana No Picture",
        "DOTA_Item_Shared_Mount": "Almond the Shared Mount",
        "DOTA_Item_Ability_Effect": "Sparrow Strike Effect",
        "DOTA_Item_Ability_Effect_2": "Sparrow Blink Effect",
        "DOTA_Item_Hero_Effigy": "Sparrow Effigy",
        "DOTA_Item_Ambient": "Sparrow Ambient",
        "DOTA_Item_Persona_Gauntlet": "Persona Gauntlet",
        "DOTA_Item_Treasure_Chest": "Treasure Chest",
        "DOTA_Item_Hud_Thing": "Hud Thing",
    }


def _db():
    # the same sequence initialize() runs on a real parse: the extracted files land in the
    # cache dir, then every stage reads them from there
    (CACHE_DIR / "items_game.txt").write_text(_items_game(), encoding="utf-8")
    (CACHE_DIR / "npc_heroes.txt").write_text(NPC_HEROES, encoding="utf-8")
    db = SkinDatabase(Path("Z:/nope"))
    db.localization = _tokens()
    db.localization_en = _tokens()
    db._parse_items_game(_items_game())
    db._parse_heroes(NPC_HEROES)
    db._parse_hero_models()
    db._categorize_items()
    db._build_dynamic_slot_map()
    return db


class ModernSlotTest(unittest.TestCase):
    def test_current_game_slots_are_loadout_slots(self):
        # real SlotName values from the current npc_heroes.txt ItemSlots blocks
        for slot in ("weapon", "head", "mount", "costume", "voice", "ambient_effects", "hero_base",
                     "ability_effects", "ability_effects_1", "ability_effects_9",
                     "hero_effigy", "weapon_persona_1", "ability_effects_3_persona_1",
                     "hero_effigy_persona_1", "misc"):
            self.assertTrue(looks_like_loadout_slot(slot), slot)
        # ... and these stay out of the hero loadout
        for slot in ("courier", "ward", "weather", "terrain", "music", "announcer", "hud_skin",
                     "cursor_pack", "taunt", "persona_selector", "loading_screen", "effigy_statue",
                     "hud_skin_slot", "versus_screen", "courier_persona"):
            self.assertFalse(looks_like_loadout_slot(slot), slot)


class ModernCatalogTest(unittest.TestCase):
    def setUp(self):
        self.db = _db()
        self.cat = self.db.get_hero_catalog(H)

    def _slot_group(self, slot):
        for g in self.cat["slots"]:
            if g["slot"] == slot:
                return g
        return None

    def _slot_names(self, slot):
        g = self._slot_group(slot)
        return [i.name for i in g["items"]] if g else []

    def test_all_arcana_shapes_are_parsed(self):
        names = [i.name for i in self.cat["arcanas"]]
        self.assertIn("arcana_prefab_style", names)        # prefab "arcana" + icon
        self.assertIn("arcana_rarity_style", names)        # prefab "wearable" + item_rarity arcana (the 2015 real shape)
        self.assertIn("arcana_wide_picture_only", names)   # picture only in image_browser/image_large
        self.assertNotIn("leftover_arcana_entry", names)   # no icon, no slot, no model: still a leftover
        self.assertNotIn("still_not_a_skin", names)        # a treasure chest is not a skin even with arcana rarity

    def test_arcana_without_any_picture_falls_back_to_its_slot(self):
        # it used to vanish completely; now it is a weapon choice with the ARCANA badge
        self.assertIn("arcana_no_picture", self._slot_names("weapon"))

    def test_multi_hero_wearable_reaches_every_hero(self):
        for hero in (H, H2):
            names = [i.name for g in self.db.get_hero_catalog(hero)["slots"] for i in g["items"]]
            self.assertIn("shared_mount", names, hero)

    def test_numbered_ability_effect_items_have_their_own_group(self):
        self.assertIn("ability_effect_cosmetic", self._slot_names("ability_effects_1"))
        # a slot the hero has NO default item for still gets its own group (setdefault path)
        self.assertIn("second_ability_effect", self._slot_names("ability_effects_2"))
        group = self._slot_group("ability_effects_1")
        self.assertEqual(group["title"], "Ability effects 1")

    def test_hero_effigy_and_ambient_items_show(self):
        self.assertIn("hero_effigy_cosmetic", self._slot_names("hero_effigy"))
        self.assertIn("ambient_effect_cosmetic", self._slot_names("ambient_effects"))
        self.assertEqual(self._slot_group("hero_effigy")["title"], "Hero effigy")

    def test_persona_part_items_still_grouped(self):
        self.assertIn("persona_part_gauntlet", self._slot_names("weapon_persona_1"))

    def test_non_loadout_stuff_stays_hidden(self):
        names = [i.name for g in self.cat["slots"] for i in g["items"]]
        self.assertNotIn("hud_thing", names)               # hud_skin is not a hero cosmetic

    def test_slot_resolver_accepts_modern_slots(self):
        self.assertEqual(self.db.resolve_slot(H, "ability_effects_2"), "ability_effects_2")
        self.assertEqual(self.db.resolve_slot(H, "hero_effigy"), "hero_effigy")
        self.assertIsNone(self.db.resolve_slot(H, "hud_skin"))

    def test_multi_hero_item_round_trips_through_the_json_cache(self):
        from chameleon.common import DATA_FILE
        self.db._save_json()
        db2 = SkinDatabase(Path("Z:/nope"))
        ok = db2._load_from_json()
        self.assertTrue(ok)
        for hero in (H, H2):
            self.assertIn("shared_mount", (db2.heroes.get(hero) or {}).get("items", []), hero)
        # and the primary hero is kept for the icon/gem code that reads used_by_hero
        self.assertEqual(db2.items["shared_mount"].used_by_hero, H)

    def test_ability_effect_pick_applies_to_its_own_slot(self):
        from chameleon.applier import SkinApplier
        ap = SkinApplier(Path("Z:/nope"), self.db, {})
        self.assertTrue(ap.apply_hero_skin(H, "ability_effect_cosmetic"))
        self.assertIn(f"hero::{H}::ability_effects_1", ap.active_overrides)
        # the override rides on the default ability-effect item, not on some other slot's default
        self.assertEqual(ap._targets(f"hero::{H}::ability_effects_1"), {"1010"})
        # a slot the hero has no default for still resolves (the build reports if it can not place it)
        self.assertTrue(ap.apply_hero_skin(H, "second_ability_effect"))
        self.assertIn(f"hero::{H}::ability_effects_2", ap.active_overrides)


class RealHeroFileTest(unittest.TestCase):
    """The real npc_heroes include chain (one file per hero) parsed from a fake VPK."""

    NPC_MASTER = '''// Dota Heroes File
#base "heroes/npc_dota_hero_base.txt"
#base "heroes/npc_dota_hero_sparrow.txt"
#base "heroes/npc_dota_hero_finch.txt"

"DOTAHeroes"
{
    "Version"    "1"
}
'''
    HERO_FILE = '''"DOTAHeroes"
{
    "npc_dota_hero_sparrow"
    {
        "workshop_guide_name"    "Sparrow"
        "AttributePrimary"       "DOTA_ATTRIBUTE_AGILITY"
        "Model"                  "models/heroes/sparrow/sparrow.vmdl"
        "ItemSlots"
        {
            "0" { "SlotName" "weapon" "SlotText" "#LoadoutSlot_Weapon" }
            "1" { "SlotName" "ability_effects_1" "SlotText" "sparrow_strike" }
            "2" { "SlotName" "hero_effigy" "SlotText" "#LoadoutSlot_HeroEffigy" }
        }
    }
}
'''

    def test_every_hero_file_is_expanded(self):
        class R:
            files = {"scripts/npc/npc_heroes.txt": b"",
                     "scripts/npc/heroes/npc_dota_hero_sparrow.txt": self.HERO_FILE.encode()}

            def extract_to_bytes(self, p):
                return self.files[p]

            def find_file(self, name_part):
                for p in self.files:
                    if p.endswith("/" + name_part):
                        return p
                return None

            def extract_file(self, path, output):
                data = self.files.get(path, b"")
                if not data:
                    return False
                output.write_bytes(data)
                return True

        db = SkinDatabase(Path("Z:/nope"))
        db.vpk_readers = [R()]
        (CACHE_DIR / "npc_heroes.txt").write_text(self.NPC_MASTER, encoding="utf-8")
        root = db._merged_hero_root(self.NPC_MASTER)
        self.assertIn("npc_dota_hero_sparrow", root)
        db._parse_heroes(self.NPC_MASTER)
        db._parse_hero_models()
        self.assertIn("npc_dota_hero_sparrow", db.heroes)
        self.assertEqual(db.heroes["npc_dota_hero_sparrow"]["attribute"], "agi")
        self.assertEqual(db.hero_models.get("npc_dota_hero_sparrow"), "models/heroes/sparrow/sparrow.vmdl")


if __name__ == "__main__":
    unittest.main()
