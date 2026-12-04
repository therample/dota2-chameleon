"""Regression tests for the binary-KV3 reader/writer (the lane fix).

A number's bytes sit in the lane its WIDTH picks (1/2/4/8) of the value's buffer - the reader used
to index the lane list itself, so ANY number inside an object or array crashed the read with a
TypeError (not KV3Error), which escaped every handler and killed the announcer script merge, the
prismatic recolour and the menu-layout patching at once. These tests pin the fix.
"""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cham_kv3_")
os.environ["CHAMELEON_HOME"] = str(Path(_TMP) / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from chameleon.kv3bin import KV3Block, KV3Error, Node, kv3_read, kv3_write, num_of, resource_data

FMT = bytes.fromhex("3902c94b8a3341c59977a76d3a32aa0d")


def s(v):
    n = Node("string", 6); n.s = v; return n


def o(m):
    n = Node("object", 9); n.members = list(m); return n


def a(items):
    n = Node("array", 8); n.items = list(items); return n


def i8(v):
    n = Node("number", 22); n.raw = struct.pack("<b", v); return n


def i16(v):
    n = Node("number", 20); n.raw = struct.pack("<h", v); return n


def i32(v):
    n = Node("number", 11); n.raw = struct.pack("<i", v); return n


def i64(v):
    n = Node("number", 3); n.raw = struct.pack("<q", v); return n


def f32(v):
    n = Node("number", 19); n.raw = struct.pack("<f", v); return n


def f64(v):
    n = Node("number", 5); n.raw = struct.pack("<d", v); return n


def boolean(v):
    n = Node("other", 2); n.value = 1 if v else 0; return n


def block(root):
    return KV3Block(version=4, fmt=FMT, buffers=[], strings=[], root=root, blobs=[],
                    head=b"", method=0, fields={}, blob_part=b"", tail=b"", inline=[], originals=[])


class LaneTest(unittest.TestCase):
    def test_every_number_width_reads_back_inside_objects_and_arrays(self):
        root = o([
            ("m_nCPInput", i32(15)), ("m_flVolume", f32(0.95)), ("m_bFlag", boolean(True)),
            ("m_h", i64(-123456789)), ("m_d", f64(2.5e-9)),
            ("m_i8", i8(-7)), ("m_i16", i16(3000)),
            ("m_vMax", a([i32(255), i32(60), i32(40)])),
            ("nested", o([("deep", f32(-2.5)), ("flag", boolean(False))])),
        ])
        back = kv3_read(kv3_write(block(root)))
        got = dict(back.root.members)
        self.assertEqual(num_of(back, got["m_nCPInput"]), 15)
        self.assertAlmostEqual(num_of(back, got["m_flVolume"]), 0.95, places=6)
        self.assertEqual(got["m_bFlag"].value, 1)
        self.assertEqual(num_of(back, got["m_h"]), -123456789)
        self.assertAlmostEqual(num_of(back, got["m_d"]), 2.5e-9, places=15)
        self.assertEqual(num_of(back, got["m_i8"]), -7)
        self.assertEqual(num_of(back, got["m_i16"]), 3000)
        self.assertEqual([num_of(back, x) for x in got["m_vMax"].items], [255, 60, 40])
        nested = dict(got["nested"].members)
        self.assertAlmostEqual(num_of(back, nested["deep"]), -2.5, places=6)
        self.assertEqual(nested["flag"].value, 0)

    def test_cells_can_be_rewritten_and_survive_a_reencode(self):
        root = o([("m_vMax", a([i32(255), i32(60), i32(40)])), ("m_flVolume", f32(1.0))])
        kv = kv3_read(kv3_write(block(root)))
        got = dict(kv.root.members)
        kv.write_cell(got["m_vMax"].items[0].cell, 80)        # an int cell takes a fraction: it is truncated
        kv.write_cell(got["m_flVolume"].cell, 0.5)
        back = kv3_read(kv3_write(kv))
        g2 = dict(back.root.members)
        self.assertEqual([num_of(back, x) for x in g2["m_vMax"].items], [80, 60, 40])
        self.assertAlmostEqual(num_of(back, g2["m_flVolume"]), 0.5, places=6)

    def test_a_fraction_is_truncated_into_an_int_cell_not_refused(self):
        root = o([("m_v", a([i32(100), i32(100), i32(100)]))])
        kv = kv3_read(kv3_write(block(root)))
        got = dict(kv.root.members)
        kv.write_cell(got["m_v"].items[0].cell, 37.647)       # d2mm's write_cell truncates in range
        self.assertEqual(num_of(kv, got["m_v"].items[0]), 37)
        with self.assertRaises(KV3Error):
            kv.write_cell(got["m_v"].items[0].cell, 99999999999)

    def test_vsndevts_like_scripts_round_trip_with_durations(self):
        events = {
            "announcer_announcer_welcome_01": o([("type", s("dota_announcer")),
                                                 ("volume", f32(1.0)),
                                                 ("vsnd_files", a([s("sounds/vo/announcer/announcer_welcome_01.vsnd")])),
                                                 ("vsnd_duration", f32(1.9))]),
        }
        kv = kv3_read(kv3_write(block(o(events.items()))))
        ev = dict(kv.root.members)["announcer_announcer_welcome_01"]
        m = dict(ev.members)
        self.assertAlmostEqual(num_of(kv, m["vsnd_duration"]), 1.9, places=6)
        self.assertEqual(m["vsnd_files"].items[0].s, "sounds/vo/announcer/announcer_welcome_01.vsnd")


if __name__ == "__main__":
    unittest.main()
