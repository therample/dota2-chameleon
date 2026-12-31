"""
Discord Rich Presence (optional). Needs the `pypresence` package and a running Discord; without either it silently does nothing.
Updates go through a small worker thread (latest state wins, at most one update per `min_interval` seconds - Discord's limit is 15 s),
so the UI never waits for Discord.
"""
import asyncio
import threading
import time
from typing import Any, Callable, Optional

from .common import log

CLIENT_ID = "1563628624442298510"
REPO_URL = "https://github.com/therample/dota2-chameleon"

TEXT = {
    "en": {"details": "Dota 2 wardrobe", "button": "Download Chameleon", "home": "In the main menu", "heroes": "Choosing a hero",
           "hero": "Dressing {x}", "extras": "Browsing the catalog", "world": "Changing the menu background",
           "favs": "Looking at favorites", "queue": "Reviewing the selection", "queue_n": "Looking at {x} mods",
           "launch": "Setting up the launch", "presets": "Managing presets", "settings": "Tuning Chameleon",
           "apply": "Building the mod", "apply_n": "Building a mod of {x} changes",
           "gemcolor": "Picking a prismatic colour"},
    "ru": {"details": "Гардероб Dota 2", "button": "Скачать Chameleon", "home": "В главном меню", "heroes": "Выбирает героя",
           "hero": "Наряжает {x}", "extras": "Смотрит каталог", "world": "Меняет фон меню",
           "favs": "Смотрит избранное", "queue": "Проверяет выбор", "queue_n": "Смотрит свои моды: {x}",
           "launch": "Настраивает запуск", "presets": "Работает с пресетами", "settings": "Настраивает Chameleon",
           "apply": "Собирает мод", "apply_n": "Собирает мод из {x} изменений",
           "gemcolor": "Выбирает цвет призматика"},
}


class DiscordRPC:
    def __init__(self, presence_cls: Optional[Callable] = None, min_interval: float = 15.0, retry_interval: float = 30.0):
        self._cls = presence_cls
        self.min_interval, self.retry_interval = min_interval, retry_interval
        self.enabled = False
        self.lang = "en"
        self._state: Optional[str] = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._thread: Optional[threading.Thread] = None
        self._rpc: Any = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._start_time = time.time()
        self._last_sent = -float("inf")
        self._sent_state: Optional[str] = None

    # ---- public
    def configure(self, enabled: bool, lang: str = "en"):
        self.lang = lang if lang in TEXT else "en"
        if enabled and not self.enabled:
            self.enabled = True
            self._stop = False
            if not self._thread or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="discord-rpc", daemon=True)
                self._thread.start()
            self._wake.set()
        elif not enabled and self.enabled:
            self.enabled = False
            self._wake.set()

    def set_page(self, page: str, detail: str = ""):
        t = TEXT[self.lang]
        key = page if page in t else "home"
        if page in ("queue", "apply") and str(detail).strip().isdigit() and int(detail) > 0:
            key = page + "_n"
        state = t[key].format(x=detail) if "{x}" in t[key] else t[key]
        with self._lock:
            if self._state == state:
                return
            self._state = state
        if self.enabled:
            self._wake.set()

    def stop(self, timeout=1.5) -> bool:
        self._stop = True
        self.enabled = False
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=timeout)
            return not self._thread.is_alive()
        return True

    # All connection and loop operations belong to the RPC worker.
    def _connect(self):
        if self._cls is not None:
            self._rpc = self._cls(CLIENT_ID)
            self._rpc.connect()
            return
        from pypresence import AioPresence
        # The synchronous Presence.connect() replaces the constructor's event loop.
        # AioPresence.connect() reuses the running loop, including on failed IPC.
        loop = self._loop = asyncio.new_event_loop()
        self._rpc = AioPresence(CLIENT_ID, loop=loop)
        loop.run_until_complete(asyncio.wait_for(self._rpc.connect(), 2.0))

    def _close(self):
        rpc, loop = self._rpc, self._loop
        self._rpc = self._loop = None
        self._sent_state = None
        try:
            if loop is None:
                if rpc is not None:
                    rpc.close()
            else:
                writer = getattr(rpc, "sock_writer", None)
                if writer is not None:
                    # Windows IPC returns a transport; Unix uses a StreamWriter.
                    writer.close()
                    if hasattr(writer, "wait_closed"):
                        loop.run_until_complete(asyncio.wait_for(writer.wait_closed(), 0.5))
                    else:
                        loop.run_until_complete(asyncio.sleep(0))
        except Exception as ex:
            log.debug("Discord IPC close: %s", ex)
        finally:
            if loop is not None:
                asyncio.set_event_loop(None)
                loop.close()

    def _send(self, state: str) -> bool:
        try:
            if self._rpc is None:
                self._connect()
            t = TEXT[self.lang]
            sent = self._rpc.update(state=state, details=t["details"], start=self._start_time,
                                    large_image="icon", buttons=[{"label": t["button"], "url": REPO_URL}])
            if self._loop is not None:
                self._loop.run_until_complete(asyncio.wait_for(sent, 2.0))
            return True
        except Exception:
            self._close()
            raise

    def _run(self):
        retry_at = 0.0
        delay: Optional[float] = None
        try:
            while not self._stop:
                self._wake.wait(timeout=delay)
                self._wake.clear()
                delay = None
                if self._stop:
                    break
                if not self.enabled:
                    self._close()
                    retry_at = 0.0
                    continue
                with self._lock:
                    state = self._state or TEXT[self.lang]["home"]
                if state == self._sent_state:
                    continue
                left = max(retry_at, self._last_sent + self.min_interval) - time.monotonic()
                if left > 0:
                    delay = left
                    continue
                try:
                    self._send(state)
                    self._sent_state, self._last_sent = state, time.monotonic()
                except Exception as ex:
                    log.info("Discord RPC unavailable: %s", ex)
                    retry_at = time.monotonic() + self.retry_interval
                    delay = self.retry_interval
        finally:
            self._close()
