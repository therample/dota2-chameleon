"""
Regression tests for the kinetic-gem work:

  * the game's REAL kinetic gems are read out of items_game's top-level "asset_modifiers"
    registry (name, loc_key, activity modifiers) - d2mm's item_builder_kinetic.rs, the only
    table the game itself keeps;
  * which hero a gem belongs to is answered by the hero's own compiled model (the activity
    modifiers its sequences carry), never by name guessing - so a gem is offered only where it
    really changes something, and taunt-only gems (the "random taunts") are left out;
  * applying one is a pure file swap: the hero's model with the modifier freed, under the model's
    own path - no items_game edit, which is what holds in every match mode;
  * a socket-gem item the registry knows ("Kinetic: Twister") routes to the same file-swap way;
  * the web icon lookups get the ENGLISH item name (both the market and the wiki are
    English-only), whatever the interface language is.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cham_kin_")
os.environ["CHAMELEON_HOME"] = str(Path(_TMP) / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_pipeline as tp
from test_gem_sets import _Block, a, i32, o, resource, s

from chameleon.kv3bin import kv3_read, kv3_write, resource_data
from chameleon import kinetic
from chameleon.vpk_io import VPKBuilder
from chameleon.database import SkinDatabase

HERO = tp.HERO          # npc_dota_hero_sparrow
FINCH = tp.FINCH        # npc_dota_hero_finch


# ------------------------------------------------------------------ fixtures
def hero_model(modifiers):
    """A compiled hero model whose ASEQ sequences carry the given activity modifiers:
    [(modifier, [activities...]), ...] plus one plain idle sequence."""
    seqs = [o([("m_name", s("idle_plain")), ("m_activityArray", a([o([("m_name", s("ACT_DOTA_IDLE"))])]))])]
    for i, (mod, acts) in enumerate(modifiers):
        seqs.append(o([("m_name", s(f"seq_{mod}")),
                       ("m_activityArray", a([o([("m_name", s(x))]) for x in acts] +
                                             [o([("m_name", s(mod))])]))]))
    return resource([(b"ASEQ", kv3_write(_Block(o([("m_localS1SeqDescArray", a(seqs))]))))])


REGISTRY = """
  "asset_modifiers"
  {
    "twister_entry"
    {
      "name" "Twister"
      "loc_key" "#DOTA_Kinetic_Twister"
      "asset_modifier"
      {
        "type" "activity"
        "modifier" "twister"
      }
    }
    "ripper_entry"
    {
      "name" "Silent Ripper"
      "loc_key" "#DOTA_Kinetic_Ripper"
      "asset_modifier"
      {
        "type" "activity"
        "asset" "ACT_DOTA_IDLE"
        "modifier" "silent_ripper"
      }
    }
    "taunty_entry"
    {
      "name" "Taunty Dance"
      "loc_key" "#DOTA_Kinetic_Taunty"
      "asset_modifier"
      {
        "type" "activity"
        "asset" "ACT_DOTA_TAUNT"
        "modifier" "taunty"
      }
    }
    "empty_entry"
    {
      "name" "No Activities"
      "asset_modifier"
      {
        "type" "activity"
      }
    }
    "not_a_gem"
    {
      "name" "Something Else"
      "asset_modifier"
      {
        "type" "particle"
        "modifier" "particles/x.vpcf"
      }
    }
  }
"""

EXTRA_ITEMS = """
    "9101" { "name" "kinetic_twister_item" "item_name" "#DOTA_Item_Kinetic_Twister" "prefab" "socket_gem"
             "item_type_name" "#DOTA_WearableType_Kinetic_Gem"
             "visuals" { "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/arcana_glow.vpcf" "modifier" "particles/econ/gems/twister.vpcf" } } }
    "9102" { "name" "kinetic_taunt_item" "item_name" "#DOTA_Item_Kinetic_Taunty" "prefab" "socket_gem"
             "item_type_name" "#DOTA_WearableType_Kinetic_Gem" }
    "9103" { "name" "prismatic_ice" "item_name" "#DOTA_Item_Prismatic_Ice" "prefab" "socket_gem"
             "item_type_name" "#DOTA_WearableType_Prismatic_Gem"
             "visuals" { "asset_modifier" { "type" "particle" "asset" "particles/units/heroes/hero_sparrow/arcana_glow.vpcf" "modifier" "particles/econ/gems/ice.vpcf" } } }
"""

LOC_EXTRA = ('"DOTA_Kinetic_Twister" "Twister" "DOTA_Kinetic_Ripper" "Silent Ripper" '
             '"DOTA_Kinetic_Taunty" "Taunty Dance" '
             '"DOTA_Item_Kinetic_Twister" "Kinetic: Twister" "DOTA_Item_Kinetic_Taunty" "Kinetic: Sparrow Taunt" '
             '"DOTA_Item_Prismatic_Ice" "Prismatic: Ice"')


def build_game(sub: str):
    game = tp.build_fake_dota(Path(_TMP) / sub)
    items = tp.ITEMS_GAME.replace('  "attribute_controlled_attached_particles"',
                                  REGISTRY + '\n  "attribute_controlled_attached_particles"', 1)
    items = items.replace('    "3001" {', EXTRA_ITEMS + '\n    "3001" {', 1)
    files = {
        "scripts/items/items_game.txt": items.encode(),
        "scripts/npc/npc_heroes.txt": tp.HEROES.encode(),
        # the English tokens with the gem names; the RUSSIAN file overrides one item name
        "resource/localization/dota_english.txt":
            tp.LOC.replace('"DOTA_Item_Finch_Persona_2" "Finch Persona Two" } }',
                           '"DOTA_Item_Finch_Persona_2" "Finch Persona Two" ' + LOC_EXTRA + ' } }').encode(),
        "resource/localization/dota_russian.txt":
            '"lang" { "Language" "Russian" "Tokens" { "DOTA_Item_Cool_Head" "Крутая шапка" '
            '"DOTA_Item_Prismatic_Ice" "Призма: лёд" } }'.encode("utf-8"),
        # Sparrow's model carries the twister and silent_ripper animations; Finch's does not
        "models/heroes/sparrow/sparrow.vmdl_c":
            hero_model([("twister", ["ACT_DOTA_IDLE"]), ("silent_ripper", ["ACT_DOTA_RUN"])]),
        "models/heroes/finch/finch.vmdl_c": hero_model([]),
    }
    b = VPKBuilder()
    for p, d in files.items():
        b.add_data(d, p)
    b.build_standalone(game / "game" / "dota" / "pak01_dir.vpk")
    return game


class _Base(unittest.TestCase):
    _n = 0

    @classmethod
    def _db(cls):
        cls._n += 1
        game = build_game(f"game{cls.__name__}{cls._n}")
        # the loose cache files and the JSON cache are shared across the whole test session:
        # ours carry the gem registry and the gem tokens, so theirs must not be served to us
        from chameleon.common import CACHE_DIR, DATA_FILE
        for stale in ("items_game.txt", "npc_heroes.txt", "dota_english.txt", "dota_russian.txt"):
            (CACHE_DIR / stale).unlink(missing_ok=True)
        DATA_FILE.unlink(missing_ok=True)
        db = SkinDatabase(game)
        db.item_language = cls.language
        assert db.initialize(), "the database must build from the fake game"
        return db, game


class RegistryTest(_Base):
    language = "english"

    def test_the_registry_is_parsed_and_only_real_gems_kept(self):
        db, _ = self._db()
        self.assertIn("twister", db.kinetic_registry)
        self.assertIn("silent ripper", db.kinetic_registry)     # keyed by the gem's own name
        # the registry keeps the game's data as it is - a taunt-only gem is simply never OFFERED
        # or applied (see below), exactly like the game's own table has it
        self.assertIn("taunty dance", db.kinetic_registry)
        self.assertNotIn("no activities", db.kinetic_registry)  # no activity modifier: not a gem
        self.assertNotIn("something else", db.kinetic_registry) # a particle modifier is not a gem
        gem = db.kinetic_registry["twister"]
        self.assertEqual(gem["token"], "#DOTA_Kinetic_Twister")
        self.assertEqual(gem["activities"], [("ALL", "twister")])
        self.assertEqual(db.kinetic_registry["silent ripper"]["activities"],
                         [("ACT_DOTA_IDLE", "silent_ripper")])
        self.assertTrue(kinetic.is_taunt_gem(db.kinetic_registry["taunty dance"]))
        self.assertFalse(kinetic.is_taunt_gem(gem))

    def test_the_models_modifiers_decide_whose_gem_it_is(self):
        db, _ = self._db()
        self.assertEqual(db._hero_model_modifiers(HERO), {"twister", "silent_ripper"})
        self.assertEqual(db._hero_model_modifiers(FINCH), set())
        kin = {k["name"]: k for k in db.hero_kinetics(HERO)}
        self.assertEqual(set(kin), {"kinetic-twister", "kinetic-silent ripper"},
                         "only the gems the model carries, the taunt gem never")
        self.assertEqual(kin["kinetic-twister"]["display_name"], "Twister")
        self.assertEqual(kin["kinetic-silent ripper"]["activities"], ["ACT_DOTA_IDLE"])
        self.assertEqual(db.hero_kinetics(FINCH), [],
                         "a hero whose model carries none of it gets nothing - not by name guessing")

    def test_an_unreadable_model_is_unknown_not_empty_and_is_retried(self):
        db, _ = self._db()
        # a hero whose model is NOT in the VPKs: the modifiers are unknown (None), never cached
        # as "has none" - so the read is retried and, once the model appears, the gems show up
        self.assertIsNone(db._hero_model_modifiers("npc_dota_hero_ghost"))
        self.assertEqual(db.hero_kinetics("npc_dota_hero_ghost"), [],
                         "an unknown model offers nothing - never everything to everyone")
        self.assertNotIn("npc_dota_hero_ghost", db._kinetic_modifiers,
                         "a failed read must not be cached")
        # with an empty (but readable) set the answer is a real, cached "has none"
        self.assertEqual(db._hero_model_modifiers(FINCH), set())
        self.assertIn(FINCH, db._kinetic_modifiers)
        self.assertEqual(db.hero_kinetics(FINCH), [],
                         "a hero whose model carries none of it gets nothing - not by name guessing")
        # None and the empty set behave the same for the offer
        self.assertEqual(kinetic.hero_kinetics(None, db.kinetic_registry, {}, "npc_dota_hero_lina"), [])

    def test_a_socket_gem_whose_name_the_registry_knows_is_found_whole(self):
        db, _ = self._db()
        self.assertIsNotNone(kinetic.registry_entry_for("Kinetic: Twister", db.kinetic_registry))
        self.assertIsNotNone(kinetic.registry_entry_for("kinetic: silent ripper", db.kinetic_registry))
        # a name that merely CONTAINS a gem's name is not that gem (the old random matches)
        self.assertIsNone(kinetic.registry_entry_for("Kinetic: Twistery Something", db.kinetic_registry))
        self.assertIsNone(kinetic.registry_entry_for("Prismatic: Ice", db.kinetic_registry))

    def test_taunt_gems_are_not_offered_as_socket_gems_either(self):
        db, _ = self._db()
        names = [g.name for g in db.get_hero_gems(HERO)]
        self.assertNotIn("kinetic_taunt_item", names,
                         "a gem that only changes a taunt never plays without an equipped taunt")
        self.assertNotIn("prismatic_ice", names,
                         "only kinetic gems are offered - a prismatic gem changes nothing as a file mod")
        self.assertIn("kinetic_twister_item", names,
                      "a kinetic gem tied to the hero is the one kind of gem still offered")


class ApplyTest(_Base):
    language = "english"

    def test_apply_kinetic_patches_the_model_under_its_own_path(self):
        from chameleon.applier import SkinApplier
        db, game = self._db()
        a = SkinApplier(game, db, {})
        self.addCleanup(a.restore)
        self.assertTrue(a.apply_kinetic(HERO, "kinetic-twister"))
        self.assertFalse(a.apply_kinetic(FINCH, "kinetic-twister"),
                         "a hero whose model does not carry it cannot take it")
        self.assertTrue(a.commit())

        import vpk
        pak = vpk.open(str(a.mod_dir / "pak01_dir.vpk"))
        model = pak.get_file("models/heroes/sparrow/sparrow.vmdl_c").read()
        self.assertTrue(model, "the hero's own model is the whole mod for a kinetic gem")
        # the gem's animations now play without the gem: the sequence that needed 'twister'
        # no longer carries it, and the plain idle lost the activity the freed one plays
        kv = kv3_read(resource_data(model, "ASEQ", 0))
        seqs = {x.get("m_name").s: [ac.get("m_name").s for ac in x.get("m_activityArray").items]
                for x in kv.root.get("m_localS1SeqDescArray").items}
        self.assertNotIn("twister", seqs["seq_twister"])
        self.assertNotIn("ACT_DOTA_IDLE", seqs["idle_plain"])
        self.assertIn("ACT_DOTA_IDLE", seqs["seq_twister"])
        # the other gem's sequence is untouched
        self.assertEqual(seqs["seq_silent_ripper"], ["ACT_DOTA_RUN", "silent_ripper"])
        # no items_game copy is needed: a pure file swap holds in every match mode
        try:
            pak.get_file("scripts/items/items_game.txt")
            self.fail("a kinetic pick alone must not ship an items_game copy")
        except KeyError:
            pass
        # the report says what it did
        entry = [r for r in a.last_report["overrides"] if r["key"] == f"kinetic::{HERO}::kinetic-twister"]
        self.assertEqual(len(entry), 1)
        self.assertNotIn("error", entry[0])
        self.assertIn("own paths", entry[0].get("note", ""))

    def test_a_registry_socket_gem_routes_to_the_same_file_swap(self):
        from chameleon.applier import SkinApplier
        db, game = self._db()
        a = SkinApplier(game, db, {})
        self.addCleanup(a.restore)
        self.assertTrue(a.apply_gem(HERO, "kinetic_twister_item"))
        self.assertIn(f"kinetic::{HERO}::kinetic-twister", a.active_overrides,
                      "'Kinetic: Twister' must be applied the registry way, not by merging modifiers")

    def test_the_picks_survive_a_restart(self):
        from chameleon.applier import SkinApplier
        db, game = self._db()
        a = SkinApplier(game, db, {})
        self.addCleanup(a.restore)
        self.assertTrue(a.apply_kinetic(HERO, "kinetic-twister"))
        self.assertTrue(a.commit())
        state = dict(a.config.get("last_state") or {})
        self.assertEqual(state.get("overrides", {}).get(f"kinetic::{HERO}::kinetic-twister"),
                         "kinetic-twister", "commit saves the picks")

        b = SkinApplier(game, db, {"last_state": state})
        self.assertTrue(b.load_last_state())
        self.assertEqual(b.active_overrides, {f"kinetic::{HERO}::kinetic-twister": "kinetic-twister"})

    def test_a_dota_update_that_wipes_gameinfo_is_repaired(self):
        from chameleon.applier import SkinApplier
        db, game = self._db()
        a = SkinApplier(game, db, {})
        self.addCleanup(a.restore)
        self.assertTrue(a.apply_kinetic(HERO, "kinetic-twister"))
        self.assertTrue(a.commit())
        self.assertTrue(a.gameinfo.is_injected())

        # a Dota update replaces gameinfo_branchspecific.gi with Valve's own: our lines are gone
        backup = a.gameinfo.backup_path
        pristine = backup.read_bytes()
        (game / "game" / "dota" / "gameinfo_branchspecific.gi").write_bytes(pristine)
        a.gameinfo.signatures.restore()
        self.assertFalse(a.gameinfo.is_injected(),
                         "the update wiped the registration (this is the 'everything fell off' case)")
        self.assertTrue(a.pak_path.exists(), "the pak itself is untouched by the update")

        self.assertTrue(a.repair_registration())
        self.assertTrue(a.gameinfo.is_injected(),
                        "the search-path lines are simply put back - no rebuild needed")


class EnglishNameTest(_Base):
    """The web icon sources are English-only: the ENGLISH name is what must travel there,
    whatever the interface language is (a localized name never found a picture - 'web loads none')."""

    language = "russian"

    def test_english_name_stays_english_under_a_russian_interface(self):
        db, _ = self._db()
        item = db.items["prismatic_ice"]
        self.assertEqual(item.localized_name, "Призма: лёд",
                         "the interface shows the Russian name")
        self.assertEqual(db.english_name(item), "Prismatic: Ice",
                         "the web lookup must get the English one")
        # localization_en holds the pure English tokens even with the overlay on
        self.assertEqual(db.localization_en.get("DOTA_Item_Prismatic_Ice"), "Prismatic: Ice")

    def test_an_item_without_a_token_falls_back_to_its_name(self):
        db, _ = self._db()
        item = db.items["generic_prismatic"] if "generic_prismatic" in db.items else \
            db.items["prismatic_ice"]
        self.assertTrue(db.english_name(item))



# ------------------------------------------------------------------ carriers + hints
# A wearable that carries the "bladebiter" kinetic gem's activity modifier (like Terrorblade's
# arcana carries "abysm"), with a compiled model of its own, and a gem whose own activity asset
# names the hero (ACT_DOTA_FINCH_PULSE). Finch's own model carries nothing at all.
CARRIER_ITEMS = """
    "9111" { "name" "finch_bladebiter_item" "item_name" "#DOTA_Item_Finch_Bladebiter" "prefab" "wearable"
             "item_slot" "weapon" "used_by_heroes" { "npc_dota_hero_finch" "1" }
             "model_player" "models/items/finch/bladebiter/bladebiter.vmdl"
             "visuals" { "asset_modifier" { "type" "activity" "asset" "ACT_DOTA_ATTACK" "modifier" "bladebiter" } } }
"""

CARRIER_REGISTRY = """
    "carrier_entry"
    {
      "name" "bladebiter"
      "loc_key" "#DOTA_Kinetic_BladeBiter"
      "asset_modifier"
      {
        "type" "activity"
        "asset" "ACT_DOTA_ATTACK"
        "modifier" "bladebiter"
      }
    }
    "hint_entry"
    {
      "name" "finch_pulse"
      "loc_key" "#DOTA_Kinetic_FinchPulse"
      "asset_modifier"
      {
        "type" "activity"
        "asset" "ACT_DOTA_FINCH_PULSE"
        "modifier" "finch_pulse"
      }
    }
"""

CARRIER_LOC = '"DOTA_Kinetic_BladeBiter" "Blade Biter" "DOTA_Kinetic_FinchPulse" "Finch Pulse" ' \
              '"DOTA_Item_Finch_Bladebiter" "Finch Blade Biter"'


def build_carrier_game(sub: str):
    game = tp.build_fake_dota(Path(_TMP) / sub)
    # the fixture's REGISTRY is the whole asset_modifiers block; the two extra entries go
    # inside it, before its closing brace
    reg = REGISTRY.rstrip()                       # ends with the block's closing '}'
    assert reg.endswith("}"), reg[-40:]
    inner = reg[:reg.rfind("}")].rstrip()
    reg = inner + "\n" + CARRIER_REGISTRY.rstrip() + "\n}"
    items = tp.ITEMS_GAME.replace('  "attribute_controlled_attached_particles"',
                                  reg + '\n  "attribute_controlled_attached_particles"', 1)
    items = items.replace('    "3001" {', CARRIER_ITEMS + '\n    "3001" {', 1)
    files = {
        "scripts/items/items_game.txt": items.encode(),
        "scripts/npc/npc_heroes.txt": tp.HEROES.encode(),
        "resource/localization/dota_english.txt":
            tp.LOC.replace('"DOTA_Item_Finch_Persona_2" "Finch Persona Two" } }',
                           '"DOTA_Item_Finch_Persona_2" "Finch Persona Two" ' + CARRIER_LOC + ' } }').encode(),
        "models/heroes/sparrow/sparrow.vmdl_c":
            hero_model([("twister", ["ACT_DOTA_IDLE"]), ("silent_ripper", ["ACT_DOTA_RUN"])]),
        # Finch's own model carries NOTHING; the gem's animations live in the ITEM's model
        "models/heroes/finch/finch.vmdl_c": hero_model([]),
        "models/items/finch/bladebiter/bladebiter.vmdl_c":
            hero_model([("bladebiter", ["ACT_DOTA_IDLE"])]),
    }
    b = VPKBuilder()
    for p, d in files.items():
        b.add_data(d, p)
    b.build_standalone(game / "game" / "dota" / "pak01_dir.vpk")
    return game


class CarrierHintTest(_Base):
    language = "english"
    _m = 0

    @classmethod
    def _db(cls):
        cls._m += 1
        from chameleon.common import CACHE_DIR, DATA_FILE
        for stale in ("items_game.txt", "npc_heroes.txt", "dota_english.txt", "dota_russian.txt"):
            (CACHE_DIR / stale).unlink(missing_ok=True)
        DATA_FILE.unlink(missing_ok=True)
        game = build_carrier_game(f"carriers{cls.__name__}{cls._m}")
        db = SkinDatabase(game)
        db.item_language = cls.language
        assert db.initialize(), "the database must build from the fake game"
        return db, game

    def test_an_item_that_carries_the_gem_offers_it_without_any_model_support(self):
        db, _ = self._db()
        keys = [g["gem_key"] for g in db.hero_kinetics("npc_dota_hero_finch")]
        self.assertIn("bladebiter", keys, "the carrier item offers the gem its modifier names")
        self.assertIn("finch_pulse", keys, "the gem whose asset names Finch is offered")
        self.assertNotIn("twister", keys, "another hero's gem is not offered")
        entry = [g for g in db.hero_kinetics("npc_dota_hero_finch") if g["gem_key"] == "bladebiter"][0]
        self.assertEqual(entry["via"], "item")
        self.assertEqual([c["name"] for c in entry["carriers"]], ["finch_bladebiter_item"])
        self.assertEqual(entry["carriers"][0]["model"], "models/items/finch/bladebiter/bladebiter.vmdl")

    def test_the_pick_patches_the_carrier_items_model_too(self):
        from chameleon.applier import SkinApplier
        db, game = self._db()
        a = SkinApplier(game, db, {})
        self.addCleanup(a.restore)
        self.assertTrue(a.apply_kinetic("npc_dota_hero_finch", "kinetic-bladebiter"),
                       "offered means applicable: the two can never disagree")
        self.assertTrue(a.commit())
        import vpk
        pak = vpk.open(str(a.mod_dir / "pak01_dir.vpk"))
        model = pak.get_file("models/items/finch/bladebiter/bladebiter.vmdl_c").read()
        self.assertTrue(model, "the item's model is patched under its own path")
        from chameleon.kv3bin import kv3_read, resource_data
        kv = kv3_read(resource_data(model, "ASEQ", 0))
        seqs = {x.get("m_name").s: [ac.get("m_name").s for ac in x.get("m_activityArray").items]
                for x in kv.root.get("m_localS1SeqDescArray").items}
        self.assertNotIn("bladebiter", seqs["seq_bladebiter"],
                         "the gem's animations play without the gem in the item's model")
        rep = [r for r in a.last_report["overrides"] if r["key"].startswith("kinetic::")][0]
        self.assertNotIn("error", rep, rep)

    def test_a_gem_that_is_not_offered_is_refused(self):
        from chameleon.applier import SkinApplier
        db, game = self._db()
        a = SkinApplier(game, db, {})
        self.addCleanup(a.restore)
        self.assertFalse(a.apply_kinetic("npc_dota_hero_finch", "kinetic-twister"),
                         "Twister is Sparrow's gem: not offered to Finch, not applicable")


if __name__ == "__main__":
    unittest.main()
