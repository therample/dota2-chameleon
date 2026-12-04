"""16.0: a start with a saved database must not parse items_game again, and the saved data must equal a fresh read."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pipeline as tp                      # noqa: E402  (fixtures: a fake Dota install)
from chameleon import database as dbm           # noqa: E402
from chameleon.database import SkinDatabase     # noqa: E402


class StartupCacheTest(unittest.TestCase):
    def test_saved_database_gives_the_same_tables_without_parsing_items_game(self):
        game = tp.build_fake_dota(Path(tempfile.mkdtemp()))
        dbm.DATA_FILE.unlink(missing_ok=True)
        fresh = SkinDatabase(game)
        self.assertTrue(fresh.initialize())
        self.assertTrue(dbm.DATA_FILE.exists())
        self.assertFalse(dbm.DATA_FILE.with_suffix(".tmp").exists(), "the cache is written atomically")
        self.assertTrue(fresh.slot_resolver.hero_slots, "the fake game has hero slots")

        cached = SkinDatabase(game)
        self.assertTrue(cached.initialize())
        self.assertEqual(cached.slot_resolver.hero_slots, fresh.slot_resolver.hero_slots)
        self.assertEqual(set(cached.items), set(fresh.items))
        self.assertEqual(sorted(cached.kinetic_registry or {}), sorted(fresh.kinetic_registry or {}))
        self.assertIsNone(cached._items_game_data, "items_game was not parsed again on the cached start")
        self.assertEqual({c: sorted(v) for c, v in cached.categories.items()}, {c: sorted(v) for c, v in fresh.categories.items()})

    def test_a_broken_cache_is_ignored_not_fatal(self):
        game = tp.build_fake_dota(Path(tempfile.mkdtemp()))
        db = SkinDatabase(game)
        self.assertTrue(db.initialize())
        dbm.DATA_FILE.write_text("{ not json", encoding="utf-8")
        again = SkinDatabase(game)
        self.assertTrue(again.initialize(), "a damaged cache falls back to a fresh read")
        self.assertEqual(set(again.items), set(db.items))


if __name__ == "__main__":
    unittest.main()
