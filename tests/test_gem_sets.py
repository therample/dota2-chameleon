"""Regression tests for the gem work: a prismatic colour must reach EVERY cosmetic of the
hero that changes colour with the gem (the arcana's own set AND the hero's other gem-coloured
items - Span of Sorrow, Scythes of Sorrow), one walk over the game's files serving every set,
a file under two sets taking the closer one, and the arcana's demon form (d2mm's "forms") hung
only when its item is among the picks.
"""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="cham_gems_")
os.environ["CHAMELEON_HOME"] = str(Path(_TMP) / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chameleon.kv3bin import Node, kv3_read, kv3_write, resource_data, resource_references
from chameleon import prismatic as P
from chameleon.deps import BaseIndex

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
    def __init__(self, root, version=4):
        self.root = root
        self.version = version
        self.format = FMT


def resource(blocks):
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


def tinted(base=(120, 60, 50), lo=(0, 0, 0), hi=(255, 60, 40)):
    """A particle that takes its colour from control point 15 (where the game puts a gem's colour)."""
    op = o([("_class", s("C_INIT_RemapCPtoVector")), ("m_nCPInput", i32(15)), ("m_nFieldOutput", i32(6)),
            ("m_nSetMethod", s("PARTICLE_SET_SCALE_INITIAL_VALUE")),
            ("m_vOutputMin", a([i32(lo[0]), i32(lo[1]), i32(lo[2])])),
            ("m_vOutputMax", a([i32(hi[0]), i32(hi[1]), i32(hi[2])]))])
    body = o([("m_ConstantColor", a([i32(base[0]), i32(base[1]), i32(base[2]), i32(255)])),
              ("m_Initializers", a([op]))])
    return resource([(b"DATA", kv3_write(_Block(body)))])


def plain_host(child="particles/econ/items/terrorblade/some/first.vpcf", attachment="attach_eye"):
    """A particle with a first child and a driver bound to an attachment, but no spread operator:
    the shape with_child_at can hang one more child on."""
    kid = o([("m_ChildRef", s(child))])
    driver = o([("m_attachmentName", s(attachment)), ("m_iControlPoint", i32(0))])
    root = o([("m_Children", a([kid])),
              ("m_controlPointConfigurations", a([o([("m_drivers", a([driver]))])]))])
    return resource([(b"DATA", kv3_write(_Block(root))),
                     (b"RERL", struct.pack("<II", 8, 0))])


def spread_host(child="particles/econ/items/terrorblade/terrorblade_horns_arcana/body.vpcf"):
    """A particle that already hands its children control points one by one (a spread operator
    whose count matches its drivers): the shape with_children can copy its first child."""
    kid = o([("m_ChildRef", s(child))])
    driver = o([("m_attachmentName", s("attach_hitloc")), ("m_iControlPoint", i32(0))])
    spread = o([("_class", s("C_OP_SetParentControlPointsToChildCP")), ("m_nNumControlPoints", i32(1))])
    root = o([("m_Children", a([kid])),
              ("m_controlPointConfigurations", a([o([("m_drivers", a([driver]))])])),
              ("m_PreEmissionOperators", a([spread]))])
    return resource([(b"DATA", kv3_write(_Block(root))),
                     (b"RERL", struct.pack("<II", 8, 0))])


class Reader:
    name = "fake"

    def __init__(self, files):
        self.files = dict(files)

    def extract_to_bytes(self, p):
        return self.files[p]


class HeroSetsTest(unittest.TestCase):
    def test_every_set_of_the_hero_the_arcana_first(self):
        self.assertEqual(P.hero_sets("terrorblade"),
                         ["terrorblade-arcana", "terrorblade-span", "terrorblade-scythes"])
        self.assertEqual(P.hero_sets("techies"), ["techies-arcana"])
        self.assertEqual(P.hero_sets("razor"), [])   # colouring only where a gem really tints - TB and Techies
        self.assertEqual(P.hero_sets("crystal_maiden"), [])
        self.assertEqual(P.hero_sets(""), [])


class MultiSetRecolorTest(unittest.TestCase):
    """One walk, every set: the arcana's own folder, another item's own folder (which also sits
    under the arcana's shared prefix - the item's own set must win), and a shared ability."""

    def test_one_walk_colours_every_set_the_closer_one_wins(self):
        files = {
            # the arcana's OWN particle: retargeted to the chosen colour, its own colour kept
            "particles/econ/items/terrorblade/terrorblade_horns_arcana/glow.vpcf_c": tinted(),
            # Span of Sorrow's OWN particle (also under the arcana's shared prefix): baked
            "particles/econ/items/terrorblade/terrorblade_back_ti8/span.vpcf_c": tinted(),
            # a shared ability of the hero: baked (the game hands the gem to Sunder, not to it)
            "particles/units/heroes/hero_terrorblade/sunder.vpcf_c": tinted(),
            "particles/econ/items/techies/techies_arcana/mine.vpcf_c": tinted(),
        }
        out, failed, changed = P.recolor_sets(BaseIndex([Reader(files)]),
                                              P.hero_sets("terrorblade"), (10, 200, 60))
        self.assertFalse(failed, failed)
        # every set's files are there in one result
        for p in files:
            if "techies" in p:
                continue
            self.assertIn(p, out, p)
        # the techies file of ANOTHER hero's set is not touched
        self.assertNotIn("particles/econ/items/techies/techies_arcana/mine.vpcf_c", out)

        # the arcana's own: the gem's range rescaled to the chosen colour (green-dominant)
        kv = kv3_read(resource_data(out["particles/econ/items/terrorblade/terrorblade_horns_arcana/glow.vpcf_c"], "DATA", 0))
        hi = [P.num_of(kv, x) for x in kv.root.get("m_Initializers").items[0].get("m_vOutputMax").items]
        self.assertGreater(hi[1], hi[0])
        self.assertGreater(hi[1], hi[2])
        # ...and its own written colour was left alone (no bake for the arcana's own files)
        rgb = [P.num_of(kv, x) for x in kv.root.get("m_ConstantColor").items[:3]]
        self.assertEqual(rgb, [120, 60, 50])

        # the span's OWN file beat the arcana's shared prefix: BAKED in the chosen colour
        kv = kv3_read(resource_data(out["particles/econ/items/terrorblade/terrorblade_back_ti8/span.vpcf_c"], "DATA", 0))
        rgb = [P.num_of(kv, x) for x in kv.root.get("m_ConstantColor").items[:3]]
        self.assertGreater(rgb[1], rgb[0])
        self.assertGreater(rgb[1], rgb[2])

        # the shared ability was baked too
        kv = kv3_read(resource_data(out["particles/units/heroes/hero_terrorblade/sunder.vpcf_c"], "DATA", 0))
        rgb = [P.num_of(kv, x) for x in kv.root.get("m_ConstantColor").items[:3]]
        self.assertGreater(rgb[1], rgb[0])

    def test_the_single_set_call_still_works(self):
        files = {"particles/econ/items/terrorblade/terrorblade_back_ti8/span.vpcf_c": tinted()}
        out, failed, changed = P.recolor_set(BaseIndex([Reader(files)]), "terrorblade-span", (10, 200, 60))
        self.assertFalse(failed, failed)
        self.assertIn("particles/econ/items/terrorblade/terrorblade_back_ti8/span.vpcf_c", out)


class RecolorPathsTest(unittest.TestCase):
    """The files an item's own pick packs must follow the hero's chosen colour: recolor_paths
    presses the colour into particles (and materials) already in hand, the same way the set
    walk would - this is what makes an equipped cosmetic inherit the gem instead of keeping
    its shipped colour on top of the recoloured hero (the Terrorblade / Techies case)."""

    def test_a_packed_item_particle_takes_the_hero_colour(self):
        files = {
            # the arcana's own particle as an item pick would pack it (its swap target path)
            "particles/econ/items/terrorblade/terrorblade_horns_arcana/glow.vpcf_c": tinted(),
            # another item's particle under the arcana's SHARED prefix
            "particles/econ/items/terrorblade/some_back/glow.vpcf_c": tinted(),
            # the hero's own ability particle
            "particles/units/heroes/hero_terrorblade/sunder.vpcf_c": tinted(),
            # another hero's file: never touched
            "particles/econ/items/techies/techies_arcana/mine.vpcf_c": tinted(),
        }
        n = P.recolor_paths(files, P.hero_sets("terrorblade"), (10, 200, 60))
        self.assertGreaterEqual(n, 3)
        for p in list(files)[:3]:
            kv = kv3_read(resource_data(files[p], "DATA", 0))
            hi = [P.num_of(kv, x) for x in kv.root.get("m_Initializers").items[0].get("m_vOutputMax").items]
            self.assertGreater(hi[1], hi[0], f"{p} must be green-dominant")
        # the other hero's file is untouched (its colour is still the tint's base)
        kv = kv3_read(resource_data(files["particles/econ/items/techies/techies_arcana/mine.vpcf_c"], "DATA", 0))
        rgb = [P.num_of(kv, x) for x in kv.root.get("m_ConstantColor").items[:3]]
        self.assertEqual(rgb, [120, 60, 50])

    def test_files_outside_every_set_and_unparsable_files_are_left_alone(self):
        junk = {"particles/econ/items/faceless_void/x.vpcf_c": b"not a particle at all"}
        before = dict(junk)
        self.assertEqual(P.recolor_paths(junk, P.hero_sets("terrorblade"), (1, 2, 3)), 0)
        self.assertEqual(junk, before)
        other = {"materials/models/items/techies/bigshot/cart.vmat_c": b"\x00" * 40}
        self.assertEqual(P.recolor_paths(other, P.hero_sets("crystal_maiden"), (1, 2, 3)), 0)
        self.assertEqual(P.recolor_paths({}, P.hero_sets("terrorblade"), (1, 2, 3)), 0)
        self.assertEqual(P.recolor_paths({"a.vpcf_c": b"x"}, ["no-such-set"], (1, 2, 3)), 0)


def arcana_model():
    """A model whose idle sequence needs the 'abysm' modifier: as_model frees it."""
    seqs = [o([("m_name", s("idle_01")),
               ("m_activityArray", a([o([("m_name", s("ACT_DOTA_IDLE"))]), o([("m_name", s("abysm"))])]))]),
            o([("m_name", s("idle_02")), ("m_activityArray", a([o([("m_name", s("ACT_DOTA_IDLE"))])]))])]
    return resource([(b"ASEQ", kv3_write(_Block(o([("m_localS1SeqDescArray", a(seqs))]))))])


class FormsTest(unittest.TestCase):
    """d2mm's "forms": the metamorphosis host carries the Dreadhunt demon-form ambient, hung on
    the eye attachment and recoloured, but only when that item is among the picks."""

    META = "particles/units/heroes/hero_terrorblade/terrorblade_metamorphosis.vpcf_c"
    DEMON = "particles/econ/items/terrorblade/dreadhunt/dreadhunt_demon_ambient.vpcf_c"

    def _build(self, item_ids):
        files = {
            "models/heroes/terrorblade/terrorblade_arcana.vmdl_c": arcana_model(),
            "models/heroes/terrorblade/horns_arcana.vmdl_c": arcana_model(),
            "particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_eyes_arcana_horns.vpcf_c":
                spread_host(),
            "particles/econ/items/terrorblade/terrorblade_horns_arcana/terrorblade_ambient_body_arcana_horns.vpcf_c":
                tinted(),
            self.META: plain_host(),
            self.DEMON: tinted(),
        }
        return P.build_arcana(BaseIndex([Reader(files)]), "terrorblade-arcana", (10, 200, 60), item_ids)

    def test_the_demon_form_is_hung_only_when_the_item_is_picked(self):
        out, failed, _ = self._build({"31410"})
        self.assertFalse(failed, failed)
        host = out[self.META]
        self.assertIn("particles/econ/items/terrorblade/dreadhunt/dreadhunt_demon_ambient.vpcf",
                      resource_references(host), "the host must name the demon form in RERL")
        # the demon ambient itself is recoloured to the chosen colour
        kv = kv3_read(resource_data(out[self.DEMON], "DATA", 0))
        rgb = [P.num_of(kv, x) for x in kv.root.get("m_ConstantColor").items[:3]]
        self.assertGreater(rgb[1], rgb[0])

        out2, _f, _c = self._build(set())            # the item not picked: no form is hung
        demon = "particles/econ/items/terrorblade/dreadhunt/dreadhunt_demon_ambient.vpcf"
        # the host either stays as the game has it, or (if something else changed it) carries no
        # demon child - the shared recolour may still ship the demon's own file, which is right
        if self.META in out2:
            self.assertNotIn(demon, resource_references(out2[self.META]))


if __name__ == "__main__":
    unittest.main()
