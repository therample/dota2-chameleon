from .qt import *
from .common import *
from .vpk_io import *
from .kv import *
from .slots import *
from .models import *
from .resolver import *
from .extras import *
from .cleanup import *
from .database import *
from .gameinfo import *
from .applier import *
from .presets import PresetManager, preset_name
from .jobs import PageWorker
from .selection import SavedSelection, restore_selection, unavailable_pick
from .kinetic import localized_name as kinetic_label
from .icons import *
# ==============================================================================
# BRIDGE
# ==============================================================================

def pretty_name(raw: str) -> str:
    """Readable name from a localized text or an internal token like '#DOTA_Item_Crown_Cursor' / 'crown_cursor_pack'."""
    s = _clean(raw).lstrip("#")
    if " " in s and not s.isupper():
        return s
    for pre in ("DOTA_Item_", "DOTA_Wearable_", "dota_item_", "item_"):
        if s.startswith(pre):
            s = s[len(pre):]
    return s.replace("_", " ").strip().title()


from . import prismatic
from .prismatic import hero_sets as prismatic_hero_sets
from .iconsrc import choose_icon_path, attribute_icons, missing_item_art


from .rpc import DiscordRPC
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
import queue
from .steam import SteamDetector


def _clean(v) -> str:
    """Never show None / 'None' / 'null' in the interface."""
    s = "" if v is None else str(v).strip()
    return "" if s.lower() in ("none", "null", "nil") else s


class ChameleonBridge(QObject):
    statusChanged = Signal(str)
    dbLoaded = Signal(bool)
    applyResult = Signal(bool)
    iconReady = Signal(str, str)
    # (hero_name, json list) - a hero page's kinetic gems once the hero's own model has
    # been read in the background. The FIRST answer of get_hero_catalog is instant and
    # may lack the model's own gems; when the background read finishes, this fires with
    # the complete list and the page shows them.
    kineticsReady = Signal(str, str)
    progressChanged = Signal(int, str, str)
    launchResult = Signal(bool)
    _applyFinished = Signal(bool)
    _pageFinished = Signal(str, int, str)
    pageResult = Signal(str, int, str)
    _kineticsComputed = Signal(str, str)        # internal: worker thread -> GUI thread

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rpc = DiscordRPC()
        self.window = None
        self.database = None
        self.applier = None
        self.preset_manager = PresetManager()
        self.config = DEFAULT_CONFIG.copy()
        self.busy = False
        self._auto_applying = False
        self._db_ready = False
        self._db_failed = False
        # one model read at a time, only for heroes the user actually opened, on a worker
        # thread - never on the window thread (see get_hero_catalog)
        self._kinetics_queue = queue.Queue()
        self._kinetics_attempted: set = set()
        self._kinetics_thread: Optional[threading.Thread] = None
        self._stopping = threading.Event()
        self._page_worker = PageWorker(self._page_data, self._pageFinished.emit)
        self._pageFinished.connect(self._publish_page_data)
        self._maintenance = ""
        self._update_thread: Optional[threading.Thread] = None
        self._applyFinished.connect(self._finish_apply)
        self._previous_report = {}
        self._kineticsComputed.connect(self._on_kinetics_computed)
        self._voice_previews = {}
        self._category_cache = {}
        self._attribute_cache = None
        self._injected_memo = (0.0, False, False)   # get_status memo (timestamp, vpk, stale)

    def _kick_kinetics(self, hero_name):
        """Ask for the hero's model read in the background (the model is
        multi-MB and its parse holds the GIL - reading it on the window thread froze the
        whole interface for seconds on every first hero click). One task per
        hero, deduplicated per session, never blocking the click that asked."""
        db = self.database
        if self._stopping.is_set() or not db or not getattr(db, "vpk_readers", None):
            return
        if not (getattr(db, "hero_models", {}) or {}).get(hero_name):
            return                  # no model path: nothing a read would add, the other sources answered
        if db._kinetic_modifiers.get(hero_name) is not None:
            return                  # already known: the disk cache of an earlier run or an earlier read
        if hero_name in self._kinetics_attempted:
            return                  # tried this session already: a miss stays lazy, no read loop
        self._kinetics_attempted.add(hero_name)
        if self._kinetics_thread is None:
            self._kinetics_thread = threading.Thread(target=self._kinetic_worker_loop, daemon=True, name="kinetics")
            self._kinetics_thread.start()
        self._kinetics_queue.put(hero_name)

    def stop_workers(self, timeout=1.0):
        deadline = time.monotonic() + timeout
        if not self._stopping.is_set() and self._kinetics_thread:
            while True:
                try:
                    self._kinetics_queue.get_nowait()
                except queue.Empty:
                    break
            self._kinetics_queue.put(None)
        self._stopping.set()
        done = self._page_worker.stop(timeout)
        for thread in (self._kinetics_thread, self._update_thread):
            if thread:
                thread.join(timeout=max(0.0, deadline - time.monotonic()))
                done = done and not thread.is_alive()
        if getattr(self, "_icons_connected", False):
            IconManager._hub().icon_ready.disconnect(self.iconReady)
            self._icons_connected = False
        return done

    def _kinetic_worker_loop(self):
        while not self._stopping.is_set():
            hero = self._kinetics_queue.get()
            if hero is None or self._stopping.is_set():
                return
            db = self.database
            if not db:
                continue
            try:
                db._hero_model_modifiers(hero)     # the heavy read: worker thread, not the window
                if self._stopping.is_set() or self.database is not db:
                    continue
                kins = db.hero_kinetics(hero)       # now served from the memory cache
                if kins and not self._stopping.is_set() and self.database is db:
                    self._kineticsComputed.emit(hero, json.dumps(kins))
            except Exception as ex:
                log.warning("kinetic worker: %s: %s", hero, ex)

    @Slot(str, str)
    def _on_kinetics_computed(self, hero, payload):
        self.kineticsReady.emit(hero, payload)

    def _connect_icons(self):
        hub = IconManager._hub()
        if not getattr(self, "_icons_connected", False):
            hub.icon_ready.connect(self.iconReady)
            self._icons_connected = True

    def set_window(self, window):
        self.window = window

    def set_database(self, database):
        self._page_worker.cancel("preview")
        self.database = database
        self._voice_previews = {}
        self._kinetics_attempted.clear()
        self._snd_files_cache = None
        self._category_cache.clear()
        self._attribute_cache = None

    def set_applier(self, applier):
        self.applier = applier
        self._startup_repair()

    def _startup_repair(self):
        """
        What makes a mod "fall off" between two runs of the app, answered at startup:
          * a Dota update replaces gameinfo_branchspecific.gi - our search-path lines vanish and
            the pak stops loading. The pak is still there, so the lines are simply put back;
          * a Dota update also makes the applied pak's items_game a copy of yesterday's file,
            which the match server will not agree with (the loadout "resets", most visibly in
            ranked). The saved picks are re-applied on their own, in the background, so the pak
            is always built against today's game files. Both need the picks: they are saved with
            every Apply and loaded back here (which is also why the queue is not empty after a
            restart).
        """
        if not self.applier or not getattr(self, "_db_ready", False):
            return
        try:
            if not self.applier.is_active():
                return
            self.applier.load_last_state()
            repaired = self.applier.repair_registration()
            stale = False
            try:
                last = self.config.get("applied_sig", "")
                stale = bool(last and self.database and last != self.database._game_signature())
            except Exception:
                pass
            if repaired:
                self.statusChanged.emit("Dota 2 update had unhooked the mod - the game files were "
                                        "re-linked, nothing else was touched")
            if (stale and self.applier.is_enabled() and self.config.get("auto_reapply", True)
                    and self.applier.has_selection()):
                self.statusChanged.emit("Dota 2 was updated - re-applying your picks against the "
                                        "new game files...")
                self._begin_apply(automatic=True)
        except Exception as ex:
            log.warning("startup repair: %s", ex)

    def mark_db_ready(self):
        self._db_failed = False
        self._db_ready = True
        if self._legacy_cursors():
            self.statusChanged.emit("Error: legacy cursor backup")
        self._startup_repair()

    def _legacy_cursors(self):
        return bool(self.applier and self.applier.cursors.legacy_file.is_file() is True)

    @Slot(result=str)
    def get_heroes(self):
        if not self.database:
            return "[]"
        heroes = []
        for hn, hd in sorted(self.database.heroes.items(), key=lambda x: x[1].get("display_name", "")):
            heroes.append({"name": hn, "display_name": hd.get("display_name", hn), "attribute": hd.get("attribute", ""),
                           "item_count": len(self.database.get_hero_skins(hn))})
        return json.dumps(heroes)

    @Slot(result=str)
    def get_attribute_icons(self):
        if not self.database:
            return "{}"
        if self._attribute_cache is None:
            self._attribute_cache = json.dumps({key: base64.b64encode(data).decode("ascii")
                                                for key, data in attribute_icons(self.database.vpk_readers).items()})
        return self._attribute_cache

    @Slot(str, result=str)
    def get_hero_skins(self, hero_name):
        if not self.database:
            return "[]"
        return json.dumps([self._item_to_dict(s) for s in self.database.get_hero_skins(hero_name)])

    @Slot(result=str)
    def get_catalog(self):
        """Groups -> categories with item counts (what the Catalog page draws)."""
        if not self.database:
            return "[]"
        groups = []
        for gid, cats in self.database.CATEGORY_GROUPS:
            entries = [{"id": c, "count": len(self.database.category_items(c))} for c in cats]
            groups.append({"id": gid, "cats": entries})
        return json.dumps(groups)

    @Slot(str, result=str)
    def get_category_items(self, category):
        if not self.database:
            return "[]"
        items = self.database.category_items(category)
        # A category contains only catalog data. Selection and favourites are
        # refreshed separately and do not invalidate thousands of item labels.
        profile = (self.config.get("language"), self.config.get("icon_field"), len(items))
        cached = self._category_cache.get(category)
        if cached and cached[0] is items and cached[1] == profile:
            self._category_cache[category] = self._category_cache.pop(category)
            return cached[2]
        try:
            compact = category == "loadings"
            payload = json.dumps([self._item_to_dict(item, compact=compact) for item in items.values()],
                                 ensure_ascii=False, separators=(",", ":"))
            if items:
                self._category_cache[category] = items, profile, payload
                while len(self._category_cache) > 4:
                    self._category_cache.pop(next(iter(self._category_cache)))
            return payload
        except Exception as e:
            log.error(f"Error getting category items: {e}")
            return "[]"

    @Slot(result=str)
    def get_favorites(self):
        # the page needs the item's real catalog category to pick it correctly -
        # a favorite that is not a hero's item (a courier, a weather pack ...) used to keep
        # the LAST VIEWED category as its pick context, and picking it failed.
        if not self.database:
            return "[]"
        out = []
        for n in self._favorite_names():
            it = self.database.items.get(n)
            if it and not self.database.is_system_item(it):
                d = self._item_to_dict(it)
                d["category"] = next((cat for cat, items in self.database.categories.items() if n in items), "")
                out.append(d)
        return json.dumps(out)

    def _favorite_names(self):
        aliases = getattr(self.database, "catalog_aliases", {})
        names = self.config.get("favorites", []) or []
        return list(dict.fromkeys(aliases.get(n, n) for n in names if isinstance(n, str)))

    @Slot(str, result=bool)
    def toggle_favorite(self, item_name):
        fav = self._favorite_names()
        now = item_name not in fav
        if now:
            fav.append(item_name)
        else:
            fav.remove(item_name)
        self.config["favorites"] = fav
        if self.window:
            self.window.save_config()
        return now

    @Slot(result=str)
    def get_favorite_names(self):
        return json.dumps(self._favorite_names())

    BUILTIN_LAUNCH = [
        {"name": "Default", "params": "-novid"},
        {"name": "Performance", "params": "-novid -high -nojoy"},
        {"name": "Low latency", "params": "-novid -high +fps_max 0"},
        {"name": "Windowed borderless", "params": "-novid -windowed -noborder"},
        {"name": "Console", "params": "-novid -console"},
        {"name": "DirectX 11", "params": "-novid -dx11"},
        {"name": "Vulkan", "params": "-novid -vulkan"},
    ]
    LAUNCH_FLAGS = [("-novid", "Skip intro video"), ("-console", "Enable console"), ("-high", "High CPU priority"),
                    ("-windowed", "Windowed"), ("-noborder", "Borderless"), ("-fullscreen", "Fullscreen"),
                    ("-dx11", "DirectX 11"), ("-vulkan", "Vulkan"), ("-nojoy", "Disable joystick")]

    def _launch_state(self):
        custom = [p for p in (self.config.get("launch_presets") or []) if isinstance(p, dict) and p.get("name")]
        allp = [dict(p, builtin=True) for p in self.BUILTIN_LAUNCH] + [dict(p, builtin=False) for p in custom]
        sel = self.config.get("launch_preset") or "Default"
        if not any(p["name"] == sel and p["params"] == self.launch_params() for p in allp):
            sel = ""
        return allp, sel

    def launch_params(self) -> str:
        return self.config.get("launch_parameters", "")

    @Slot(result=str)
    def get_launch_presets(self):
        allp, sel = self._launch_state()
        return json.dumps({"presets": allp, "selected": sel, "params": self.launch_params(), "flags": self.LAUNCH_FLAGS})

    @Slot(str, result=bool)
    def save_preset(self, name):
        if not self.applier:
            return False
        ap = self.applier
        saved = self.preset_manager.save_preset(
            name, ap.active_overrides.copy(),
            {"styles": dict(ap.active_styles), "disabled": sorted(ap.disabled)},
            ap.river_color_builder.color,
            {"path": ap.background_builder.background_path, "blur": int(self.config.get("bg_blur", 0) or 0),
             "dim": int(self.config.get("bg_dim", 10) or 0)},
            {h: list(rgb) for h, rgb in ap.gem_colors.items()})
        self.statusChanged.emit(f"Preset saved: {name}" if saved else f"Error saving preset: {name}")
        return saved

    @Slot(str, result=bool)
    def load_preset(self, name):
        preset = self.preset_manager.load_preset(name)
        if self.busy or not preset or not self.applier:
            return False
        bg = preset.get("background")
        try:
            if isinstance(bg, dict) and bg.get("path"):
                blur, dim = int(bg.get("blur", 0) or 0), int(bg.get("dim", 10) or 0)
            else:
                blur = dim = None
            if not restore_selection(self.applier, preset):
                return False
        except Exception as exc:
            log.warning("Failed to load preset %s: %s", name, exc, exc_info=True)
            return False
        if blur is not None:
            self.set_background_look(blur, dim)
        self.statusChanged.emit(f"Loaded preset: {name}")
        return True

    # ---- menu background (blur / dim) ----
    @Slot(result=str)
    def get_background_state(self):
        if not self.applier:
            return "{}"
        bg = self.applier.background_builder
        return json.dumps({"path": bg.background_path, "ffmpeg": bool(bg.ffmpeg_path()), "blur": int(self.config.get("bg_blur", 0) or 0),
                           "dim": int(self.config.get("bg_dim", 10) or 0)})

    @Slot(str)
    def set_background(self, path):
        if self.applier and not self.busy:
            self.applier.set_background(path)

    @Slot(int, int)
    def set_background_look(self, blur, dim):
        if self.busy:
            return
        self.config["bg_blur"] = max(0, min(30, int(blur)))
        self.config["bg_dim"] = max(0, min(90, int(dim)))
        if self.window:
            self.window.save_config()

    @Slot()
    def browse_background(self):
        if not self.window or not self.applier:
            return
        p = QFileDialog.getOpenFileName(self.window, "Select a video or picture", "", "Video or picture (*.webm *.mp4 *.mov *.mkv *.avi *.gif *.png *.jpg *.jpeg *.webp)")[0]
        if p:
            self.set_background(p)
            self.statusChanged.emit(f"Selected: background {Path(p).name}")

    # ---- the game's own effect list (Frostbloom, Gold Drop, ...), seasonal particles from the files ----
    @Slot(result=bool)
    def get_mod_enabled(self):
        return bool(self.applier.is_enabled()) if self.applier else True

    @Slot(bool, result=bool)
    def set_mod_enabled(self, on):
        try:
            ok = bool(self.applier and not self.busy and self.applier.set_enabled(bool(on)))
        except OSError as exc:
            log.error("Could not switch mod: %s", exc)
            ok = False
        if ok:
            self._injected_memo = (0.0, False, False)
        self.statusChanged.emit(("Selected: mod switched on" if on else "Selected: mod switched off") if ok else "Failed: cannot switch mod. Close Dota 2 and check game files or re-apply.")
        return ok

    # ---- updates / links / audio preview ----
    updateChecked = Signal(str)

    @Slot()
    def check_update(self):
        if self._stopping.is_set() or not self.config.get("check_updates", True) or getattr(self, "_checking", False):
            return
        import threading
        from .updater import check
        self._checking = True

        def check_version():
            try:
                result = check()
                if not self._stopping.is_set():
                    self.updateChecked.emit(json.dumps(result))
            finally:
                self._checking = False

        self._update_thread = threading.Thread(target=check_version, daemon=True, name="check-update")
        self._update_thread.start()


    @Slot(result=bool)
    def star_check(self):
        """Counts a successful Apply; asks for a GitHub star on the 2nd one and then on every 4th (unless dismissed for good)."""
        n = int(self.config.get("apply_count", 0) or 0) + 1
        self.config["apply_count"] = n
        if self.window:
            self.window.save_config()
        return bool((n == 2 or (n > 2 and n % 4 == 2)) and not self.config.get("star_hidden", False))

    @Slot()
    def star_hide(self):
        self.config["star_hidden"] = True
        if self.window:
            self.window.save_config()

    @Slot()
    def open_licenses(self):
        root = Path(__file__).resolve().parent.parent
        notices = root / "OPEN-SOURCE-LICENSES.txt"
        if not notices.is_file():
            notices = root / "THIRD_PARTY.md"
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(notices))):
            self.statusChanged.emit("Error: could not open license notices")

    @Slot(str)
    def open_url(self, url):
        from .updater import RELEASES_URL
        if url in (RELEASES_URL, "https://github.com/therample/dota2-chameleon", "https://t.me/chameleontool"):
            QDesktopServices.openUrl(QUrl(url))

    def get_preview(self, item_name, cancelled=lambda: False):
        """Audio of a music pack / announcer / mega-kills pack, read from the game files ('' when the pack has no sound we can read)."""
        from .preview import find_sound, extract_audio, music_pack_ids, preview_sound_paths, announcer_pack_tokens, compiled
        db = self.database
        previews = self._voice_previews
        it = db.items.get(item_name) if db else None
        if not it:
            return ""
        raw = it.raw_item_data or {}

        def read_file(paths, **metadata):
            for r in db.vpk_readers:
                for want in paths:
                    if cancelled() or self.database is not db:
                        return ""
                    if want in r.files:
                        got = extract_audio(r.extract_to_bytes(want) or b"")
                        if got and not cancelled():
                            import base64
                            return json.dumps({"mime": got[0], "b64": base64.b64encode(got[1]).decode("ascii"),
                                               **metadata})
            return ""

        # 1. the pack's own preview sounds (real data: "announcer_preview" / store preview .vsnd assets)
        own = preview_sound_paths(raw)
        if item_name in db.announcers or item_name in db.mega_kills:
            # Start with Valve's samples, then cycle through the exact VO folder.
            # A substring search here can play mega-kills in the announcer tab.
            from .soundevents import pack_scripts_of, _stem
            if item_name not in previews:
                mods = [v for v in (raw.get("visuals") or {}).values() if isinstance(v, dict)]
                pool = set()
                for script in pack_scripts_of(mods):
                    if self.applier and _stem(script).endswith("_killing_spree") == (item_name in db.mega_kills):
                        pool.update(self.applier._sound_index().recordings(_stem(script)))
                if pool:
                    own = [path for path in own if path in pool]
                extra = sorted(pool.difference(own))
                random.shuffle(extra)
                if cancelled():
                    return ""
                previews[item_name] = (own + extra, 0)
            pool, start = previews[item_name]
            for offset in range(min(len(pool), 8)):
                pos = (start + offset) % len(pool)
                got = read_file(compiled(pool[pos]), position=pos + 1, total=len(pool))
                if cancelled():
                    return ""
                previews[item_name] = (pool, (pos + 1) % len(pool))
                if got:
                    return got
            if pool:
                return ""
        if own:
            for p in own:
                got = read_file(compiled(p))
                if got:
                    return got
        # 2. the pack's own folder (music ids / announcer script tokens) in the game's sound files
        names = music_pack_ids(raw, db.music_ids())
        kind = "music" if names else "announcer"
        if kind == "announcer":
            names = announcer_pack_tokens(raw)
        # the game's sound file list is built once and reused (a pack's preview used to
        # collect every sounds/music + sounds/vo path of every VPK on each click - tens of
        # thousands of strings copied again and again)
        files = getattr(self, "_snd_files_cache", None)
        if files is None:
            files = []
            for r in db.vpk_readers:
                files.extend(f for f in r.files if f.startswith(("sounds/music/", "sounds/vo/")))
                if cancelled() or self.database is not db:
                    return ""
            self._snd_files_cache = files
        hit = find_sound(files, kind, names)
        if not hit:
            return ""
        return read_file(compiled(hit)) if not hit.endswith("_c") else read_file([hit])

    @Slot(str, str)
    def rpc_state(self, page, detail):
        self.rpc.set_page(page, detail)

    @Slot(str, str)
    def save_launch_preset(self, name, params):
        name = (name or "").strip()[:40]
        params = re.sub(r"[^\w\s\-\+\.\=:/,]", "", params or "").strip()[:300]
        if not name or name in [p["name"] for p in self.BUILTIN_LAUNCH]:
            self.statusChanged.emit("Failed: choose another preset name")
            return
        custom = [p for p in (self.config.get("launch_presets") or []) if p.get("name") != name]
        custom.append({"name": name, "params": params})
        self.config["launch_presets"] = custom
        self.config["launch_preset"] = name
        self.config["launch_parameters"] = params
        if self.window:
            self.window.save_config()
        self.statusChanged.emit(f"Selected: launch preset {name}")

    @Slot(str)
    def delete_launch_preset(self, name):
        self.config["launch_presets"] = [p for p in (self.config.get("launch_presets") or []) if p.get("name") != name]
        if self.config.get("launch_preset") == name:
            self.config["launch_preset"] = "Default"
            self.config["launch_parameters"] = self.BUILTIN_LAUNCH[0]["params"]
        if self.window:
            self.window.save_config()

    @Slot(str)
    def select_launch_preset(self, name):
        allp, _ = self._launch_state()
        for p in allp:
            if p["name"] == name:
                self.config["launch_preset"] = name
                self.config["launch_parameters"] = p["params"]
                if self.window:
                    self.window.save_config()
                self.statusChanged.emit(f"Selected: launch preset {name}")
                return

    @Slot(str, int, result=bool)
    def apply_style(self, item_name, style_id):
        if self.busy or not self.applier:
            return False
        ok = self.applier.apply_style(item_name, style_id)
        if ok:
            self.statusChanged.emit(f"Style set: {item_name} -> {style_id}")
        return ok

    @Slot()
    def clear_all_overrides(self):
        if self.busy or not self.applier:
            return
        self.applier.active_overrides.clear()
        self.applier.active_styles.clear()
        self.applier.disabled.clear()
        self.applier.persona_parts.clear()
        self.applier.gem_colors.clear()
        self.applier.river_color_builder.clear()
        self.applier.background_builder.clear()
        self.statusChanged.emit("All overrides cleared")

    @Slot(str, result=bool)
    def clear_style(self, item_name):
        if self.busy or not self.applier:
            return False
        return self.applier.clear_style(item_name)

    @Slot(str, result=str)
    def get_active_style(self, item_name):
        if not self.applier:
            return ""
        style_id = self.applier.active_styles.get(item_name)
        return str(style_id) if style_id is not None else ""

    @Slot(str)
    def remove_override(self, key):
        if self.busy or not self.applier:
            return
        if key in self.applier.active_overrides:
            del self.applier.active_overrides[key]
        self.applier.disabled.discard(key)
        self.applier.on_removed(key)
        self.statusChanged.emit(f"Removed: {key}")

    @Slot(str, bool)
    def set_override_enabled(self, key, on):
        """Switch ONE selected item off / on without removing it (it is left out of the next build)."""
        if not self.busy and self.applier and key in self.applier.active_overrides:
            name = self.applier.active_overrides[key]
            if on and not unavailable_pick(self.applier.database, key, name):
                self.applier.disabled.discard(key)
            else:
                self.applier.disabled.add(key)

    @Slot(str)
    def set_river_color(self, color_name):
        if self.busy or not self.applier:
            return
        self.applier.set_river_color("" if color_name == "default" else color_name)
        self.statusChanged.emit(f"River color: {color_name}")

    @Slot(str, result=str)
    def get_hero_catalog(self, hero_name):
        if not self.database:
            return "{}"
        cat = self.database.get_hero_catalog(hero_name, self.config.get("language", "en"), include_socket_gems=False)
        # the catalog is answered AT ONCE (the hero's model is never read
        # here); when the model's own gems are not in the cache yet, a background worker
        # reads that ONE model and the page gets the rest via kineticsReady.
        self._kick_kinetics(hero_name)
        short = (hero_name or "").replace("npc_dota_hero_", "")
        gem_set_keys = prismatic_hero_sets(short)
        kinetics = []
        try:
            kinetics = cat.get("kinetics", []) or []
        except Exception:
            kinetics = []
        return json.dumps({
            "slots": [{"slot": g["slot"], "title": g["title"], "items": [self._item_to_dict(i) for i in g["items"]]}
                      for g in cat["slots"]],
            "arcanas": [self._item_to_dict(i) for i in cat["arcanas"]],
            "personas": [self._item_to_dict(i) for i in cat["personas"]],
            "taunts": [],
            # the Gems tab offers the kinetic REGISTRY gems only (below) - the socket-gem
            # items are the same kinetics reached another way, so they are not shown twice. The
            # colour palette (color_gem) is offered only to the heroes whose files can really
            # take a gem colour - Terrorblade and Techies.
            "gems": [],
            "kinetics": kinetics,
            "color_gem": bool(gem_set_keys),
            "gem_sets": [prismatic.RECOLOR_SETS[k]["name"] for k in gem_set_keys
                         if k in prismatic.RECOLOR_SETS],
            "gem_color": list(getattr(self.applier, "gem_colors", {}).get(hero_name, ())),
        })

    @Slot(result=str)
    def get_cursor_packs(self):
        """The cursor packs there are, which one Dota itself keeps live (equipped in the game)
        and which one this app installed - so the Cursors page can say why a pack may not show."""
        if not self.applier:
            return json.dumps({"packs": [], "live": "", "installed": ""})
        try:
            return json.dumps(self.applier.cursors.packs_state())
        except Exception as ex:
            log.error(f"cursor packs: {ex}")
            return json.dumps({"packs": [], "live": "", "installed": ""})

    @Slot(result=str)
    def get_applied_counts(self):
        """How many mods are picked per hero and per hero slot - drives the badges in the UI."""
        per_hero: Dict[str, int] = {}
        per_slot: Dict[str, int] = {}
        if self.applier:
            for key in self.applier.active_overrides:
                if key in self.applier.disabled:
                    continue
                parts = key.split("::")
                if parts[0] in ("hero", "bugged", "kinetic") and len(parts) >= 3:
                    per_hero[parts[1]] = per_hero.get(parts[1], 0) + 1
                    per_slot[f"{parts[1]}::{parts[2]}"] = per_slot.get(f"{parts[1]}::{parts[2]}", 0) + 1
                # no "gem::" counting - socket gems are no longer a pick kind
        return json.dumps({"heroes": per_hero, "slots": per_slot})

    @Slot(result=str)
    def get_build_report(self):
        """What the last Apply actually did, item by item (modifier counts, packed files, problems)."""
        return json.dumps(self._report(), default=str)

    def _report(self):
        return self._previous_report if self.busy else getattr(self.applier, "last_report", {})

    @Slot(result=str)
    def get_item_languages(self):
        return json.dumps(self.database.available_languages() if self.database else [])

    @Slot(result=str)
    def get_featured(self):
        """Random showcase of arcanas / personas / immortals / legendaries for the Home page
        (the pool itself is database.showcase_items: wearable hero cosmetics only - a taunt,
        a courier or a loading screen never makes the showcase)."""
        if not self.database:
            return "[]"
        import random
        pool = self.database.showcase_items()
        # Prefer different heroes over several pieces of the same set. The
        # database returns a copy, so this cannot reorder its cached pool.
        random.shuffle(pool)
        picks, rest, heroes = [], [], set()
        for item in pool:
            if item.used_by_hero in heroes:
                rest.append(item)
                continue
            heroes.add(item.used_by_hero)
            picks.append(item)
            if len(picks) == 12:
                break
        picks.extend(rest[:12 - len(picks)])
        out = []
        for it in picks:
            d = self._item_to_dict(it)
            hd = self.database.heroes.get(it.used_by_hero, {})
            d["hero"] = it.used_by_hero
            d["hero_name"] = hd.get("display_name", it.used_by_hero)
            out.append(d)
        return json.dumps(out)

    @Slot(result=str)
    def get_icon_stats(self):
        return json.dumps(IconManager.stats())

    @Slot(result=str)
    def get_river_colors(self):
        opts = self.applier.river_color_builder.options() if self.applier else {}
        return json.dumps(["default"] + sorted(opts.keys()))

    @Slot(result=str)
    def get_active_overrides(self):
        if not self.applier:
            return "{}"
        return json.dumps({
            "overrides": self.applier.active_overrides,
            "styles": self.applier.active_styles,
            "river_color": self.applier.river_color_builder.color,
            "disabled": sorted(self.applier.disabled),
            "background": self.applier.background_builder.background_path,
            "gem_colors": {h: list(rgb) for h, rgb in getattr(self.applier, "gem_colors", {}).items()},
        })

    @Slot(result=str)
    def get_selected_items(self):
        """Restore cards and translated labels even if the hero page hasn't been opened."""
        if not self.applier or not self.database:
            return "{}"
        out = {}
        for key, name in self.applier.active_overrides.items():
            item = self.database.items.get(name)
            entry = {"unavailable": unavailable_pick(self.database, key, name)}
            if item and not entry["unavailable"]:
                entry["item"] = self._item_to_dict(item)
            parts = key.split("::")
            if len(parts) == 3 and parts[0] == "hero":
                entry["title"] = self.database.slot_resolver.title(parts[1], parts[2], self.config.get("language", "en"))
            out[key] = entry
        return json.dumps(out)

    @Slot(result=str)
    def get_presets(self):
        return json.dumps(self.preset_manager.list_presets())

    @Slot(str, result=str)
    def get_preset_name(self, name):
        return preset_name(name)

    @Slot(result=str)
    def get_preset_summaries(self):
        """Only send metadata for the first five items. Images use the normal lazy cache."""
        rows = [self._preset_summary(name) for name in self.preset_manager.list_presets()]
        return json.dumps(rows, ensure_ascii=False, separators=(",", ":"))

    def _preset_summary(self, name):
        db = self.database
        ru = self.config.get("language") == "ru"
        row = {"name": name, "count": 0, "items": [], "extra": "", "error": False}
        saved = SavedSelection.parse(self.preset_manager.load_preset(name))
        if saved is None:
            row.update(error=True, extra="Не удалось прочитать файл" if ru else "Cannot read preset")
            return row
        aliases = getattr(db, "catalog_aliases", {})
        missing = 0
        for key, original in saved.picks.items():
            if not isinstance(original, str) or not db:
                missing += 1
                continue
            current = aliases.get(original, original)
            item = db.items.get(current)
            gem = db.kinetic_gem(current) if key.startswith("kinetic::") else None
            if not gem and (not item or unavailable_pick(db, key, current)):
                missing += 1
                continue
            if len(row["items"]) >= 5:
                continue
            if gem:
                card = {"name": current, "localized_name": "", "display_name": kinetic_label(gem, db.localization),
                        "item_id": None, "icon_path": KINETIC_GEM_ICON, "presentation": "", "is_kinetic": True}
            else:
                card = self._item_to_dict(item)
            row["items"].append(card)
        extras = []
        if saved.river:
            extras.append("Река" if ru else "River")
        if saved.background:
            extras.append("Фон" if ru else "Background")
        if saved.colors:
            extras.append(("Цвета" if ru else "Colors") + f" × {len(saved.colors)}")
        if missing:
            row["error"] = missing == len(saved.picks) and not extras
            extras.append(("Недоступно" if ru else "Unavailable") + f" × {missing}")
        row["count"] = len(saved.picks) + len(saved.colors) + bool(saved.background) + bool(saved.river)
        row["extra"] = " · ".join(extras)
        return row

    @Slot(result=str)
    def get_config(self):
        return json.dumps({k: v for k, v in self.config.items() if k not in RUNTIME_KEYS and k != "favorites"})

    @Slot(result=str)
    def get_status(self):
        from .common import APP_VERSION
        if not self.database or not self._db_ready:
            return json.dumps({"status": "error" if self._db_failed else "loading",
                               "language": self.config.get("language", "en"),
                               "items": 0, "heroes": 0, "vpk": False,
                               "profile_error": getattr(self.window, "_profile_error", False) is True,
                               "dota_path": self.config.get("dota_path", ""), "version": APP_VERSION})
        # the answer is memoized for two seconds. This is called on every refresh (every
        # pick) and by the loading poll; each call read gameinfo_branchspecific.gi, stat()ed the
        # mod pak AND stat()ed the game paks for the staleness check - all on the window thread,
        # which with a live antivirus stalled the interface for tens of ms. Apply / restore paths
        # invalidate the memo themselves.
        now = time.monotonic()
        if now - self._injected_memo[0] > 2.0:
            try:
                path = self.config.get("dota_path")
                vpk = bool(path) and (self.applier.is_active() if self.applier else GameInfoManager(Path(path)).is_injected())
            except Exception:
                vpk = False
            stale = vpk and self._is_stale()
            self._injected_memo = (now, vpk, stale)
        _, vpk, stale = self._injected_memo
        return json.dumps({"status": "ready", "items": getattr(self.database, "visible_count", len(self.database.items)),
                           "heroes": len(self.database.heroes), "vpk": vpk, "dota_path": self.config.get("dota_path", ""),
                           "stale": stale, "enabled": self.get_mod_enabled(), "version": APP_VERSION,
                           "legacy_cursors": self._legacy_cursors()})

    def _is_stale(self) -> bool:
        """The mod is registered but Dota was updated since the last Apply -> it must be applied again."""
        try:
            last = self.config.get("applied_sig", "")
            return bool(last and self.database and last != self.database._game_signature())
        except Exception:
            return False

    @Slot(str, int, str, result=bool)
    def request_page_data(self, kind, ticket, value):
        if self._stopping.is_set() or kind not in ("preview", "size", "clear", "icons"):
            return False
        if kind in ("clear", "icons"):
            if self.busy or self._maintenance:
                self.statusChanged.emit("Error: wait for the current build")
                return False
            self._maintenance = kind
            if kind == "icons":
                IconManager.begin_clear()
        return self._page_worker.request(kind, ticket, value)

    @Slot(str)
    def cancel_page_data(self, kind):
        if kind in ("preview", "size"):
            self._page_worker.cancel(kind)

    def _page_data(self, kind, value, cancelled):
        if kind == "preview":
            return self.get_preview(value, cancelled)
        if kind == "size":
            size = CleanupManager.get_cache_size(cancelled)
            return CleanupManager.format_size(size)
        if kind == "icons":
            return str(IconManager.purge_files())
        count, _ = CleanupManager.clear_cache(cancelled)
        return str(count)

    @Slot(str, int, str)
    def _publish_page_data(self, kind, ticket, result):
        if kind in ("icons", "clear"):
            self._maintenance = ""
            if kind == "icons":
                IconManager.end_clear()
            if not result:
                self.statusChanged.emit("Error: cannot clear cache")
            elif kind == "clear":
                self.statusChanged.emit(f"Cleared {result} cache files")
        if not self._stopping.is_set():
            self.pageResult.emit(kind, ticket, result)

    @Slot(result=str)
    def get_pack_report(self):
        report = self._report()
        return json.dumps({"items": report.get("pack_items", {}), "total_files": report.get("total_files", 0),
                           "packed_files": report.get("packed_files", 0),
                           "total_kb": round(report.get("total_bytes", 0) / 1024, 1)})

    @Slot("QStringList")
    def discard_icon_requests(self, keys):
        IconManager.discard_requests(set(keys))

    @Slot(str, int, result=str)
    def get_hero_icon(self, hero_name, size):
        key, b64 = IconManager.request("hero", hero_name, "", size)
        return b64

    @Slot(str, int, result=str)
    def get_hero_portrait_icon(self, hero_name, size):
        # Uses IconManager's asynchronous VPK extraction/cache and iconReady signal,
        # exactly like the compact hero icons; only the source texture differs.
        key, b64 = IconManager.request("hero_portrait", hero_name, "", size)
        return b64

    @Slot(str, result=str)
    def get_home_art(self, hero):
        """Use the installed game's existing loading screens, decoded off the UI thread."""
        if hero not in ("crystal_maiden", "faceless_void", "razor"):
            return ""
        path = f"loadingscreens/ti6_keyart_{hero}/loadingscreen"
        return IconManager.request("art", hero, path, 1024, "art_" + hero)[1]

    @Slot(str, str, int, result=str)
    def get_item_icon(self, combined_name, icon_path, size):
        item_name = combined_name.split("@@@")[0]
        it = self.database.items.get(item_name) if self.database else None
        if it is None and item_name.startswith("kinetic-"):
            # a kinetic registry gem - the ONE standard gem icon everywhere, and never
            # the web (the registry name is no item on the market)
            return IconManager.request("item", item_name, _clean(icon_path), size)[1]
        # the web sources (the market, the wiki) are English-only: a localized name never finds
        # a picture there, so the ENGLISH name is what travels - that is why "web loads none"
        web_name = (_clean(self.database.english_name(it))
                    if it and self.config.get("icon_item_source") in ("web", "auto") else "")
        path = self._icon_path(it) if it else _clean(icon_path)
        key, b64 = IconManager.request("item", item_name, path, size, f"item_{it.item_id}" if it else None,
                                       web_name)
        return b64

    @Slot(str, str, result=bool)
    def set_gem_color(self, hero, color):
        """The user's own prismatic colour ('r,g,b' 0-255) for a hero's arcana, chosen in the palette."""
        if self.busy or not self.applier:
            return False
        ok = False
        try:
            ok = self.applier.apply_gem_color(hero, [float(c) for c in str(color).split(",")])
        except Exception:
            ok = False
        self.statusChanged.emit("Gem colour set" if ok else "This hero's arcana cannot take a custom colour")
        return ok

    @Slot(str, result=bool)
    def clear_gem_color(self, hero):
        if self.busy or not self.applier:
            return False
        return self.applier.clear_gem_color(hero)

    @Slot(str, str, str, str)
    def apply_skin(self, category, hero, item_name, slot):
        if self.busy or not self.applier:
            return
        ok = True
        if category in ("hero", "heroes"):
            ok = self.applier.apply_hero_skin(hero, item_name, slot)
        elif category == "gems":
            ok = self.applier.apply_gem(hero, item_name)
        elif category == "kinetics":
            ok = self.applier.apply_kinetic(hero, item_name)
        elif category == "bugged":
            ok = self.applier.apply_bugged_item(hero, item_name)
        else:
            ok = self.applier.apply_category(category, item_name)
        self.statusChanged.emit(f"Selected: {item_name}" if ok else f"Failed: {item_name} cannot be applied here")

    @Slot()
    def apply_all(self):
        if self.busy:
            self.statusChanged.emit("Error: wait for the current build")
            if self._auto_applying:
                self.applyResult.emit(False)
            return
        if not self.applier or self.path_pending() or self._maintenance or self._stopping.is_set():
            self.statusChanged.emit("Error: build busy or folder change pending restart")
            self.applyResult.emit(False)
            return
        self._begin_apply(automatic=False)

    def _begin_apply(self, *, automatic):
        self.busy = True
        self._auto_applying = automatic
        self._previous_report = getattr(self.applier, "last_report", {})
        # Workers use a stable snapshot. Only the two build results are copied back.
        self.applier.config = dict(self.config)
        if not automatic:
            self.statusChanged.emit("Applying changes...")
        def apply_thread():
            def cb(msg):
                if msg.startswith("@@"):
                    try:
                        pct, stage, detail = msg[2:].split("|", 2)
                        self.progressChanged.emit(int(pct), stage, detail)
                    except ValueError:
                        pass
                else:
                    self.statusChanged.emit(msg)
            import sys
            old_switch = sys.getswitchinterval()
            sys.setswitchinterval(0.0005)             # the build is pure Python: let the window thread run often, or the progress card freezes
            try:
                success = self.applier.commit() if automatic else self.applier.commit(progress_callback=cb)
            except Exception:
                log.exception("Unexpected build failure")
                success = False
            finally:
                sys.setswitchinterval(old_switch)
            self._applyFinished.emit(success)
        try:
            threading.Thread(target=apply_thread, daemon=True, name="apply").start()
        except RuntimeError as ex:
            log.error("Cannot start build: %s", ex)
            self._finish_apply(False)

    @Slot(bool)
    def _finish_apply(self, success):
        automatic = self._auto_applying
        if success:
            for key in RUNTIME_KEYS:
                if key in self.applier.config:
                    self.config[key] = self.applier.config[key]
        self.applier.config = self.config
        self._previous_report = {}
        self._injected_memo = (0.0, False, False)
        self.busy = self._auto_applying = False
        if automatic:
            if success:
                self.save_config()
                if self._report().get("problems"):
                    self.statusChanged.emit("Error: partial auto re-apply - see Settings > Build report")
            else:
                self.statusChanged.emit("Error: auto re-apply failed - open the app and press Apply")
        else:
            self.applyResult.emit(success)

    def path_pending(self):
        return bool(self.applier and self.config.get("dota_path")
                    and Path(self.config["dota_path"]) != self.applier.dota_path)

    @Slot(result=bool)
    def restore_all(self):
        if not self.applier or self.busy:
            self.statusChanged.emit("Error: wait for the current build")
            return False
        ok = self.applier.restore()
        self._injected_memo = (0.0, False, False)
        if ok and self.window:
            self.window.save_config()
        if ok:
            self.statusChanged.emit("Error: legacy cursor backup" if self._legacy_cursors() else "Restored.")
        else:
            error = getattr(self.applier, "last_restore_error", "")
            self.statusChanged.emit(f"Error: {error}" if error else "Error: restore failed. Close Dota 2 and retry.")
        return ok

    @Slot()
    def launch_dota(self):
        if self.busy or not self.applier:
            return
        params = self.launch_params()
        success = self.applier.launch_dota(params)
        self.launchResult.emit(success)
        if success:
            self.statusChanged.emit("Launching Dota 2")
        else:
            self.statusChanged.emit("Failed to launch Dota 2")

    @Slot(str, result=bool)
    def delete_preset(self, name):
        deleted = self.preset_manager.delete_preset(name)
        self.statusChanged.emit(f"Deleted: {name}" if deleted else f"Error deleting preset: {name}")
        return deleted

    @Slot(str, str, result=bool)
    def set_option(self, key, value):
        """Persist a validated setting before applying any side effects."""
        if self.busy:
            self.statusChanged.emit("Error: wait for the current build")
            return False
        if key in SWITCHES and value in ("true", "false"):
            updated = value == "true"
        elif key in CHOICES and value in CHOICES[key]:
            updated = value
        elif key == "item_language" and re.fullmatch(r"[a-z_]{3,20}", value or ""):
            updated = value
        else:
            return False
        previous = self.config.get(key)
        self.config[key] = updated
        if self.window and self.window.save_config() is False:
            if previous is None:
                self.config.pop(key, None)
            else:
                self.config[key] = previous
            return False
        if key == "pack_resources" and self.applier:
            self.applier.pack_resources = self.config[key]
        if key == "discord_rpc":
            self.rpc.configure(self.config.get("discord_rpc", True), self.config.get("language", "en"))
        if key == "language":
            self.rpc.lang = value if value in ("en", "ru") else "en"
        if key in ("icon_source", "icon_item_source", "icon_field"):
            # the tinted-picture fix is always on: it is part of the decoder, not a choice
            IconManager.configure(self.config.get("icon_source", "auto"), True, self.config.get("icon_item_source", "auto"),
                                  self.config.get("icon_field", "inventory"))
        if key == "patch_signatures" and self.applier:
            self.applier.gameinfo.sign = (value == "true")
        if key != "teleport_tab":
            self.statusChanged.emit("Settings saved")
        return True

    @Slot(str)
    def set_launch_params(self, params):
        self.config["launch_parameters"] = params
        self.config["launch_preset"] = next(
            (p["name"] for p in self._launch_state()[0] if p["params"] == params), "")
        if self.window:
            self.window.save_config()

    @Slot(result=str)
    def browse_dota_path(self):
        if not self.window or getattr(self.window, "_loading", False) is True:
            return ""
        if self._legacy_cursors():
            self.statusChanged.emit("Error: legacy cursor backup")
            return ""
        p = QFileDialog.getExistingDirectory(self.window, "Select Dota 2 Directory")
        if not p:
            return ""
        if not SteamDetector.is_dota(Path(p)):
            self.statusChanged.emit("Error: select the Dota 2 folder containing game/dota/pak01_dir.vpk")
            return ""
        if self.busy or (self.applier and self.applier.is_active()):
            self.statusChanged.emit("Error: restore the current mod before changing folders")
            return ""
        previous = self.config.get("dota_path", "")
        self.config["dota_path"] = p
        if self.window.save_config() is False:
            self.config["dota_path"] = previous
            return ""
        if not self.window.database:
            try:
                self.window.load_database()
                self.statusChanged.emit("Loading the new Dota 2 folder...")
            except Exception as ex:
                log.error(f"reload after path change: {ex}")
                self._db_failed = True
                self.dbLoaded.emit(False)
        return p

    @Slot(result=bool)
    def rebuild_database(self):
        if self.busy:
            self.statusChanged.emit("Error: wait for the current build")
            return False
        try:
            DATA_FILE.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Cannot delete catalog: %s", exc)
            self.statusChanged.emit("Error: cannot clear cache")
            return False
        self.statusChanged.emit("Database cache deleted. Restart to rebuild.")
        return True

    @Slot()
    def save_config(self):
        if self.window and self.window.save_config() is False:
            return
        self.statusChanged.emit("Settings saved")

    @Slot()
    def start_move(self):
        if self.window and self.window.windowHandle():
            self.window.windowHandle().startSystemMove()

    @Slot(str)
    def start_resize(self, edge):
        if self.window and self.window.windowHandle():
            edges = {
                'n': Qt.Edge.TopEdge, 's': Qt.Edge.BottomEdge, 'e': Qt.Edge.RightEdge, 'w': Qt.Edge.LeftEdge,
                'ne': Qt.Edge.TopEdge | Qt.Edge.RightEdge, 'nw': Qt.Edge.TopEdge | Qt.Edge.LeftEdge,
                'se': Qt.Edge.BottomEdge | Qt.Edge.RightEdge, 'sw': Qt.Edge.BottomEdge | Qt.Edge.LeftEdge
            }
            self.window.windowHandle().startSystemResize(edges.get(edge, Qt.Edge.LeftEdge))

    @Slot()
    def minimize_window(self):
        if self.window:
            self.window.showMinimized()

    @Slot()
    def toggle_maximize_window(self):
        if self.window:
            if self.window.isMaximized():
                self.window.showNormal()
            else:
                self.window.showMaximized()

    @Slot()
    def close_window(self):
        if self.window:
            self.window.close()

    def _icon_path(self, item: SkinItem) -> str:
        raw = item.raw_item_data or {}
        mode = self.config.get("icon_field", "inventory")
        p = _clean(choose_icon_path(raw, mode, item.icon_path if mode == "auto" else ""))
        if not p and mode != "auto":
            p = _clean(choose_icon_path(raw, "auto", item.icon_path))
        if not p and self.database:                        # the game lists some items twice, one copy without a picture
            p = _clean(self.database.sibling_icon(item))
        return p

    def _item_presentation(self, item):
        if not self.database:
            return ""
        for category in ("courier_effects", "team_teleports"):
            if item.name in self.database.categories.get(category, {}):
                return category
        if missing_item_art(item.icon_path, self.database.vpk_readers):
            return "text"
        return ""

    def _item_to_dict(self, item: SkinItem, *, compact=False) -> dict:
        display_name = pretty_name(item.localized_name if item.localized_name and not item.localized_name.startswith("#") else item.name)
        for prefix in ["Item ", "Default "]:
            if display_name.startswith(prefix):
                display_name = display_name[len(prefix):]
        card = {
            "name": item.name,
            "display_name": getattr(self.database, "teleport_labels", {}).get(item.name, display_name),
            "localized_name": item.localized_name if item.localized_name != item.name else "",
            "item_id": item.item_id, "icon_path": "" if compact else self._icon_path(item), "rarity": _clean(item.rarity),
            "item_slot": item.item_slot, "used_by_hero": item.used_by_hero,
            "styles": [{"id": s.style_id, "name": s.name} for s in item.styles],
        }
        aliases = getattr(self.database, "catalog_search_aliases", {}).get(item.name)
        if aliases:
            card["aliases"] = aliases
        # A loading screen carries no hero abilities or socket data. Avoid
        # repeating unused metadata for every item sent through WebChannel.
        if compact and not (item.is_arcana or item.is_persona or item.is_gem or item.is_immortal or item.is_bugged):
            # get_item_icon resolves the current profile's art by name, on first visibility.
            # Do not compute or transmit paths and empty hero metadata for thousands of screens.
            return {k: v for k, v in card.items() if v or k in ("item_id", "name", "display_name")}
        meta = []
        if item.rarity:
            meta.append(item.rarity.title())
        if item.is_arcana:
            meta.append("ARCANA")
        if item.is_immortal:
            meta.append("IMMORTAL")
        if item.is_persona:
            meta.append("PERSONA")
        if item.is_gem:
            meta.append("GEM")
        if item.is_bugged:
            meta.append("BUGGED")
        if item.item_slot and item.item_slot != "none":
            title = (self.database.slot_resolver.title(item.used_by_hero, item.item_slot, self.config.get("language", "en"))
                     if self.database and item.used_by_hero else item.item_slot)
            meta.append(title.upper())
        if item.gem_type and item.is_gem:
            meta.append(item.gem_type.upper())
        ability_count = len(item.ability_overrides)
        if ability_count > 0:
            meta.append(f"{ability_count} ABILITY OVRS")
        style_count = len(item.styles)
        if style_count > 0:
            meta.append(f"{style_count} STYLES")
        
        raw_token = ""
        if item.raw_item_data:
            raw_token = item.raw_item_data.get("item_name", "")
        
        return {
            **card,
            "raw_token": raw_token,
            "presentation": self._item_presentation(item),
            "gem_color": self.database.gem_color(item) if self.database and item.prefab == "socket_gem" else "",
            "is_arcana": item.is_arcana, "is_persona": item.is_persona, "is_immortal": item.is_immortal,
            "is_bugged": item.is_bugged, "is_gem": item.is_gem, "item_type": item.item_type,
            "gem_type": item.gem_type, "meta": " · ".join(meta[:4]),
            "ability_overrides": [{"ability_id": ao.ability_id, "icon": ao.icon} for ao in item.ability_overrides],
            "slots": item.slots,
        }

# ==============================================================================
# HTML UI
