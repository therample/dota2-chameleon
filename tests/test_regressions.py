"""Offline tests. Set CHAMELEON_TEST_DOTA to the installation root for the VPK tests."""
import hashlib
import json
import logging
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

# All runtime files (even the log and cached game extracts) stay outside the user's profile.
_sandbox = tempfile.TemporaryDirectory()
os.environ["CHAMELEON_HOME"] = _sandbox.name

from chameleon import soundevents as sound
from chameleon.applier import SkinApplier
from chameleon.database import SkinDatabase
from chameleon.iconsrc import IconSource, candidates_from_inventory_path, choose_icon_path, attribute_icons, missing_item_art
from chameleon.itemdef import is_modifier_key
from chameleon.kv import KeyValueParser
from chameleon.models import SkinItem
from chameleon.preview import compiled, extract_audio
from chameleon.kv3bin import KV3Block, Node, kv3_read, kv3_write, num_of, resource_data
from chameleon.slots import DynamicSlotResolver
from chameleon.vpk_io import VPKReader, VPKBuilder


def tearDownModule():
    # On Windows an open FileHandler prevents removal of the temporary directory.
    logger = logging.getLogger()
    for handler in logger.handlers[:]:
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).parent == Path(_sandbox.name):
            logger.removeHandler(handler)
            handler.close()
    _sandbox.cleanup()


class CatalogTests(unittest.TestCase):
    def test_large_texture_matches_scalar_across_blocks_and_without_numpy(self):
        from random import Random
        from chameleon.vtex import _ycocg, _ycocg_scalar
        data = bytearray(Random(7).randbytes(4 * (65536 + 123)))
        expected = data.copy()
        _ycocg_scalar(expected)
        for unavailable in (False, True):
            with self.subTest(unavailable=unavailable):
                actual = data.copy()
                if unavailable:
                    with patch.dict("sys.modules", {"numpy": None}):
                        _ycocg(actual)
                else:
                    _ycocg(actual)
                self.assertEqual(expected, actual)

    def test_titles_are_per_hero_and_do_not_change_model_targets(self):
        resolver = DynamicSlotResolver()
        resolver.read_slot_text({"a": {"ItemSlots": {"1": {
            "SlotName": "Back", "SlotText": "#LoadoutSlot_Quiver"}}}})
        resolver.labels["ru"] = {"loadoutslot_quiver": "Колчан", "loadoutslot_back": "Спина"}
        resolver.build_from_items_game({"items": {"71": {
            "prefab": "default_item", "item_slot": "back", "used_by_heroes": {"a": "1"}}}})
        self.assertEqual(resolver.title("a", "back", "ru"), "Колчан")
        self.assertEqual(resolver.title("b", "back", "ru"), "Спина")
        self.assertEqual(resolver.resolve_slot("a", " Back "), "back")
        self.assertEqual(resolver.targets_for("a", "Back"), (["71"], "back"))

    def test_persona_and_numbered_effects_never_fall_into_each_other(self):
        resolver = DynamicSlotResolver()
        resolver.hero_slots["a"] = {"arms_persona_1": ["11"], "ability_effects_2": ["12"]}
        for missing in ("head_persona_1", "arms", "ability_effects_1"):
            self.assertEqual(resolver.targets_for("a", missing), ([], missing))

    def test_greevil_effect_gets_no_substitute_image(self):
        raw = {"courier_wearable": {"slot": "effect", "courier": "greevil"},
               "particle_folder": "particles/econ/courier/courier_greevil_naked"}
        self.assertEqual(choose_icon_path(raw, "auto"), "")
        raw["image_inventory"] = "econ/own"
        self.assertEqual(choose_icon_path(raw, "auto"), "econ/own")
        compiled = "panorama/images/econ/own_png.vtex_c"
        self.assertEqual(candidates_from_inventory_path(compiled)[0], compiled)

    def test_missing_image_diagnostics(self):
        result = IconSource([]).explain("econ/items/missing")
        self.assertFalse(result["decodes"])
        self.assertFalse(result["exist"])

    def test_interface_includes_both_fonts_offline(self):
        from chameleon.chromium import interface_html
        from urllib.parse import quote
        html = interface_html()
        self.assertEqual(html.count("data:font/woff2;base64,d09GMg"), 2)
        self.assertNotIn("fonts.googleapis.com", html)
        # setHtml sends a percent-encoded data URL to Qt WebEngine.
        self.assertLess(len(quote(html, safe="")), 2 * 1024 * 1024 - 64)

    def test_render_mode_is_opt_in_and_idempotent(self):
        from chameleon.chromium import configure
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "CHAMELEON_HOME": folder, "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-features=OtherFeature"
        }):
            configure()
            self.assertNotIn("--disable-gpu", os.environ["QTWEBENGINE_CHROMIUM_FLAGS"])
            (Path(folder) / "config.json").write_text('{"software_rendering":true}', encoding="utf-8")
            configure()
            configure()
            flags = os.environ["QTWEBENGINE_CHROMIUM_FLAGS"]
            self.assertEqual(flags.count("--disable-gpu"), 1)
            self.assertIn("OtherFeature", flags)
            self.assertEqual(flags.count("CalculateNativeWinOcclusion"), 1)


def _voice_bank(prefix, lines):
    root = Node("object", 9)
    for name, length in lines:
        event = Node("object", 9)
        event.set("type", sound._string_node("dota_update_vo_switch"))
        event.set("vsnd_files", sound._string_node(f"sounds/vo/{prefix}/{name}.vsnd"))
        seconds = Node("number", 5)
        seconds.raw = struct.pack("<d", length)
        event.set("vsnd_duration", seconds)
        root.set(prefix + "_" + name, event)
    kv = KV3Block(5, bytes(16), [], [], root, [], b"", 1, {}, b"", b"", [], [])
    data = kv3_write(kv, keep_v5=True)
    return struct.pack("<IHHII4sII", 28 + len(data), 12, 0, 8, 1, b"DATA", 8, len(data)) + data


class LoadoutTests(unittest.TestCase):
    """Build real archives from small item tables, without a Steam installation."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = SkinDatabase(self.root)
        self.ap = SkinApplier(self.root, self.db)

    def build(self, items):
        from copy import deepcopy
        game = {"items": deepcopy(items)}
        self.db.slot_resolver.build_from_items_game(game)
        loaded = ({"items_game": game}, game, game["items"], {})
        with (patch.object(self.ap, "_load_items_game", return_value=loaded),
              patch.object(self.ap.gameinfo, "inject_vpk", return_value=True),
              patch.object(self.ap.cursors, "restore", return_value=0)):
            self.assertTrue(self.ap.commit())
        self.archive = VPKReader(self.ap.pak_path)
        raw = self.archive.extract_to_bytes("scripts/items/items_game.txt")
        self.assertTrue(raw, "Dota needs the updated default item even for a single pick")
        return KeyValueParser(raw.decode()).parse()["items_game"]["items"]

    def test_stock_model_keeps_its_path_and_gets_the_selected_icon(self):
        builder = VPKBuilder()
        builder.add_data(b"base", "models/base.vmdl_c")
        builder.add_data(b"chosen", "models/chosen.vmdl_c")
        self.db.vpk_readers.append(VPKReader(builder.build_standalone(self.root / "pak01_dir.vpk")))
        items = {
            "1": {"name": "Belt", "prefab": "default_item", "item_slot": "belt", "used_by_heroes": {"h": "1"},
                  "model_player": "models/base.vmdl", "image_inventory": "econ/base",
                  "item_name": "#Old", "item_description": "#Old_Description",
                  "visuals": {"skip_model_combine": "1"}},
            "2": {"name": "Chosen", "prefab": "wearable", "item_slot": "belt", "used_by_heroes": {"h": "1"},
                  "item_name": "#Chosen", "item_rarity": "mythical", "item_quality": "unique",
                  "model_player": "models/chosen.vmdl", "image_inventory": "econ/chosen"},
        }
        self.db.items["Chosen"] = SkinItem(2, "Chosen", item_slot="belt")
        self.assertTrue(self.ap.apply_hero_skin("h", "Chosen"))
        for mode in ("minimal", "full"):
            self.ap.config["pack_mode"] = mode
            for icon in ("econ/chosen", "econ/base", ""):
                with self.subTest(mode=mode, icon=icon):
                    items["2"]["image_inventory"] = icon
                    result = self.build(items)
                    self.assertEqual(self.archive.extract_to_bytes("models/base.vmdl_c"), b"chosen")
                    expected = dict(items["1"], image_inventory=icon or "econ/base",
                                    item_name="#Chosen", item_rarity="mythical", item_quality="unique")
                    del expected["item_description"]
                    self.assertEqual(result["1"], expected)
                    self.assertEqual(result["2"], items["2"])

    def test_exact_model_texture_only_replaces_missing_or_stock_art(self):
        builder = VPKBuilder()
        for path in ("econ/base", "econ/items/h/hat", "econ/items/h/hat_blue"):
            builder.add_data(b"texture", f"panorama/images/{path}_png.vtex_c")
        self.db.vpk_readers.append(VPKReader(builder.build_standalone(self.root / "pak01_dir.vpk")))
        default = {"image_inventory": "econ/base"}
        for source, expected in (("econ/base", "econ/items/h/hat"), ("econ/missing", "econ/items/h/hat"),
                                 ("econ/items/h/hat_blue", "econ/items/h/hat_blue")):
            with self.subTest(source=source):
                pick = {"image_inventory": source, "model_player": "models/items/h/hat.vmdl"}
                self.assertEqual(self.ap._override_item(default, pick, True)["image_inventory"], expected)
                self.assertEqual(pick["image_inventory"], source)
        pick = {"image_inventory": "econ/base", "model_player": "models/items/h/hat2.vmdl"}
        self.assertEqual(self.ap._override_item(default, pick, True)["image_inventory"], "econ/base")

    def test_unavailable_art_keeps_the_slot_icon_and_explains_why(self):
        builder = VPKBuilder()
        builder.add_data(b"wearable", "models/items/h/hat.vmdl_c")
        for path in ("base", "custom"):
            builder.add_data(b"texture", f"panorama/images/econ/{path}_png.vtex_c")
        self.db.vpk_readers.append(VPKReader(builder.build_standalone(self.root / "pak01_dir.vpk")))
        items = {
            "1": {"name": "Head", "prefab": "default_item", "item_slot": "head", "used_by_heroes": {"h": "1"},
                  "image_inventory": "econ/base"},
            "2": {"name": "Hat", "item_slot": "head", "model_player": "models/items/h/hat.vmdl"},
        }
        self.db.items["Hat"] = SkinItem(2, "Hat", item_slot="head")
        self.assertTrue(self.ap.apply_hero_skin("h", "Hat"))
        for icon in ("missing", "base", "custom"):
            with self.subTest(icon=icon):
                items["2"]["image_inventory"] = "econ/" + icon
                result = self.build(items)
                self.assertEqual(result["1"]["image_inventory"], "econ/custom" if icon == "custom" else "econ/base")
                self.assertEqual(result["1"]["model_player"], items["2"]["model_player"])
                self.assertEqual(result["2"], items["2"])
                row, = self.ap.last_report["overrides"]
                self.assertEqual(bool(row.get("default_icon")), icon != "custom")

    def test_style_uses_its_icon_index_and_falls_back_to_the_item(self):
        builder = VPKBuilder()
        for icon in ("hat", "blue"):
            builder.add_data(b"texture", f"panorama/images/econ/{icon}_png.vtex_c")
        self.db.vpk_readers.append(VPKReader(builder.build_standalone(self.root / "pak01_dir.vpk")))
        items = {
            "1": {"name": "Head", "prefab": "default_item", "item_slot": "head", "used_by_heroes": {"h": "1"}},
            "2": {"name": "Hat", "image_inventory": "econ/hat", "visuals": {
                "styles": {"0": {}, "1": {"alternate_icon": "3"}, "2": {"alternate_icon": "1"}},
                "alternate_icons": {"3": {"icon_path": "econ/blue"}, "1": {"icon_path": "econ/missing"}}}},
        }
        self.db.items["Hat"] = SkinItem(2, "Hat", item_slot="head")
        self.assertTrue(self.ap.apply_hero_skin("h", "Hat"))
        for style, icon in ((1, "econ/blue"), (2, "econ/hat"), (0, "econ/hat")):
            with self.subTest(style=style):
                self.ap.active_styles["Hat"] = style
                result = self.build(items)
                self.assertEqual(result["1"]["image_inventory"], icon)
                self.assertEqual(result["2"], items["2"])

    def test_voice_channels_do_not_share_a_default_or_duplicate_a_speaker(self):
        items = {
            "1": {"name": "Default Announcer", "baseitem": "1", "player_loadout": "1", "prefab": "announcer",
                  "item_slot": "announcer", "image_inventory": "econ/base"},
            "2": {"name": "Voice", "prefab": "announcer", "item_slot": "mega_kills", "image_inventory": "econ/voice",
                  "item_name": "#voice", "visuals": {
                      "asset_modifier0": {"type": "announcer", "modifier": "announcer_dlc_sample_killing_spree"},
                      "asset_modifier1": {"type": "announcer_preview", "asset": "a"},
                      "asset_modifier2": {"type": "announcer_preview", "asset": "b"}}},
        }
        voice = SkinItem(2, "Voice", prefab="announcer")
        self.db.items[voice.name] = voice
        self.db.categories["mega_kills"] = {voice.name: voice}
        self.assertTrue(self.ap.apply_mega_kills(voice.name))
        stem = "announcer_dlc_sample_killing_spree"
        script = f"soundevents/voscripts/game_sounds_vo_{stem}.vsndevts"
        events = [("announcer_kill_double_01", 2.0)]
        pack = _voice_bank(stem, events)
        stock = _voice_bank("announcer_killing_spree", events)
        recordings = [f"sounds/vo/{stem}/announcer_kill_double_01.vsnd"]
        for original in (stock, None, b"damaged stock bank"):
            scripts = {script: pack, sound.STOCK_KILLING_SPREE: original}
            with (self.subTest(original=original is stock),
                  patch.object(sound.SoundEventIndex, "script", side_effect=scripts.get),
                  patch.object(sound.SoundEventIndex, "recordings", return_value=recordings)):
                result = self.build(items)
                self.assertEqual(result["1"], items["1"])
                self.assertEqual(result["2"], items["2"])
                row, = self.ap.last_report["overrides"]
                target, = row["targets"]
                new = result[target]
                self.assertEqual((new["baseitem"], new["player_loadout"], new["item_slot"]), ("1", "1", "mega_kills"))
                self.assertEqual((new["item_name"], new["image_inventory"]), ("#voice", "econ/voice"))
                mods = list(new["visuals"].values())
                self.assertEqual([m["asset"] for m in mods if m["type"] == "announcer_preview"], ["a", "b"])
                self.assertEqual([m for m in mods if m["type"] == "announcer"],
                                 [{"type": "announcer", "asset": "npc_dota_hero_" + stem, "modifier": script}])
                self.assertEqual(row["voice_source"], "item")
                self.assertEqual(sound.STOCK_KILLING_SPREE in self.archive.files, original is stock)
                self.assertNotIn(sound.STOCK_ANNOUNCER, self.archive.files)
                self.assertFalse(any(f.endswith(".vrr_c") for f in self.archive.files))

    def test_unplayable_native_bank_keeps_stock_even_without_stock_aliases(self):
        stem = "announcer_dlc_sample"
        script = f"soundevents/voscripts/game_sounds_vo_{stem}.vsndevts"
        stock = _voice_bank("announcer", [("announcer_battle_begin_01", 1.0)])
        pack = _voice_bank(stem, [("game_started_01", 2.0)])
        for original in (stock, None):
            for native in (b"damaged pack", pack):
                scripts = {script: native, sound.STOCK_ANNOUNCER: original}
                source = {"visuals": {"asset_modifier": {"type": "announcer", "modifier": stem}}}
                with (self.subTest(has_stock=bool(original), valid_bank=native is pack),
                      patch.object(sound.SoundEventIndex, "script", side_effect=scripts.get),
                      patch.object(sound.SoundEventIndex, "recordings", return_value=[f"sounds/vo/{stem}/other.vsnd"])):
                    error = self.ap._prepare_voice("announcers", source)
                    self.assertIn("default voice was kept", error)
                    self.assertNotIn("item_slot", source)
                    self.assertNotIn("asset", source["visuals"]["asset_modifier"])
                    self.assertFalse(self.ap._generated_sounds)

    def test_bad_voice_keeps_stock_slot_and_does_not_break_other_picks(self):
        items = {
            "1": {"name": "Default Announcer", "baseitem": "1", "player_loadout": "1", "prefab": "announcer",
                  "item_slot": "announcer", "image_inventory": "econ/stock"},
            "2": {"name": "Voice", "prefab": "announcer", "item_slot": "announcer", "image_inventory": "econ/dlc"},
            "3": {"name": "Weather", "prefab": "weather", "item_slot": "weather", "image_inventory": "econ/rain"},
        }
        for cat, iid in (("announcers", 2), ("weather", 3)):
            raw = items[str(iid)]
            it = SkinItem(iid, raw["name"], prefab=raw["prefab"])
            self.db.items[it.name] = it
            self.db.categories[cat] = {it.name: it}
            self.assertTrue(self.ap.apply_category(cat, it.name))
        for mod in ({"type": "announcer_preview"}, {"type": "announcer", "modifier": "announcer_dlc_missing"},
                    {"type": "announcer", "modifier": "announcer_dlc_wrong_killing_spree"},
                    {"type": "announcer", "modifier": "announcer_dlc_a", "asset": "npc_dota_hero_announcer_dlc_b"}):
            with self.subTest(mod=mod):
                items["2"]["visuals"] = {"asset_modifier": mod}
                result = self.build(items)
                self.assertEqual(result["1"], items["1"])
                self.assertNotIn(sound.STOCK_ANNOUNCER, self.archive.files)
                bad, good = self.ap.last_report["overrides"]
                self.assertIn("error", bad)
                self.assertEqual(result[good["targets"][0]]["image_inventory"], "econ/rain")

    def test_misc_teleport_cannot_replace_the_multikill_banner(self):
        items = {}
        # A new item between the two picks forces the default index to see the promoted banner.
        for iid, cat, slot, prefab in ((1, "multikill_banners", "multikill_banner", "misc"),
                                       (2, "ancients", "ancient", "ancient"),
                                       (3, "teleport_effects", "teleport_effect", "misc")):
            items[str(iid)] = {"name": slot, "prefab": prefab, "item_slot": slot, "image_inventory": "econ/" + slot}
            it = SkinItem(iid, slot, prefab=prefab)
            self.db.items[slot] = it
            self.db.categories[cat] = {slot: it}
            self.assertTrue(self.ap.apply_category(cat, slot))
        result = self.build(items)
        self.assertEqual(result["1"], dict(items["1"], baseitem="1"))
        target, = self.ap.last_report["overrides"][-1]["targets"]
        self.assertEqual(result[target]["item_slot"], "teleport_effect")
        self.assertEqual(result[target]["image_inventory"], "econ/teleport_effect")


class VoiceTests(unittest.TestCase):
    def test_sound_cache_retries_failures_and_evicts_lru(self):
        from unittest.mock import Mock
        reader = Mock(files={"a.vrr_c": {}, "b.vrr_c": {}, "c.vrr_c": {}})
        reader.extract_to_bytes.side_effect = [OSError("busy"), b"aa", b"bb", b"cc", b"new"]
        index = sound.SoundEventIndex([reader])
        index.MAX_BYTES = 4
        with patch.object(sound.time, "monotonic", return_value=1) as now:
            self.assertIsNone(index.script("a.vrr"))
            self.assertIsNone(index.script("a.vrr"))
            self.assertEqual(reader.extract_to_bytes.call_count, 1)
            now.return_value = 3
            self.assertEqual(index.script("a.vrr"), b"aa")
            self.assertEqual(index.script("b.vrr"), b"bb")
            self.assertEqual(index.script("a.vrr_c"), b"aa")
            self.assertEqual(index.script("c.vrr"), b"cc")
            self.assertEqual(index.script("b.vrr"), b"new")
            self.assertLessEqual(index._bytes, 4)
            self.assertIsNone(index.script("missing.vrr"))

    def test_stream_offset_wins_over_false_tags_inside_mp3_frames(self):
        body = b"\xff\xfb\x90\xc4" + bytes(54) + b"ID3" + bytes(205) + b"OggS" + bytes(42)
        header = (32).to_bytes(4, "little") + b"\x0c\x00" + bytes(26)
        self.assertEqual(extract_audio(header + body), ("audio/mpeg", body))

    def test_compiled_path_is_not_suffixed_twice(self):
        self.assertEqual(compiled("SOUNDS/VO/test.vsnd_c"), ["sounds/vo/test.vsnd_c", "sounds/vo/test.vsnd"])

    def test_missing_voice_takes_cannot_mix_teams_conditions_or_countdowns(self):
        routes = {"dire": ["dire_01", "dire_02", "dire_03", "radiant_03"],
                  "other": ["dire_02", "dire_03", "count_pick_5", "count_pick_6"]}
        self.assertEqual(sound._missing_takes(routes, {"dire_01", "dire_02", "radiant_01", "count_pick_5"}),
                         {"dire_03": "dire_02"})

    def test_extra_recordings_keep_their_context(self):
        ev = Node("object", 9)
        ev.set("vsnd_files", sound._string_node("sounds/vo/pack/dire_top_01.vsnd"))
        ev.set("vsnd_duration", Node("number"))
        paths = ["sounds/vo/pack/" + x + ".vsnd" for x in
                 ("dire_top_01", "dire_top_01_02", "dire_bot_01", "radiant_top_01")]
        self.assertEqual(sound._extra_takes([("test", ev)], paths), 1)
        self.assertEqual(sound._vsnd_files(ev), paths[:2])
        self.assertIsNotNone(ev.get("vsnd_duration"))

    def test_direct_events_keep_unmatched_audio_and_duration_without_talker_files(self):
        stock = _voice_bank("announcer", [("announcer_battle_begin_01", 1.0), ("announcer_other", 2.0)])
        pack = _voice_bank("announcer_dlc_example", [("game_started_01", 2.5), ("game_started_02", 4.0)])
        data, stats = sound.build_pack_script(stock, pack, "announcer_dlc_example", sound.STOCK_ANNOUNCER)
        result = kv3_read(resource_data(data))
        self.assertEqual(result.version, 5)
        self.assertEqual(stats["kept"], 1)
        self.assertEqual(list(dict(result.root.members)), ["announcer_announcer_battle_begin_01", "announcer_announcer_other"])
        first = result.root.get("announcer_announcer_battle_begin_01")
        self.assertEqual(first.get("vsnd_files").element, (6, 0))
        self.assertEqual(sound._vsnd_files(first), ["sounds/vo/announcer_dlc_example/game_started_01.vsnd",
                                                   "sounds/vo/announcer_dlc_example/game_started_02.vsnd"])
        self.assertEqual(num_of(result, first.get("vsnd_duration")), 4.0)
        other = result.root.get("announcer_announcer_other")
        self.assertEqual(sound._vsnd_files(other), ["sounds/vo/announcer/announcer_other.vsnd"])
        self.assertEqual(num_of(result, other.get("vsnd_duration")), 2.0)

    def test_streamed_archive_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pak01_dir.vpk"
            builder = VPKBuilder()
            builder.add_data(b"first", "a/test.txt")
            builder.add_data(b"two", "z/test.vrr_c", preload=b"prefix")
            builder.add_data(b"replacement", "a/test.txt")
            builder.build_standalone(path)
            data = path.read_bytes()
            self.assertEqual(hashlib.md5(data[:-16]).digest(), data[-16:])
            reader = VPKReader(path)
            self.assertEqual(reader.extract_to_bytes("a/test.txt"), b"replacement")
            self.assertEqual(reader.extract_to_bytes("z/test.vrr_c"), b"prefixtwo")

    def test_failed_build_preserves_existing_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            applier = SkinApplier(root, SkinDatabase(root))
            applier.mod_dir.mkdir(parents=True)
            applier.pak_path.write_bytes(b"previous")
            with patch.object(applier, "_load_items_game", return_value=None):
                self.assertFalse(applier.commit())
            self.assertEqual(applier.pak_path.read_bytes(), b"previous")


@unittest.skipUnless(os.environ.get("CHAMELEON_TEST_DOTA"), "no local game requested")
class InstalledGameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = SkinDatabase(Path(os.environ["CHAMELEON_TEST_DOTA"]))
        if not cls.db.initialize():
            raise RuntimeError("could not load test game")

    def test_real_icon_sources_and_slots(self):
        from chameleon.bridge import ChameleonBridge
        bridge = ChameleonBridge()
        bridge.database = self.db
        src = IconSource(self.db.vpk_readers)
        icons = attribute_icons(self.db.vpk_readers)
        self.assertEqual(set(icons), {"str", "agi", "int", "uni"})
        self.assertEqual(len(set(icons.values())), 4)
        effects = json.loads(bridge.get_category_items("courier_effects"))
        self.assertGreaterEqual(len(effects), 28)
        self.assertTrue(all(i["presentation"] == "courier_effects" for i in effects))
        for name in ("Dark Carnival Ward", "Blade of Cruel Reprisal", "Pudgette - Arms"):
            item = self.db.items[name]
            if missing_item_art(item.icon_path, self.db.vpk_readers):
                self.assertEqual(bridge._item_presentation(item), "text")
                self.assertFalse(src.explain(item.icon_path)["decodes"])
        for hero in self.db.heroes:
            groups = self.db.get_hero_catalog(hero, "ru")["slots"]
            keys = [g["slot"].lower() for g in groups]
            self.assertEqual(len(keys), len(set(keys)), hero)
        self.assertEqual(self.db.slot_resolver.title("npc_dota_hero_tiny", "armor"), "Body")

    def test_discovered_teleports_are_unique_complete_and_exclusive(self):
        db = self.db
        teams = db.categories["team_teleports"]
        self.assertGreaterEqual(len(teams), 28)
        pairs = set()
        for item in teams.values():
            mods = db._team_teleport(item.raw_item_data)
            self.assertEqual(len(mods), 2)
            pair = tuple(sorted(x["modifier"] for x in mods.values()))
            self.assertIn("/teleport_end_", pair[0])
            self.assertIn("/teleport_start_", pair[1])
            self.assertNotIn(pair, pairs)
            pairs.add(pair)
        self.assertFalse(db._team_teleport(db.items["The International 2018 Effects"].raw_item_data))
        applier = SkinApplier(Path(_sandbox.name), db)
        self.assertTrue(applier.apply_category("teleport_effects", next(iter(db.categories["teleport_effects"]))))
        self.assertTrue(applier.apply_category("team_teleports", next(iter(teams))))
        self.assertEqual(len(applier.active_overrides), 1)
        for effect in ("Ghostly Courier Effect", "Exort Air"):
            self.assertTrue(applier.apply_category("courier_effects", effect))
        self.assertEqual(len(applier.active_overrides), 2)

    def test_preview_rotates_within_each_voice_pack(self):
        from chameleon.bridge import ChameleonBridge
        bridge = ChameleonBridge()
        bridge.database = self.db
        bridge.applier = SkinApplier(Path(_sandbox.name), self.db)
        clips = set()
        for category in ("announcers", "mega_kills"):
            name = next(n for n in self.db.categories[category] if "rick and morty" in n.lower())
            previews = [json.loads(bridge.get_preview(name)) for _ in range(3)]
            self.assertEqual([x["position"] for x in previews], [1, 2, 3])
            self.assertGreaterEqual(previews[0]["total"], 605 if category == "announcers" else 98)
            sample = {x["b64"] for x in previews}
            self.assertNotIn("", sample)
            self.assertEqual(len(sample), 3)
            self.assertFalse(clips.intersection(sample))
            clips.update(sample)

    def _build_archive(self, picks):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        applier = SkinApplier(Path(folder.name), self.db, {"patch_signatures": False})
        for category, name in picks.items():
            self.assertTrue(applier.apply_category(category, name), name)
        with (patch.object(applier.gameinfo, "inject_vpk", return_value=True),
              patch.object(applier, "write_autoexec"),
              patch.object(applier.cursors, "restore", return_value=0)):
            self.assertTrue(applier.commit())
        return VPKReader(applier.pak_path)

    def test_ti6_teleport_packs_different_start_and_end(self):
        archive = self._build_archive({"team_teleports": "In-Game Effects Ti6 Radiant"})
        for phase in ("start", "end"):
            target = f"particles/items2_fx/teleport_{phase}.vpcf_c"
            source = f"particles/events/ti6_teams/teleport_{phase}_ti6_lvl3_radiant.vpcf_c"
            original = next(r for r in self.db.vpk_readers if source in r.files)
            self.assertTrue(archive.extract_to_bytes(target), target)
            self.assertEqual(archive.extract_to_bytes(target), original.extract_to_bytes(source))

    def test_one_speaker_per_channel_in_actual_archive(self):
        picks = {"announcers": "Announcer: Meepo", "mega_kills": "Mega-Kills: Rick and Morty"}
        archive = self._build_archive(picks)
        raw = archive.extract_to_bytes("scripts/items/items_game.txt")
        self.assertTrue(raw)
        items = KeyValueParser(raw.decode()).parse()["items_game"]["items"]
        index = sound.SoundEventIndex(self.db.vpk_readers)
        for category, iid, bank, calls in (
            ("announcers", "11173", sound.STOCK_ANNOUNCER,
             ["announcer_announcer_battle_begin_01", "announcer_announcer_twr_attack_yr_top"]),
            ("mega_kills", "586", sound.STOCK_KILLING_SPREE,
             ["announcer_killing_spree_announcer_1stblood_01", "announcer_killing_spree_announcer_kill_double_01"]),
        ):
            picked = self.db.items[picks[category]]
            target = items[iid]
            self.assertEqual(target["baseitem"], "1")
            self.assertEqual(target["player_loadout"], "1")
            self.assertEqual(target["item_slot"], picked.item_slot)
            self.assertEqual(target["image_inventory"], picked.icon_path)
            self.assertEqual(target["item_name"], picked.raw_item_data["item_name"])
            self.assertEqual(target["visuals"], items[str(picked.item_id)]["visuals"])
            speaker, = [v for k, v in target["visuals"].items() if is_modifier_key(k) and v["type"] == "announcer"]
            script = speaker["modifier"]
            stem = sound._stem(script)
            self.assertEqual(speaker["asset"], "npc_dota_hero_" + stem)
            self.assertNotIn(script + "_c", archive.files)
            self.assertNotIn(sound.rules_path(script), archive.files)
            self.assertNotIn(sound.rules_path(bank), archive.files)
            native = kv3_read(resource_data(index.script(script)))
            native_rules = kv3_read(resource_data(index.script(sound.rules_path(script))))
            native_refs = {n for group in sound._routes(native_rules, stem).values() for n in group}
            files = {f.lower() for n, ev in native.root.members if n.lower() in native_refs for f in sound._vsnd_files(ev)}
            self.assertTrue(files)
            self.assertFalse(files - set(index.recordings(stem)))
            direct = kv3_read(resource_data(archive.extract_to_bytes(bank)))
            for call in calls:
                event = direct.root.get(call)
                self.assertGreater(num_of(direct, event.get("vsnd_duration")), 0)
                takes = sound._vsnd_files(event)
                self.assertTrue(takes)
                self.assertLessEqual(set(takes), files)
                for path in takes:
                    source = next(r for r in self.db.vpk_readers if path + "_c" in r.files)
                    self.assertTrue(extract_audio(source.extract_to_bytes(path + "_c")), path)

    def test_write_v5_keeps_valve_sound_bank_layout(self):
        index = sound.SoundEventIndex(self.db.vpk_readers)
        # Phoenix includes typed lists of sound files as well as single paths.
        for script in (sound.STOCK_ANNOUNCER, sound.STOCK_KILLING_SPREE,
                       "soundevents/voscripts/game_sounds_vo_phoenix.vsndevts_c"):
            original = kv3_read(resource_data(index.script(script)))
            rebuilt = kv3_read(kv3_write(original, keep_v5=True))
            self.assertEqual(rebuilt.version, original.version)
            self.assertEqual(rebuilt.format, original.format)
            self.assertEqual(rebuilt.buffers, original.buffers)
            for key, field in original.fields.items():
                if not key.startswith("cmp"):
                    self.assertEqual(rebuilt.fields[key], field, key)

    def test_direct_voice_aliases_without_rules(self):
        index = sound.SoundEventIndex(self.db.vpk_readers)
        for stock in (sound.STOCK_ANNOUNCER, sound.STOCK_KILLING_SPREE):
            pack = stock.replace("_vo_announcer", "_vo_announcer_dlc_rick_and_morty")
            data, stats = sound.build_pack_script(index.script(stock), index.script(pack), pack, stock)
            if stock == sound.STOCK_KILLING_SPREE:
                self.assertEqual(stats["kept"], stats["stock"])
            else:
                events = dict(sound._events(kv3_read(resource_data(data))))
                for team, word in (("dire", "dire"), ("rad", "radiant")):
                    files = sound._vsnd_files(events["announcer_announcer_team_complete_" + team])
                    self.assertTrue(files)
                    self.assertTrue(all("/" + word + "_team_complete_" in f for f in files))

    def test_all_voice_rules_resolve_to_their_own_sound_bank(self):
        from copy import deepcopy
        applier = SkinApplier(Path(_sandbox.name), self.db)
        index = applier._sound_index()
        for category, stock in (("announcers", sound.STOCK_ANNOUNCER),
                                ("mega_kills", sound.STOCK_KILLING_SPREE)):
            original = kv3_read(resource_data(index.script(stock)))
            stock_events = dict(original.root.members)
            rules = kv3_read(resource_data(index.script(sound.rules_path(stock))))
            routes = sound._routes(rules, sound._stem(stock))
            refs = {event for group in routes.values() for event in group}
            for item in self.db.categories[category].values():
                with self.subTest(item=item.name):
                    applier._generated_sounds.clear()
                    source = deepcopy(item.raw_item_data)
                    self.assertEqual(applier._prepare_voice(category, source), "")
                    self.assertEqual(source["visuals"], item.raw_item_data["visuals"])
                    bank = kv3_read(resource_data(applier._generated_sounds[stock]))
                    events = dict(bank.root.members)
                    self.assertEqual(list(events), list(stock_events))
                    self.assertLessEqual(refs, events.keys())
                    stats = applier._voice_stats[category]
                    src, = sound.pack_scripts_of(source["visuals"].values())
                    self.assertEqual(stats["script"], src)
                    recordings = set(index.recordings(sound._stem(src)))
                    native = kv3_read(resource_data(index.script(src)))
                    native_events = {n.lower() for n, _ in native.root.members}
                    talker = kv3_read(resource_data(index.script(sound.rules_path(src))))
                    responses = sound._routes(talker, sound._stem(src))
                    requested = {name for group in responses.values() for name in group}
                    missing = requested - native_events
                    if missing:
                        self.assertEqual(set(applier._generated_sounds), {stock, src + "_c"})
                        fixed = kv3_read(resource_data(applier._generated_sounds[src + "_c"]))
                        fixed_events = {n.lower(): sound._vsnd_files(ev) for n, ev in fixed.root.members}
                        self.assertEqual(set(fixed_events) - native_events, missing)
                        for group in responses.values():
                            for name in missing.intersection(group):
                                self.assertIn(fixed_events[name], [fixed_events[n] for n in group if n in native_events])
                    else:
                        self.assertEqual(set(applier._generated_sounds), {stock})
                    changed = set()
                    for name, event in events.items():
                        takes = sound._vsnd_files(event)
                        if takes == sound._vsnd_files(stock_events[name]):
                            continue
                        changed.add(name)
                        self.assertTrue(takes)
                        self.assertFalse(set(takes) - recordings, name)
                        self.assertGreater(num_of(bank, event.get("vsnd_duration")), 0)
                    self.assertTrue(changed & refs)
                    self.assertEqual(len(changed), stats["kept"])
                    if "rick and morty" in item.name.lower():
                        self.assertGreaterEqual(stats["routed"], 577 if category == "announcers" else 98)
                        if category == "announcers":
                            horn = "sounds/vo/" + sound._stem(src) + "/game_started_01.vsnd"
                            self.assertEqual([n for n, ev in events.items() if horn in sound._vsnd_files(ev)],
                                             ["announcer_announcer_battle_begin_01"])
                            for number, lane, count in (("01", "top", 3), ("02", "mid", 3), ("03", "bot", 4)):
                                takes = sound._vsnd_files(events["announcer_announcer_missing_lane_" + number])
                                self.assertEqual(len(takes), count)
                                self.assertTrue(all(f"/{lane}_is_missing_" in path for path in takes))
                        else:
                            self.assertEqual(changed, set(stock_events))

    @unittest.skipUnless(os.environ.get("CHAMELEON_TEST_UI") == "1", "Qt layout check disabled")
    def test_windows_layout_and_navigation(self):
        """Render the real UI with local assets and an isolated, read-only game connection."""
        from time import monotonic
        from chameleon import chromium
        chromium.configure()
        from PySide6.QtTest import QTest
        from chameleon.qt import QApplication, QWebChannel, QWebEngineView, Qt, QUrl
        from chameleon.bridge import ChameleonBridge
        from chameleon.icons import IconManager

        app = QApplication.instance() or QApplication(["chameleon-test"])
        view = QWebEngineView()
        view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        view.page().setAudioMuted(True)
        bridge = ChameleonBridge()
        bridge.config.update(language="ru", icon_source="game", icon_item_source="game",
                             check_updates=False, discord_rpc=False, auto_reapply=False)
        bridge.rpc.configure(False, "ru")
        bridge.database = self.db
        bridge.applier = SkinApplier(Path(_sandbox.name), self.db, bridge.config)
        bridge._db_ready = True
        channel = QWebChannel(view)
        channel.registerObject("chameleon", bridge)
        view.page().setWebChannel(channel)
        IconManager.configure("game", True, "game")
        bridge._connect_icons()
        IconManager.set_vpk_readers(self.db.vpk_readers)

        def wait_for(expression):
            deadline = monotonic() + 8
            while monotonic() < deadline:
                reply = []
                view.page().runJavaScript(f"Boolean({expression})", reply.append)
                while not reply and monotonic() < deadline:
                    QTest.qWait(15)
                if reply and reply[0]:
                    return
                QTest.qWait(25)
            self.fail(f"Timed out waiting for {expression}")

        try:
            view.setHtml(chromium.interface_html(), QUrl("qrc:///"))
            view.show()
            wait_for("document.querySelectorAll('.page.on .home-tools button').length === 3")
            for family, selector in (("Manrope", ".home-copy button"), ("Unbounded", ".home-copy h1")):
                wait_for(f"""[...document.fonts].some(f => f.family === '{family}' && f.status === 'loaded')
                             && getComputedStyle(document.querySelector('{selector}')).fontFamily.startsWith('{family}')""")
            for width, height in ((1200, 800), (1600, 970), (1000, 640)):
                view.resize(width, height)
                wait_for(f"innerWidth === {width} && innerHeight === {height}")
                wait_for("""(() => {
                    const h=document.querySelector('.hero-banner h1');
                    const banner=h.closest('.hero-banner').getBoundingClientRect();
                    const title=h.getBoundingClientRect();
                    return title.width < banner.width*.44 && title.left > banner.left &&
                           Math.abs(title.height - 2*parseFloat(getComputedStyle(h).lineHeight)) < 2;
                })()""")
                wait_for("""[...document.querySelectorAll('.home-tools button')].every((b, i, all) =>
                    b.offsetTop === all[0].offsetTop && b.offsetHeight === all[0].offsetHeight &&
                    Math.abs(b.offsetWidth - all[0].offsetWidth) <= 1)""")
            view.page().runJavaScript("go('heroes')")
            wait_for("""[...document.querySelectorAll('.page.on .hero-attrs img')]
                        .filter(img => img.naturalWidth > 0).length === 4""")
            for group, category in (("items", "courier_effects"), ("effects", "team_teleports")):
                view.page().runJavaScript(f"S.grp='{group}'; S.cat='{category}'; go('extras')")
                grid = ".team-grid" if group == "effects" else ".effect-grid:not(.team-grid)"
                count = len(self.db.categories[category])
                wait_for(f"document.querySelector('.page.on #cgrid{grid}')?.childElementCount === {count}")
                wait_for("!document.querySelector('#cgrid img') && $('p-extras').scrollHeight <= $('p-extras').clientHeight")
            view.page().runJavaScript("S.grp='interface'; S.cat='loadings'; go('extras')")
            wait_for("document.querySelectorAll('#cgrid .card').length > 0")
            wait_for("$('cgrid').childElementCount < S.catItems.length")
            view.page().runJavaScript("go('extras'); go('heroes'); go('extras'); go('home')")
            wait_for("document.querySelector('.page.on .home-tools') && document.querySelectorAll('.page.on').length === 1")
        finally:
            IconManager.stop_worker()
            view.close()
            view.deleteLater()
            app.processEvents()
            QTest.qWait(50)
