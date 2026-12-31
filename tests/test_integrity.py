"""Small independent game generations, no Steam client or user profile."""
import json
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class BuildIntegrityTests(unittest.TestCase):
    hero = "npc_dota_hero_antimage"
    schema = "scripts/items/items_game.txt"

    def setUp(self):
        tree = tempfile.TemporaryDirectory()
        self.addCleanup(tree.cleanup)
        self.root = Path(tree.name)
        self.enterContext(patch.dict(os.environ, {"CHAMELEON_HOME": tree.name}))
        from chameleon import applier, database, cursors, gameinfo
        for handler in logging.getLogger().handlers[:]:
            if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).parent == self.root:
                self.addCleanup(handler.close)
                self.addCleanup(logging.getLogger().removeHandler, handler)
        for mod in (applier, database):
            self.enterContext(patch.object(mod, "CACHE_DIR", self.root))
        for mod in (gameinfo, cursors):
            self.enterContext(patch.object(mod, "BACKUP_DIR", self.root / "backups"))
        self.catalog = self.root / "catalog.json"
        self.enterContext(patch.object(database, "DATA_FILE", self.catalog))
        self.game = self.root / "game/dota"
        self.game.mkdir(parents=True)
        (self.game / "gameinfo.gi").write_text("FileSystem\n{\n SearchPaths\n {\n Game dota\n Mod dota\n }\n}\n")
        (self.game / "gameinfo_branchspecific.gi").write_text("FileSystem\n{\n Other value\n}\n")
        self.install("initial")
        self.db = database.SkinDatabase(self.root)
        self.assertTrue(self.db.initialize())
        self.ap = applier.SkinApplier(self.root, self.db)
        self.assertTrue(self.ap.apply_hero_skin(self.hero, "Chosen"))

    def install(self, version):
        from chameleon.kv import KeyValueWriter
        from chameleon.vpk_io import VPKBuilder
        belt = {"item_slot": "belt", "used_by_heroes": {self.hero: "1"}}
        items = {"1": dict(belt, name="Default Belt", prefab="default_item", baseitem="1", item_name="#base"),
                 "2": dict(belt, name="Chosen", prefab="wearable", item_name="#" + version, item_rarity="rare")}
        self.original = KeyValueWriter.write_bytes({"items_game": {"items": items, "version": version}})
        builder = VPKBuilder()
        builder.add_data(self.original, self.schema)
        builder.build_standalone(self.game / "pak01_dir.vpk")

    def test_strict_kv_and_chunk_boundaries(self):
        from chameleon.kv import KeyValueParser, KeyValueWriter, kv_set_unique
        data = {str(i): 'x"\\ж' for i in range(4097)}
        data['key"with\\escapes'] = {}
        kv_set_unique(data, "1", "last")
        self.assertEqual(KeyValueParser(KeyValueWriter.write_bytes(data).decode()).parse(strict=True), data)
        for broken in ('"key" {', '"key" "broken', '"a" "b" }', '/* open', 'orphan'):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                KeyValueParser(broken).parse(strict=True)

    def test_updated_game_does_not_get_an_old_build_marked_current(self):
        self.assertTrue(self.ap.commit())
        old = self.ap.pak_path.read_bytes()
        signature = self.ap.config["applied_sig"]
        self.install("changed_during_session")
        self.assertFalse(self.ap.commit())
        self.assertEqual(self.ap.pak_path.read_bytes(), old)
        self.assertEqual(self.ap.config["applied_sig"], signature)
        self.assertNotEqual(signature, self.db._game_signature())

    def test_bad_requests_cannot_publish_empty_mods(self):
        self.assertTrue(self.ap.commit())
        old = self.ap.pak_path.read_bytes()
        state = self.ap.config["last_state"].copy()
        self.ap.disabled.update(self.ap.active_overrides)
        self.assertFalse(self.ap.commit())
        self.ap.active_overrides.clear()
        self.assertFalse(self.ap.commit())
        self.ap.set_background(str(self.root / "missing.mp4"))
        self.assertFalse(self.ap.commit())
        self.assertEqual(self.ap.pak_path.read_bytes(), old)
        self.assertEqual(self.ap.config["last_state"], state)

    def test_staged_archive_checks_preload_replacement_and_all_digests(self):
        from chameleon.vpk_io import VPKReader, VPKBuilder
        builder = VPKBuilder()
        for i in range(500):
            builder.add_data(str(i).encode(), "ONE", preload=b"prefix")
        self.assertEqual(len(builder.entries), 1)
        builder.add_data(b"", "dir/p.txt", preload=b"pre")
        path = builder.build_standalone(self.root / "test_dir.vpk")
        VPKReader(path).verify_standalone()
        original = path.read_bytes()
        for offset in (-1, -17, -33, -49, 28):
            buf = bytearray(original)
            buf[offset] ^= 1
            path.write_bytes(buf)
            with self.assertRaises(ValueError):
                VPKReader(path).verify_standalone()

    def test_bad_text_and_snapshot_recovered_from_current_vpk(self):
        from chameleon.vpk_io import VPKReader
        self.assertTrue(self.ap.commit())
        (self.root / "items_game.txt").write_bytes(b'"items_game" { "items" {')
        (self.root / "items_game_snapshot.bin").write_bytes(b"incomplete")
        self.assertTrue(self.ap.commit())
        self.assertEqual((self.root / "items_game.txt").read_bytes(), self.original)
        body = VPKReader(self.ap.pak_path).extract_to_bytes(self.schema)
        self.assertEqual(body.count(b"#initial"), 2)

    def test_limit_applies_across_dependencies_before_payload_read(self):
        from chameleon.deps import BaseIndex, walk
        from chameleon.vpk_io import VPKReader, VPKBuilder
        builder = VPKBuilder(max_bytes=18)
        for i in range(3):
            builder.add_data(b"123456", f"models/{i}.vmdl_c")
        builder.add_data(b"same!!", "models/0.vmdl_c")
        with self.assertRaises(RuntimeError):
            builder.add_data(b"x", "extra")
        reader = VPKReader(builder.build_standalone(self.root / "sample_dir.vpk"))
        index = BaseIndex([reader])
        self.ap.config["pack_mode"] = "full"
        self.ap.MAX_PACK_BYTES = 10
        self.ap._final_sources = [(str(i), {"model_player": f"models/{i}.vmdl"}, "") for i in range(3)]
        with patch.object(self.ap, "_base_index", return_value=index), patch.object(
                reader, "extract_to_bytes", wraps=reader.extract_to_bytes) as read:
            with self.assertRaises(RuntimeError):
                self.ap._collect_pack_files()
            read.assert_called_once_with("models/0.vmdl_c")
        with patch("chameleon.deps.scan_refs", return_value={"models/other.vmdl"}):
            _, missing = walk(index, ["models/0.vmdl"], max_depth=0)
            self.assertEqual(missing, {"models/other.vmdl"})

    def test_bad_nested_catalog_rebuilt_once(self):
        from chameleon.database import SkinDatabase
        for field in ("heroes", "slot_map"):
            cache = json.loads(self.catalog.read_bytes())
            if field == "heroes":
                cache[field][self.hero]["items"].append({})
            else:
                cache[field][self.hero]["belt"].append({})
            self.catalog.write_text(json.dumps(cache))
            db = SkinDatabase(self.root)
            with patch.object(db, "_parse_from_vpk", wraps=db._parse_from_vpk) as rebuild:
                self.assertTrue(db.initialize())
                rebuild.assert_called_once()
            self.assertIn("Chosen", db.items)

    def test_numeric_quality_and_rarity_resolve_both_table_shapes(self):
        from chameleon.kv import KeyValueWriter
        self.db._parse_items_game(KeyValueWriter.write({"items_game": {
            "qualities": {"4": {"name": "Unique"}}, "rarities": {"legendary": {"value": "5"}},
            "items": {"3": {"name": "Numbers", "item_quality": "4", "item_rarity": "5"}}}}))
        item = self.db.items["Numbers"]
        self.assertEqual((item.rarity, item.quality), ("legendary", "unique"))

    def test_disabled_selector_suspends_owned_parts_but_keeps_manual_changes(self):
        self.ap.active_overrides = {"selector": "persona", "arm": "stock", "head": "picked", "base": "hook"}
        self.ap.persona_parts = {"h": {"persona": "selector", "items": {"arm": "stock", "head": "stock"}}}
        self.ap.disabled.add("selector")
        self.assertEqual(self.ap._active_personas(), {})
        self.assertEqual(self.ap.effective_picks(), {"head": "picked", "base": "hook"})
        self.ap.disabled.clear()
        self.assertEqual(self.ap.effective_picks(), self.ap.active_overrides)
        self.assertIn("h", self.ap._active_personas())

    def test_unavailable_style_and_distinct_model(self):
        from chameleon.deps import BaseIndex
        original = {"model_player": "models/items/h/hat.vmdl"}
        with patch.object(BaseIndex, "read", side_effect=lambda p: p == original["model_player"]):
            src = {"model_player": "models/h/hat.vmdl"}
            self.assertFalse(self.ap._validate_wearable(src, original, {}))
            self.assertEqual(src, original)
            self.assertTrue(self.ap._validate_wearable({"model_player": "models/h/hat_2.vmdl"}, original, {}))

    def test_reapply_includes_independent_extras(self):
        self.ap.disabled.update(self.ap.active_overrides)
        self.assertFalse(self.ap.has_selection())
        self.ap.set_background("menu.webm")
        self.assertTrue(self.ap.has_selection())
        self.ap.set_background("")
        self.ap.river_color_builder.color = "blue"
        self.assertTrue(self.ap.has_selection())
