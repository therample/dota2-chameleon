"""
Where an item's web picture is asked for, and what was heard back.

The fetching itself lives in icons.py and goes through Qt's own network stack
(QNetworkAccessManager). This module only builds the ask plan and keeps the disk memory.
What each source is (checked 2026-11, from a clean network):

  * the Steam market's LISTING page for the item's own name - the exact art of the exact item,
    in the page's og:image / preload link as an economy CDN hash. The old JSON render endpoint
    (/market/search/render/) answers 404 to everything now, but the HTML pages answer fine;
  * the market's SEARCH page - the cards name each result and carry its hash; the card whose
    title is the item's name (or "name - slot") is the item, a quality prefix ("Exalted ...")
    is not;
  * Liquipedia's commons API - the mirror of the wiki's Cosmetic_icon files, asked with an
    agent that names the project (d2mm's second wiki).

The Dota wiki (Fandom) is NOT asked any more: Cloudflare 403-blocks every client that is not a
real browser - python-requests, urllib and Qt's own stack alike - so every ask there died and
"the web loads none". A miss is remembered for a week, a hit for good; a source that did not
ANSWER (a timeout, a 5xx) is never remembered as a miss. Everything is English-only, so the
caller must send the item's ENGLISH name.
"""
import json
import re
import time
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import quote, urlencode, urlsplit

from .common import APP_VERSION
from .atomic import atomic_write

MARKET_RENDER = "https://steamcommunity.com/market/search/render/?query={name}&appid=570&norender=1&count=10"
CLEAN_SIZE = "256x256"            # no "f": the picture keeps its transparency
MARKET_LISTING = "https://steamcommunity.com/market/listings/570/{name}"
MARKET_SEARCH = "https://steamcommunity.com/market/search?q={name}&appid=570"
LIQ_API = "https://liquipedia.net/commons/api.php"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
PROJECT_UA = "Dota2Chameleon/{version} (+https://github.com/)"
MISS_TTL = 7 * 24 * 3600          # a miss is retried after a week, not next second
MIN_PICTURE = 400                 # smaller than this is not an icon
MAX_PICTURE = 512 * 1024
ECON_SIZE = "256x256"             # the clean size: colours and transparency as the item has them
ECON_FILL = "256fx256f"           # the filled size: only when the clean one is refused

_WS = re.compile(r"[\s\x0b\x0c\xa0\u2028\u2029]+")
# an economy CDN hash: base64url-ish, no slash, with an optional size suffix
_ECON_TAIL = r"/economy/image/[A-Za-z0-9_-]{40,}(?:/\d+fx\d+f)?"
_ECON = re.compile(rf"https://[^\"'\s)]+?{_ECON_TAIL}")
_OG_IMAGE = re.compile(rf'property="og:image"\s+content="(https://[^"]+?{_ECON_TAIL})"')
_PRELOAD = re.compile(rf'<link\s+rel="preload"\s+as="image"\s+href="(https://[^"]+?{_ECON_TAIL})"')
# a search card: the heavy title span, then the card's background image
_CARD = re.compile(rf"--line-clamp:2\">([^<]{{2,120}})</span>.{{0,1500}}?--bg-image:url\((https://[^)\s]+?{_ECON_TAIL})\)",
                   re.S)


def sniff_picture(data: bytes) -> bool:
    """True when the bytes are a whole picture this app can show (PNG / JPEG / WEBP)."""
    if not isinstance(data, (bytes, bytearray)) or not (MIN_PICTURE < len(data) <= MAX_PICTURE):
        return False
    if data[:4] == b"\x89PNG":
        return data[-8:-4] == b"IEND" or b"IEND" in data[-16:]
    if data[:3] == b"\xff\xd8\xff":
        return data[-2:] == b"\xff\xd9" or b"\xff\xd9" in data[-4:]
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def render_icon_url(answer: dict, name: str) -> Optional[str]:
    """
    The market's JSON search (norender=1): results[].asset_description has market_hash_name and icon_url (the economy image id).
    Only an EXACT name match is trusted (ignoring case and spacing) - the first result of a fuzzy search is often another item.
    """
    if not isinstance(answer, dict) or not answer.get("success"):
        return None
    want = _WS.sub(" ", name or "").strip().lower()
    for item in answer.get("results") or []:
        asset = item.get("asset_description") or {}
        icon = asset.get("icon_url")
        got = _WS.sub(" ", str(asset.get("market_hash_name") or item.get("hash_name") or "")).strip().lower()
        if icon and got == want and re.fullmatch(r"[A-Za-z0-9_-]{40,}", icon):
            return f"https://community.cloudflare.steamstatic.com/economy/image/{icon}/{CLEAN_SIZE}"
    return None


def econ_picture_url(hash_url: str, size: str = ECON_SIZE) -> str:
    """A market hash URL as the address of the picture itself, in the icon size."""
    base = re.sub(r"/(\d+fx\d+f|62fx62f)$", "", hash_url)
    return f"{base}/{size}"


def listing_icon_url(html: str) -> Optional[str]:
    """The item's own art out of its market LISTING page: the preload / og:image economy hash.
    A page that names no economy hash (an error page, a redirect) answers None."""
    for pat in (_PRELOAD, _OG_IMAGE):
        m = pat.search(html)
        if m:
            return econ_picture_url(m.group(1))
    m = _ECON.search(html)
    return econ_picture_url(m.group(0)) if m else None


def search_icon_url(html: str, name: str) -> Optional[str]:
    """The art of the card whose title IS the item: "Name" or "Name - Slot" wins, a quality
    prefix ("Exalted Name") or another item's name never does."""
    want = _WS.sub(" ", (name or "")).strip().lower()
    if not want:
        return None
    best = None
    for title, url in _CARD.findall(html):
        t = _WS.sub(" ", title).strip().lower()
        if t == want or t.startswith(want + " - "):
            best = url                            # the last exact card wins (order is stable)
    return econ_picture_url(best) if best else None


def trusted_icon_url(url: object) -> bool:
    if not isinstance(url, str) or len(url) > 4096 or "\\" in url:
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return (parts.scheme == "https" and parts.port in (None, 443) and parts.username is None
                and any(host == domain or host.endswith("." + domain)
                        for domain in ("steamstatic.com", "steamcommunity.com", "steamusercontent.com",
                                       "liquipedia.net", "liquipedia.com")))
    except ValueError:
        return False


def liq_image_url(answer: dict, name: str = "") -> Optional[str]:
    """The picture out of a Liquipedia allimages answer: the file whose name is the item's
    (spacing and punctuation aside - "Cosmetic_icon_Fractal_Horns_of_Inner_Abysm.png"), else
    the first file the listing has."""
    try:
        images = (answer.get("query") or {}).get("allimages") or []
    except (AttributeError, TypeError):
        return None
    want = re.sub(r"[^a-z0-9]+", "", (name or "").lower())
    first = None
    if not isinstance(images, list):
        return None
    for img in images:
        if not isinstance(img, dict):
            continue
        url = str(img.get("url", "") or "")
        title = str(img.get("title", "") or "")
        if not url.startswith("http"):
            continue
        if first is None:
            first = url
        if want:
            stem = re.sub(r"(?i)^file:cosmetic_icon_", "", title)
            stem = re.sub(r"\.(png|jpe?g|webp)$", "", stem, flags=re.I)
            if re.sub(r"[^a-z0-9]+", "", stem.lower()) == want:
                return url
    return first


def fill_variant(url: str) -> Optional[str]:
    """The same economy picture in the filled size (a fallback for when the clean size is refused)."""
    return url.replace(f"/{ECON_SIZE}", f"/{ECON_FILL}") if url.endswith(f"/{ECON_SIZE}") else None


def market_alt_url(url: str) -> Optional[str]:
    """The same market picture on the mirror CDN (for when one of them refuses)."""
    if "community.akamai.steamstatic.com" in url:
        return url.replace("community.akamai.steamstatic.com", "community.cloudflare.steamstatic.com")
    if "community.cloudflare.steamstatic.com" in url:
        return url.replace("community.cloudflare.steamstatic.com", "community.akamai.steamstatic.com")
    return None


class WebCache:
    """
    What the disk remembers about a name: the URL its picture was last seen at, or that there
    was none (until the miss expires). Kept in one JSON file next to the icon pictures.
    """
    MAX_ENTRIES = 4096
    MAX_BYTES = 2 * 1024 * 1024

    def __init__(self, cache_file: Path):
        self.cache_file = Path(cache_file)
        try:
            if self.cache_file.stat().st_size > self.MAX_BYTES:
                raise ValueError("Oversized icon URL cache")
            data = json.loads(self.cache_file.read_text(encoding="utf-8"))
            self.urls = dict(list(data.items())[-self.MAX_ENTRIES:]) if isinstance(data, dict) else {}
        except (OSError, ValueError, RecursionError):
            self.urls = {}

    def _save(self):
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            while len(self.urls) > self.MAX_ENTRIES:
                self.urls.pop(next(iter(self.urls)))
            payload = json.dumps(self.urls).encode("utf-8")
            while len(payload) > self.MAX_BYTES:
                self.urls = dict(list(self.urls.items())[max(1, len(self.urls) // 4):])
                payload = json.dumps(self.urls).encode("utf-8")
            atomic_write(self.cache_file, payload)
        except OSError:
            pass

    def miss_fresh(self, name: str) -> bool:
        """A miss that has not expired yet: do not ask again."""
        key = "miss::" + (name or "").strip()
        stamp = self.urls.get(key + "::at")
        return bool(self.urls.get(key) and isinstance(stamp, (float, int))
                    and 0 <= time.time() - stamp < MISS_TTL)

    def remember_miss(self, name: str):
        key = "miss::" + (name or "").strip()
        self.urls[key] = True
        self.urls[key + "::at"] = time.time()
        self.urls.pop("url::" + (name or "").strip(), None)
        self._save()

    def remember_url(self, name: str, url: str):
        self.urls["url::" + (name or "").strip()] = url
        self.urls.pop("miss::" + (name or "").strip(), None)
        self.urls.pop("miss::" + (name or "").strip() + "::at", None)
        self._save()

    def known_url(self, name: str) -> Optional[str]:
        url = self.urls.get("url::" + (name or "").strip())
        return url if trusted_icon_url(url) else None

    def forget_misses(self) -> int:
        """Drop every remembered miss (a fresh start after the sources changed)."""
        gone = [k for k in self.urls if k.startswith("miss::")]
        for k in gone:
            self.urls.pop(k, None)
        self._save()
        return len(gone)


# ------------------------------------------------------------------ the ask plan
def quote_pairs(pairs) -> str:
    return urlencode(pairs)


def project_ua(app_version: str = APP_VERSION) -> str:
    return PROJECT_UA.format(version=app_version)


def source_plan(name: str, app_version: str = APP_VERSION, with_render: bool = False) -> List[Tuple[str, str, str]]:
    """
    Every ask for one item, in order: (url, user-agent, how to read the answer).
      "raw"       -> the answer IS the picture;
      "listing"   -> the market's listing page (HTML): the item's own art is in og:image;
      "search"    -> the market's search page (HTML): the card titled with the item's name;
      "liq"       -> Liquipedia's allimages JSON: the first file URL is the picture.
    The plan is walked one ask at a time (icons.py spaces them out); the first answer that
    sniffs as a picture wins. A remembered hit's URL is asked first, straight as a picture.
    The market's old JSON search (MARKET_RENDER) is NOT asked any more: the endpoint answers
    404 to everything (checked from a clean network), so it only burned a second per item.
    """
    s = _WS.sub(" ", (name or "")).strip()
    if not s:
        return []
    return [
        (MARKET_LISTING.format(name=quote(s)), BROWSER_UA, "listing"),
        (MARKET_SEARCH.format(name=quote_plus_space(s)), BROWSER_UA, "search"),
        (LIQ_API + "?" + quote_pairs(
            [("action", "query"), ("list", "allimages"),
             ("aiprefix", "Cosmetic_icon_" + _liq_prefix(s)), ("ailimit", "10"), ("format", "json")]),
         project_ua(app_version), "liq"),
    ]


def quote_plus_space(s: str) -> str:
    """The market's search box spelling of a query: words joined by '+'."""
    return quote(s)


def _liq_prefix(name: str) -> str:
    """The listing prefix d2mm asks Liquipedia for: the first word, or two when the first is short."""
    words = [w for w in re.findall(r"[A-Za-z0-9_.']+", name) if w]
    if not words:
        return ""
    n = 2 if len(words[0]) < 5 else 1
    return "_".join(words[:n])


# kept name for the tests and anything older
MarketIcons = WebCache
