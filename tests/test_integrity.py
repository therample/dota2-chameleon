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
        for broken in ('"key" {', '"key" "broken', '"a" "b" }', '/* open', '/*/', 'orphan'):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                KeyValueParser(broken).parse(strict=True)

    def test_strict_kv_nested_batches_and_long_quoted_runs(self):
        from chameleon.kv import KeyValueParser, KeyValueWriter
        data = {str(i): "value" for i in range(2047)}
        data["nested"] = {"empty": {}, "child": {"text": "Я" * 32768 + '\\\"\n' + 'x' * 32768}}
        data["tail"] = {"path": 'a\\b\\', "zero": ""}
        raw = KeyValueWriter.write_bytes(data)
        self.assertTrue(raw.endswith(b'\n\t"zero"\t\t""\n}'))
        parser = KeyValueParser('/**/\n' + raw.decode())
        self.assertEqual(parser.parse(strict=True), data)
        self.assertEqual(parser.parse(strict=True), data)
        with self.assertRaises(ValueError):
            KeyValueParser('"key" "' + "x" * 32768 + '\\"').parse(strict=True)

    def test_updated_game_does_not_get_an_old_build_marked_current(self):
        self.assertTrue(self.ap.commit())
        old = self.ap.pak_path.read_bytes()
        signature = self.ap.config["applied_sig"]
        self.install("changed_during_session")
        self.assertFalse(self.ap.commit())
        self.assertEqual(self.ap.pak_path.read_bytes(), old)
        self.assertEqual(self.ap.config["applied_sig"], signature)
        self.assertNotEqual(signature, self.db._game_signature())

    def test_partial_report_is_consistent_across_restart_and_scoped_to_installation(self):
        from chameleon.applier import SkinApplier
        from chameleon.bridge import ChameleonBridge
        bridge = ChameleonBridge()
        self.ap.set_background(str(self.root / "missing.mp4"))
        self.assertTrue(self.ap.commit())
        self.assertEqual(self.ap.last_report["problems"], 1)
        self.assertTrue(self.ap.last_report["background"]["error"])
        bridge.applier = SkinApplier(self.root, self.db)
        self.assertEqual(json.loads(bridge.get_build_report()), self.ap.last_report)
        pack = json.loads(bridge.get_pack_report())
        self.assertEqual((pack["total_files"], pack["packed_files"]), (1, 0))
        self.assertGreater(pack["total_kb"], 0)
        self.assertEqual(SkinApplier(self.root / "elsewhere", self.db).last_report, {})
        path = self.root / "last_build_report.json"
        path.write_text(json.dumps(dict(self.ap.last_report, overrides=[False])))
        self.assertEqual(SkinApplier(self.root, self.db).last_report, {})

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
        snap = self.root / "items_game_snapshot.bin"
        data = snap.read_bytes()
        self.assertIn(b"#initial", data)
        snap.write_bytes(data.replace(b"#initial", b"#changed"))
        self.assertTrue(self.ap.commit())
        body = VPKReader(self.ap.pak_path).extract_to_bytes(self.schema)
        self.assertEqual(body.count(b"#initial"), 2)
        self.assertNotIn(b"#changed", body)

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

    def test_cursor_ownership_and_external_change(self):
        from chameleon.cursors import CursorPackInstaller
        a = self.ap.cursors
        b = CursorPackInstaller(self.root / "other")
        for installer in (a, b):
            installer.live.mkdir(parents=True)
            (installer.live / "arrow.bmp").write_bytes(b"original")
        a._write_over("arrow.bmp", b"mod")
        a._write_over("extra.ani", b"added")
        (b.live / "extra.ani").write_bytes(b"foreign")
        self.assertTrue(self.ap.is_active())
        self.assertNotEqual(a.state_file, b.state_file)
        self.assertEqual(b.restore(), 0)
        self.assertEqual((b.live / "extra.ani").read_bytes(), b"foreign")
        (a.live / "extra.ani").write_bytes(b"updated")
        with self.assertRaises(ValueError):
            a.restore()
        self.assertEqual((a.live / "arrow.bmp").read_bytes(), b"mod")
        self.assertEqual((a.live / "extra.ani").read_bytes(), b"updated")
        self.assertTrue(a.state_file.is_file())

    def test_legacy_cursor_backup_never_touches_another_game(self):
        from chameleon.bridge import ChameleonBridge
        from unittest.mock import Mock
        cursor = self.ap.cursors
        cursor.legacy_file.parent.mkdir(parents=True, exist_ok=True)
        cursor.legacy_file.write_bytes(b'{"made":["arrow.bmp"],"backed":[]}')
        cursor.live.mkdir(parents=True)
        target = cursor.live / "arrow.bmp"
        target.write_bytes(b"other game")
        bridge = ChameleonBridge()
        bridge.applier, bridge.database, bridge.window = self.ap, self.db, Mock()
        events = []
        bridge.statusChanged.connect(events.append)
        self.assertTrue(bridge.restore_all())
        self.assertEqual(events[-1], "Error: legacy cursor backup")
        self.assertEqual(bridge.browse_dota_path(), "")
        with self.assertRaises(ValueError):
            cursor.install("valve/test")
        self.assertEqual(target.read_bytes(), b"other game")
        self.assertTrue(cursor.legacy_file.is_file())

    def test_partial_or_ambiguous_autoexec_blocks_are_never_removed(self):
        a = self.ap
        a.autoexec_path.parent.mkdir(parents=True)
        a._ring_swapped = True
        for marker in (a.AUTOEXEC_BEGIN, a.AUTOEXEC_END, a._autoexec_block() * 2):
            original = f"// user\n{marker}\nbind X own-command\n".encode()
            a.autoexec_path.write_bytes(original)
            for operation in (a.write_autoexec, a.remove_autoexec_block):
                with self.assertRaises(ValueError):
                    operation()
                self.assertEqual(a.autoexec_path.read_bytes(), original)

    def test_gameinfo_skips_braces_in_strings_and_comments(self):
        gi = self.ap.gameinfo
        original = b'// FileSystem {\n"FileSystem"\n{\n // } \n "label" "}" /* } */\n Other value\n}\n'
        gi.branch_path.write_bytes(original)
        self.assertTrue(gi.inject_vpk())
        patched = gi.branch_path.read_bytes()
        self.assertGreater(patched.index(b"SearchPaths"), patched.index(b"Other value"))
        self.assertTrue(gi.remove_vpk())
        self.assertEqual(gi.branch_path.read_bytes(), original)
        gi.branch_path.write_bytes(original * 2)
        with self.assertRaises(ValueError):
            gi.inject_vpk()
        self.assertEqual(gi.branch_path.read_bytes(), original * 2)

    def test_failed_restore_or_switch_rolls_back_cursors(self):
        ap = self.ap
        self.assertTrue(ap.commit())
        cur = ap.cursors
        cur.live.mkdir(parents=True)
        target = cur.live / "arrow.bmp"
        target.write_bytes(b"owner")
        cur._write_over("arrow.bmp", b"new")
        cur._mark("valve/test")
        state = cur.state_file.read_bytes()
        original_unlink = Path.unlink

        def locked(path, **kw):
            if path == ap.pak_path:
                raise PermissionError("locked")
            return original_unlink(path, **kw)

        with patch.object(Path, "unlink", locked):
            self.assertFalse(ap.restore())
        self.assertEqual(target.read_bytes(), b"new")
        self.assertEqual(cur.state_file.read_bytes(), state)
        self.assertTrue(ap.gameinfo.is_injected())
        with patch.object(cur, "restore", side_effect=OSError("locked")):
            self.assertFalse(ap.set_enabled(False))
        self.assertTrue(ap.pak_path.exists())
        self.assertTrue(ap.set_enabled(False))
        ap.cursor_pack = "valve/test"
        with patch.object(cur, "install", return_value=(0, "missing", "")):
            self.assertFalse(ap.set_enabled(True))
        self.assertFalse(ap.is_enabled())
        self.assertEqual(target.read_bytes(), b"owner")

    def test_failed_archive_replace_rolls_back_loose_files(self):
        ap = self.ap
        ap.cursor_pack = "valve/old"
        ap.mod_dir.mkdir()
        ap.pak_path.write_bytes(b"old")
        ap.cursors.live.mkdir(parents=True)
        stock = ap.cursors.live / "stock.bmp"
        stock.write_bytes(b"original")
        replace = os.replace

        def locked(src, dst):
            if dst == ap.pak_path:
                raise PermissionError("busy")
            replace(src, dst)

        with (patch.object(ap, "_commit_cursors", side_effect=lambda: ap.cursors._write_over("stock.bmp", b"new")),
              patch("os.replace", side_effect=locked)):
            self.assertFalse(ap.commit())
        self.assertEqual(stock.read_bytes(), b"original")
        self.assertEqual(ap.cursor_pack, "valve/old")
        self.assertFalse(ap.cursors.state_file.exists())
        self.assertEqual(ap.pak_path.read_bytes(), b"old")
        self.assertFalse(ap.gameinfo.is_injected())
