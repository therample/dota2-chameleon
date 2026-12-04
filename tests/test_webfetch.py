"""
The web icon fetcher's state machine, with the network faked: the market's listing page is
asked first, an answer that points at a picture is followed (on the economy CDN, and on its
mirror when the first refuses), a miss is remembered only when a source really ANSWERED, and
a remembered miss is never asked again. No event loop, no real network - the replies are
fired by hand.
"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication  # noqa: F401  (the module needs Qt importable; no app instance
                                              # is created here - one made at collection time aborts a later QApplication)

from chameleon.webicons import BROWSER_UA

PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + (64).to_bytes(4, "big") * 2 + b"\x08\x06\x00\x00\x00" + b"\x00\x00\x00\x00IDAT" + b"x" * 500 + b"\x00\x00\x00\x00IEND\xaeB`\x82")

HASH = "i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttydbPaERSR0Wqmu7LAocGI2zyUS1Q"
AKAMAI = f"https://community.akamai.steamstatic.com/economy/image/{HASH}/256x256"
CLOUDFLARE = f"https://community.cloudflare.steamstatic.com/economy/image/{HASH}/256x256"
# QUrl's toString() spells %20 as a space, so the fakes are keyed by the space form
LISTING = "https://steamcommunity.com/market/listings/570/Cool Head"
SEARCH = "https://steamcommunity.com/market/search?q=Cool Head&appid=570"
LISTING_PAGE = f'<meta property="og:image" content="{AKAMAI}">'.encode()


class _Sig:
    def __init__(self): self.cb = None

    def connect(self, cb): self.cb = cb

    def fire(self): self.cb and self.cb()


class _Reply:
    def __init__(self, data, status=200):
        self._data, self._status = data, status
        self.finished = _Sig()

    def attribute(self, *_): return self._status

    def readAll(self): return self._data

    def deleteLater(self): pass

    def abort(self): pass


class _Nam:
    def __init__(self, answers):         # url -> (status, bytes) or a list of them
        self.answers = answers
        self.sent = []

    def get(self, req):
        url = req.url().toString()
        ua = ""
        try:
            from PySide6.QtNetwork import QNetworkRequest
            got = req.header(QNetworkRequest.KnownHeaders.UserAgentHeader)
            ua = str(got) if got else bytes(req.rawHeader(b"User-Agent")).decode("utf-8", "replace")
        except Exception:
            pass
        self.sent.append((url, ua))
        a = self.answers.get(url)
        if isinstance(a, list):
            a = a.pop(0) if a else (404, b"")
        status, data = a if a else (404, b"")
        r = _Reply(data, status)
        return r


class _Hub:
    """Only what _WebFetch touches (the real _Hub needs a GUI session)."""

    def __init__(self):
        self.nam = None
        self.pending = set()
        self.cache = {}
        self.stats = {"from_web": 0, "missing": 0}
        self.stored = []

    def _store(self, key, data):
        self.stored.append((key, bytes(data[:8])))
        self.pending.discard(key)
        return True

    def from_disk(self, key):
        return None


from chameleon.icons import _WebFetch          # noqa: E402  (after the Qt app exists)


def _fetch(answers, tmp="/tmp/chameleon_webfetch_test", fresh=True):
    import shutil
    if fresh:
        shutil.rmtree(tmp, ignore_errors=True)
    Path(tmp).mkdir(parents=True, exist_ok=True)
    hub = _Hub()
    hub.nam = _Nam(answers)
    w = _WebFetch.__new__(_WebFetch)      # no QTimer: built by hand below
    w.hub = hub
    from chameleon.webicons import WebCache
    w.cache = WebCache(Path(tmp) / "cache.json")
    from collections import deque
    w.queue, w.asked = deque(), set()
    w.steps, w.key, w.name, w.hit_url = [], "", "", ""
    w.answered = False
    w.reply = None
    w.GAP = 0
    w.PIC_GAP = 0

    class _T:
        def start(self, *_): pass

        def stop(self): pass

        def isActive(self): return False
    w.timer = _T()
    return w, hub


def _drive(w, rounds=30):
    """Pump the ask loop by hand: fire the open reply, else take the next ask, until it rests."""
    for _ in range(rounds):
        if w.reply is not None:
            w.reply.finished.fire()
        elif w.steps or w.key or w.queue:
            w._tick()
        else:
            return


class WebFetchTest(unittest.TestCase):
    def test_a_429_makes_the_market_rest_not_a_miss(self):
        # "too many requests" is a pause, never a "no picture": the item is asked again later
        w, hub = _fetch({LISTING: (429, b""), SEARCH: (429, b"")})
        w.ask("item_cool", "Cool Head")
        w._tick()
        w.reply.finished.fire()
        self.assertFalse(w.cache.miss_fresh("Cool Head"), "a rate limit is not a 'no picture'")
        self.assertEqual(hub.stats["missing"], 0)

    def test_a_picture_ask_is_not_delayed_like_a_page_ask(self):
        # the economy CDN is not rate-limited: the picture the listing page named goes out at
        # PIC_GAP, the next market page at GAP - that pace is what made the web feel dead
        w, hub = _fetch({LISTING: (200, LISTING_PAGE), AKAMAI: (200, PNG)})
        w.GAP, w.PIC_GAP = 700, 120                      # the real paces, so the assert means something
        w.ask("item_cool", "Cool Head")
        delays = []
        import types
        timer = types.SimpleNamespace(start=lambda ms=0: delays.append(ms), stop=lambda: None,
                                      isActive=lambda: False, setSingleShot=lambda *a: None)
        w.timer = timer
        w._tick()                                   # the listing page
        w.reply.finished.fire()                     # points at the picture
        self.assertEqual(delays[-1], 120, "a picture ask waits only PIC_GAP")
        w._tick()                                   # the picture itself
        w.reply.finished.fire()
        self.assertEqual(hub.stored[0][0], "item_cool")


class RenderFlowTest(unittest.TestCase):
    """The market's old JSON search endpoint is gone (404 to everything), so the plan must not
    ask it: the listing page is the first ask, and no time is burned on a dead endpoint."""

    def test_the_dead_json_search_is_not_in_the_plan(self):
        from chameleon.webicons import source_plan, MARKET_RENDER
        from urllib.parse import unquote
        plan = source_plan("Cool Head")
        urls = [u for u, _ua, mode in plan]
        modes = [mode for _u, _a, mode in plan]
        self.assertEqual(modes[0], "listing", "the item's own listing page is the first ask")
        self.assertNotIn(unquote(MARKET_RENDER.split("?", 1)[0]), " ".join(urls),
                         "the dead JSON endpoint is never asked")
        self.assertTrue(any(u.startswith("https://steamcommunity.com/market/search?") for u in urls),
                        "the market's search page comes next")
        self.assertTrue(urls[-1].startswith("https://liquipedia.net/commons/api.php"),
                        "Liquipedia is the last resort")

    def test_the_exact_item_from_the_old_json_answer_is_still_understood(self):
        # kept for the day the endpoint returns: an exact-name answer points at the clean picture
        import json
        from chameleon.webicons import render_icon_url
        icon = "Z" * 60
        answer = {"success": True, "results": [
            {"asset_description": {"market_hash_name": "Cool Head", "icon_url": icon}}]}
        clean = f"https://community.cloudflare.steamstatic.com/economy/image/{icon}/256x256"
        self.assertEqual(render_icon_url(answer, "Cool Head"), clean)
        self.assertIsNone(render_icon_url({"success": True, "results": []}, "Cool Head"))


class WebFetchFlowTest(unittest.TestCase):
    def test_the_listing_page_is_asked_first_and_its_picture_followed(self):
        w, hub = _fetch({LISTING: (200, LISTING_PAGE), AKAMAI: (200, PNG)})
        w.ask("item_cool", "Cool Head")
        hub.pending.add("item_cool")
        w._tick()
        self.assertEqual(w.hub.nam.sent[0][0], LISTING, "the item's own listing page is the first ask")
        self.assertEqual(w.hub.nam.sent[0][1], BROWSER_UA, "asked with a browser's agent")
        w.reply.finished.fire()
        w._tick()                                       # the picture the page named
        self.assertTrue(w.hub.nam.sent[1][0].startswith(AKAMAI), "the picture the page named is fetched")
        w.reply.finished.fire()
        self.assertEqual(hub.stored, [("item_cool", PNG[:8])], "the picture is stored for the key")
        self.assertEqual(hub.stats["from_web"], 1)
        self.assertEqual(w.cache.known_url("Cool Head"), AKAMAI, "the hit's URL is remembered")

    def test_a_refusing_cdn_falls_to_the_mirror(self):
        w, hub = _fetch({LISTING: (200, LISTING_PAGE), AKAMAI: (403, b""),
                         CLOUDFLARE: (200, PNG)})
        w.ask("item_cool", "Cool Head")
        _drive(w)
        urls = [u for u, _ua in w.hub.nam.sent]
        self.assertIn(CLOUDFLARE, urls, "the mirror CDN is asked when the first refuses")
        self.assertEqual(hub.stored[0][0], "item_cool")

    def test_the_search_page_answers_when_the_listing_has_nothing(self):
        page = ('--line-clamp:2">Cool Head </span><i></i>'
                f'<div style="--bg-image:url({AKAMAI.replace("/256x256", "/256fx256f")})"></div>').encode()
        w, hub = _fetch({LISTING: (404, b"<html>no such item</html>"), SEARCH: (200, page),
                         AKAMAI: (200, PNG)})
        w.ask("item_cool", "Cool Head")
        _drive(w)
        urls = [u for u, _ua in w.hub.nam.sent]
        self.assertIn(SEARCH, urls, "the search page is the second ask")
        self.assertTrue(urls[-1].startswith(AKAMAI), "the card's picture is fetched")
        self.assertEqual(hub.stored[0][0], "item_cool")

    def test_a_refused_clean_size_falls_back_to_the_filled_one(self):
        # a picture URL that answers with the filled size still counts (the fx variant)
        w, hub = _fetch({LISTING: (200, LISTING_PAGE), AKAMAI: (403, b"")})
        fill = AKAMAI.replace("/256x256", "/256fx256f")
        w.cache.urls["url::Cool Head"] = AKAMAI          # a remembered hit
        answers = w.hub.nam.answers
        answers[AKAMAI] = (403, b"")
        answers[fill] = (200, PNG)
        w.ask("item_cool", "Cool Head")
        _drive(w)
        self.assertIn(fill, [u for u, _ua in w.hub.nam.sent], "the filled size is the fallback")
        self.assertEqual(hub.stored[0][0], "item_cool")

    def test_a_full_miss_is_remembered_and_never_asked_again(self):
        w, hub = _fetch({})
        w.ask("item_none", "Nothing At All")
        hub.pending.add("item_none")
        _drive(w)
        self.assertEqual(hub.stats["missing"], 1)
        self.assertTrue(w.cache.miss_fresh("Nothing At All"))
        w2, _ = _fetch({}, fresh=False)               # the same cache on disk
        w2.ask("item_none", "Nothing At All")         # a remembered miss is not asked again
        self.assertEqual(w2.hub.stats["missing"], 1)
        self.assertFalse(w2.queue)

    def test_a_source_that_did_not_answer_is_not_a_miss(self):
        # every ask times out / errors: nothing may be remembered, or one bad network day
        # would hide the icon for a week
        w, hub = _fetch({LISTING: (0, b""), SEARCH: (0, b"")})
        w.ask("item_down", "Cool Head")
        _drive(w)
        self.assertEqual(hub.stats["missing"], 1)
        self.assertFalse(w.cache.miss_fresh("Cool Head"), "a network error is not a 'no picture'")


if __name__ == "__main__":
    unittest.main()
