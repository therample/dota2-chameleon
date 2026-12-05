from collections import OrderedDict, deque

from .qt import *
from .common import *
from .vpk_io import *
from .models import *
from .iconsrc import looks_like_stub, IconSource
from .webicons import (WebCache, source_plan, sniff_picture, listing_icon_url, CLEAN_SIZE, search_icon_url,
                       liq_image_url, market_alt_url, econ_picture_url, fill_variant, project_ua, BROWSER_UA)

# ==============================================================================
# ICON MANAGER
#
# Threading: QPixmap lives in the GUI thread only. The worker thread produces PNG BYTES; results travel through a Qt
# signal to the _Hub (GUI thread) which decodes, caches and notifies the page. Web pictures are fetched by _WebFetch
# with Qt's own network stack - python-requests is 403-blocked by the wiki's Cloudflare, Qt is not (hero portraits
# already come through it).
#
# Settings (Settings > Icons):
#   source : applies to HERO pictures. auto = Steam CDN first, then game files | game = game files only | cdn = Steam CDN only
#   item_source : item pictures. game = game files only | web = the wiki / the market only | auto = game files, then the web
#   cast   : pictures read from the game files that have a yellow cast are rejected
# The disk cache file name contains the profile, so changing a setting never shows icons made under another one.
# ==============================================================================

HERO_CDN = ["https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/{short}.png",
            "https://cdn.akamai.steamstatic.com/apps/dota2/images/dota_react/heroes/{short}.png"]


class _Worker(QThread):
    done = Signal(str, bytes)          # cache_key, png bytes (empty = not found in the VPKs)

    def __init__(self, readers):
        super().__init__()
        self.source = IconSource(readers)
        self.queue: deque = deque()
        self.mutex = QMutex()
        self.cond = QWaitCondition()
        self.running = True

    def add(self, task: tuple):
        self.mutex.lock()
        self.queue.append(task)
        self.cond.wakeAll()
        self.mutex.unlock()

    def clear_queue(self):
        self.mutex.lock()
        self.queue.clear()
        self.mutex.unlock()

    def stop(self):
        self.running = False
        self.cond.wakeAll()

    def run(self):
        while self.running:
            self.mutex.lock()
            if not self.queue:
                self.cond.wait(self.mutex, 400)
            task = self.queue.popleft() if self.queue else None
            self.mutex.unlock()
            if task is None:
                continue
            kind, key, a, b, cast = task
            self.msleep(1)                    # a breath for the window thread between two pictures
            try:
                # the cast check applies to ITEM pictures too: a texture that decodes into the yellow
                # garbage (read from the wrong offset) must be refused, not shown - the item then falls
                # back to its web picture or the placeholder, exactly like the hero pictures do.
                png = self.source.hero_icon(a, cast) if kind == "hero" else self.source.item_icon(a, b, cast)
            except Exception as e:
                log.error("icon worker %s: %s", key, e)
                png = None
            self.done.emit(key, png or b"")


class _WebFetch:
    """
    Item pictures off the web, asked with Qt's own network stack (QNetworkAccessManager) - the
    same stack that loads the hero portraits. The plan itself is webicons.source_plan: the
    market's listing page for the item's own art, its search page, then Liquipedia (the wiki's
    Fandom side 403-blocks every client that is not a real browser, Qt's own stack included,
    so it is not asked at all any more). One ask at a time, spaced out: the market's PAGES are
    rate-limited (GAP between them), but the picture CDN is not (PIC_GAP) - that is what made
    a scrolled-through grid feel like "the web loads none": every icon waited over a second
    for the ask after it. A miss is remembered only when a source actually ANSWERED (a listing
    page that names no picture, a search page with no card of that name) - a timeout or a 5xx
    is never written down as "no picture", or one bad network day would hide icons for a week.
    A plain object, not a QObject: it owns nothing but a QTimer parented to the hub, so it can
    be unit-tested with the hub faked.
    """
    GAP = 700                      # ms between two asks of the market's pages
    PIC_GAP = 120                  # ms before a picture ask - the economy CDN is not rate-limited
    MAX_QUEUE = 140               # a scrolled-through grid must not pile up hours of asks

    def __init__(self, hub: "_Hub"):
        self.hub = hub
        self.cache = WebCache(ICONS_DIR / "market_urls.json")
        self.queue: deque = deque()          # (key, english name), newest last
        self.asked: Set[str] = set()
        self.steps: List[tuple] = []         # the asks left for the key in flight
        self.key = ""
        self.name = ""
        self.hit_url = ""                   # the URL a picture actually came from (remembered)
        self.answered = False               # did any source of this key really answer?
        self.reply: Optional[QNetworkReply] = None
        self.timer = QTimer()               # parentless: self.timer keeps it alive
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._tick)

    # ---- queue
    def ask(self, key: str, name: str):
        name = (name or "").strip()
        if not name or key in self.asked:
            return
        self.asked.add(key)
        if self.cache.miss_fresh(name):
            self.hub.pending.discard(key)
            self.hub.stats["missing"] += 1
            return                          # a fresh miss: do not hammer the sources again
        self.queue.append((key, name))
        while len(self.queue) > self.MAX_QUEUE:
            drop = self.queue.popleft()
            self.hub.pending.discard(drop[0])
        if not self.timer.isActive():
            self.timer.start(50)

    def clear(self):
        self.queue.clear()
        self.steps = []
        self.key = ""
        self.name = ""
        self.hit_url = ""
        self.answered = False
        self.asked.clear()
        if self.reply is not None:
            self.reply.abort()
            self.reply = None
        self.timer.stop()

    # ---- the ask loop
    def _tick(self):
        if self.reply is not None:          # a reply is still open: come back later
            self.timer.start(400)
            return
        if not self.steps:
            if self.key:
                return self.miss()          # the whole plan ran out with no picture
            while self.queue:
                key, name = self.queue.popleft()
                if key in self.hub.cache or self.hub.from_disk(key) is not None:
                    continue                # served in the meantime
                self.key, self.name = key, name
                self.answered = False
                known = self.cache.known_url(name)
                self.steps = ([(known, BROWSER_UA, "raw")] if known else []) + source_plan(name)
                if self.steps:
                    break
                self.miss()                 # a name with no plan at all (empty name and the like)
                return
            if not self.steps:
                return                      # nothing queued: the timer stays off until the next ask
        url, ua, mode = self.steps.pop(0)
        req = QNetworkRequest(QUrl(url))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, ua)
        req.setRawHeader(b"Accept", b"text/html,application/xhtml+xml,application/xml;q=0.9,image/*;q=0.8,*/*;q=0.5")
        req.setRawHeader(b"Accept-Language", b"en-US,en;q=0.9")
        req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                         QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        try:
            req.setTransferTimeout(30000)               # the market's pages are a few MB now
        except (AttributeError, TypeError):
            pass
        self.reply = self.hub.nam.get(req)

        def finished():
            reply, self.reply = self.reply, None
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            data = bytes(reply.readAll())
            reply.deleteLater()
            self._answer(status, data, mode, url)

        self.reply.finished.connect(finished)

    def _answer(self, status, data: bytes, mode: str, url: str):
        if mode == "raw":
            if (status or 0) in (200, 203) and sniff_picture(data):
                self.hit_url = url
                if self._store(data):
                    return
            fx = fill_variant(url)
            if fx:                                          # the clean size was refused: try the filled one before the mirror
                self.steps.insert(0, (fx, BROWSER_UA, "raw"))
        elif mode in ("listing", "search"):
            status = status or 0
            if status in (200, 203) and data:
                self.answered = True                      # a real page came back
                page = data.decode("utf-8", "replace")
                nxt = (listing_icon_url(page) if mode == "listing"
                       else search_icon_url(page, self.name))
                if nxt:
                    extra = [(nxt, BROWSER_UA, "raw")]
                    alt = market_alt_url(nxt)
                    if alt:
                        extra.append((alt, BROWSER_UA, "raw"))
                    self.steps[0:0] = extra               # fetch the picture the page pointed at
            elif status == 404:
                self.answered = True                      # "no such item on the market" is an answer
            elif status == 429:                            # asked too fast: let the market rest for a while
                self.timer.start(max(self.GAP, 20000))
                return
        else:
            try:
                answer = json.loads(data.decode("utf-8", "replace"))
            except ValueError:
                answer = None
            if (status or 0) == 200 and isinstance(answer, dict):
                self.answered = True
                nxt = liq_image_url(answer, self.name)
                if nxt:
                    self.steps[0:0] = [(nxt, project_ua(), "raw")]
        # pace the next ask: a picture on the economy CDN may go at once, a market page waits
        nxt = self.steps[0] if self.steps else None
        self.timer.start(self.PIC_GAP if (nxt and nxt[2] == "raw") else self.GAP)

    def _store(self, data: bytes) -> bool:
        if looks_like_stub(data):
            return False                                    # a 1-pixel / empty answer is no picture
        if self.hub._store(self.key, data):
            self.hub.stats["from_web"] += 1
            if self.hit_url:
                self.cache.remember_url(self.name, self.hit_url)   # refetched straight next time
            self._done()
            return True
        return False

    def _done(self):
        self.steps = []
        self.key = ""
        self.name = ""
        self.hit_url = ""
        self.answered = False
        if self.queue:
            self.timer.start(self.GAP)      # the next key

    def miss(self):
        # only a source that really answered may be remembered as "no picture here" - a network
        # error must not hide the icon for a week (that is how one bad afternoon outlived itself)
        if self.name and self.answered:
            self.cache.remember_miss(self.name)
        self.hub.stats["missing"] += 1
        self.hub.pending.discard(self.key)
        self._done()


class _Hub(QObject):
    icon_ready = Signal(str, str)      # cache_key, base64 png (scaled)

    # how many scaled base64 pictures stay encoded: a big grid asks for hundreds of icons in a
    # row, and re-encoding a PNG in the GUI thread on every one of them is what made scrolling lag
    B64_KEEP = 1600

    def __init__(self):
        super().__init__()
        self.cache: Dict[str, QPixmap] = {}
        self.b64: "OrderedDict[Tuple[str, int], str]" = OrderedDict()
        self.pending: Set[str] = set()
        self.worker: Optional[_Worker] = None
        self.nam = QNetworkAccessManager(self)
        self.paths: Dict[str, str] = {}
        self.replies: List[QNetworkReply] = []
        self.source = "auto"
        self.cast = True                 # the tinted-picture fix is part of the decoder now, always on
        self.item_source = "auto"
        self.web_names: Dict[str, str] = {}
        self.web = _WebFetch(self)
        self.stats = {"requested": 0, "from_vpk": 0, "from_cdn": 0, "from_web": 0, "from_disk": 0, "missing": 0}

    @property
    def profile(self) -> str:
        return f"{self.source}{int(self.cast)}{self.item_source[0]}"

    def reset(self):
        self.cache.clear()
        self.b64.clear()
        self.pending.clear()
        self.paths.clear()
        for r in list(self.replies):
            r.abort()
        self.replies.clear()
        self.web.clear()
        if self.worker:
            self.worker.clear_queue()

    # ---- helpers (GUI thread only)
    @staticmethod
    def to_b64(pm: QPixmap, size: int = 128) -> str:
        if pm.isNull():
            return ""
        scaled = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        buf = QByteArray()
        qb = QBuffer(buf)
        qb.open(QIODevice.OpenModeFlag.WriteOnly)
        scaled.save(qb, "PNG")
        return base64.b64encode(bytes(buf.data())).decode("ascii")

    def b64_for(self, key: str, pm: Optional[QPixmap], size: int = 128) -> str:
        """A picture's scaled base64, kept by (key, size): scaling and PNG-encoding the same
        icon again for every card that asks is the GUI-thread cost that made scrolling lag."""
        at = (key, int(size))
        got = self.b64.get(at)
        if got is not None:
            self.b64.move_to_end(at)              # touched: the oldest entries go first
            return got
        out = self.to_b64(pm, size) if pm is not None else ""
        if out:
            self.b64[at] = out
            while len(self.b64) > self.B64_KEEP:
                self.b64.popitem(last=False)
        return out

    def file_for(self, key: str) -> Path:
        return ICONS_DIR / f"v9_{self.profile}_{key}.png"      # v9: the YCoCg detectors were rebuilt (scale-byte, alpha and round-trip signatures) - re-decode

    def _store(self, key: str, data: bytes) -> bool:
        pm = QPixmap()
        if not data or not pm.loadFromData(data) or pm.isNull():
            return False
        self.cache[key] = pm
        try:
            self.file_for(key).write_bytes(data)
        except OSError:
            pass
        self.pending.discard(key)
        self.icon_ready.emit(key, self.b64_for(key, pm, 128))
        return True

    def from_disk(self, key: str) -> Optional[QPixmap]:
        f = self.file_for(key)
        if f.exists() and f.stat().st_size > 100:
            pm = QPixmap(str(f))
            if not pm.isNull():
                self.cache[key] = pm
                return pm
        return None

    # ---- worker result
    @Slot(str, bytes)
    def on_worker_done(self, key: str, data: bytes):
        if data and self._store(key, data):
            self.stats["from_vpk"] += 1
            return
        if key.startswith("hero_") and self.source == "auto":      # game files had nothing: Steam as the backup
            return self.cdn_for(key)
        if not key.startswith("hero_") and self.item_source in ("auto", "web"):
            name = self.web_names.pop(key, "")                     # game files had no picture: ask the web
            if name:
                return self.web.ask(key, name)
        self.stats["missing"] += 1
        self.pending.discard(key)

    def cdn_for(self, key: str, then_game=None):
        """Hero portraits only. `then_game` is called when the CDN has nothing (or is unreachable)."""
        if not key.startswith("hero_"):
            if then_game:
                then_game()
            return
        self._cdn(key, [u.format(short=key[len("hero_"):]) for u in HERO_CDN], then_game)

    def _cdn(self, key: str, urls: List[str], then_game=None):
        if not urls:
            if then_game:
                then_game()
            else:
                self.stats["missing"] += 1
                self.pending.discard(key)
            return
        req = QNetworkRequest(QUrl(urls[0]))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"Chameleon/{APP_VERSION}")
        reply = self.nam.get(req)
        self.replies.append(reply)
        profile = self.profile

        def finished():
            data = bytes(reply.readAll())
            if reply in self.replies:
                self.replies.remove(reply)
            reply.deleteLater()
            if profile != self.profile:                # settings changed while downloading: drop the result
                return
            if self._store(key, data):
                self.stats["from_cdn"] += 1
            else:
                self._cdn(key, urls[1:], then_game)
        reply.finished.connect(finished)


class IconManager:
    hub: Optional[_Hub] = None

    @classmethod
    def _hub(cls) -> _Hub:
        if cls.hub is None:
            cls.hub = _Hub()
        return cls.hub

    @classmethod
    def configure(cls, source: str = "auto", cast: bool = True, item_source: str = "game") -> bool:
        """Apply the icon settings. Returns True when they changed (the page must re-request its icons).
        The tinted-picture fix (cast) has no setting any more: it is always on; the parameter stays
        so tests and callers can state it."""
        hub = cls._hub()
        source = source if source in ("auto", "game", "cdn") else "auto"
        item_source = item_source if item_source in ("game", "web", "auto") else "game"
        changed = (source != hub.source) or (bool(cast) != hub.cast) or (item_source != hub.item_source)
        hub.source, hub.cast, hub.item_source = source, bool(cast), item_source
        if changed:
            hub.reset()
        return changed

    @classmethod
    def profile(cls) -> str:
        return cls._hub().profile

    @classmethod
    def clear_disk_cache(cls) -> int:
        n = 0
        for f in ICONS_DIR.glob("v*_*.png"):
            try:
                f.unlink()
                n += 1
            except OSError:
                pass
        cls._hub().reset()
        return n

    @classmethod
    def set_vpk_readers(cls, readers: List[VPKReader]):
        hub = cls._hub()
        if readers and hub.worker is None:
            hub.worker = _Worker(readers)
            hub.worker.done.connect(hub.on_worker_done)      # queued: hub lives in the GUI thread
            hub.worker.start()

    @classmethod
    def stats(cls) -> dict:
        h = cls._hub()
        return dict(h.stats, source=h.source, cast=h.cast)

    @classmethod
    def stop_worker(cls):
        if cls.hub:
            cls.hub.web.clear()                # no web ask outlives the app
            if cls.hub.worker:
                cls.hub.worker.stop()
                cls.hub.worker.wait(2000)

    @classmethod
    def request(cls, kind: str, name: str, icon_path: str = "", size: int = 128, key: Optional[str] = None, web_name: str = "") -> Tuple[str, str]:
        """Returns (cache_key, base64 or ''). When '' is returned the icon arrives later via icon_ready."""
        hub = cls._hub()
        if kind == "hero":
            short = name.replace("npc_dota_hero_", "")
            key = f"hero_{short}"
            task = ("hero", key, short, "", hub.cast)
        else:
            key = key or ("item_" + re.sub(r"[^a-zA-Z0-9_]", "_", name))
            task = ("item", key, icon_path or "", name, hub.cast)
        pm = hub.cache.get(key) or hub.from_disk(key)
        if pm is not None:
            hub.stats["from_disk"] += 1
            return key, hub.b64_for(key, pm, size)
        hub.stats["requested"] += 1
        if icon_path:
            hub.paths[key] = icon_path
        if key in hub.pending:
            return key, ""
        hub.pending.add(key)
        if kind == "hero" and hub.source == "cdn":
            hub.cdn_for(key, then_game=(lambda: hub.worker.add(task)) if hub.worker else None)
                                                   # Steam first; when the CDN has nothing (or is
                                                   # unreachable), the game's own files answer
        elif kind != "hero" and hub.item_source == "web":
            hub.web.ask(key, web_name or name)                # the web only (no game files)
        elif hub.worker is not None:
            if kind != "hero" and hub.item_source in ("auto", "web"):
                hub.web_names[key] = web_name or name
            hub.worker.add(task)                              # game files first (heroes: Steam is the backup in "auto")
        else:
            hub.stats["missing"] += 1
            hub.pending.discard(key)
        return key, ""
