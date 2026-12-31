"""Backend regression tests. Never change the game or a user's saved presets."""
import base64
import json
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


def setUpModule():
    # When run standalone, import-time directories and the logger must also be temporary.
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


class PresetTests(unittest.TestCase):
    def setUp(self):
        from chameleon.applier import SkinApplier
        from chameleon.bridge import ChameleonBridge
        from chameleon.database import SkinDatabase
        from chameleon.models import SkinItem, StyleDefinition

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        paths = patch("chameleon.presets.PRESETS_DIR", self.root)
        paths.start()
        self.addCleanup(paths.stop)
        self.db = SkinDatabase(self.root)
        self.bridge = ChameleonBridge()
        self.bridge.config.update(language="ru", discord_rpc=False)
        self.bridge.database = self.db
        self.ap = self.bridge.applier = SkinApplier(self.root, self.db)
        self.regular = "cat::teleport_effects::teleport_effect"
        self.team = "cat::team_teleports::tool"
        for i, (key, name) in enumerate(((self.regular, "A"), (self.team, "B"))):
            _, cat, prefab = key.split("::")
            item = SkinItem(i, name, prefab=prefab, icon_path=f"image/{i}",
                            styles=[StyleDefinition(2, "Custom")])
            self.db.items[name] = item
            self.db.categories[cat] = {name: item}

    def test_tab_migrates_and_user_choice_survives(self):
        from chameleon.common import clean_config
        cfg = {"last_state": {"overrides": {self.team: "B"}}, "item_language": "russian"}
        self.assertEqual(clean_config(cfg)["teleport_tab"], "team_teleports")
        self.assertEqual(clean_config(cfg)["item_language"], "russian")
        self.bridge.config.update(cfg)
        self.bridge.set_option("teleport_tab", "teleport_effects")
        self.bridge.set_option("teleport_tab", "bad")
        self.assertEqual(clean_config(self.bridge.config)["teleport_tab"], "teleport_effects")

    def test_both_preset_and_restart_resolve_legacy_conflicts(self):
        self.db.catalog_aliases = {"old": "A"}
        state = {"overrides": {self.regular: "old", self.team: "B"}, "disabled": [self.team],
                 "styles": {"old": 2}, "background_path": "old.png"}
        self.ap.config["last_state"] = state
        self.assertTrue(self.ap.load_last_state())
        self.assertEqual(self.ap.active_overrides, {self.regular: "A"})
        self.assertEqual(self.ap.active_styles, {"A": 2})
        self.assertEqual(self.ap.background_builder.background_path, "old.png")
        self.assertEqual(self.ap.disabled, set())
        state["disabled"] = []
        (self.root / "V1.json").write_text(json.dumps(state), encoding="utf-8-sig")
        self.assertTrue(self.bridge.load_preset("V1"))
        self.assertEqual(self.ap.active_overrides, {self.team: "B"})
        self.bridge.set_override_enabled(self.team, False)
        self.assertTrue(self.bridge.save_preset("V2"))
        self.bridge.clear_all_overrides()
        self.assertTrue(self.bridge.load_preset("V2"))
        self.assertEqual(self.ap.disabled, {self.team})
        self.assertTrue(self.ap.apply_category("teleport_effects", "A"))
        self.assertEqual(self.ap.disabled, set())

    def test_disabled_legacy_voice_cannot_displace_active_pick_in_either_channel(self):
        from chameleon.models import SkinItem
        from chameleon.selection import restore_selection

        enabled, inactive = {}, {}
        for cat in ("announcers", "mega_kills"):
            self.db.categories[cat] = {}
            for label, picks, key in (("current", enabled, "announcer"), ("old", inactive, "legacy")):
                name = cat + " " + label
                item = SkinItem(len(self.db.items) + 1, name, prefab="announcer")
                self.db.items[name] = self.db.categories[cat][name] = item
                picks[f"cat::{cat}::{key}"] = name
        for overrides in (enabled | inactive, inactive | enabled):
            for startup in (False, True):
                settings = {"disabled": list(inactive)}
                state = {"overrides": overrides, **(settings if startup else {"settings": settings})}
                self.assertTrue(restore_selection(self.ap, state, startup=startup))
                self.assertEqual(self.ap.active_overrides, enabled)
                self.assertFalse(self.ap.disabled)

    def test_bad_preset_never_replaces_queue_or_saved_file(self):
        self.ap.active_overrides[self.regular] = "A"
        self.assertTrue(self.bridge.save_preset("Normal"))
        original = (self.root / "Normal.json").read_bytes()
        with patch("chameleon.presets.os.replace", side_effect=PermissionError("busy")):
            self.assertFalse(self.bridge.save_preset("Normal"))
        self.assertEqual((self.root / "Normal.json").read_bytes(), original)
        for bad in ("{}", "{", "[]", '{"overrides":[]}', '{"overrides":{"lost":"Gone"}}'):
            (self.root / "Bad.json").write_text(bad, encoding="utf-8")
            self.assertFalse(self.bridge.load_preset("Bad"))
            self.assertEqual(self.ap.active_overrides, {self.regular: "A"})
            self.assertTrue(json.loads(self.bridge.get_preset_summaries())[0]["error"])
        self.assertFalse(self.bridge.save_preset(".."))
        self.assertFalse(self.bridge.save_preset("CON"))
        self.assertTrue(self.bridge.delete_preset("Bad"))

    def test_summary_has_five_items_and_world_settings(self):
        from chameleon.models import SkinItem
        for n in range(7):
            item = SkinItem(n, str(n), localized_name=f"Шлем {n}", icon_path=f"image/{n}")
            self.db.items[item.name] = item
            self.ap.active_overrides[f"hero::somebody::{n}"] = item.name
        self.ap.set_background("loading.png")
        self.ap.river_color_builder.color = "blue"
        self.assertTrue(self.bridge.save_preset("Мой: набор"))
        summary, = json.loads(self.bridge.get_preset_summaries())
        self.assertEqual(summary["name"], self.bridge.get_preset_name("Мой: набор"))
        self.assertEqual(summary["count"], 9)
        self.assertFalse(summary["error"])
        self.assertEqual([it["item_id"] for it in summary["items"]], list(range(5)))
        self.assertEqual(summary["items"][3]["localized_name"], "Шлем 3")
        self.assertEqual(summary["extra"], "Река · Фон")

    def test_imported_file_keeps_its_exact_identity(self):
        pm = self.bridge.preset_manager
        for name in ("My Set", "My  Set"):
            (self.root / (name + ".json")).write_text(json.dumps({"name": name, "overrides": {}}))
        self.assertEqual(pm.load_preset("My  Set")["name"], "My  Set")
        self.assertFalse(pm.save_preset("My  Set", {}))
        self.assertFalse(pm.delete_preset("../My Set"))
        self.assertTrue(pm.delete_preset("My  Set"))
        self.assertEqual(pm.list_presets(), ["My Set"])
        self.assertIsNone(pm.load_preset("My  Set"))

    def test_invalid_extras_do_not_replace_live_queue(self):
        from chameleon.selection import restore_selection
        self.ap.active_overrides = {self.regular: "A"}
        self.ap.river_color_builder.color = "keep"
        for state in ({"background": {"path": False}}, {"background_path": "no-such-file.png"},
                      {"overrides": {self.team: "B"}, "river_color": "invalid"}):
            self.assertFalse(restore_selection(self.ap, state))
            self.assertEqual(self.ap.active_overrides, {self.regular: "A"})
            self.assertEqual(self.ap.river_color_builder.color, "keep")

    def test_unavailable_legacy_items_stay_removable_but_cannot_be_enabled(self):
        from chameleon.models import SkinItem
        hero = "npc_dota_hero_arc_warden"
        key = f"hero::{hero}::ambient_effects"
        gone = "cat::weather::weather"
        self.db.items["Helper"] = SkinItem(19007, "Helper", used_by_hero=hero)
        self.db.filter_reasons["Helper"] = "hidden_ambient"
        self.db.catalog_aliases["Legacy B"] = "B"
        picks = {key: "Helper", gone: "Removed weather", self.team: "Legacy B"}
        file = self.root / "Old.json"
        original = json.dumps({"overrides": picks}).encode()
        file.write_bytes(original)
        summary, = json.loads(self.bridge.get_preset_summaries())
        self.assertEqual(summary["extra"], "Недоступно × 2")
        self.assertFalse(summary["error"])
        self.assertEqual([it["name"] for it in summary["items"]], ["B"])
        self.assertTrue(self.bridge.load_preset("Old"))
        self.assertEqual(self.ap.active_overrides, {**picks, self.team: "B"})
        self.assertFalse(self.ap.apply_hero_skin(hero, "Helper", "ambient_effects"))
        rows = json.loads(self.bridge.get_selected_items())
        self.assertFalse(rows[self.team]["unavailable"])
        for stale in (key, gone):
            self.assertTrue(rows[stale]["unavailable"])
            self.assertNotIn("item", rows[stale])
            self.bridge.set_override_enabled(stale, True)
            self.assertIn(stale, self.ap.disabled)
        self.assertTrue(self.bridge.save_preset("Copy"))
        self.assertTrue(self.bridge.load_preset("Copy"))
        self.assertEqual(self.ap.disabled, {key, gone})
        self.bridge.remove_override(key)
        self.bridge.remove_override(gone)
        self.assertEqual(self.ap.disabled, set())
        self.assertEqual(self.ap.active_overrides, {self.team: "B"})
        self.assertEqual(file.read_bytes(), original)
        stale_state = {"overrides": {key: "Helper"}}
        (self.root / "Stale.json").write_text(json.dumps(stale_state), encoding="utf-8")
        self.assertFalse(self.bridge.load_preset("Stale"))
        self.assertEqual(self.ap.active_overrides, {self.team: "B"})
        self.ap.config["last_state"] = stale_state
        self.assertTrue(self.ap.load_last_state())
        self.assertEqual(self.ap.disabled, {key})
        self.assertTrue(json.loads(self.bridge.get_selected_items())[key]["unavailable"])

    def test_content_cache_reuses_payload_and_respects_profile(self):
        self.db.categories["loadings"] = self.db.items
        with patch.object(self.bridge, "_item_to_dict", wraps=self.bridge._item_to_dict) as encode:
            first = self.bridge.get_category_items("loadings")
            self.assertEqual(json.loads(first)[0]["styles"], [{"id": 2, "name": "Custom"}])
            self.assertEqual(first, self.bridge.get_category_items("loadings"))
            self.assertEqual(encode.call_count, 2)
            self.bridge.config["icon_field"] = "preview"
            self.bridge.get_category_items("loadings")
            self.assertEqual(encode.call_count, 4)
            self.bridge.set_database(self.db)
            self.assertEqual(self.bridge._category_cache, {})


class ThumbnailTests(unittest.TestCase):
    def test_texture_path_generation_and_late_results(self):
        from chameleon import icons
        from dataclasses import replace
        with tempfile.TemporaryDirectory() as folder, patch.object(icons, "ICONS_DIR", Path(folder)):
            job = icons._Request(0, "test", "item_1", 128, "item", "Hat", "hat", "")
            other = replace(job, path="new_hat")
            newer = replace(job, source_id="updated")
            self.assertEqual(len({job.file, other.file, newer.file}), 3)
            worker = icons._Worker([])
            image = icons.QImage(128, 128, icons.QImage.Format.Format_ARGB32)
            image.fill(0xFFAABBCC)
            with patch.object(worker.source, "item_icon", return_value=icons._resize_png(image, 128)) as fetch:
                self.assertEqual(worker._read(job)[0], "vpk")
                self.assertEqual(worker._read(other)[0], "vpk")
                self.assertEqual(worker._read(newer)[0], "vpk")
                self.assertEqual(fetch.call_count, 3)
                worker.clear_queue(generation=1)
                self.assertEqual(icons._trim_icons(clear=True)[1], 3)
                worker._read(job)
                self.assertFalse(job.file.exists())

    def test_icon_disk_budget_and_age(self):
        from chameleon import icons
        with (tempfile.TemporaryDirectory() as folder, patch.object(icons, "ICONS_DIR", Path(folder)),
              patch.object(icons, "_DISK_LIMIT", 4)):
            old, keep, other = (Path(folder) / f for f in ("v9_first.png", "v10_recent.png", "user.png"))
            for path in (old, keep, other):
                path.write_bytes(b"123")
            os.utime(old, (10, 10))
            self.assertEqual(icons._trim_icons(), (3, 1))
            self.assertTrue(keep.exists())
            self.assertFalse(old.exists())
            self.assertEqual(icons._trim_icons(reserve=2), (0, 1))
            self.assertTrue(other.is_file())

    def test_worker_drops_last_payload_before_idle(self):
        import threading
        from chameleon import icons
        released = threading.Event()

        class Payload(bytes):
            def __del__(self):
                released.set()

        with tempfile.TemporaryDirectory() as folder, patch.object(icons, "ICONS_DIR", Path(folder)):
            worker = icons._Worker([])
            worker.start()
            try:
                worker.add(icons._Request(0, "test", "item_1", 128, "item", "Hat", "hat", "",
                                          mode="web", payload=Payload(524287)))
                self.assertTrue(released.wait(3))
            finally:
                worker.stop()
                self.assertTrue(worker.wait(2000))

    def test_thumbnail_disk_hit_and_bad_file_fallback(self):
        from chameleon import icons
        from chameleon.qt import QImage
        with tempfile.TemporaryDirectory() as folder, patch.object(icons, "ICONS_DIR", Path(folder)):
            job = icons._Request(0, "test", "item_1", 128, "item", "Hat", "hat", "")
            worker = icons._Worker([])
            image = QImage(512, 256, QImage.Format.Format_ARGB32)
            image.fill(0xFFAABBCC)
            job.file.write_bytes(b"partial image")
            with patch.object(worker.source, "item_icon", return_value=icons._resize_png(image, 512)) as fetch:
                src, data = worker._read(job)
                self.assertEqual(src, "vpk")
                self.assertEqual(QImage.fromData(base64.b64decode(data)).width(), 128)
                self.assertEqual(QImage.fromData(job.file.read_bytes()).width(), 256)
                self.assertEqual(worker._read(job)[0], "disk")
                self.assertEqual(fetch.call_count, 1)
            worker.add(job)
            self.assertEqual(worker.clear_queue({job.key}), {job.key})
            self.assertFalse(worker.queue)


@unittest.skipUnless(os.environ.get("CHAMELEON_TEST_DOTA"), "no local game requested")
class InstalledTests(unittest.TestCase):
    def test_poogie_migration_and_output(self):
        from chameleon.applier import SkinApplier
        from chameleon.bridge import ChameleonBridge
        from chameleon.database import SkinDatabase
        from chameleon.vpk_io import VPKReader
        db = SkinDatabase(Path(os.environ["CHAMELEON_TEST_DOTA"]))
        self.assertTrue(db.initialize())
        name = "Poogie - Memorial Stripes"
        self.assertIn(name, db.categories["pets"])
        self.assertNotIn(name, db.categories["emblems"])
        with tempfile.TemporaryDirectory() as folder:
            ap = SkinApplier(Path(folder), db, {"patch_signatures": False})
            hidden = next(it for it in db.items.values() if str(it.item_id) == "19007")
            hidden_key = "hero::npc_dota_hero_arc_warden::ambient_effects"
            ap.config["last_state"] = {"overrides": {"cat::emblems::wearable": name, hidden_key: hidden.name}}
            self.assertTrue(ap.load_last_state())
            self.assertEqual(ap.active_overrides, {"cat::pets::wearable": name, hidden_key: hidden.name})
            bridge = ChameleonBridge()
            bridge.applier, bridge.database = ap, db
            self.assertTrue(json.loads(bridge.get_selected_items())[hidden_key]["unavailable"])
            bridge.set_override_enabled(hidden_key, True)
            self.assertEqual(ap.disabled, {hidden_key})
            with (patch.object(ap.gameinfo, "inject_vpk", return_value=True),
                  patch.object(ap, "write_autoexec"),
                  patch.object(ap.cursors, "restore", return_value=0)):
                self.assertTrue(ap.commit())
            self.assertEqual(ap.last_report["overrides"][0]["targets"], [str(db.items[name].item_id)])
            self.assertEqual(len(ap.last_report["overrides"]), 1)
            raw = VPKReader(ap.pak_path).extract_to_bytes("scripts/items/items_game.txt")
            offset = raw.index(name.encode())
            picked = raw[offset:raw.index(b"\n\t\t}\n", offset)]
            self.assertIn(b'"pet_effigy"', picked)
            self.assertRegex(picked, rb'"baseitem"\s+"1"')
