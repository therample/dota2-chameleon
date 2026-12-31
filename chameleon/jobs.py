"""One serial worker for optional page data and user-requested cache maintenance."""
import logging
import threading
from typing import Optional


class PageWorker:
    def __init__(self, process, publish):
        self._process = process
        self._publish = publish
        self._condition = threading.Condition()
        self._pending: dict[str, tuple[int, str, threading.Event]] = {}
        self._current: dict[str, threading.Event] = {}
        self._stopping = False
        self._thread: Optional[threading.Thread] = None

    def request(self, kind, ticket, value):
        with self._condition:
            if self._stopping:
                return False
            self.cancel(kind)
            self._pending[kind] = ticket, value, threading.Event()
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="page-data")
                self._thread.start()
            self._condition.notify()
            return True

    def cancel(self, kind):
        with self._condition:
            self._pending.pop(kind, None)
            if kind in self._current:
                self._current[kind].set()

    def stop(self, timeout=1.0):
        with self._condition:
            self._stopping = True
            self._pending.clear()
            for cancel in self._current.values():
                cancel.set()
            self._condition.notify()
        if self._thread:
            self._thread.join(timeout=timeout)
            return not self._thread.is_alive()
        return True

    def _run(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._stopping or self._pending)
                if self._stopping:
                    return
                kind = next(iter(self._pending))
                ticket, value, cancel = self._pending.pop(kind)
                self._current[kind] = cancel
            try:
                result = self._process(kind, value, cancel.is_set)
            except Exception:
                logging.getLogger("Chameleon").exception("Page job failed: %s", kind)
                result = ""
            with self._condition:
                self._current.pop(kind, None)
                if not cancel.is_set():
                    self._publish(kind, ticket, result)
            del result, value, cancel
