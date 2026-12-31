import ctypes
from ctypes import wintypes

from . import chromium
from .atomic import atomic_write

chromium.configure()

from .qt import *
from PySide6.QtCore import QEvent
from .common import *
from .vpk_io import *
from .kv import *
from .models import *
from .database import *
from .applier import *
from .presets import *
from .icons import *
from .cleanup import *
from .bridge import *
from .steam import *


class ChameleonWindow(QMainWindow):
    db_loaded_signal = Signal(bool)
    status_signal = Signal(str)
    database_ready = Signal(object)

    def __init__(self):
        super().__init__()
        self._native_applied = False
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(1000, 640)
        self.resize(1200, 800)
        self._loading = False
        self._closing = threading.Event()
        self._exit_pending = False
        self.config = self.load_config()
        self.database = None
        self.applier = None
        self.bridge = ChameleonBridge()
        self.bridge.set_window(self)
        self.bridge.applyResult.connect(self._save_applied)
        self.bridge.config = self.config
        self.bridge.rpc.configure(self.config.get('discord_rpc', True), self.config.get('language', 'en'))
        IconManager._hub()
        IconManager.configure(self.config.get('icon_source', 'auto'), True, self.config.get('icon_item_source', 'auto'),
                              self.config.get('icon_field', 'inventory'))
        self.bridge._connect_icons()
        self.setup_ui()
        # the native frame is applied in showEvent, on the first show only
        self.db_loaded_signal.connect(self._on_db_loaded)
        self.db_loaded_signal.connect(self.bridge.dbLoaded)
        self.status_signal.connect(lambda msg: self.bridge.statusChanged.emit(msg))
        self.database_ready.connect(self._publish_database)
        self.auto_detect_paths()


    def load_config(self):
        cfg = DEFAULT_CONFIG.copy()
        self._profile_error = False
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict) or not isinstance(raw.get("dota_path", ""), str):
                raise ValueError("Invalid settings or installation path")
            cfg.update(clean_config(raw))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError) as exc:
            # Never auto-detect a different installation or restore a mod with fallback settings.
            self._profile_error = True
            cfg.update(auto_restore_on_exit=False, auto_reapply=False, discord_rpc=False, check_updates=False)
            log.error("Cannot load settings, automatic game changes suspended: %s", exc)
        return cfg

    def _save_applied(self, ok):
        if ok:
            self.save_config()

    def _on_db_loaded(self, ok):
        if ok and self.database:
            IconManager.set_vpk_readers(self.database.vpk_readers)
        elif not ok:
            # The WebChannel can connect after this signal. Keep the error
            # available to the first status poll and allow a new folder.
            self.bridge._db_failed = True
            self.database = None

    def save_config(self):
        try:
            if getattr(self, "_profile_error", False) is True:
                if not self.config.get("dota_path"):
                    return False
                # Preserve the damaged profile before an explicit folder selection starts recovery.
                suffix = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                atomic_write(CONFIG_DIR / f"config-{suffix}.bak", CONFIG_FILE.read_bytes())
            content = json.dumps(clean_config(self.config), ensure_ascii=False, indent=2)
            atomic_write(CONFIG_FILE, content.encode("utf-8"))
            self._profile_error = False
        except (OSError, TypeError, ValueError) as exc:
            log.error("Saving settings failed: %s", exc)
            self.status_signal.emit("Error: could not save settings")
            return False
        return True

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        central.setObjectName("centralWidget")
        central.setStyleSheet("#centralWidget { background: #070707; }")
        central.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.web_view = QWebEngineView()
        self.web_view.page().setBackgroundColor(QColor("#070707"))
        from PySide6.QtWebEngineCore import QWebEngineSettings
        attr = QWebEngineSettings.WebAttribute
        for flag in (attr.LocalContentCanAccessFileUrls, attr.LocalContentCanAccessRemoteUrls,
                     attr.JavascriptCanOpenWindows, attr.JavascriptCanAccessClipboard,
                     attr.AllowRunningInsecureContent):
            self.web_view.settings().setAttribute(flag, False)
        self.web_view.setAcceptDrops(False)
        self.web_channel = QWebChannel(self.web_view)
        self.web_channel.registerObject("chameleon", self.bridge)
        self.web_view.page().setWebChannel(self.web_channel)
        html = chromium.interface_html(font_cache=CACHE_DIR / "fonts")
        self.web_view.setHtml(html, QUrl("qrc:///"))
        layout.addWidget(self.web_view)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "web_view"):
            # Frameless-window occlusion detection is off to prevent flicker. Explicitly
            # pause browser frame callbacks only when Windows actually minimizes us.
            self.web_view.page().setVisible(not self.isMinimized())

    def showEvent(self, event):
        super().showEvent(event)
        # Only on the first show. Re-applying the native frame on every show event
        # (each restore from minimize) forced a SetWindowPos(SWP_FRAMECHANGED) - Windows
        # re-frames and repaints the whole window, which reads as a flash on every un-minimize.
        if not self._native_applied:
            self._apply_native_corners()

    def _apply_native_corners(self):
        if sys.platform != "win32":
            self._native_applied = True
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            dwmapi = ctypes.windll.dwmapi

            # 64-bit-safe signatures for the window style calls
            user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
            user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t

            GWL_STYLE = -16
            style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
            user32.SetWindowLongPtrW(hwnd, GWL_STYLE, style | 0x00040000 | 0x00C00000)

            dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
            dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(ctypes.c_int(0x002c2c2c)), 4)

            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)
            self._native_applied = True
        except Exception:
            pass


    def nativeEvent(self, eventType, message):
        if sys.platform == "win32" and eventType == b"windows_generic_MSG" and self._native_applied:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0083 and msg.wParam:  # WM_NCCALCSIZE
                try:
                    user32 = ctypes.windll.user32
                    user32.IsZoomed.argtypes = [wintypes.HWND]
                    user32.IsZoomed.restype = wintypes.BOOL
                    if user32.IsZoomed(msg.hWnd):
                        rgrc = wintypes.RECT.from_address(int(msg.lParam))
                        frame = user32.GetSystemMetrics(32)
                        pad = user32.GetSystemMetrics(92)
                        rgrc.left += frame + pad
                        rgrc.top += frame + pad
                        rgrc.right -= frame + pad
                        rgrc.bottom -= frame + pad
                except Exception:
                    pass
                return True, 0
        return super().nativeEvent(eventType, message)

    def auto_detect_paths(self):
        if getattr(self, "_profile_error", False) is True:
            self.db_loaded_signal.emit(False)
            return
        steam_path = SteamDetector.detect_steam()
        if steam_path:
            self.config["steam_path"] = str(steam_path)
        # Never silently install into a different library if a saved path is offline.
        saved = self.config.get("dota_path")
        dota_path = Path(saved) if saved else (SteamDetector.detect_dota(steam_path) if steam_path else None)
        if dota_path and SteamDetector.is_dota(dota_path):
            self.config["dota_path"] = str(dota_path)
            self.save_config()
            self.load_database()
            return
        if steam_path:
            self.status_signal.emit("Dota 2 not found")
        else:
            self.status_signal.emit("Steam not found")
        self.db_loaded_signal.emit(False)

    def load_database(self):
        if self._loading or self._closing.is_set():
            return
        self._loading = True
        self.bridge._db_failed = False
        self.status_signal.emit("Loading database...")
        path = Path(self.config["dota_path"])
        language = self.config.get("item_language") or "english"
        options = dict(self.config)

        def progress(message):
            if self._closing.is_set():
                raise InterruptedError("Closing during catalog load")
            self.status_signal.emit(message)

        def load_thread():
            result = None
            try:
                database = SkinDatabase(path)
                database.item_language = language
                if database.initialize(progress_callback=progress) and not self._closing.is_set():
                    database.available_languages()
                    if not self._closing.is_set():
                        applier = SkinApplier(path, database, options)
                        applier.cursors._vpk_pack_folders()
                        result = applier
            except Exception as exc:
                if not self._closing.is_set():
                    log.exception("Database load error")
                    self.status_signal.emit(f"Error: {exc}")
            finally:
                self.database_ready.emit(result)

        threading.Thread(target=load_thread, name="catalog", daemon=True).start()

    @Slot(object)
    def _publish_database(self, applier):
        self._loading = False
        if self._closing.is_set():
            # The first close hid the window while the loader unwound. Qt only emits
            # lastWindowClosed for visible windows, so complete the deferred exit here.
            self._complete_close()
            return
        if applier is not None:
            try:
                self.applier = applier
                self.applier.config = self.config
                self.applier.pack_resources = self.config.get("pack_resources", True)
                self.applier.gameinfo.sign = self.config.get("patch_signatures", False)
                self.database = applier.database
                self.bridge.set_database(self.database)
                self.bridge.set_applier(self.applier)
                self.bridge.mark_db_ready()
            except Exception:
                log.exception("Cannot initialize the mod builder")
                self.applier = self.database = None
        self.db_loaded_signal.emit(self.database is not None)

    def _complete_close(self):
        if self.close() and QApplication.quitOnLastWindowClosed():
            QApplication.quit()

    def closeEvent(self, event):
        if self._loading:
            self._closing.set()
            event.ignore()
            self.hide()
            return
        if self.bridge.busy:
            event.ignore()
            self.status_signal.emit("Error: wait for the build to finish before closing")
            return
        if not self._exit_pending:
            self.hide()
            if self.config.get("auto_restore_on_exit", True) and self.applier and not self.bridge.restore_all():
                self.show()
                event.ignore()
                return
            self._exit_pending = True
            self._closing.set()
        # Keep the Qt owners and event loop alive while a read or IPC call completes.
        workers = self.bridge.stop_workers(timeout=0)
        icons = IconManager.stop_worker(timeout_ms=0)
        discord = self.bridge.rpc.stop(timeout=0)
        if not (workers and icons and discord):
            event.ignore()
            QTimer.singleShot(40, self._complete_close)
            return
        self.save_config()
        event.accept()


def main():
    sys.setswitchinterval(0.001)      # worker threads (icons, builds) share the GIL with the window thread: switch often, or the window stutters
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    icon = Path(__file__).resolve().parent.parent / "changer.ico"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    app.setFont(QFont("Segoe UI", 10))
    window = ChameleonWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
