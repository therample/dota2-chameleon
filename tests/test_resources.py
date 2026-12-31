"""Resource limits and failure recovery. No Steam installation or network needed."""
import json
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


class ResourceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.dict(os.environ, {"CHAMELEON_HOME": folder.name}))
        self.enterContext(patch("chameleon.presets.PRESETS_DIR", self.root / "presets"))
        for handler in logging.getLogger().handlers[:]:
            if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename).parent == self.root:
                self.addCleanup(handler.close)
                self.addCleanup(logging.getLogger().removeHandler, handler)

    def test_incomplete_stream_preserves_destination(self):
        from chameleon.atomic import atomic_output
        path = self.root / "профиль.json"
        path.write_bytes(b"old")
        with self.assertRaises(OSError):
            with atomic_output(path) as output:
                output.write(b"incomplete")
                raise OSError("disk full")
        self.assertEqual(path.read_bytes(), b"old")
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_packed_directory_collisions_growth_and_overrides(self):
        from chameleon import vpk_io
        # Force every path to share a bucket, including on table growth.
        index = vpk_io._Directory(1)
        paths = [f"Каталог/{i}.bin" for i in range(40)] + ["a", "ab", "abc"]
        with patch.object(vpk_io, "hash", return_value=-1, create=True):
            for i, path in enumerate(paths):
                index.add(path.encode(), vpk_io._ENTRY.pack(i, 2, 0, i, 1, 65535) + b"ab")
            index.add(b"a", vpk_io._ENTRY.pack(80, 0, 0, 17, 1, 65535))
            self.assertEqual(list(index), paths)
            self.assertEqual(len(index), len(paths))
            self.assertEqual(index["a"]["offset"], 17)
            self.assertEqual(index["ab"]["preload"], b"ab")
            self.assertNotIn("abcd", index)
            with self.assertRaises(KeyError):
                index["missing"]
            for i, path in enumerate(paths[:-3]):
                self.assertEqual(index[path]["crc"], i)

    def test_packed_directory_iteration_across_batches(self):
        from chameleon.vpk_io import VPKBuilder, VPKReader
        builder = VPKBuilder()
        for i in reversed(range(2050)):
            builder.add_data(str(i).encode(), f"folder/{i:05}.bin")
        reader = VPKReader(builder.build_standalone(self.root / "pak01_dir.vpk"))
        self.assertEqual(list(reader.files), [f"folder/{i:05}.bin" for i in range(2050)])
        self.assertEqual(reader.extract_to_bytes("folder/01024.bin"), b"1024")

    def test_stock_swaps_do_not_copy_archive_indexes(self):
        from chameleon.applier import SkinApplier
        from chameleon.database import SkinDatabase

        class NoScan(dict):
            def __iter__(self):
                raise AssertionError("an exact lookup must not enumerate the VPK")

        db = SkinDatabase(self.root)
        db.vpk_readers = [Mock(files=NoScan({"a/stock": 1})), Mock(files=NoScan({"b/new": 2}))]
        ap = SkinApplier(self.root, db)
        ap._swap_pairs = {}
        self.assertFalse(ap._swap_stock_file("a/stock", "a/STOCK"))
        self.assertFalse(ap._swap_stock_file("a/stock", "missing"))
        self.assertTrue(ap._swap_stock_file("A/stock", "b\\NEW"))
        self.assertEqual(ap._swap_pairs, {"a/stock": "b/new"})

    def test_mixed_preload_and_large_body_are_checked_before_publication(self):
        from chameleon.vpk_io import VPKBuilder, VPKReader
        builder = VPKBuilder()
        body = b"abc" * 800000
        builder.add_data(body, "a/item.bin", preload=b"prefix")
        pak = builder.build_standalone(self.root / "pak01_dir.vpk")
        reader = VPKReader(pak)
        out = self.root / "sub" / "item"
        self.assertTrue(reader.extract_file("A\\ITEM.bin", out))
        self.assertEqual(out.read_bytes(), b"prefix" + body)
        with pak.open("r+b") as stream:
            stream.seek(reader.data_section_offset + len(body) - 1)
            stream.write(b"!")
        out.write_bytes(b"previous")
        self.assertFalse(reader.extract_file("a/item.bin", out))
        self.assertEqual(out.read_bytes(), b"previous")
        self.assertFalse(list(out.parent.glob("*.tmp")))

    def test_catalog_batch_boundaries_and_legacy_json(self):
        from chameleon import database
        from chameleon.models import SkinItem
        path = self.root / "data.json"
        db = database.SkinDatabase(self.root)
        with patch.object(database, "DATA_FILE", path):
            for count in (1, 128, 129, 256):
                db.items = {f"Карта {i}": SkinItem(i, f"Карта {i}", raw_item_data={"label": "甲\n\""})
                            for i in range(count)}
                db._save_json()
                result = database._read_catalog(path)
                self.assertEqual(json.loads(path.read_bytes()), result)
                self.assertEqual(list(result["items"]), list(db.items))
                self.assertTrue(db._load_from_json(result))
                streamed = database._read_catalog(path, decode_items=True)
                self.assertEqual(streamed["items"], db.items)
            saved = path.read_bytes()
            with patch("os.replace", side_effect=OSError("read only")):
                db._save_json()
            self.assertEqual(path.read_bytes(), saved)
            path.write_bytes(saved[:-1])
            with self.assertRaises(ValueError):
                database._read_catalog(path)
            path.write_text(json.dumps(result), encoding="utf-8")
            self.assertEqual(database._read_catalog(path), result)

    def test_bad_catalog_record_rejected_before_home_screen(self):
        from chameleon.database import SkinDatabase
        item = {"id": 1, "prefab": "wearable", "raw_item_data": {}, "model_player": "hat",
                "used_by_heroes": "npc_dota_hero_axe", "item_slot": "head"}
        db = SkinDatabase(self.root)
        for field, invalid in (("rarity", None), ("icons", ["wrong"]), ("used_by_heroes", [{}])):
            with self.subTest(field=field):
                self.assertFalse(db._load_from_json({"items": {"hat": {**item, field: invalid}}}))
        self.assertTrue(db._load_from_json({"items": {"hat": item}}))
        self.assertEqual(db.items["hat"].used_by_heroes_all, ["npc_dota_hero_axe"])

    def test_bad_profile_cannot_trigger_automatic_game_changes(self):
        from chameleon import window
        store = Mock()
        path = self.root / "config.json"
        path.write_bytes(b'{"dota_path":')
        with (patch.object(window, "CONFIG_DIR", self.root), patch.object(window, "CONFIG_FILE", path),
              patch.object(window.SteamDetector, "detect_steam") as detect):
            store.config = window.ChameleonWindow.load_config(store)
            window.ChameleonWindow.auto_detect_paths(store)
            detect.assert_not_called()
            self.assertFalse(store.config["auto_restore_on_exit"])
            self.assertFalse(window.ChameleonWindow.save_config(store))
            self.assertEqual(path.read_bytes(), b'{"dota_path":')
            store.config["dota_path"] = str(self.root / "replacement")
            self.assertTrue(window.ChameleonWindow.save_config(store))
            self.assertEqual(next(self.root.glob("config-*.bak")).read_bytes(), b'{"dota_path":')

    def test_manifest_failure_keeps_original_cursor(self):
        from chameleon.cursors import CursorPackInstaller
        installer = CursorPackInstaller(self.root)
        installer.backup_dir = self.root / "backup"
        installer.state_file = installer.backup_dir / "installed.json"
        installer.live.mkdir(parents=True)
        target = installer.live / "arrow.bmp"
        target.write_bytes(b"original")
        replace = os.replace

        def locked(src, dst):
            if dst == installer.state_file:
                raise PermissionError("locked")
            replace(src, dst)

        with patch("os.replace", side_effect=locked), self.assertRaises(PermissionError):
            installer._write_over(target.name, b"new")
        self.assertEqual(target.read_bytes(), b"original")
        self.assertFalse(installer.state_file.exists())
        self.assertFalse(list(installer.backup_dir.glob("*.tmp")))

    def test_cursor_case_change_preserves_first_backup(self):
        from chameleon.cursors import CursorPackInstaller
        installer = CursorPackInstaller(self.root)
        installer.backup_dir = self.root / "backup"
        installer.state_file = installer.backup_dir / "installed.json"
        installer.live.mkdir(parents=True)
        target = installer.live / "arrow.bmp"
        target.write_bytes(b"original")
        installer._write_over("arrow.bmp", b"first")
        installer._write_over("ARROW.bmp", b"second")
        self.assertEqual(target.read_bytes(), b"second")
        state = installer._state()
        self.assertEqual(state["backed"], ["arrow.bmp"])
        installer.state_file.write_text(json.dumps({**state, "made": ["ARROW.bmp"]}))
        with self.assertRaises(ValueError):
            installer.restore()
        self.assertEqual(target.read_bytes(), b"second")
        installer.state_file.write_text(json.dumps(state))
        installer.restore()
        self.assertEqual(target.read_bytes(), b"original")

    def test_failed_publication_returns_previous_archive_to_pause(self):
        from chameleon.applier import SkinApplier
        from chameleon.database import SkinDatabase
        ap = SkinApplier(self.root, SkinDatabase(self.root))
        ap.pack_resources = False
        ap.mod_dir.mkdir(parents=True)
        paused = Path(str(ap.pak_path) + ".off")
        paused.write_bytes(b"paused")
        replace = os.replace

        def locked(src, dst):
            if dst == ap.pak_path:
                raise PermissionError("locked")
            replace(src, dst)

        with (patch.object(ap, "_generate_modified_items_game", return_value=("", {})),
              patch.object(ap, "_stock_files", return_value={"a.txt": b"next"}),
              patch.object(ap.gameinfo, "inject_vpk", return_value=True),
              patch("os.replace", side_effect=locked)):
            self.assertFalse(ap.commit())
        self.assertEqual(paused.read_bytes(), b"paused")
        self.assertFalse(ap.pak_path.exists())

    def test_autoexec_exact_roundtrip_without_final_newline(self):
        from chameleon.applier import SkinApplier
        from chameleon.database import SkinDatabase
        ap = SkinApplier(self.root, SkinDatabase(self.root))
        ap.autoexec_path.parent.mkdir(parents=True)
        ap._ring_swapped = True
        for ending in (b"", b"\n", b"\r\n"):
            original = b"// user \xff\r\nbind X test" + ending
            ap.autoexec_path.write_bytes(original)
            ap.write_autoexec()
            ap.write_autoexec()
            ap.remove_autoexec_block()
            self.assertEqual(ap.autoexec_path.read_bytes(), original)

    def test_busy_build_protects_queue_and_does_not_emit_false_completion(self):
        from chameleon.bridge import ChameleonBridge
        bridge = ChameleonBridge()
        bridge.applier = Mock()
        bridge.applier.active_overrides = {"cat::x::y": "abc"}
        bridge.busy = True
        finished = []
        bridge.applyResult.connect(finished.append)
        bridge.apply_all()
        bridge.remove_override("cat::x::y")
        bridge.clear_all_overrides()
        bridge.apply_skin("hero", "a", "b", "c")
        self.assertEqual(bridge.applier.active_overrides, {"cat::x::y": "abc"})
        bridge.applier.apply_hero_skin.assert_not_called()
        self.assertFalse(finished)

    def test_cancelled_kinetics_skip_the_second_computation(self):
        import threading
        from chameleon.bridge import ChameleonBridge
        entered, release = threading.Event(), threading.Event()
        bridge = ChameleonBridge()
        db = bridge.database = Mock(vpk_readers=[1], hero_models={"test": "model"}, _kinetic_modifiers={})

        def wait_for_read(hero):
            entered.set()
            release.wait(3)

        db._hero_model_modifiers.side_effect = wait_for_read
        bridge._kick_kinetics("test")
        try:
            self.assertTrue(entered.wait(2))
            self.assertFalse(bridge.stop_workers(timeout=0))
        finally:
            release.set()
            self.assertTrue(bridge.stop_workers())
        db.hero_kinetics.assert_not_called()

    def test_only_latest_preview_is_delivered(self):
        import threading
        from chameleon.jobs import PageWorker
        entered, release, done = threading.Event(), threading.Event(), threading.Event()
        results = []

        def process(kind, value, cancelled):
            entered.set()
            release.wait(2)
            return value

        def publish(kind, ticket, value):
            results.append((ticket, value))
            done.set()

        worker = PageWorker(process, publish)
        try:
            worker.request("preview", 1, "old")
            self.assertTrue(entered.wait(1))
            worker.request("preview", 2, "obsolete")
            worker.request("preview", 3, "new")
            release.set()
            self.assertTrue(done.wait(2))
            self.assertEqual(results, [(3, "new")])
        finally:
            release.set()
            self.assertTrue(worker.stop())
        self.assertFalse(worker.request("preview", 4, "late"))

    def test_invalid_cached_market_records_are_ignored(self):
        from chameleon.webicons import WebCache, trusted_icon_url
        path = self.root / "market.json"
        for value in ([], {"miss::hat": True, "miss::hat::at": "bad", "url::hat": "file:///test"}):
            path.write_text(json.dumps(value), encoding="utf-8")
            cache = WebCache(path)
            self.assertFalse(cache.miss_fresh("hat"))
            self.assertIsNone(cache.known_url("hat"))
        self.assertTrue(trusted_icon_url("https://community.cloudflare.steamstatic.com/economy/image/abc"))
        self.assertFalse(trusted_icon_url("https://steamstatic.com.example.org/icon"))

    def test_large_png_and_color_math_are_lossless(self):
        import random
        from io import BytesIO
        from PIL import Image
        from chameleon.vtex import encode_png, _ycocg, _ycocg_scalar
        rgba = bytearray(random.Random(27).randbytes(257 * 259 * 4))
        expected = rgba.copy()
        _ycocg_scalar(expected)
        _ycocg(rgba)
        self.assertEqual(rgba, expected)
        with Image.open(BytesIO(encode_png(rgba, 257, 259))) as result:
            self.assertEqual(result.tobytes(), expected)

    def test_large_webm_is_rejected_without_full_read(self):
        from chameleon.extras import BackgroundVPKBuilder
        path = self.root / "clip.webm"
        with path.open("wb") as stream:
            stream.write(b"\x1a\x45\xdf\xa3V_VP9")
            stream.truncate(20 * 1024 * 1024)
        builder = BackgroundVPKBuilder([], self.root)
        builder.set_background(str(path))
        with patch.object(builder, "ffmpeg_path", return_value=""), patch.object(Path, "read_bytes", side_effect=AssertionError):
            self.assertIsNone(builder._read_media())
        self.assertIn("14 MB", builder.last_error)

    def test_conversion_timeout_never_publishes_partial_cache(self):
        import subprocess
        from chameleon.extras import BackgroundVPKBuilder
        path = self.root / "clip.mp4"
        path.touch()
        builder = BackgroundVPKBuilder([], self.root)

        def fail(command, **kwargs):
            Path(command[-1]).write_bytes(b"x" * 2048)
            raise subprocess.TimeoutExpired(command, 1)

        with (patch.object(builder, "ffmpeg_path", return_value="ffmpeg"),
              patch.object(builder, "_duration", return_value=1),
              patch("subprocess.run", side_effect=fail)):
            self.assertIsNone(builder.convert(path))
        self.assertFalse(list((self.root / "converted").iterdir()))

    def test_close_while_catalog_loads_exits_cleanly(self):
        import subprocess
        import sys
        # Run the actual event loop. Closing an already hidden last window does not
        # generate Qt's usual lastWindowClosed event.
        game = self.root / "fixture"
        directory = game / "game/dota"
        directory.mkdir(parents=True)
        (directory / "pak01_dir.vpk").touch()
        (self.root / "config.json").write_text(json.dumps({
            "dota_path": str(game), "check_updates": False, "discord_rpc": False,
            "auto_reapply": False, "auto_restore_on_exit": False, "patch_signatures": False,
        }), encoding="utf-8")
        probe = """
from unittest.mock import patch
from threading import Event
from chameleon.window import QApplication, ChameleonWindow, Qt
from PySide6.QtCore import QTimer
import sys
started = Event()
release = Event()

def initialize(self, progress_callback):
    started.set()
    release.wait(5)
    progress_callback('cancelled')
    return False

app = QApplication(['close-test'])
with patch('chameleon.window.SkinDatabase.initialize', initialize), patch('chameleon.webfonts._download'):
    win = ChameleonWindow()
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    win.show()
    assert started.wait(2)
    QTimer.singleShot(0, win.close)
    QTimer.singleShot(50, release.set)
    QTimer.singleShot(6000, lambda: app.exit(77))
    sys.exit(app.exec())
"""
        result = subprocess.run([sys.executable, "-c", probe], timeout=25,
                                cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                env=dict(os.environ, CHAMELEON_HOME=str(self.root), PYTHONUTF8="1"))
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])
        self.assertFalse((game / "game/chameleon_tool").exists())

    def test_locked_restore_keeps_registration_and_queue(self):
        from chameleon.applier import SkinApplier
        from chameleon.database import SkinDatabase
        ap = SkinApplier(self.root, SkinDatabase(self.root))
        ap.gameinfo.game_dir.mkdir(parents=True)
        ap.mod_dir.mkdir()
        ap.pak_path.write_bytes(b"old")
        ap.active_overrides["key"] = "pick"
        branch = ap.gameinfo.branch_path
        branch.write_bytes(b"original")
        unlink = Path.unlink

        def locked(path, **kwargs):
            if path == ap.pak_path:
                raise PermissionError("locked")
            unlink(path, **kwargs)

        with (patch.object(ap.gameinfo, "remove_vpk", side_effect=lambda: branch.write_bytes(b"changed")),
              patch.object(ap.cursors, "restore"), patch.object(Path, "unlink", locked)):
            self.assertFalse(ap.restore())
        self.assertEqual(branch.read_bytes(), b"original")
        self.assertEqual(ap.pak_path.read_bytes(), b"old")
        self.assertEqual(ap.active_overrides, {"key": "pick"})
