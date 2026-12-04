"""Regression tests for the 15.6.1 bug fixes (all Qt-free, run on the synthetic Dota install)."""
import os, sys, tempfile, unittest
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cham_fix_")
os.environ["CHAMELEON_HOME"] = str(Path(_TMP) / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_pipeline as tp
from chameleon.kv import KeyValueParser
from chameleon.preview import music_pack_ids
from chameleon.vtex import png_has_yellow_cast, encode_png
from test_vtex import build as vtex_build
from test_icons import FakeReader
from chameleon.iconsrc import IconSource


def build_game(sub: str, extra_files: dict = None):
    from chameleon.vpk_io import VPKBuilder
    game = tp.build_fake_dota(Path(_TMP) / sub)
    files = dict(tp.GAME_FILES)
    files.update(extra_files or {})
    b = VPKBuilder()
    for p, d in files.items():
        b.add_data(d, p)
    b.build_standalone(game / "game" / "dota" / "pak01_dir.vpk")
    return game


class FeaturedShowcaseTest(unittest.TestCase):
    """The Home page's подборка holds wearable hero cosmetics only: a taunt with a top rarity
    still has no place in it, and neither has any other side content."""

    @classmethod
    def setUpClass(cls):
        game = build_game("showcase")
        from chameleon.database import SkinDatabase
        cls.db = SkinDatabase(game)
        assert cls.db.initialize()

    def test_a_taunt_with_a_top_rarity_is_not_in_the_showcase(self):
        taunt = self.db.items["funny_taunt"]
        taunt.rarity = "immortal"                      # the loudest offender: an "immortal" taunt
        names = {i.name for i in self.db.showcase_items()}
        self.assertNotIn("funny_taunt", names, "a taunt never makes the подборка, whatever its rarity")
        self.assertIn("arcana_weapon", names, "the arcana is exactly what the showcase is for")

    def test_side_content_never_makes_the_showcase(self):
        names = {i.name for i in self.db.showcase_items()}
        for gone in ("junk_hud_thing", "snow_weather", "ghost_effigy", "bird_creeps", "crow_towers"):
            self.assertNotIn(gone, names, f"{gone} is not a wearable hero skin")
        for it in self.db.showcase_items():
            self.assertTrue(it.used_by_hero, "everything in the showcase belongs to a hero")


class EmptyValueTest(unittest.TestCase):
    def test_empty_quoted_value_does_not_stop_the_parse(self):
        # dota_english.txt is full of "KEY" "" entries; the old parser stopped at the first one
        text = ('"lang"\n{\n\t"Tokens"\n\t{\n\t\t"A"\t\t"one"\n\t\t"B"\t\t""\n\t\t"C"\t\t"three"\n'
                '\t\t"D"\t\t""\n\t\t"E"\t\t"five"\n\t}\n}\n')
        d = KeyValueParser(text).parse()
        tokens = d.get("lang", d).get("Tokens", {})
        self.assertEqual(tokens.get("A"), "one")
        self.assertEqual(tokens.get("B"), "")
        self.assertEqual(tokens.get("C"), "three")
        self.assertEqual(tokens.get("E"), "five")

    def test_parse_still_stops_at_end_of_file(self):
        p = KeyValueParser('"a" "b"')
        d = p.parse()
        self.assertEqual(d, {"a": "b"})
        self.assertGreaterEqual(p.pos, p.len)

    def test_repeated_keys_are_kept_after_an_empty_value(self):
        text = '"vis"\n{\n\t"a"\t\t""\n\t"m"\t\t"1"\n\t"m"\t\t"2"\n}\n'
        d = KeyValueParser(text).parse()["vis"]
        vals = [v for k, v in d.items() if k.split("\x01", 1)[0] == "m"]
        self.assertEqual(vals, ["1", "2"])


class TopLevelBaseIncludeTest(unittest.TestCase):
    """Current npc_heroes.txt keeps the #base lines at the TOP LEVEL, outside the DOTAHeroes block."""

    MASTER = ('// Dota Heroes File\n'
              '#base "heroes/npc_dota_hero_sparrow.txt"\n'
              '#base "heroes/npc_dota_hero_finch.txt"\n\n'
              '"DOTAHeroes"\n{\n\t"Version"\t"1"\n}\n')
    SPARROW_FILE = (b'"DOTAHeroes" { "npc_dota_hero_sparrow" { "Model" "models/heroes/sparrow/sparrow.vmdl" '
                    b'"AttributePrimary" "DOTA_ATTRIBUTE_AGILITY" "workshop_guide_name" "Sparrow" } }')

    def _db(self, sub):
        game = build_game(sub, {"scripts/npc/npc_heroes.txt": self.MASTER.encode(),
                                "scripts/npc/heroes/npc_dota_hero_sparrow.txt": self.SPARROW_FILE,
                                "scripts/npc/heroes/npc_dota_hero_finch.txt":
                                    b'"DOTAHeroes" { "npc_dota_hero_finch" { "Model" "models/heroes/finch/finch.vmdl" '
                                    b'"AttributePrimary" "DOTA_ATTRIBUTE_ALL" "workshop_guide_name" "Finch" } }'})
        from chameleon.database import SkinDatabase
        db = SkinDatabase(game)
        self.assertTrue(db.initialize())
        return db, game

    def test_heroes_attributes_and_models_are_found(self):
        db, _ = self._db("toplevel1")
        self.assertEqual(db.heroes[tp.HERO]["attribute"], "agi")
        self.assertEqual(db.heroes[tp.FINCH]["attribute"], "uni")
        self.assertEqual(db.hero_models.get(tp.HERO), "models/heroes/sparrow/sparrow.vmdl")
        self.assertEqual(db.hero_files.get(tp.HERO), "scripts/npc/heroes/npc_dota_hero_sparrow.txt")

    def test_arcana_model_reaches_the_mod_pak(self):
        db, game = self._db("toplevel2")
        from chameleon.applier import SkinApplier
        a = SkinApplier(game, db, {"pack_resources": True})
        self.addCleanup(a.restore)
        a.apply_hero_skin(tp.HERO, "arcana_weapon")
        self.assertTrue(a.commit())
        import vpk
        pak = vpk.open(str(a.mod_dir / "pak01_dir.vpk"))
        text = pak.get_file("scripts/npc/heroes/npc_dota_hero_sparrow.txt").read().decode()
        self.assertIn("sparrow_arcana.vmdl", text)


class ArcanaGemsTest(unittest.TestCase):
    """
    Prismatic / Ethereal / Kinetic gems are offered for heroes that own an arcana (Terrorblade, Techies)
    even when items_game carries no hero tie for the generic gems - the gem items of a real install have
    no used_by_heroes and no visuals at all.
    """

    @classmethod
    def setUpClass(cls):
        game = build_game("arcgems", {
            # a generic gem with NO tie data: name/type carry the word, nothing else
            "scripts/items/items_game.txt": ((tp.ITEMS_GAME % {"h": tp.HERO, "f": tp.FINCH}).replace(
                '"3001" {', '"9001" { "name" "generic_prismatic" "prefab" "socket_gem" '
                            '"item_type_name" "#DOTA_WearableType_Prismatic_Gem"\n    "3001" {')).encode(),
        })
        from chameleon.database import SkinDatabase
        from chameleon.models import SkinItem
        cls.db = SkinDatabase(game)
        assert cls.db.initialize()
        # FINCH owns no gem-word item and has no arcana -> nothing (already covered by the old tests);
        # give FINCH an arcana without any gem data on it
        cls.db.items["finch_arcana"] = SkinItem(
            item_id=9002, name="finch_arcana", prefab="arcana", rarity="arcana", used_by_hero=tp.FINCH,
            is_arcana=True, raw_item_data={"image_inventory": "econ/items/finch/arcana", "prefab": "arcana",
                                           "item_rarity": "arcana", "name": "finch_arcana"})
        cls.db.heroes[tp.FINCH]["items"].append("finch_arcana")
        cls.db.categories["gems"]["generic_prismatic"] = cls.db.items["generic_prismatic"]
        cls.db._gem_support = {}

    def test_arcana_hero_without_tie_data_still_gets_the_gems(self):
        gems = [g.name for g in self.db.get_hero_gems(tp.FINCH)]
        self.assertIn("generic_prismatic", gems)

    def test_hero_without_arcana_and_without_ties_gets_nothing(self):
        self.assertEqual(self.db.get_hero_gems("npc_dota_hero_unknown"), [])


class MusicPackIdsTest(unittest.TestCase):
    def test_sound_event_prefix_becomes_the_pack_folder(self):
        raw = {"visuals": {"asset_modifier0": {"type": "sound", "asset": "valve_dota_001.music.ui_startup",
                                               "modifier": "valve_ti5.music.ui_startup"},
                           "asset_modifier1": {"type": "sound", "asset": "valve_dota_001.music.",
                                               "modifier": "valve_ti5.music."}}}
        self.assertEqual(music_pack_ids(raw), ["valve_ti5"])

    def test_folder_named_directly_is_kept(self):
        raw = {"visuals": {"asset_modifier0": {"type": "music", "asset": "music_pack", "modifier": "odd_pack"}}}
        self.assertEqual(music_pack_ids(raw, known_ids=("odd_pack",)), ["odd_pack"])

    def test_announcer_items_produce_nothing(self):
        raw = {"visuals": {"asset_modifier0": {"type": "announcer", "asset": "announcer",
                                               "modifier": "announcer_dlc_x"}}}
        self.assertEqual(music_pack_ids(raw), [])


class TintedPictureTest(unittest.TestCase):
    def test_embedded_png_with_a_cast_is_rejected_but_kept_without_the_setting(self):
        yellow = vtex_build(16, 8, 8, encode_png(bytes([235, 205, 25, 255]) * 64, 8, 8))
        blue = vtex_build(16, 8, 8, encode_png(bytes([30, 70, 200, 255]) * 64, 8, 8))
        src = IconSource([FakeReader({"panorama/images/heroes/axe_png.vtex_c": yellow,
                                      "panorama/images/heroes/lina_png.vtex_c": blue})])
        self.assertIsNone(src.hero_icon("axe", True))
        self.assertIsNotNone(src.hero_icon("axe", False))
        self.assertIsNotNone(src.hero_icon("lina", True))

    def test_plain_png_file_with_a_cast_is_rejected(self):
        yellow = encode_png(bytes([235, 205, 25, 255]) * 64, 8, 8)
        src = IconSource([FakeReader({"panorama/images/heroes/bane_png.vtex_c": yellow})])
        self.assertIsNone(src.hero_icon("bane", True))

    def test_png_cast_check_never_rejects_what_it_cannot_decode(self):
        self.assertFalse(png_has_yellow_cast(b"not a png at all"))
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("LA", (8, 8)).save(buf, "PNG")          # grayscale: the check is skipped on purpose
        self.assertFalse(png_has_yellow_cast(buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
