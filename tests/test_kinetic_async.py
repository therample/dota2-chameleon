"""
Pins the rule "a hero click must never read the hero's multi-MB model on the window thread".

hero_kinetics -> _hero_model_modifiers is a multi-MB VPK extract plus a pure-Python parse
(GIL), so it must never run on the click itself, and nothing may walk all heroes' models
at start-up either.

Pinned:
  * get_hero_catalog / hero_kinetics(want_model=False) NEVER touch the model;
  * the bridge's kinetic worker reads ONE model per OPENED hero, off the window thread,
    deduplicated per session, and hands the complete list in via kineticsReady;
  * the applier's validation (kinetic_offered_for) still reads the model when it must - a
    pick is validated against the real data, never against a guess;
  * the window class has no start-up warm-up.
"""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_kinetic as tk                      # noqa: E402  (the fixture game: Sparrow's model carries the gems)
import test_pipeline as tp                     # noqa: E402
from chameleon.database import SkinDatabase    # noqa: E402

HERO = "npc_dota_hero_sparrow"                 # Sparrow's model carries twister + silent_ripper


def _fresh_game(sub: str) -> Path:
    """A fixture game plus a CLEAN cache home: the suite shares one CHAMELEON_HOME, and
    another test's kinetic_modifiers.json / database cache would otherwise ride along on the
    same-second mtime signature and preload exactly the answers this file pins the
    first-ever-click behavior of."""
    from chameleon import database as dbm
    for stale in ("items_game.txt", "npc_heroes.txt", "dota_english.txt", "dota_russian.txt",
                  "kinetic_modifiers.json", "items_game_snapshot.bin"):
        (dbm.CACHE_DIR / stale).unlink(missing_ok=True)
    dbm.DATA_FILE.unlink(missing_ok=True)
    return tk.build_game(str(Path(tempfile.mkdtemp()) / sub))


class InstantCatalogTest(unittest.TestCase):
    """The database side: the page's first answer reads no model."""

    def test_catalog_and_want_model_false_never_read_the_model(self):
        db = SkinDatabase(_fresh_game("instant"))
        self.assertTrue(db.initialize())
        reads = []

        def _spy(hero_name):
            reads.append(hero_name)
            return db._real_hero_model_modifiers(hero_name)

        db._real_hero_model_modifiers, real = db._hero_model_modifiers, db._hero_model_modifiers
        db._hero_model_modifiers = _spy
        try:
            cat = db.get_hero_catalog(HERO)
            self.assertEqual(reads, [], "get_hero_catalog must not read the hero model")
            self.assertIn("kinetics", cat)
            db.hero_kinetics(HERO, want_model=False)
            self.assertEqual(reads, [], "want_model=False must not read the hero model")
        finally:
            db._hero_model_modifiers = real

    def test_applier_validation_still_reads_the_model_when_needed(self):
        db = SkinDatabase(_fresh_game("applier"))
        self.assertTrue(db.initialize())
        reads = []

        def _spy(hero_name):
            reads.append(hero_name)
            return real(hero_name)

        real, db._hero_model_modifiers = db._hero_model_modifiers, _spy
        try:
            full = db.hero_kinetics(HERO)               # the default: the applier's path
            self.assertEqual(len(reads), 1, "the lazy read happened exactly once")
            db.kinetic_offered_for(HERO, full[0]["name"])
            self.assertEqual(len(reads), 1, "the second validation is served from the cache")
        finally:
            db._hero_model_modifiers = real

    def test_instant_kinetics_are_a_subset_of_the_full_answer(self):
        db = SkinDatabase(_fresh_game("subset"))
        self.assertTrue(db.initialize())
        instant = db.hero_kinetics(HERO, want_model=False)
        full = db.hero_kinetics(HERO)
        self.assertTrue({g["gem_key"] for g in instant} <= {g["gem_key"] for g in full},
                        "the instant answer may never invent gems the full answer would not offer")


class KineticWorkerTest(unittest.TestCase):
    """The bridge side: one background read per opened hero, delivered via kineticsReady."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_click_is_instant_and_kinetics_arrive_via_the_worker(self):
        from chameleon.bridge import ChameleonBridge

        db = SkinDatabase(_fresh_game("worker"))
        self.assertTrue(db.initialize())
        br = ChameleonBridge()
        br.set_database(db)

        reads = []

        def _spy(hero_name):
            reads.append((hero_name, threading.current_thread().name))
            return real(hero_name)

        real, db._hero_model_modifiers = db._hero_model_modifiers, _spy
        got = []
        try:
            t0 = time.perf_counter()
            answer = br.get_hero_catalog(HERO)          # what the page gets on the click
            click_ms = (time.perf_counter() - t0) * 1000
            self.assertLess(click_ms, 50, f"the click answered in {click_ms:.0f} ms - no model read on it")
            self.assertEqual(reads, [], "nothing was read on the window thread")

            br.kineticsReady.connect(lambda h, s: got.append((h, s)))
            deadline = time.time() + 15                 # the read is a real VPK extract: give it room
            while not got and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertTrue(got, "kineticsReady fired")
            hero, payload = got[0]
            self.assertEqual(hero, HERO)
            import json
            kins = json.loads(payload)
            self.assertTrue(kins, "Sparrow's model carries twister + silent_ripper")
            self.assertEqual(len(reads), 1, "exactly ONE read, done by the worker")
            self.assertNotIn("MainThread", reads[0][1], "the read ran on the worker thread")

            # the page's instant answer and the worker's answer tell the same story
            full = db.hero_kinetics(HERO)
            self.assertEqual({g["gem_key"] for g in kins}, {g["gem_key"] for g in full})
        finally:
            db._hero_model_modifiers = real

    def test_one_read_per_hero_per_session(self):
        from chameleon.bridge import ChameleonBridge

        db = SkinDatabase(_fresh_game("dedup"))
        self.assertTrue(db.initialize())
        br = ChameleonBridge()
        br.set_database(db)
        reads = []
        real = db._hero_model_modifiers

        def _spy(hero_name):
            reads.append(hero_name)
            return real(hero_name)

        db._hero_model_modifiers = _spy
        try:
            for _ in range(3):
                br.get_hero_catalog(HERO)              # the page is opened again and again
            deadline = time.time() + 15
            while len(reads) < 1 and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertEqual(len(reads), 1, "one model read serves every open of the hero")
        finally:
            db._hero_model_modifiers = real

    def test_no_startup_warmup_hammer(self):
        from chameleon.window import ChameleonWindow
        self.assertFalse(hasattr(ChameleonWindow, "_warm_kinetics"),
                         "the start-up warm-up that read ALL heroes' models is gone")


if __name__ == "__main__":
    unittest.main()
