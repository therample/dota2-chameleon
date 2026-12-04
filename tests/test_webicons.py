"""
The web icon ask plan: the Steam market's LISTING page first (the item's own art, no login),
its SEARCH page second, Liquipedia last; a miss is remembered for a week, a hit's URL for good.
The fetching itself is Qt's (icons.py); this is the part that can be tested without a network.
The wiki (Fandom) is gone from the plan: Cloudflare 403-blocks every client that is not a real
browser, Qt's own stack included - every ask there died, which is why "the web loads none".
"""
import sys, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chameleon.webicons import (WebCache, source_plan, sniff_picture, listing_icon_url,
                                search_icon_url, liq_image_url, market_alt_url, econ_picture_url)

PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\x00" * 13 +
       b"\x00\x00\x00\x00IDAT" + b"x" * 500 + b"\x00\x00\x00\x00IEND\xaeB`\x82")

HASH = "i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttydbPaERSR0Wqmu7LAocGI2zyUS1Q"
ECON = f"https://community.akamai.steamstatic.com/economy/image/{HASH}"


def listing_page(hash_url=ECON):
    return (f'<meta property="og:image" content="{hash_url}">'
            f'<link rel="preload" as="image" href="{hash_url}"><title>x</title>')


def search_page():
    title = ('--text-weight:var(--font-weight-heavy);--text-color:var(--color-text-body-title);'
             '--line-clamp:2">{} </span>')
    bg = f'<div style="--bg-image:url({ECON})"></div>'
    cards = "".join(
        title.format(t) + f'<div style="--flex-grow:1"></div>' + bg
        for t in ("Exalted Cool Head",                      # a quality prefix: NOT the item
                  "Cool Head - Helm",                       # the item, with its slot named
                  "Cool Head",                              # the item, plain
                  "Cool Headphones"))                       # another item entirely
    return "<html><body>" + cards + "</body></html>"


class PlanTest(unittest.TestCase):
    def test_the_listing_page_first_no_dead_endpoints_no_wiki(self):
        plan = source_plan("Cool Head")
        urls = [u for u, _ua, mode in plan]
        modes = [mode for _u, _a, mode in plan]
        self.assertEqual(modes[0], "listing", "the item's own listing page is the first ask")
        self.assertTrue(urls[0].startswith("https://steamcommunity.com/market/listings/570/Cool%20Head"),
                        "the item's own listing page")
        self.assertEqual(modes[1], "search", "the market's search page comes next")
        self.assertTrue(any(u.startswith("https://steamcommunity.com/market/search?") for u in urls),
                        "the market's search page comes next")
        self.assertTrue(urls[-1].startswith("https://liquipedia.net/commons/api.php"),
                        "Liquipedia is the last resort")
        self.assertFalse(any("/market/search/render/" in u for u in urls),
                         "the market's dead JSON endpoint (404 since 2026) is not asked at all")
        self.assertNotIn("dota2.fandom.com", " ".join(urls),
                         "the Fandom wiki is not asked: Cloudflare 403-blocks Qt itself")
        # an empty name has no plan at all
        self.assertEqual(source_plan("   "), [])

    def test_only_whole_pictures_count(self):
        self.assertTrue(sniff_picture(PNG))
        self.assertFalse(sniff_picture(b""))                       # nothing
        self.assertFalse(sniff_picture(b"<html>404</html>" * 50))  # an error page
        self.assertFalse(sniff_picture(PNG[:100]))                 # a cut-off file


class AnswerTest(unittest.TestCase):
    def test_the_listing_page_answer(self):
        self.assertEqual(listing_icon_url(listing_page()), f"{ECON}/256x256")
        # a preload link wins over og:image, and a page with no economy hash answers nothing
        self.assertEqual(listing_icon_url(
            f'<link rel="preload" as="image" href="{ECON}"><meta property="og:image" content="https://x/y.png">'),
            f"{ECON}/256x256")
        self.assertIsNone(listing_icon_url("<html><title>Error</title></html>"))
        # a size already on the URL is replaced, not doubled
        self.assertEqual(econ_picture_url(f"{ECON}/62fx62f"), f"{ECON}/256x256")

    def test_the_search_page_answer(self):
        got = search_icon_url(search_page(), "Cool Head")
        self.assertEqual(got, f"{ECON}/256x256")
        # the exact plain card is the item; quality prefixes and other names are not
        self.assertEqual(search_icon_url(search_page(), "cool head"), f"{ECON}/256x256")
        # a card that merely STARTS with the name ("Cool Headphones") is not the item
        only = ('--line-clamp:2">Cool Headphones </span>'
                f'<div style="--bg-image:url({ECON})"></div>')
        self.assertIsNone(search_icon_url(f"<html>{only}</html>", "Cool Head"),
                          "a longer card name is never the item")
        self.assertIsNone(search_icon_url(search_page(), "Warm Socks"),
                          "no card of that name: no picture")
        self.assertIsNone(search_icon_url("<html></html>", "Cool Head"))

    def test_the_liquipedia_answer(self):
        good = f"https://liquipedia.net/a/Cosmetic_icon_Cool_Head.png"
        other = "https://liquipedia.net/a/Cosmetic_icon_Cool_Headphones.png"
        ans = {"query": {"allimages": [
            {"title": "File:Cosmetic_icon_Cool_Headphones.png", "url": other},
            {"title": "File:Cosmetic_icon_Cool_Head.png", "url": good}]}}
        self.assertEqual(liq_image_url(ans, "Cool Head"), good)
        self.assertEqual(liq_image_url(ans, "cool HEAD!"), good, "spacing and punctuation aside")
        # a listing with no exact name match still gives its first file
        self.assertEqual(liq_image_url(ans, "Something Else"), other)
        self.assertIsNone(liq_image_url({}, "x"), "a broken answer is no picture")

    def test_the_market_mirror(self):
        alt = market_alt_url(f"{ECON}/256x256")
        self.assertIn("community.cloudflare.steamstatic.com", alt)


class CacheTest(unittest.TestCase):
    def _cache(self, tmp):
        return WebCache(Path(tmp) / "cache.json")

    def test_a_miss_is_remembered_but_not_forever(self, tmp="/tmp/chameleon_webcache_test"):
        import tempfile, shutil
        shutil.rmtree(tmp, ignore_errors=True)
        Path(tmp).mkdir(parents=True, exist_ok=True)
        c = self._cache(tmp)
        c.remember_miss("Nothing At All")
        self.assertTrue(c.miss_fresh("Nothing At All"))
        # the miss expires after a week
        c.urls["miss::Nothing At All::at"] = time.time() - 8 * 24 * 3600
        self.assertFalse(c.miss_fresh("Nothing At All"))
        # and it survives a reload
        c2 = self._cache(tmp)
        c2.remember_miss("Nothing At All")
        self.assertTrue(self._cache(tmp).miss_fresh("Nothing At All"))
        shutil.rmtree(tmp, ignore_errors=True)

    def test_a_hit_is_remembered_and_beats_the_miss(self, tmp="/tmp/chameleon_webcache_test2"):
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        Path(tmp).mkdir(parents=True, exist_ok=True)
        c = self._cache(tmp)
        c.remember_miss("Cool Head")
        c.remember_url("Cool Head", f"{ECON}/256x256")
        self.assertFalse(c.miss_fresh("Cool Head"), "a hit clears the miss")
        self.assertEqual(c.known_url("Cool Head"), f"{ECON}/256x256")
        self.assertEqual(self._cache(tmp).known_url("Cool Head"),
                         f"{ECON}/256x256", "the URL survives a reload")
        # the fresh-start call drops remembered misses only
        c.remember_miss("Nothing At All")
        self.assertGreaterEqual(c.forget_misses(), 1)
        self.assertFalse(c.miss_fresh("Nothing At All"))
        self.assertEqual(c.known_url("Cool Head"), f"{ECON}/256x256")
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()


class RenderAnswerTest(unittest.TestCase):
    def test_only_an_exact_name_is_trusted(self):
        from chameleon.webicons import render_icon_url
        icon = "A" * 60
        data = {"success": True, "results": [
            {"asset_description": {"market_hash_name": "Cool Headphones", "icon_url": "B" * 60}},
            {"asset_description": {"market_hash_name": "  cool   HEAD ", "icon_url": icon}}]}
        self.assertEqual(render_icon_url(data, "Cool Head"),
                         "https://community.cloudflare.steamstatic.com/economy/image/%s/256x256" % icon)
        self.assertIsNone(render_icon_url({"success": True, "results": data["results"][:1]}, "Cool Head"))    # fuzzy hit: not trusted
        self.assertIsNone(render_icon_url({"success": False}, "Cool Head"))
        self.assertIsNone(render_icon_url({"success": True, "results": [{"asset_description": {"market_hash_name": "Cool Head", "icon_url": "short"}}]}, "Cool Head"))
        self.assertIsNone(render_icon_url(None, "x"))
