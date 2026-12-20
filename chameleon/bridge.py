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
from .presets import *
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
from .iconsrc import choose_icon_path


from .rpc import DiscordRPC
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
import queue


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
    _kineticsComputed = Signal(str, str)        # internal: worker thread -> GUI thread

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rpc = DiscordRPC()
        self.window = None
        self.database = None
        self.applier = None
        self.preset_manager = PresetManager()
        self.config = DEFAULT_CONFIG.copy()
        self._db_ready = False
        # one model read at a time, only for heroes the user actually opened, on a worker
        # thread - never on the window thread (see get_hero_catalog)
        self._kinetics_queue = queue.Queue()
        self._kinetics_attempted: set = set()
        self._kinetics_thread_on = False
        self._kineticsComputed.connect(self._on_kinetics_computed)
        self._injected_memo = (0.0, False, False)   # get_status memo (timestamp, vpk, stale)

    def _kick_kinetics(self, hero_name):
        """Ask for the hero's model read in the background (the model is
        multi-MB and its parse holds the GIL - reading it on the window thread froze the
        whole interface for seconds on every first hero click). One task per
        hero, deduplicated per session, never blocking the click that asked."""
        db = self.database
        if not db or not getattr(db, "vpk_readers", None):
            return
        if not (getattr(db, "hero_models", {}) or {}).get(hero_name):
            return                  # no model path: nothing a read would add, the other sources answered
        if db._kinetic_modifiers.get(hero_name) is not None:
            return                  # already known: the disk cache of an earlier run or an earlier read
        if hero_name in self._kinetics_attempted:
            return                  # tried this session already: a miss stays lazy, no read loop
        self._kinetics_attempted.add(hero_name)
        if not self._kinetics_thread_on:
            self._kinetics_thread_on = True
            threading.Thread(target=self._kinetic_worker_loop, daemon=True).start()
        self._kinetics_queue.put(hero_name)

    def _kinetic_worker_loop(self):
        while True:
            hero = self._kinetics_queue.get()
            db = self.database
            if not db:
                continue
            try:
                db._hero_model_modifiers(hero)     # the heavy read: worker thread, not the window
                kins = db.hero_kinetics(hero)       # now served from the memory cache
                if kins:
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
        self.database = database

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
            if stale and self.config.get("auto_reapply", True) and self.applier.active_overrides:
                self.statusChanged.emit("Dota 2 was updated - re-applying your picks against the "
                                        "new game files...")
                def reapply():
                    try:
                        self.applier.commit()
                    except Exception as ex:
                        log.error("auto re-apply failed: %s", ex)
                        self.statusChanged.emit("Auto re-apply failed - open the app and press Apply")
                threading.Thread(target=reapply, daemon=True).start()
        except Exception as ex:
            log.warning("startup repair: %s", ex)

    def mark_db_ready(self):
        self._db_ready = True
        self._startup_repair()

    @Slot(result=str)
    def get_heroes(self):
        if not self.database:
            return "[]"
        heroes = []
        for hn, hd in sorted(self.database.heroes.items(), key=lambda x: x[1].get("display_name", "")):
            heroes.append({"name": hn, "display_name": hd.get("display_name", hn), "attribute": hd.get("attribute", ""), "item_count": len(hd.get("items", []))})
        return json.dumps(heroes)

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
        try:
            return json.dumps([self._item_to_dict(item) for item in items.values()])
        except Exception as e:
            log.error(f"Error getting category items: {e}")
            return "[]"

    @Slot(result=str)
    def get_favorites(self):
        # the page needs the item's real catalog category to pick it correctly -
        # a favorite that is not a hero's item (a courier, a weather pack ...) used to keep
        # the LAST VIEWED category as its pick context, and picking it failed.
        cat_of = {}
        if self.database:
            for cat, items in getattr(self.database, "categories", {}).items():
                for n in items:
                    cat_of.setdefault(n, cat)
        out = []
        for n in (self.config.get("favorites", []) or []):
            it = self.database.items.get(n) if self.database else None
            if it:
                d = self._item_to_dict(it)
                d["category"] = cat_of.get(n, "")
                out.append(d)
        return json.dumps(out)

    @Slot(str, result=bool)
    def toggle_favorite(self, item_name):
        fav = list(self.config.get("favorites", []) or [])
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
        return json.dumps(self.config.get("favorites", []) or [])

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
        if sel not in [p["name"] for p in allp]:
            sel = "Default"
        return allp, sel

    def launch_params(self) -> str:
        allp, sel = self._launch_state()
        for p in allp:
            if p["name"] == sel:
                return p["params"]
        return self.config.get("launch_parameters", "")

    @Slot(result=str)
    def get_launch_presets(self):
        allp, sel = self._launch_state()
        return json.dumps({"presets": allp, "selected": sel, "flags": self.LAUNCH_FLAGS})

    @Slot(str)
    def save_preset(self, name):
        if not self.applier:
            return
        ap = self.applier
        self.preset_manager.save_preset(
            name, ap.active_overrides.copy(), {"styles": dict(ap.active_styles)}, ap.river_color_builder.color,
            {"path": ap.background_builder.background_path, "blur": int(self.config.get("bg_blur", 0) or 0), "dim": int(self.config.get("bg_dim", 10) or 0)},
            {h: list(rgb) for h, rgb in getattr(ap, "gem_colors", {}).items()})
        self.statusChanged.emit(f"Preset saved: {name}")

    @Slot(str)
    def load_preset(self, name):
        """Old preset files (with gems / frostbloom / background_path keys) still load; unknown keys are ignored."""
        preset = self.preset_manager.load_preset(name)
        if not preset or not self.applier:
            return
        ap, db = self.applier, self.database
        ap.active_overrides.clear()
        ap.active_styles.clear()
        for key, item_name in preset.get("overrides", {}).items():
            parts = key.split("::")
            if parts[0] == "kinetic":
                # a registry kinetic pick ("kinetic-<gem>") is not an items_game item: the
                # applier re-validates it against the hero's own data
                if ap.apply_kinetic(parts[1] if len(parts) > 1 else "", item_name):
                    pass
            elif parts[0] == "bugged" and item_name in db.items:
                # a bugged-item pick keeps its key (slot inside the key)
                ap.active_overrides[key] = item_name
            elif parts[0] in ("hero", "cat") and item_name in db.items:
                ap.active_overrides[key] = item_name
            # "gem::" socket-gem picks are NOT restored - the only gems now are
            # the kinetics (kinetic::) and the colours (gem_colors below, Terrorblade / Techies)
        for k, v in ((preset.get("settings") or {}).get("styles") or {}).items():
            if k in db.items:
                ap.active_styles[k] = v
        if preset.get("river_color"):
            ap.set_river_color(preset["river_color"])
        if hasattr(ap, "gem_colors"):
            ap.gem_colors.clear()
            for h, rgb in (preset.get("gem_colors") or {}).items():
                try:
                    ap.apply_gem_color(h, rgb)
                except Exception:
                    pass
        bg = preset.get("background") or {}
        path = bg.get("path") or preset.get("background_path") or ""
        ap.set_background(path)
        if path:
            self.config["bg_blur"], self.config["bg_dim"] = int(bg.get("blur", 0) or 0), int(bg.get("dim", 10) or 0)
        self.statusChanged.emit(f"Loaded preset: {name}")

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
        if self.applier:
            self.applier.set_background(path)
            self.config["background_path"] = path

    @Slot(int, int)
    def set_background_look(self, blur, dim):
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
        ok = bool(self.applier and self.applier.set_enabled(bool(on)))
        self.statusChanged.emit(("Selected: mod switched on" if on else "Selected: mod switched off") if ok else "Failed: nothing to switch")
        return ok

    # ---- updates / links / audio preview ----
    updateChecked = Signal(str)

    @Slot()
    def check_update(self):
        if not self.config.get("check_updates", True):
            return
        import threading
        from .updater import check
        threading.Thread(target=lambda: self.updateChecked.emit(json.dumps(check())), daemon=True).start()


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

    @Slot(str)
    def open_url(self, url):
        if str(url).startswith("https://"):
            QDesktopServices.openUrl(QUrl(url))

    @Slot(str, result=str)
    def get_preview(self, item_name):
        """Audio of a music pack / announcer / mega-kills pack, read from the game files ('' when the pack has no sound we can read)."""
        from .preview import find_sound, extract_audio, music_pack_ids, preview_sound_paths, announcer_pack_tokens, compiled
        db = self.database
        it = db.items.get(item_name) if db else None
        if not it:
            return ""
        raw = it.raw_item_data or {}

        def read_file(paths):
            for r in db.vpk_readers:
                for want in paths:
                    if want in r.files:
                        got = extract_audio(r.extract_to_bytes(want) or b"")
                        if got:
                            import base64
                            return json.dumps({"mime": got[0], "b64": base64.b64encode(got[1]).decode("ascii")})
            return ""

        # 1. the pack's own preview sounds (real data: "announcer_preview" / store preview .vsnd assets)
        own = preview_sound_paths(raw)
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
        if not self.applier:
            return False
        ok = self.applier.apply_style(item_name, style_id)
        if ok:
            self.statusChanged.emit(f"Style set: {item_name} -> {style_id}")
        return ok

    @Slot()
    def clear_all_overrides(self):
        if not self.applier:
            return
        self.applier.active_overrides.clear()
        self.applier.active_styles.clear()
        self.applier.disabled.clear()
        self.statusChanged.emit("All overrides cleared")

    @Slot(str, result=bool)
    def clear_style(self, item_name):
        if not self.applier:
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
        if not self.applier:
            return
        if key in self.applier.active_overrides:
            del self.applier.active_overrides[key]
        self.applier.disabled.discard(key)
        self.applier.on_removed(key)
        self.statusChanged.emit(f"Removed: {key}")

    @Slot(str, bool)
    def set_override_enabled(self, key, on):
        """Switch ONE selected item off / on without removing it (it is left out of the next build)."""
        if self.applier and key in self.applier.active_overrides:
            (self.applier.disabled.discard if on else self.applier.disabled.add)(key)

    @Slot(str)
    def set_river_color(self, color_name):
        if not self.applier:
            return
        self.applier.set_river_color("" if color_name == "default" else color_name)
        self.config["river_color"] = color_name
        self.statusChanged.emit(f"River color: {color_name}")

    @Slot(str, result=str)
    def get_hero_catalog(self, hero_name):
        if not self.database:
            return "{}"
        cat = self.database.get_hero_catalog(hero_name)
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
        return json.dumps(getattr(self.applier, "last_report", {}) if self.applier else {}, default=str)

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
        random.shuffle(pool)
        out = []
        for it in pool[:12]:
            d = self._item_to_dict(it)
            hd = self.database.heroes.get(it.used_by_hero, {})
            d["hero"] = it.used_by_hero
            d["hero_name"] = hd.get("display_name", it.used_by_hero)
            out.append(d)
        return json.dumps(out)

    @Slot(result=int)
    def clear_icon_cache(self):
        return IconManager.clear_disk_cache()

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
    def get_presets(self):
        return json.dumps(self.preset_manager.list_presets())

    @Slot(result=str)
    def get_config(self):
        return json.dumps(self.config)

    @Slot(result=str)
    def get_status(self):
        from .common import APP_VERSION
        if not self.database or not self._db_ready:
            return json.dumps({"status": "loading", "items": 0, "heroes": 0, "vpk": False, "dota_path": self.config.get("dota_path", ""), "version": APP_VERSION})
        # the answer is memoized for two seconds. This is called on every refresh (every
        # pick) and by the loading poll; each call read gameinfo_branchspecific.gi, stat()ed the
        # mod pak AND stat()ed the game paks for the staleness check - all on the window thread,
        # which with a live antivirus stalled the interface for tens of ms. Apply / restore paths
        # invalidate the memo themselves.
        gi = GameInfoManager(Path(self.config.get("dota_path", "")))
        now = time.time()
        if now - self._injected_memo[0] > 2.0:
            try:
                vpk = (self.applier.is_active() if self.applier else gi.is_injected()) \
                    if self.config.get("dota_path") else False
            except Exception:
                vpk = False
            try:
                stale = self._is_stale(gi)
            except Exception:
                stale = False
            self._injected_memo = (now, vpk, stale)
        _, vpk, stale = self._injected_memo
        return json.dumps({"status": "ready", "items": len(self.database.items), "heroes": len(self.database.heroes), "vpk": vpk, "dota_path": self.config.get("dota_path", ""), "stale": stale, "version": APP_VERSION})

    def _is_stale(self, gi) -> bool:
        """The mod is registered but Dota was updated since the last Apply -> it must be applied again."""
        try:
            last = self.config.get("applied_sig", "")
            return bool((self.applier.is_active() if self.applier else gi.is_injected()) and last and self.database and last != self.database._game_signature())
        except Exception:
            return False

    @Slot(result=str)
    def get_cache_size(self):
        return json.dumps({"size": CleanupManager.get_cache_size(), "formatted": CleanupManager.format_size(CleanupManager.get_cache_size())})

    @Slot(result=str)
    def get_pack_report(self):
        if not self.applier:
            return json.dumps({"items": {}, "total_files": 0, "total_kb": 0})
        report = getattr(self.applier, "last_pack_report", {}) or {}
        total_files = sum(r["files"] for r in report.values())
        total_kb = sum(r["bytes"] for r in report.values()) / 1024
        return json.dumps({"items": report, "total_files": total_files, "total_kb": round(total_kb, 1)})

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
        web_name = _clean(self.database.english_name(it)) if (it and self.database) else ""
        key, b64 = IconManager.request("item", item_name, _clean(icon_path), size, f"item_{it.item_id}" if it else None,
                                       web_name)
        return b64

    @Slot(str, str, result=bool)
    def set_gem_color(self, hero, color):
        """The user's own prismatic colour ('r,g,b' 0-255) for a hero's arcana, chosen in the palette."""
        if not self.applier:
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
        if not self.applier:
            return False
        return self.applier.clear_gem_color(hero)

    @Slot(str, str, str, str)
    def apply_skin(self, category, hero, item_name, slot):
        if not self.applier:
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
        if not self.applier:
            return
        self.applier.config = self.config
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
                time.sleep(0.003)                     # hand the CPU to the window thread after every message
            import sys
            old_switch = sys.getswitchinterval()
            sys.setswitchinterval(0.0005)             # the build is pure Python: let the window thread run often, or the progress card freezes
            try:
                success = self.applier.commit(progress_callback=cb)
            finally:
                sys.setswitchinterval(old_switch)
            self.applyResult.emit(success)
            self._injected_memo = (0.0, False, False)         # the state pill must re-read the disk now
            # the background failing must be SAID, not silently swallowed (the menu then just
            # keeps the last game, and the user has no idea why)
            try:
                bg = getattr(self.applier, "background_builder", None)
                if bg is not None and bg.background_path and bg.last_error:
                    self.statusChanged.emit(f"Error: background not applied - {bg.last_error}")
            except Exception:
                pass
        threading.Thread(target=apply_thread, daemon=True).start()

    @Slot()
    def restore_all(self):
        if not self.applier:
            return
        self.applier.restore()
        self._injected_memo = (0.0, False, False)         # the state pill must re-read the disk now
        self.statusChanged.emit("Restored.")

    @Slot()
    def launch_dota(self):
        if not self.applier:
            return
        params = self.launch_params()
        success = self.applier.launch_dota(params)
        self.launchResult.emit(success)
        if success:
            self.statusChanged.emit("Launching Dota 2")
        else:
            self.statusChanged.emit("Failed to launch Dota 2")

    @Slot(str)
    def delete_preset(self, name):
        self.preset_manager.delete_preset(name)
        self.statusChanged.emit(f"Deleted: {name}")

    @Slot()
    def clear_cache(self):
        c, s = CleanupManager.clear_cache()
        self.statusChanged.emit(f"Cleared {c} cache files")

    @Slot()
    def clear_icons(self):
        c, s = CleanupManager.clear_icons()
        self.statusChanged.emit(f"Cleared {c} icons")

    @Slot()
    def clear_backups(self):
        c, s = CleanupManager.clear_backups()
        self.statusChanged.emit(f"Cleared {c} backups")

    @Slot()
    def clear_logs(self):
        c, s = CleanupManager.clear_logs()
        self.statusChanged.emit("Cleared logs")

    @Slot()
    def clear_all_cache(self):
        c, s = CleanupManager.clear_all()
        self.statusChanged.emit(f"Cleared all: {c} files")

    @Slot()
    def cleanup_mod(self):
        if not self.applier:
            return
        self.applier.restore()
        self._injected_memo = (0.0, False, False)         # the state pill must re-read the disk now
        self.statusChanged.emit("Mod deleted, game restored.")

    @Slot(float, float, bool, bool)
    def save_hud_settings(self, hud_scale, minimap_scale, pack_resources, show_rarity_colors):
        # hud_scale / minimap_scale were features removed long ago - the keys were still
        # written here and then silently dropped by clean_config on every save. Only what exists
        # is written now; the parameters stay so the page can keep calling it as before.
        self.config["pack_resources"] = pack_resources
        self.config["show_rarity_colors"] = show_rarity_colors
        if self.window:
            self.window.save_config()
        self.statusChanged.emit("Settings saved")

    @Slot(str, str)
    def set_option(self, key, value):
        """Whitelisted string options from the settings page."""
        allowed = {"pack_mode": {"minimal", "full"}, "patch_hero_model": {"true", "false"},
                   "language": {"en", "ru"}, "item_language": None, "patch_signatures": {"true", "false"},
                   "particle_swap": {"off", "hero", "all"},
                   "icon_field": {"inventory", "auto", "preview"}, "icon_source": {"auto", "game", "cdn"},
                   "default_mode": {"auto", "replace", "create"},
                   "check_updates": {"true", "false"}, "show_rarity_colors": {"true", "false"}, "icon_item_source": {"game", "web", "auto"},   "discord_rpc": {"true", "false"}, "stock_models": {"true", "false"}, "effect_mode": {"slot", "hero", "both"}, "ui_density": {"s", "m", "l"},
                   "auto_reapply": {"true", "false"}}
        if key not in allowed or (allowed[key] is not None and value not in allowed[key]):
            return
        if key == "item_language" and not re.fullmatch(r"[a-z_]{3,20}", value or ""):
            return
        self.config[key] = (value == "true") if key in ("patch_hero_model", "patch_signatures", "discord_rpc", "stock_models", "check_updates", "show_rarity_colors", "auto_reapply") else value
        if key == "discord_rpc":
            self.rpc.configure(self.config.get("discord_rpc", True), self.config.get("language", "en"))
        if key == "language":
            self.rpc.lang = value if value in ("en", "ru") else "en"
        if key in ("icon_source", "icon_item_source"):
            # the tinted-picture fix is always on: it is part of the decoder, not a choice
            IconManager.configure(self.config.get("icon_source", "auto"), True, self.config.get("icon_item_source", "auto"))
        if key == "patch_signatures" and self.applier:
            self.applier.gameinfo.sign = (value == "true")
        if self.window:
            self.window.save_config()
        self.statusChanged.emit("Settings saved")

    @Slot(str)
    def set_launch_params(self, params):
        self.config["launch_parameters"] = params
        if self.window:
            self.window.save_config()
        self.statusChanged.emit(f"Launch params: {params}")

    @Slot(bool)
    def set_auto_restore(self, val):
        self.config["auto_restore_on_exit"] = val
        if self.window:
            self.window.save_config()
        self.statusChanged.emit("Settings saved")

    @Slot(bool)
    def set_auto_apply(self, val):
        self.config["auto_apply_on_select"] = val
        if self.window:
            self.window.save_config()
        self.statusChanged.emit("Settings saved")

    @Slot(str)
    def set_dota_path(self, path):
        self.config["dota_path"] = path
        if self.window:
            self.window.save_config()
        self.statusChanged.emit(f"Dota path: {path}")

    @Slot(result=str)
    def browse_dota_path(self):
        if not self.window:
            return ""
        p = QFileDialog.getExistingDirectory(self.window, "Select Dota 2 Directory")
        if p:
            self.config["dota_path"] = p
        if self.window:
            self.window.save_config()
        # a newly chosen folder loads the database right away - picking the folder in
        # Settings used to sit dead until the app was restarted by hand.
        if p and self.window and not getattr(self.window, "database", None):
            try:
                self.window.load_database()
                self.statusChanged.emit("Loading the new Dota 2 folder...")
            except Exception as ex:
                log.error(f"reload after path change: {ex}")
        return p

    @Slot()
    def rebuild_database(self):
        if DATA_FILE.exists():
            DATA_FILE.unlink()
        self.statusChanged.emit("Database cache deleted. Restart to rebuild.")

    @Slot()
    def save_config(self):
        if self.window:
            self.window.save_config()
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
        if not p and mode == "inventory":                  # no own icon at all: use any other picture of the item
            p = _clean(choose_icon_path(raw, "auto", item.icon_path))
        if not p and self.database:                        # the game lists some items twice, one copy without a picture
            p = _clean(self.database.sibling_icon(item))
        return p

    def _item_to_dict(self, item: SkinItem) -> dict:
        display_name = pretty_name(item.localized_name if item.localized_name and not item.localized_name.startswith("#") else item.name)
        for prefix in ["Item ", "Default "]:
            if display_name.startswith(prefix):
                display_name = display_name[len(prefix):]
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
        if item.item_slot:
            meta.append(item.item_slot.upper())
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
            "name": item.name, 
            "display_name": display_name, 
            "localized_name": item.localized_name if item.localized_name != item.name else "",
            "raw_token": raw_token,
            "item_id": item.item_id, "gem_color": (self.database.gem_color(item) if self.database and item.prefab == "socket_gem" else ""), "rarity": _clean(item.rarity), "icon_path": self._icon_path(item), "is_arcana": item.is_arcana, "is_persona": item.is_persona, "is_immortal": item.is_immortal, "is_bugged": item.is_bugged, "is_gem": item.is_gem, "item_slot": item.item_slot, "item_type": getattr(item, 'item_type', ''), "gem_type": item.gem_type, "meta": " · ".join(meta[:4]), "used_by_hero": item.used_by_hero, "ability_overrides": [{"ability_id": ao.ability_id, "icon": ao.icon} for ao in item.ability_overrides], "styles": [{"id": s.style_id, "name": s.name} for s in item.styles], "slots": getattr(item, 'slots', [item.item_slot] if item.item_slot else [])
        }

# ==============================================================================
# HTML UI
