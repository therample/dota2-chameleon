"""Regression tests for the arcana-as-the-hero's-own-look machinery (prismatic.py) and the
KV3 fixes it needed (detached numbers, RERL references).

The menu-background bug these pin: a node copied out of a block (the sourceLineColumn of a
layout panel) lost its numbers' bytes, the writer then wrote fewer lane entries than the walk
reads, and reading the patched layout back died with "kv3: a lane ran out" - which is why the
background fell back and the game showed the last match instead.
"""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cham_arcana_")
os.environ["CHAMELEON_HOME"] = str(Path(_TMP) / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chameleon.kv3bin import (KV3Error, Node, kv3_read, kv3_write, detached, resource_data,
                              resource_id, resource_references, set_resource_references, with_resource_references)
from chameleon import prismatic as P

FMT = bytes.fromhex("3902c94b8a3341c59977a76d3a32aa0d")


def s(v):
    n = Node("string", 6); n.s = v; return n


def o(m):
    n = Node("object", 9); n.members = list(m); return n


def a(items):
    n = Node("array", 8); n.items = list(items); return n


def i32(v):
    n = Node("number", 11); n.raw = struct.pack("<i", v); return n


class _Block:
    """The minimum kv3_write needs of a block."""
    def __init__(self, root, version=4):
        self.root = root
        self.version = version
        self.format = FMT


def roundtrip(root, version=4):
    """Write a tree, read it back, return the block (raises when the lanes do not add up)."""
    return kv3_read(kv3_write(_Block(root, version)))


class DetachedTest(unittest.TestCase):
    def test_numbers_take_their_bytes_along(self):
        root = o([("eType", s("PANEL")), ("name", s("P")),
                  ("sourceLineColumn", a([i32(3), i32(7), i32(11)]))])
        kv = roundtrip(root)
        line = kv.root.get("sourceLineColumn")
        # a number read from a block points into the block's buffers: detached must materialize
        copy = detached(line, kv)
        out = roundtrip(o([("eType", s("PANEL")), ("name", s("X")), ("sourceLineColumn", copy)]))
        self.assertEqual([P.num_of(out, x) for x in out.root.get("sourceLineColumn").items], [3.0, 7.0, 11.0])

    def test_without_the_block_the_bytes_are_lost_and_the_write_is_refused_by_the_reader(self):
        root = o([("sourceLineColumn", a([i32(3), i32(7)]))])
        kv = roundtrip(root)
        line = kv.root.get("sourceLineColumn")
        copy = detached(line)                    # no block: nothing to take the bytes from
        with self.assertRaises(KV3Error):
            roundtrip(o([("sourceLineColumn", copy)]))


class ModelActivityTest(unittest.TestCase):
    def _model(self, with_aseq=True):
        seqs = [
            o([("m_name", s("idle_01")), ("m_activityArray", a([o([("m_name", s("ACT_DOTA_IDLE"))]),
                                                                 o([("m_name", s("abysm"))])]))]),
            o([("m_name", s("idle_02")), ("m_activityArray", a([o([("m_name", s("ACT_DOTA_IDLE"))])]))]),
            o([("m_name", s("spawn_01")), ("m_activityArray", a([o([("m_name", s("ACT_DOTA_SPAWN"))]),
                                                                  o([("m_name", s("abysm"))])]))]),
        ]
        blocks = [(b"ASEQ", kv3_write(_Block(o([("m_localS1SeqDescArray", a(seqs))])))),
                  (b"RERL", struct.pack("<II", 8, 0))]
        out = bytearray(16 + 12 * len(blocks))
        pos = len(out)
        entries = []
        for name, b in blocks:
            pos = (pos + 15) & ~15
            entries.append((name, pos, len(b)))
            out += b"\x00" * (pos - len(out))
            out += b
            pos = len(out)
        struct.pack_into("<I", out, 0, len(out))
        struct.pack_into("<II", out, 8, 8, len(blocks))
        for i, (name, off, ln) in enumerate(entries):
            e = 16 + 12 * i
            out[e:e + 4] = name
            struct.pack_into("<II", out, e + 4, off - (e + 4), ln)
        return bytes(out)

    def test_as_model_frees_the_item_gated_animations(self):
        model = self._model()
        out = P.as_model(model, "abysm")
        # the ASEQ block was rewritten: read it back and check the modifier is gone
        from chameleon.kv3bin import resource_data
        kv = kv3_read(resource_data(out, "ASEQ"))
        acts = [[P._name_of(x) for x in seq.get("m_activityArray").items]
                for seq in kv.root.get("m_localS1SeqDescArray").items]
        self.assertEqual(acts, [["ACT_DOTA_IDLE"], [], ["ACT_DOTA_SPAWN"]])   # 'abysm' taken off,
        # and the plain sequence that duplicated the activity lost it (the gated ones own it now)
        self.assertNotIn("abysm", str(acts))

    def test_as_model_without_a_modifier_changes_nothing(self):
        model = self._model()
        self.assertEqual(P.as_model(model, None), model)
        self.assertEqual(P.as_model(model, ""), model)


class RerlTest(unittest.TestCase):
    def _particle(self):
        child = o([("m_ChildRef", s("particles/econ/items/x/ambient.vpcf"))])
        driver = o([("m_attachmentName", s("attach_hitloc")), ("m_iControlPoint", i32(0))])
        spread = o([("_class", s("C_OP_SetParentControlPointsToChildCP")),
                    ("m_nNumControlPoints", i32(1))])
        root = o([("m_Children", a([child])),
                  ("m_controlPointConfigurations", a([o([("m_drivers", a([driver]))])])),
                  ("m_PreEmissionOperators", a([spread]))])
        blocks = [(b"DATA", kv3_write(_Block(root))), (b"RERL", struct.pack("<II", 8, 0))]
        out = bytearray(16 + 12 * len(blocks))
        pos = len(out)
        entries = []
        for name, b in blocks:
            pos = (pos + 15) & ~15
            entries.append((name, pos, len(b)))
            out += b"\x00" * (pos - len(out))
            out += b
            pos = len(out)
        struct.pack_into("<I", out, 0, len(out))
        struct.pack_into("<II", out, 8, 8, len(blocks))
        for i, (name, off, ln) in enumerate(entries):
            e = 16 + 12 * i
            out[e:e + 4] = name
            struct.pack_into("<II", out, e + 4, off - (e + 4), ln)
        return bytes(out)

    def test_with_children_adds_the_child_and_names_it_in_rerl(self):
        out = P.with_children(self._particle(), [
            {"path": "particles/econ/items/x/body.vpcf", "attachment": "attach_hitloc"}])
        self.assertIn("particles/econ/items/x/body.vpcf", resource_references(out))
        from chameleon.kv3bin import resource_data
        kv = kv3_read(resource_data(out, "DATA"))
        kids = kv.root.get("m_Children").items
        self.assertEqual(len(kids), 2)
        self.assertEqual(kids[1].get("m_ChildRef").s, "particles/econ/items/x/body.vpcf")
        drivers = kv.root.get("m_controlPointConfigurations").items[0].get("m_drivers").items
        self.assertEqual(len(drivers), 2)                                  # point 1 bound for the child
        self.assertEqual(P.num_of(kv, drivers[1].get("m_iControlPoint")), 1.0)
        self.assertEqual(drivers[1].get("m_attachmentName").s, "attach_hitloc")
        spread = [x for x in kv.root.get("m_PreEmissionOperators").items
                  if x.get("_class") is not None and x.get("_class").s == "C_OP_SetParentControlPointsToChildCP"][0]
        self.assertEqual(P.num_of(kv, spread.get("m_nNumControlPoints")), 2.0)

    def test_resource_id_matches_the_valve_hash_shape(self):
        # a 64-bit id that is stable and depends on the whole path
        self.assertEqual(resource_id("materials/x.vmat"), resource_id("materials/x.vmat"))
        self.assertNotEqual(resource_id("materials/x.vmat"), resource_id("materials/y.vmat"))
        self.assertEqual(resource_id("a/b/c") >> 32, resource_id("a/b/c") >> 32)

    def test_references_round_trip(self):
        data = self._particle()
        out = with_resource_references(data, ["particles/new/one.vpcf"])
        self.assertEqual(resource_references(out), ["particles/new/one.vpcf"])
        out2 = with_resource_references(out, ["particles/new/one.vpcf"])     # once only
        self.assertEqual(resource_references(out2), ["particles/new/one.vpcf"])
        out3 = set_resource_references(data, ["a.vpcf", "b.vpcf"])
        self.assertEqual(resource_references(out3), ["a.vpcf", "b.vpcf"])


class RecolorSetBakeTest(unittest.TestCase):
    def test_bake_all_forces_the_bake_flag(self):
        """build_arcana bakes every file (a default hero has no gem): the tint's result is written
        into the particle's own colours instead of only rescaling the gem's range."""
        from chameleon.deps import BaseIndex

        def tinted_particle(base_color, lo, hi):
            op = o([("_class", s("C_INIT_RemapCPtoVector")),
                    ("m_nCPInput", i32(15)), ("m_nFieldOutput", i32(6)),
                    ("m_nSetMethod", s("PARTICLE_SET_SCALE_INITIAL_VALUE")),
                    ("m_vOutputMin", a([i32(lo[0]), i32(lo[1]), i32(lo[2])])),
                    ("m_vOutputMax", a([i32(hi[0]), i32(hi[1]), i32(hi[2])]))])
            body = o([("m_ConstantColor", a([i32(base_color[0]), i32(base_color[1]), i32(base_color[2]), i32(255)])),
                      ("m_Initializers", a([op]))])
            blocks = [(b"DATA", kv3_write(_Block(body)))]
            out = bytearray(16 + 12 * len(blocks))
            pos = len(out)
            entries = []
            for name, b in blocks:
                pos = (pos + 15) & ~15
                entries.append((name, pos, len(b)))
                out += b"\x00" * (pos - len(out))
                out += b
                pos = len(out)
            struct.pack_into("<I", out, 0, len(out))
            struct.pack_into("<II", out, 8, 8, len(blocks))
            for i, (name, off, ln) in enumerate(entries):
                e = 16 + 12 * i
                out[e:e + 4] = name
                struct.pack_into("<II", out, e + 4, off - (e + 4), ln)
            return bytes(out)

        class R:
            name = "fake"
            files = {"particles/econ/items/terrorblade/terrorblade_horns_arcana/glow.vpcf_c":
                         tinted_particle((90, 40, 40), (0, 0, 0), (255, 60, 40))}

            def extract_to_bytes(self, p):
                return self.files[p]

        files, failed, changed = P.recolor_set(BaseIndex([R()]), "terrorblade-arcana", (10, 200, 60), bake_all=True)
        self.assertTrue(files, failed)
        kv = kv3_read(resource_data(files["particles/econ/items/terrorblade/terrorblade_horns_arcana/glow.vpcf_c"],
                                    "DATA", 0))
        rgb = [P.num_of(kv, x) for x in kv.root.get("m_ConstantColor").items[:3]]
        # the chosen colour, in the range the tint would have made of it (green-heavy here)
        self.assertGreater(rgb[1], rgb[0])
        self.assertGreater(rgb[1], rgb[2])
        # and the gem's range was rescaled to the chosen colour too (retarget)
        op = kv.root.get("m_Initializers").items[0]
        hi = [P.num_of(kv, x) for x in op.get("m_vOutputMax").items]
        self.assertGreater(hi[1], hi[0])


class BuildArcanaTest(unittest.TestCase):
    """The whole arcana-as-the-hero's-own-look build: models under the hero's own names (their
    item-gated animations set free), the ambient particle from the arcana with its own hung on it,
    the _alt1 portraits under the plain names, and the arcana's version of another item's particle."""

    def _resource(self, blocks):
        out = bytearray(16 + 12 * len(blocks))
        pos = len(out)
        entries = []
        for name, b in blocks:
            pos = (pos + 15) & ~15
            entries.append((name, pos, len(b)))
            out += b"\x00" * (pos - len(out))
            out += b
            pos = len(out)
        struct.pack_into("<I", out, 0, len(out))
        struct.pack_into("<II", out, 8, 8, len(blocks))
        for i, (name, off, ln) in enumerate(entries):
            e = 16 + 12 * i
            out[e:e + 4] = name
            struct.pack_into("<II", out, e + 4, off - (e + 4), ln)
        return bytes(out)

    def _arcana_model(self):
        seqs = [o([("m_name", s("idle_01")),
                   ("m_activityArray", a([o([("m_name", s("ACT_DOTA_IDLE"))]), o([("m_name", s("abysm"))])]))]),
                o([("m_name", s("idle_02")), ("m_activityArray", a([o([("m_name", s("ACT_DOTA_IDLE"))])]))])]
        return self._resource([(b"ASEQ", kv3_write(_Block(o([("m_localS1SeqDescArray", a(seqs))]))))])

    def _host_particle(self):
        child = o([("m_ChildRef", s("particles/econ/items/terrorblade/terrorblade_horns_arcana/first.vpcf"))])
        driver = o([("m_attachmentName", s("attach_hitloc")), ("m_iControlPoint", i32(0))])
        spread = o([("_class", s("C_OP_SetParentControlPointsToChildCP")), ("m_nNumControlPoints", i32(1))])
        root = o([("m_Children", a([child])),
                  ("m_controlPointConfigurations", a([o([("m_drivers", a([driver]))])])),
                  ("m_PreEmissionOperators", a([spread]))])
        return self._resource([(b"DATA", kv3_write(_Block(root))),
                               (b"RERL", struct.pack("<II", 8, 0))])

    def _tinted(self):
        op = o([("_class", s("C_INIT_RemapCPtoVector")), ("m_nCPInput", i32(15)), ("m_nFieldOutput", i32(6)),
                ("m_nSetMethod", s("PARTICLE_SET_SCALE_INITIAL_VALUE")),
                ("m_vOutputMin", a([i32(0), i32(0), i32(0)])),
                ("m_vOutputMax", a([i32(255), i32(60), i32(40)]))])
        body = o([("m_ConstantColor", a([i32(120), i32(60), i32(50), i32(255)])),
                  ("m_Initializers", a([op]))])
        return self._resource([(b"DATA", kv3_write(_Block(body)))])

    def test_build_arcana_puts_the_whole_look_under_the_heros_own_names(self):
        from chameleon.deps import BaseIndex

        files = {
            "models/heroes/terrorblade/terrorblade_arcana.vmdl_c": self._arcana_model(),
            "models/heroes/terrorblade/horns_arcana.vmdl_c": b"HORNS",
            "particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_eyes_arcana_horns.vpcf_c":
                self._host_particle(),
            "particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_body_arcana_horns.vpcf_c":
                self._tinted(),
            "particles/econ/items/terrorblade/dreadhunt/dreadhunt_arcana_head_ambient.vpcf_c": self._tinted(),
            "panorama/images/heroes/terrorblade/terrorblade_alt1.vtex_c": b"ALT1_PORTRAIT",
            "panorama/images/heroes/terrorblade/terrorblade.vtex_c": b"PLAIN_PORTRAIT",
        }

        class R:
            name = "fake"
            files = {}

            def extract_to_bytes(self, p):
                return self.files[p]

        R.files = dict(files)
        out, failed, changed = P.build_arcana(BaseIndex([R()]), "terrorblade-arcana", (10, 200, 60))
        self.assertFalse(failed, failed)
        # the arcana's models under the hero's own names, animations freed of the item gate
        self.assertIn("models/heroes/terrorblade/terrorblade.vmdl_c", out)
        self.assertIn("models/heroes/terrorblade/horns.vmdl_c", out)
        self.assertEqual(out["models/heroes/terrorblade/horns.vmdl_c"], b"HORNS")
        aseq = kv3_read(resource_data(out["models/heroes/terrorblade/terrorblade.vmdl_c"], "ASEQ", 0))
        self.assertNotIn("abysm", str([[P._name_of(x) for x in s.get("m_activityArray").items]
                                       for s in aseq.root.get("m_localS1SeqDescArray").items]))
        # the ambient particle comes from the arcana, with the arcana's body particle as a child
        host = out["particles/units/heroes/hero_terrorblade/terrorblade_ambient_eyes.vpcf_c"]
        self.assertIn("particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_body_arcana_horns.vpcf",
                      resource_references(host))
        # everything is baked in the chosen colour: green-dominant, not the arcana's red
        body = out["particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_body_arcana_horns.vpcf_c"]
        kv = kv3_read(resource_data(body, "DATA", 0))
        rgb = [P.num_of(kv, x) for x in kv.root.get("m_ConstantColor").items[:3]]
        self.assertGreater(rgb[1], rgb[0])
        self.assertGreater(rgb[1], rgb[2])
        # the arcana's version of another item's particle lands under that item's path
        self.assertIn("particles/econ/items/terrorblade/dreadhunt/dreadhunt_head_ambient.vpcf_c", out)
        # the _alt1 portrait goes under the plain one's name
        self.assertEqual(out["panorama/images/heroes/terrorblade/terrorblade.vtex_c"], b"ALT1_PORTRAIT")


if __name__ == "__main__":
    unittest.main()
