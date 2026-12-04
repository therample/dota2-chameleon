import sys, struct, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from chameleon.iconsrc import IconSource, candidates_from_inventory_path, hero_candidates, _clean
from chameleon.vtex import encode_png
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_vtex import build


class FakeReader:
    def __init__(self, files): self.files = files
    def extract_to_bytes(self, p): return self.files[p]


class IconLookupTest(unittest.TestCase):
    def test_inventory_path_without_extension_finds_png_vtex(self):
        # exactly the case the old code missed
        self.assertIn("panorama/images/econ/items/ursa/claws/claws_png.vtex_c",
                      candidates_from_inventory_path("econ/items/ursa/claws/claws"))

    def test_clean_variants(self):
        for raw in ("econ/items/a/b", "s2r://panorama/images/econ/items/a/b_png.png", "panorama/images/econ/items/a/b.vtex_c",
                    "images/econ/items/a/b.png"):
            self.assertEqual(_clean(raw), "econ/items/a/b", raw)

    def test_item_icon_decoded_from_vpk(self):
        tex = build(4, 2, 2, bytes([200, 100, 50, 255]) * 4)
        src = IconSource([FakeReader({"panorama/images/econ/items/ursa/claws/claws_png.vtex_c": tex})])
        png = src.item_icon("econ/items/ursa/claws/claws")
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_renamed_file_is_found_inside_the_same_folder(self):
        tex = build(4, 1, 1, bytes([1, 2, 3, 255]))
        # the item lists an OLD name; the real file in that folder has a new name
        src = IconSource([FakeReader({"panorama/images/econ/items/ursa/claws/claws_v2_icon_png.vtex_c": tex})])
        self.assertIsNotNone(src.item_icon("econ/items/ursa/claws/claws_icon"))
        # two pictures in the folder: the closest name wins, a very different one is not guessed
        a, b = build(4, 1, 1, bytes([9, 9, 9, 255])), build(4, 1, 1, bytes([200, 10, 10, 255]))
        src2 = IconSource([FakeReader({"panorama/images/econ/items/x/set/set_icon_png.vtex_c": a,
                                       "panorama/images/econ/items/x/set/unrelated_name_png.vtex_c": b})])
        self.assertIsNotNone(src2.item_icon("econ/items/x/set/set_icon_old"))
        src3 = IconSource([FakeReader({"panorama/images/econ/items/x/set/zzzz_png.vtex_c": a, "panorama/images/econ/items/x/set/qqqq_png.vtex_c": b})])
        self.assertIsNone(src3.item_icon("econ/items/x/set/set_icon"))

    def test_a_picture_from_another_folder_is_never_used(self):
        tex = build(4, 1, 1, bytes([1, 2, 3, 255]))
        src = IconSource([FakeReader({"panorama/images/econ/items_v2/claws/claws_png.vtex_c": tex})])
        self.assertIsNone(src.item_icon("econ/items/ursa/claws/claws"))

    def test_generic_file_names_never_match_an_unrelated_texture(self):
        # a bare name like "icon" used to resolve many different items to ONE wrong (e.g. gold) image
        tex = build(4, 1, 1, bytes([230, 200, 20, 255]))
        src = IconSource([FakeReader({"panorama/images/misc/generic/icon_png.vtex_c": tex})])
        self.assertIsNone(src.item_icon("econ/items/ursa/claws/icon"))
        self.assertIsNone(src.item_icon("econ/items/axe/blade/icon"))

    def test_item_icon(self):
        tex = build(4, 1, 1, bytes([9, 9, 9, 255]))
        src = IconSource([FakeReader({"panorama/images/heroes/antimage_png.vtex_c": tex})])
        self.assertIsNotNone(src.hero_icon("antimage"))
        self.assertEqual(hero_candidates("axe")[:3], ["panorama/images/heroes/axe_png.vtex_c", "panorama/images/heroes/npc_dota_hero_axe_png.vtex_c", "panorama/images/heroes/selection/npc_dota_hero_axe_png.vtex_c"])
        self.assertIn("panorama/images/heroes/icons/axe_png.vtex_c", hero_candidates("axe"))

    def test_yellow_garbage_item_icon_is_refused_with_the_cast_check(self):
        # a texture that decodes into the yellow noise (read from the wrong offset): with the cast
        # check the ITEM picture is refused too, so the web picture / placeholder is used instead
        yellow = build(4, 5, 5, bytes([220, 210, 30, 255]) * 25)
        good = build(4, 5, 5, bytes([30, 90, 220, 255]) * 25)
        src = IconSource([FakeReader({"panorama/images/econ/items/ursa/claws/claws_png.vtex_c": yellow})])
        self.assertIsNone(src.item_icon("econ/items/ursa/claws/claws", reject_cast=True))
        self.assertIsNotNone(src.item_icon("econ/items/ursa/claws/claws", reject_cast=False))
        src2 = IconSource([FakeReader({"panorama/images/econ/items/ursa/claws/claws_png.vtex_c": good})])
        self.assertIsNotNone(src2.item_icon("econ/items/ursa/claws/claws", reject_cast=True))

    def test_missing_returns_none(self):
        self.assertIsNone(IconSource([FakeReader({})]).item_icon("econ/nothing/here"))


if __name__ == "__main__":
    unittest.main()


class StemAndReportTest(unittest.TestCase):
    def test_a_unique_file_name_finds_the_picture_after_a_folder_rename(self):
        tex = build(4, 32, 32, bytes((i * 7 + i // 5) % 256 for i in range(4096)))
        files = {"panorama/images/econ/items_v2/ursa/ursa_claws_new/ursa_claws_old_set_png.vtex_c": tex}
        src = IconSource([FakeReader(files)])
        self.assertTrue(src.item_icon("econ/items/ursa/ursa_claws_old/ursa_claws_old_set").startswith(b"\x89PNG"))
        # two pictures with the same file name: never a guess
        files["panorama/images/econ/items/ursa/other/ursa_claws_old_set_png.vtex_c"] = tex
        src2 = IconSource([FakeReader(files)])
        self.assertIsNone(src2.item_icon("econ/items/ursa/ursa_claws_old/ursa_claws_old_set"))
        self.assertIsNone(IconSource([FakeReader(files)])._stem_pick("econ/items/x/ab"))         # too short to trust

    def test_explain_tells_how_a_picture_was_found(self):
        tex = build(4, 2, 2, bytes([1, 2, 3, 255]) * 4)
        src = IconSource([FakeReader({"panorama/images/econ/items/a/b/xyz_png.vtex_c": tex})])
        e = src.explain("econ/items/a/b/xyz")
        self.assertEqual((e["how"], e["decodes"]), ("exact", True))
        self.assertEqual(src.explain("econ/items/a/b/zz")["how"], "same folder")
        self.assertEqual(src.explain("econ/items/q/w/e")["used"], "")

    def test_icon_report_counts(self):
        from chameleon.diagnose import icon_report
        tex = build(4, 2, 2, bytes([1, 2, 3, 255]) * 4)

        class It:
            def __init__(s, n, p): s.name, s.icon_path, s.raw_item_data = n, p, {"image_inventory": p}

        class Db:
            vpk_readers = [FakeReader({"panorama/images/econ/items/a/b/xyz_png.vtex_c": tex})]
            items = {"x": It("x", "econ/items/a/b/xyz"), "y": It("y", "econ/items/a/b/c"), "z": It("z", "econ/none/none/none"), "w": It("w", "")}
        r = icon_report(Db(), 10)
        self.assertIn("with an icon path: 3", r)
        self.assertIn("exact 1", r)
        self.assertIn("same folder 1", r)
        self.assertIn("none 1", r)
        self.assertIn("no picture: z", r)
