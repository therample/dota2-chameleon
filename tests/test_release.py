"""Release regressions. All filesystem mutations use throwaway profiles/installs."""
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch, Mock
import zlib


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, {"CHAMELEON_HOME": folder.name})
        env.start()
        self.addCleanup(env.stop)
        from chameleon import common, window
        import logging
        for handler in logging.getLogger().handlers[:]:
            if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).parent == self.root:
                self.addCleanup(handler.close)
                self.addCleanup(logging.getLogger().removeHandler, handler)
        self.window = window
        self.common = common
        # Another test module may have imported presets under a now-deleted home.
        self.enterContext(patch("chameleon.presets.PRESETS_DIR", self.root / "presets"))
        for key in ("CONFIG_DIR", "CONFIG_FILE"):
            setting = patch.object(window, key, self.root if key == "CONFIG_DIR" else self.root / "config.json")
            setting.start()
            self.addCleanup(setting.stop)

    def test_all_options_round_trip_and_bad_profile(self):
        from chameleon.bridge import ChameleonBridge
        cfg = self.common
        store = Mock()
        bridge = ChameleonBridge()
        bridge.rpc = Mock()
        bridge.window = store
        store.config = bridge.config
        store.save_config.side_effect = lambda: self.window.ChameleonWindow.save_config(store)
        with patch("chameleon.bridge.IconManager.configure"):
            for key, values in {**cfg.CHOICES, "item_language": ["russian"],
                                **{k: ["true", "false"] for k in cfg.SWITCHES}}.items():
                for value in values:
                    with self.subTest(key=key, value=value):
                        bridge.set_option(key, value)
                        expected = value == "true" if key in cfg.SWITCHES else value
                        bridge.set_option(key, "INVALID")
                        self.assertEqual(self.window.ChameleonWindow.load_config(store)[key], expected)
        bad = cfg.clean_config({"language": {}, "bg_dim": 500, "bg_blur": -5, "pack_resources": "false",
                                "launch_presets": [{}], "favorites": ["A", "A", {}, 5], "last_state": 1})
        self.assertEqual(bad, {"teleport_tab": "teleport_effects", "bg_blur": 0, "bg_dim": 90,
                               "launch_presets": [], "favorites": ["A"]})

    def test_settings_are_transactional_and_blocked_while_building(self):
        from chameleon.bridge import ChameleonBridge
        bridge = ChameleonBridge()
        bridge.applier = Mock(pack_resources=True)
        bridge.window = Mock()
        bridge.config.update(pack_mode="minimal", pack_resources=True)
        bridge.busy = True
        self.assertFalse(bridge.set_option("pack_mode", "full"))
        self.assertEqual(bridge.config["pack_mode"], "minimal")
        bridge.window.save_config.assert_not_called()
        bridge.busy = False
        bridge.window.save_config.return_value = False
        self.assertFalse(bridge.set_option("pack_resources", "false"))
        self.assertTrue(bridge.config["pack_resources"])
        self.assertTrue(bridge.applier.pack_resources)
        bridge.window.save_config.return_value = True
        self.assertTrue(bridge.set_option("pack_resources", "false"))
        self.assertFalse(bridge.applier.pack_resources)

    def test_save_failure_keeps_previous_profile(self):
        store = Mock(config={"language": "ru"})
        write = self.window.ChameleonWindow.save_config
        self.assertTrue(write(store))
        store.config["language"] = "en"
        with patch("os.replace", side_effect=PermissionError("locked")):
            self.assertFalse(write(store))
        self.assertEqual(self.window.ChameleonWindow.load_config(store)["language"], "ru")
        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_manual_launch_options_and_selected_preset(self):
        from chameleon.bridge import ChameleonBridge
        b = ChameleonBridge()
        b.save_launch_preset("Mine", "-high")
        b.set_launch_params("+fps_max 120")
        self.assertEqual(b.launch_params(), "+fps_max 120")
        self.assertEqual(json.loads(b.get_launch_presets())["selected"], "")
        b.select_launch_preset("Mine")
        self.assertEqual(b.launch_params(), "-high")
        b.delete_launch_preset("Mine")
        self.assertEqual(b.launch_params(), "-novid")
        b.set_launch_params("")
        self.assertEqual(b.launch_params(), "")

    def test_manual_library_precedes_detection(self):
        saved = self.root / "saved"
        vpk = saved / "game/dota/pak01_dir.vpk"
        vpk.parent.mkdir(parents=True)
        vpk.touch()
        store = Mock(config={"dota_path": str(saved)})
        with patch.object(self.window, "SteamDetector", wraps=self.window.SteamDetector) as steam:
            steam.detect_steam.return_value = self.root
            self.window.ChameleonWindow.auto_detect_paths(store)
            steam.detect_dota.assert_not_called()
        store.load_database.assert_called_once()
        self.assertEqual(Path(store.config["dota_path"]), saved)

    def test_versions_and_offline_updater(self):
        from chameleon import updater, webicons
        v = self.common.APP_VERSION
        self.assertEqual(v, updater.local_version())
        self.assertIn(v, webicons.project_ua())
        self.assertFalse(updater.check(fetch=lambda _: v)["available"])
        self.assertFalse(updater.check(fetch=lambda _: "<html>500</html>")["available"])
        self.assertTrue(updater.check(fetch=lambda _: "99.0.1")["available"])
        self.assertFalse(updater.check(fetch=Mock(side_effect=TimeoutError))["available"])

    def test_corruption_does_not_publish_partial_vpk(self):
        from chameleon.vpk_io import VPKReader, VPKBuilder
        path = self.root / "pak01_dir.vpk"
        builder = VPKBuilder()
        builder.add_data(b"first", "a.txt")
        builder.add_data(b"second", "B.TXT")
        builder.build_standalone(path)
        data = bytearray(path.read_bytes())
        tree_end = 28 + struct.unpack_from("<I", data, 8)[0]
        data[tree_end] ^= 1
        path.write_bytes(data)
        arc = VPKReader(path)
        self.assertIsNone(arc.extract_to_bytes("a.txt"))
        self.assertEqual(arc.extract_to_bytes("b.txt"), b"second")
        data[tree_end - 1] = 65
        path.write_bytes(data)
        self.assertFalse(VPKReader(path).files)
        path.write_bytes(data[:27])
        self.assertFalse(VPKReader(path).files)
        with self.assertRaises(ValueError):
            builder.add_data(b"x", "../bad.vtex_c")

    def test_external_segment_preload_only_and_mixed_case(self):
        from chameleon.vpk_io import VPKReader, VPKBuilder
        path = self.root / "pak01_dir.vpk"
        body, head = b"main", b"prefix"
        for version in (1, 2):
            for payload in (b"", body):
                meta = struct.pack("<IHHIIH", zlib.crc32(head + payload), len(head), 7, 2, len(payload), 65535)
                tree = b"vtex_c\0Dir\0MiXeD\0" + meta + head + b"\0\0\0"
                header = struct.pack("<III", 0x55AA1234, version, len(tree)) + bytes(16 if version == 2 else 0)
                path.write_bytes(header + tree)
                arc = VPKReader(path)
                segment = self.root / "pak01_007.vpk"
                if payload:
                    self.assertIsNone(arc.extract_to_bytes("dir/mixed.vtex_c"))
                    segment.write_bytes(b"xx" + payload)
                self.assertEqual(arc.extract_to_bytes(r"DIR\mixed.VTEX_C"), head + payload)
                segment.unlink(missing_ok=True)
        builder = VPKBuilder()
        builder.add_data(b"", "ROOT", preload=b"packed")
        builder.build_standalone(path)
        self.assertEqual(VPKReader(path).extract_to_bytes("root"), b"packed")

    def test_source2_headers_and_external_references(self):
        from chameleon.kv3bin import resource_replace, KV3Error, resource_references
        from chameleon.deps import scan_refs
        ref = b"Materials/Two Words.vmat\0"
        rerl = struct.pack("<IIQq", 8, 1, 42, 8) + ref
        header = struct.pack("<IHHII4sII", 28 + len(rerl), 12, 1, 8, 1, b"RERL", 8, len(rerl))
        data = header + rerl + b"stream"
        self.assertEqual(scan_refs(data), {"materials/two words.vmat"})
        out = resource_replace(data, "RERL", 0, rerl + b"\0")
        self.assertEqual(out[struct.unpack_from("<I", out)[0]:], b"stream")
        with self.assertRaises(KV3Error):
            resource_references(header + rerl[:-1] + b"x")
        with self.assertRaises(KV3Error):
            resource_references(data[:4] + b"\xff\xff" + data[6:])

    def test_compact_kv3_flags_survive_zero_one_flip(self):
        from chameleon.kv3bin import Cell, KV3Block, Node, num_of
        for ty in (15, 17, 26):
            node = Node("number", ty)
            node.type_at = Cell(0, 0, 1, False, False)
            kv = KV3Block(5, b"", [bytes([128 | ty])], [], node, [], b"", 0, {}, b"", b"", [], [])
            for value in (1, 0):
                self.assertTrue(kv.set_number(node, value))
                self.assertEqual(num_of(kv, node), value)
                self.assertEqual(kv.buffers[0][0], 128 | (ty + value))

    def test_restore_keeps_foreign_files_and_branch_format(self):
        from chameleon.applier import SkinApplier
        from chameleon.database import SkinDatabase
        ap = SkinApplier(self.root, SkinDatabase(self.root))
        gi = ap.gameinfo
        gi.backup_path = self.root / "original"
        gi.game_dir.mkdir(parents=True)
        gi.main_path.write_bytes(b"SearchPaths\n{\n Game dota\n Mod dota\n}\n")
        original = b"GameInfo\n{\n FileSystem\n {\n  // retain me\n }\n}\n"
        gi.branch_path.write_bytes(original)
        self.assertTrue(gi.inject_vpk())
        self.assertTrue(gi.inject_vpk())
        ap.mod_dir.mkdir()
        ap.pak_path.touch()
        extra = ap.mod_dir / "pak02_dir.vpk"
        extra.write_bytes(b"other")
        ap.cursors.backup_dir = self.root / "backups"
        ap.cursors.state_file = ap.cursors.backup_dir / "installed.json"
        self.assertTrue(ap.restore())
        self.assertEqual(gi.branch_path.read_bytes(), original)
        self.assertFalse(ap.pak_path.exists())
        self.assertEqual(extra.read_bytes(), b"other")
        self.assertTrue(ap.restore())

    def test_resume_after_game_update_or_conflicting_mod(self):
        from chameleon.applier import SkinApplier
        from chameleon.database import SkinDatabase
        ap = SkinApplier(self.root, SkinDatabase(self.root))
        gi = ap.gameinfo
        gi.backup_path = self.root / "original"
        gi.game_dir.mkdir(parents=True)
        gi.main_path.write_bytes(b"SearchPaths\n{\n Game dota\n Mod dota\n}\n")
        original = b"GameInfo\n{\n FileSystem\n {\n }\n}\n"
        foreign = original.replace(b" {", b" {\n SearchPaths { Game another_mod }")
        gi.branch_path.write_bytes(foreign)
        ap.mod_dir.mkdir()
        off = Path(str(ap.pak_path) + ".off")
        off.write_bytes(b"paused")
        self.assertFalse(ap.set_enabled(True))
        self.assertEqual(gi.branch_path.read_bytes(), foreign)
        self.assertEqual(off.read_bytes(), b"paused")
        self.assertFalse(ap.pak_path.exists())
        gi.branch_path.write_bytes(original)
        self.assertTrue(ap.set_enabled(True))
        self.assertTrue(gi.is_injected())
        self.assertEqual(ap.pak_path.read_bytes(), b"paused")

    def test_cursor_manifest_keeps_created_files_and_refreshes_backups(self):
        from chameleon.cursors import CursorPackInstaller
        ap = CursorPackInstaller(self.root)
        ap.backup_dir = self.root / "backup"
        ap.state_file = ap.backup_dir / "installed.json"
        ap.live.mkdir(parents=True)
        stock = ap.live / "arrow.bmp"
        for old in (b"original", b"after Steam update"):
            stock.write_bytes(old)
            ap._write_over("arrow.bmp", b"changed")
            ap._write_over("new.ani", b"new")
            ap._mark("valve/test")
            ap.restore()
            self.assertEqual(stock.read_bytes(), old)
            self.assertFalse((ap.live / "new.ani").exists())
            stock.write_bytes(b"external")
            self.assertEqual(ap.restore(), 0)
            self.assertEqual(stock.read_bytes(), b"external")

    def test_registration_failure_keeps_previous_build(self):
        from chameleon.applier import SkinApplier
        from chameleon.database import SkinDatabase
        ap = SkinApplier(self.root, SkinDatabase(self.root))
        ap.mod_dir.mkdir(parents=True)
        ap.pak_path.write_bytes(b"previous")
        branch = ap.gameinfo.branch_path
        branch.parent.mkdir()
        branch.write_bytes(b"original")
        ap.pack_resources = False

        def fail():
            branch.write_bytes(b"partial")
            raise PermissionError("locked")

        with (patch.object(ap, "_generate_modified_items_game", return_value=("", {})),
              patch.object(ap, "_stock_files", return_value={"a.txt": b"next"}),
              patch.object(ap.gameinfo, "inject_vpk", side_effect=fail)):
            self.assertFalse(ap.commit())
        self.assertEqual(branch.read_bytes(), b"original")
        self.assertEqual(ap.pak_path.read_bytes(), b"previous")
        self.assertEqual(list(ap.mod_dir.iterdir()), [ap.pak_path])
