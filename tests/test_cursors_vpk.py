"""Regression tests for the cursor work:

  * a pack whose folder is NOT on disk (a verify or an update can leave it packed-only) is read
    from the game's own VPKs and installs all the same - pictures AND its own cursor.res;
  * the pack Dota itself keeps live (the one EQUIPPED in the game, whose own .bmp bytes sit over
    the stock files) is recognised, and installing another pack over it returns the warning that
    says why the chosen one would not show.
"""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# the suite shares one CHAMELEON_HOME, bound by the first importer: keep it that way (importing
# test_pipeline re-binds nothing new). The cursor BACKUP folder is module-global in
# chameleon.cursors - each test below points it at a fresh private dir and puts the shared one
# back, so the pipeline tests' stock backups are never ours.
import test_pipeline  # noqa: E402  (sets the shared home, binds chameleon.common)
import chameleon.cursors as _cursors  # noqa: E402

ROOT = Path(tempfile.mkdtemp(prefix="curgame_"))

from chameleon.cursors import CursorPackInstaller, rgba_from_bmp, parse_res  # noqa: E402


def bmp(w, h, r, g, b):
    """A 32-bit BGRA bottom-up BMP like Valve's own cursor pictures."""
    stride = w * 4
    px = bytearray()
    for y in range(h - 1, -1, -1):
        for x in range(w):
            edge = (x < 2 or y < 2 or x >= w - 2 or y >= h - 2)
            px += bytes((b, g, r, 255 if edge else 0))
    image = len(px)
    out = b"BM" + struct.pack("<IHHI", 54 + image, 0, 0, 54)
    out += struct.pack("<Iiihhiiiiii", 40, w, h, 1, 32, 0, image, 2835, 2835, 0, 0)
    return out + px


class FakeReader:
    """Stands in for a VPKReader: full paths -> bytes."""
    name = "fake"

    def __init__(self, files):
        self.files = dict(files)

    def extract_to_bytes(self, p):
        return self.files[p]


def build_game():
    live = ROOT / "game" / "dota" / "resource" / "cursor"
    (live / "valve").mkdir(parents=True, exist_ok=True)
    for name in ("cursor_default", "cursor_buy"):
        (live / f"{name}.ani").write_bytes(b"stub")
        (live / f"{name}.bmp").write_bytes(bmp(32, 32, 200, 200, 200))
        for i, size in enumerate((32, 48, 72, 96)):
            (live / f"{name}_vsz{i}.bmp").write_bytes(bmp(size, size, 200, 200, 200))
    (live / "cursor.res").write_text(
        '"resource/cursor/cursor.res"\n{\n\tcursor_default\n\t{\n\t\t"hotx"\t\t"0"\n\t\t"hoty"\t\t"0"\n\t}\n}\n',
        encoding="utf-8")
    return live


def vpk_reader():
    """A pack that exists ONLY inside the game's packed files (no loose folder on disk)."""
    res = ('"resource/cursor/cursor.res"\n{\n\tcursor_default\n\t{\n\t\t"hotx"\t\t"3"\n\t\t"hoty"\t\t"4"\n\t}\n}\n')
    return FakeReader({
        "resource/cursor/valve/ti6/cursor_default.bmp": bmp(32, 32, 255, 80, 40),
        "resource/cursor/valve/ti6/cursor_buy.bmp": bmp(32, 32, 255, 80, 40),
        "resource/cursor/valve/ti6/cursor.res": res.encode("utf-8"),
    })


class VpkPackTest(unittest.TestCase):
    def setUp(self):
        self._shared_backup = _cursors.BACKUP_DIR
        _cursors.BACKUP_DIR = Path(tempfile.mkdtemp(prefix="curback_"))  # ours alone, for this test
        self.live = build_game()
        self.inst = CursorPackInstaller(ROOT, readers=[vpk_reader()])

    def tearDown(self):
        _cursors.BACKUP_DIR = self._shared_backup

    def test_a_packed_only_pack_installs_from_the_games_own_files(self):
        self.assertEqual(self.inst.pack_folders(), ["valve/ti6"],
                         "the pack must be listed even with no folder on disk")
        n, why, warn = self.inst.install("valve/ti6")
        self.assertEqual(why, "", why)
        self.assertEqual(warn, "", warn)
        self.assertGreater(n, 0)
        # the pack's picture is written over the stock sizes
        got = rgba_from_bmp((self.live / "cursor_default_vsz3.bmp").read_bytes())
        r, g, b, _a = got[2][95][0]
        self.assertEqual((r, g, b), (255, 80, 40))
        # its own cursor.res (from the VPK) set the hotspots, scaled per size
        res = parse_res((self.live / "cursor.res").read_text(encoding="utf-8"))
        self.assertEqual(res.get("cursor_default"), (3, 4))
        self.assertEqual(res.get("cursor_default_vsz3"), (9, 12))

    def test_the_pack_dota_keeps_live_is_recognised_from_the_packed_bytes(self):
        self.inst.install("valve/ti6")
        self.inst.restore()                                # ours off: the stock back, state clear
        # the game itself put the equipped pack's own bytes over the stock files
        reader = vpk_reader()
        for stem in ("cursor_default", "cursor_buy"):
            (self.live / f"{stem}.bmp").write_bytes(reader.extract_to_bytes(f"resource/cursor/valve/ti6/{stem}.bmp"))
        self.assertEqual(self.inst.live_pack(), "valve/ti6")
        # what the UI asks for says which pack is live right now, and none is ours yet
        state = self.inst.packs_state()
        self.assertEqual(state["live"], "valve/ti6")
        self.assertEqual(state["installed"], "")
        # a second pack installed over it: the warning names the equipped one
        with_loose = FakeReader({
            "resource/cursor/valve/other/cursor_default.bmp": bmp(32, 32, 10, 200, 30),
            "resource/cursor/valve/other/cursor_buy.bmp": bmp(32, 32, 10, 200, 30),
        })
        self.inst.readers.append(with_loose)
        n, why, warn = self.inst.install("valve/other")
        self.assertGreater(n, 0)
        self.assertEqual(why, "", why)
        self.assertIn("valve/ti6", warn)
        self.assertIn("Unequip", warn)
        self.assertEqual(self.inst.packs_state()["installed"], "valve/other")


if __name__ == "__main__":
    unittest.main()
