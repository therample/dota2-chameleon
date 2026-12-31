from .common import *
from .atomic import atomic_output, atomic_write
import tempfile
from contextlib import contextmanager
from .deps import BaseIndex, walk
from .itemdef import *
from .itemdef import merge_asset_modifiers
from .vpk_io import *
from .kv import *
from .slots import *
from .models import *
from .resolver import *
from .extras import *
from .database import *
from .gameinfo import *
from . import soundevents
from .soundevents import SoundEventIndex, pack_scripts_of
from . import prismatic
from . import kinetic as kinetic_mod
from . import couriers as courier_mod
from .prismatic import RECOLOR_SETS, hero_sets
from .cursors import CursorPackInstaller
from .selection import VOICE_SLOTS, exclusive_categories, restore_selection
# ==============================================================================
# SKIN APPLIER
# ==============================================================================

CARRIER_SLOT = "__main__"


def _cursor_pack_folder(mods: List[dict]) -> str:
    """The game-folder pack a cursor item names: resource/cursor/<valve|workshop>/<pack>."""
    for v in mods:
        for key in ("modifier", "asset"):
            folder = normalise_path(str(v.get(key) or "")).rstrip("/")
            if folder.startswith("resource/cursor/"):
                return folder[len("resource/cursor/"):]
            if folder and "/" in folder and not folder.endswith((".cur", ".ani", ".bmp")):
                low = folder.lower()
                if low.startswith("valve/") or low.startswith("workshop/"):
                    return folder
    return ""


# What an emblem's visuals hold besides the aura the selection ring carries: the aura itself and the
# loadout-screen copies (particle_create, scale, pedestal) are not needed once the ring is swapped.
_AURA_TYPES = frozenset({"particle_create", "particle", "entity_scale", "portrait_background_model"})


def _emblem_without_aura(src: dict) -> Optional[dict]:
    """The emblem with its aura and loadout-only modifiers taken out, or None when nothing is left
    (the attack effect of the Diretide emblems is what is left, for example)."""
    vis = src.get("visuals")
    if not isinstance(vis, dict):
        return None
    keep = {}
    for k, v in vis.items():
        if is_modifier_key(k) and isinstance(v, dict):
            if str(v.get("type", "")).lower() in _AURA_TYPES or str(v.get("asset", "")).lower() == "npc_dota_loadout_generic":
                continue
        keep[k] = v
    if not any(is_modifier_key(k) and isinstance(v, dict) for k, v in keep.items()):
        return None
    return dict(src, visuals=keep)


class SkinApplier:
    MAX_PACK_BYTES = 1024 * 1024 * 1024

    def __init__(self, dota_path: Path, database: 'SkinDatabase', config: Optional[dict] = None):
        self.dota_path = dota_path
        self.database = database
        self.config = config if config is not None else {}
        self.override_dir = CACHE_DIR / "override_build"
        self.gameinfo = GameInfoManager(dota_path, sign=bool((config or {}).get('patch_signatures', False)))
        self.active_overrides: Dict[str, str] = {}
        self._data_changed = False
        self.disabled: set = set()
        self.persona_parts: Dict[str, dict] = {}
        self.pack_resources: bool = self.config.get("pack_resources", True)
        self.river_color_builder = RiverColorVPKBuilder(database.vpk_readers)
        self.background_builder = BackgroundVPKBuilder(database.vpk_readers)
        self.cursors = CursorPackInstaller(dota_path, database.vpk_readers)
        self.cursor_pack = ""                         # the pack folder to install ("" = stock)
        self._packed_resources: Set[str] = set()
        self.last_report = self._load_report()
        self.last_restore_error = ""
        self._build_lock = threading.Lock()
        self._build_index: Optional[BaseIndex] = None
        self.active_styles: Dict[str, int] = {}
        self._generated_sounds: Dict[str, bytes] = {}
        self._voice_stats: dict = {}
        self.gem_colors: Dict[str, Tuple[int, int, int]] = {}   # hero -> chosen prismatic colour
        self._generated_colors: Dict[str, bytes] = {}   # recoloured files of the current build
        self._kinetic_models: Dict[str, bytes] = {}      # hero models patched for kinetic gems

    def _load_report(self) -> dict:
        path = CACHE_DIR / "last_build_report.json"
        try:
            if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
                return {}
            report = json.loads(path.read_text(encoding="utf-8"))
            if (not isinstance(report, dict) or report.get("installation") != self.cursors.installation
                    or not isinstance(report.get("overrides"), list)
                    or any(type(report.get(key)) is not int or report[key] < 0
                           for key in ("total_files", "total_bytes", "packed_files", "problems"))
                    or any(not isinstance(report.get(key, {}), dict)
                           for key in ("background", "cursors", "pack_items", "voices", "missing_references"))):
                return {}
            for entry in report["overrides"]:
                if (not isinstance(entry, dict) or not isinstance(entry.get("key"), str)
                        or not isinstance(entry.get("item"), str) or not isinstance(entry.get("targets", []), list)
                        or not isinstance(entry.get("modifiers", {}), dict)
                        or type(entry.get("replaces_particles", 0)) is not int):
                    return {}
            for stats in report.get("pack_items", {}).values():
                if not isinstance(stats, dict) or any(type(stats.get(k)) is not int or stats[k] < 0
                                                      for k in ("files", "bytes")):
                    return {}
            lists = [report.get("background", {}).get("replaced", []), *report.get("missing_references", {}).values()]
            if any(not isinstance(row, list) or not all(isinstance(s, str) for s in row) for row in lists):
                return {}
            return report
        except (OSError, ValueError, RecursionError):
            return {}

    def apply_style(self, item_name: str, style_id: int) -> bool:
        item = self.database.items.get(item_name)
        if not item or not item.styles:
            return False
        if not any(s.style_id == style_id for s in item.styles):
            return False
        self.active_styles[item_name] = style_id
        return True

    def clear_style(self, item_name: str) -> bool:
        return self.active_styles.pop(item_name, None) is not None

    # ---- one pick per (category, prefab): Dire and Radiant towers/creeps are different prefabs and can both be set
    def _cat_key(self, cat: str, item: SkinItem) -> str:
        prefab = (str(item.prefab).split() or ["x"])[0]
        return f"cat::{cat}::{prefab}"

    def apply_category(self, cat: str, item_name: str) -> bool:
        item = self.database.category_items(cat).get(item_name)
        if not item:
            return False
        if cat in ("taunts", "gems"):
            return False                     # taunts / gems need a hero: use apply_taunt / apply_gem
        key = self._cat_key(cat, item)
        exclusive = exclusive_categories(cat)
        if exclusive:
            # The different prefabs share a single visual target.
            for other in list(self.active_overrides):
                if self.category_of_key(other) in exclusive:
                    self.active_overrides.pop(other)
                    self.disabled.discard(other)
        self.disabled.discard(key)
        self.active_overrides.pop(key, None)
        self.active_overrides[key] = item_name
        return True

    def category_of_key(self, key: str) -> str:
        parts = key.split("::")
        return parts[1] if parts[0] == "cat" and len(parts) > 1 else ""

    def apply_hero_skin(self, hero_name, item_name, item_slot=""):
        item = self.database.items.get(item_name)
        if not item or self.database.is_system_item(item):
            return False
        if item.item_slot == "taunt" or item_name in self.database.taunts:
            return False                       # taunts are not supported
        for cat, items in getattr(self.database, "categories", {}).items():
            if item_name in items:
                return self.apply_category(cat, item_name)

        slot = item.item_slot or item_slot or "weapon"
        resolved = self.database.resolve_slot(hero_name, slot)
        if not resolved:
            if item.is_arcana or item.is_persona:
                resolved = CARRIER_SLOT          # arcana whose slot the hero does not have: ride on its main item
            else:
                log.warning("Hero %s has no slot '%s' - item %s not applied", hero_name, slot, item_name)
                return False
        key = f"hero::{hero_name}::{resolved}"
        self.disabled.discard(key)
        self.active_overrides.pop(key, None)
        self.active_overrides[key] = item_name
        self._drop_overlaps(hero_name, key)
        if item.is_persona:
            self._put_persona_parts(hero_name, item_name, key)
        return True

    def _put_persona_parts(self, hero: str, persona_name: str, persona_key: str):
        """A persona made of several items: its other parts go on the hero together with the selector (and leave with it).
        A part's own slot ('weapon_persona_1' ...) is where the game swaps it, so that is where it is put.
        The selector's persona number is remembered: picks for base slots are redirected to the
        persona's part slots while this persona is on."""
        self._drop_persona_parts(hero)
        mine = self._targets(persona_key)
        keys = []
        for n in self.database.persona_parts(hero, persona_name):
            it = self.database.items[n]
            slot = self.database.resolve_slot(hero, it.item_slot)
            if not slot:
                continue
            k = f"hero::{hero}::{slot}"
            if k == persona_key or (mine & self._targets(k)) or k in self.active_overrides:
                continue                                  # never over the selector or over something the user picked
            self.active_overrides[k] = n
            keys.append(k)
        self.persona_parts[hero] = {"persona": persona_key, "keys": keys,
                                    "items": {k: self.active_overrides[k] for k in keys},
                                    "number": self.database.persona_number(persona_name)}

    def _drop_persona_parts(self, hero: str):
        info = self.persona_parts.pop(hero, None)
        for k, n in ((info or {}).get("items") or {}).items():
            if self.active_overrides.get(k) == n:
                del self.active_overrides[k]
                self.disabled.discard(k)

    def _active_personas(self) -> dict:
        return {hero: info for hero, info in self.persona_parts.items()
                if info["persona"] in self.active_overrides and info["persona"] not in self.disabled}

    def effective_picks(self) -> dict:
        """A disabled selector also suspends its own unmodified parts."""
        active = self._active_personas()
        suspended = {k for h, info in self.persona_parts.items() if h not in active
                     for k, n in info.get("items", {}).items() if self.active_overrides.get(k) == n}
        return {k: n for k, n in self.active_overrides.items() if k not in self.disabled and k not in suspended}

    def has_selection(self) -> bool:
        return bool(self.effective_picks() or self.gem_colors or self.river_color_builder.color
                    or self.background_builder.background_path)

    def on_removed(self, key: str):
        """Called after a pick is removed: the parts of a persona leave with it."""
        for hero, info in list(self.persona_parts.items()):
            if info.get("persona") == key:
                self._drop_persona_parts(hero)

    def _targets(self, key: str) -> set:
        p = key.split("::")
        if len(p) < 3:
            return set()
        if p[2] == CARRIER_SLOT:
            c = self._taunt_carrier(p[1])
            return {c} if c else set()
        return set(self.database.slot_resolver.targets_for(p[1], p[2])[0])

    def _drop_overlaps(self, hero: str, key: str):
        """Two picks that land on the same default item stack up into nonsense: the new pick replaces the older one."""
        mine = self._targets(key)
        for k in list(self.active_overrides):
            if k != key and k.startswith(f"hero::{hero}::") and mine & self._targets(k):
                del self.active_overrides[k]
                self.disabled.discard(k)

    def apply_ward(self, n): return self.apply_category("wards", n)
    def apply_courier(self, n): return self.apply_category("couriers", n)
    def apply_weather(self, n): return self.apply_category("weather", n)
    def apply_terrain(self, n): return self.apply_category("terrain", n)
    def apply_music(self, n): return self.apply_category("music", n)
    def apply_tower(self, n): return self.apply_category("towers", n)
    def apply_announcer(self, n): return self.apply_category("announcers", n)
    def apply_mega_kills(self, n): return self.apply_category("mega_kills", n)

    def apply_gem(self, hero_name, item_name):
        """
        a socket-gem item is applied ONLY as the kinetic registry gem it names
        ("Kinetic: Silent Ripper" -> the registry way: the hero's model with the gem's
        animations set free). Prismatic / ethereal / unusual / autograph gems are NOT offered
        any more - they change nothing as a file mod; a colour is the palette card
        (Terrorblade and Techies only)."""
        if item_name not in self.database.categories.get("gems", {}):
            return False
        gem = self.database.items.get(item_name)
        if gem is None:
            return False
        try:
            self.database._ensure_kinetic_registry()      # may be lazy after a JSON load
        except Exception:
            pass
        label = f"{gem.localized_name or gem.name}"
        entry = kinetic_mod.registry_entry_for(label, getattr(self.database, "kinetic_registry", None) or {})
        if entry is None:
            return False                     # not a kinetic gem: not implemented as a mod
        return self.apply_kinetic(hero_name, "kinetic-" + str(entry["name"]).lower())

    def apply_kinetic(self, hero_name: str, pick_name: str) -> bool:
        """
        One of the game's real kinetic gems (items_game's registry) for a hero: the hero's
        model - and, when the gem shipped inside a cosmetic (Terrorblade's arcana "abysm",
        Kunkka's BladeBiter), THAT item's model too - is rebuilt with the gem's animations made
        the ones it plays, under the models' own paths: a pure file replacement, no items_game
        edit. A gem is accepted when the hero really has it (compiled model modifiers, the item
        that carries the gem's modifier, or the gem's own activity asset naming the hero) - the
        same three sources the Gems tab offers from, so a pick can never be refused here while
        being offered there. A gem that only changes a TAUNT is refused: a taunt plays only
        while one is equipped."""
        offered = self.database.kinetic_offered_for(hero_name, pick_name)
        if offered is None:
            return False
        entry = self.database.kinetic_gem(pick_name)
        if entry is None or kinetic_mod.is_taunt_gem(entry):
            return False
        self.active_overrides.pop(f"gem::{hero_name}::socket", None)
        key = f"kinetic::{hero_name}::{pick_name}"
        self.active_overrides.pop(key, None)
        self.active_overrides[key] = pick_name
        return True

    def apply_gem_color(self, hero_name: str, rgb) -> bool:
        """A prismatic colour of the user's own choosing (the palette on the Gems tab): the hero's
        arcana is equipped and every gem-coloured file the hero has - the arcana's own set AND the
        other cosmetics that follow the very same gem (Span of Sorrow, Scythes of Sorrow ...) - is
        recoloured to exactly this colour."""
        hero = self.database.heroes.get(hero_name)
        if not hero:
            return False
        try:
            r, g, b = (int(round(float(c))) for c in rgb)
        except (TypeError, ValueError, OverflowError):
            return False
        if not all(0 <= c <= 255 for c in (r, g, b)):
            return False
        short = hero_name.replace("npc_dota_hero_", "")
        if not hero_sets(short):
            return False                            # nothing of this hero changes with a gem
        self.gem_colors[hero_name] = (r, g, b)
        self.active_overrides.pop(f"gem::{hero_name}::socket", None)
        arcana = self._arcana_for_set(hero_name)
        if arcana:
            self._equip_arcana(hero_name, arcana)   # the colour rides on the arcana when there is one
        return True

    def clear_gem_color(self, hero_name: str) -> bool:
        return self.gem_colors.pop(hero_name, None) is not None

    # _gem_styles (the socket-gem -> arcana style guess) is gone with the socket
    # gems: the only gem a socket item can stand for now is a kinetic one, and a colour is the
    # palette card - it equips the arcana and picks the style itself (apply_gem_color).

    def _hero_arcana(self, hero: str):
        """The hero's most relevant arcana (an equipped one first, else the first with styles, else the first)."""
        equipped = [self.database.items.get(n) for k, n in self.active_overrides.items()
                    if k.startswith(f"hero::{hero}::")]
        equipped = [i for i in equipped if i and i.is_arcana]
        if equipped:
            return equipped[0]
        arc = list(self.database.get_hero_catalog(hero).get("arcanas") or [])
        with_styles = [a for a in arc if a.styles]
        return (with_styles or arc or [None])[0]

    def _arcana_for_set(self, hero: str):
        """The arcana a gem-colour set belongs to: the ARCANA set's own named arcana if the game
        has it, else the hero's most relevant one (an equipped one first)."""
        short = hero.replace("npc_dota_hero_", "")
        keys = hero_sets(short)
        arcana_key = next((k for k in keys if k in prismatic.ARCANA_SETS), keys[0] if keys else "")
        want = (prismatic.RECOLOR_SETS.get(arcana_key or "") or {}).get("name", "").lower()
        if want:
            for it in (self.database.get_hero_catalog(hero).get("arcanas") or []):
                if str(it.name).lower() == want:
                    return it
        return self._hero_arcana(hero)

    def _equip_arcana(self, hero: str, item):
        slot = item.item_slot or self.database.get_arcana_base_slot(hero) or "weapon"
        resolved = self.database.resolve_slot(hero, slot) or CARRIER_SLOT
        key = f"hero::{hero}::{resolved}"
        if self.active_overrides.get(key) != item.name:
            self.active_overrides[key] = item.name
            self._drop_overlaps(hero, key)

    def apply_bugged_item(self, hero_name, item_name):
        if item_name not in self.database.bugged_items:
            return False
        item = self.database.items[item_name]
        raw_slot = ""
        if item.raw_item_data:
            raw_slot = item.raw_item_data.get("item_slot", "")
        slot = raw_slot or item.item_slot or "weapon"
        if hero_name and hero_name != "all":
            resolved_slot = self.database.resolve_slot(hero_name, slot)
            if not resolved_slot:
                return False
            self.active_overrides[f"bugged::{hero_name}::{resolved_slot}"] = item_name
        else:
            for hn in self.database.heroes:
                resolved_slot = self.database.resolve_slot(hn, slot)
                if resolved_slot:
                    self.active_overrides[f"bugged::{hn}::{resolved_slot}"] = item_name
        return True

    def set_background(self, path: str):
        self.background_builder.set_background(path)

    def set_river_color(self, color_name):
        self.river_color_builder.set_color(color_name)
        return True

    # ================================================================== where the mod is installed
    # One method: our own folder next to Dota's, registered in gameinfo_branchspecific.gi, with one dota.signatures line.
    @property
    def mod_dir(self) -> Path:
        return self.dota_path / "game" / MOD_FOLDER_NAME

    @property
    def pak_path(self) -> Path:
        return self.mod_dir / "pak01_dir.vpk"

    def is_enabled(self) -> bool:
        """The mod is switched off while its pak is named *.vpk.off (nothing is deleted). The
        cursors are loose files, so they follow the same switch."""
        return not Path(str(self.pak_path) + ".off").exists()

    def set_enabled(self, on: bool) -> bool:
        if not self._build_lock.acquire(blocking=False):
            return False
        try:
            return self._switch_archive(on)
        finally:
            self._build_lock.release()

    def _switch_archive(self, on: bool) -> bool:
        pak, off = self.pak_path, Path(str(self.pak_path) + ".off")
        if pak.exists() and off.exists():
            return False
        src, dst = (off, pak) if on else (pak, off)
        if not src.is_file():
            return False
        try:
            with self._registration_transaction(), self.cursors.transaction():
                if on:
                    if not self.gameinfo.is_injected() and not self.gameinfo.inject_vpk():
                        raise OSError("Could not register paused mod")
                    if self.cursor_pack:
                        _, why, _ = self.cursors.install(self.cursor_pack)
                        if why:
                            raise OSError(why)
                else:
                    self.cursors.restore()
                src.rename(dst)
            return True
        except (OSError, ValueError) as ex:
            log.warning("cursors not switched: %s", ex)
            return False

    def is_active(self) -> bool:
        return bool(self.cursors.state_file.exists() or self.gameinfo.is_injected()
                    or self.pak_path.exists() or Path(str(self.pak_path) + ".off").exists())

    def launch_dota(self, params=""):
        try:
            launch_params = params or self.config.get("launch_parameters", "")
            url = "steam://run/570//" + quote(launch_params, safe="-") if launch_params else "steam://run/570"
            if not webbrowser.open(url):
                return False
            log.info("Launching Dota 2")
            return True
        except Exception as e:
            log.error(f"Launch error: {e}")
            return False

    # ================================================================== items_game
    def _load_items_game(self):
        """Each build mutates its own tree. Stream the optional snapshot without retaining it."""
        import pickle

        class TreeReader(pickle.Unpickler):
            def find_class(self, module, name):
                raise pickle.UnpicklingError("Expected plain item data")

        path = CACHE_DIR / "items_game.txt"
        if not self.database._ensure_items_game_in_cache():
            return None
        logical = "scripts/items/items_game.txt"
        entry = next(r.files[logical] for r in self.database.vpk_readers if logical in r.files)
        stamp = struct.pack("<4sII", b"KV02", entry["crc"], entry["length"] + len(entry["preload"]))

        def checksum(stream):
            crc = 0
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                crc = zlib.crc32(chunk, crc)
            return struct.pack("<I", crc)

        def checked(data):
            root = data.get("items_game") if isinstance(data, dict) else None
            if not isinstance(root, dict) or not isinstance(root.get("prefabs", {}), dict):
                raise ValueError("Invalid items_game root or prefabs")
            items = root.get("items")
            if (not isinstance(items, dict) or not items
                    or any(not isinstance(record, dict) for record in items.values())
                    or any(str(item.item_id) not in items for item in self.database.items.values())):
                raise ValueError("Incomplete items_game. Restart Chameleon to reload the catalog.")
            return data, root, items, root.get("prefabs", {})

        snap = CACHE_DIR / "items_game_snapshot.bin"
        try:
            if snap.is_file() and snap.stat().st_size <= 4 * path.stat().st_size + 1024:
                with snap.open("rb") as stream:
                    if stream.read(len(stamp)) == stamp:
                        expected = stream.read(4)
                        if checksum(stream) != expected:
                            raise ValueError("Snapshot CRC mismatch")
                        stream.seek(len(stamp) + 4)
                        return checked(TreeReader(stream).load())
        except Exception as exc:
            log.warning("Ignoring unreadable item snapshot: %s", exc)
        raw = path.read_bytes()
        if zlib.crc32(raw) != entry["crc"]:
            raise ValueError("items_game changed while loading")
        text = raw.decode("utf-8-sig")
        del raw
        loaded = checked(KeyValueParser(text).parse(strict=True))
        del text
        try:
            with atomic_output(snap) as output:
                output.write(stamp + bytes(4))
                pickle.dump(loaded[0], output, pickle.HIGHEST_PROTOCOL)
                output.seek(len(stamp) + 4)
                digest = checksum(output)
                output.seek(len(stamp))
                output.write(digest)
        except (OSError, pickle.PickleError, RecursionError) as exc:
            log.warning("Skipping item snapshot: %s", exc)
        return loaded

    @staticmethod
    def _hero_defaults(items: dict) -> Dict[str, Dict[str, List[str]]]:
        out: Dict[str, Dict[str, List[str]]] = {}
        for iid, d in items.items():
            if not isinstance(d, dict) or "default_item" not in str(d.get("prefab", "")).split():
                continue
            ub = d.get("used_by_heroes")
            if isinstance(ub, dict):
                for hero in ub:
                    out.setdefault(hero, {}).setdefault(d.get("item_slot", ""), []).append(iid)
        return out

    def _source_block(self, item_name: str, items: dict, prefabs: dict) -> Optional[dict]:
        """The wanted item as the game would see it: prefab-resolved, style applied, gating removed."""
        item = self.database.items.get(item_name)
        if not item:
            return None
        raw = items.get(str(item.item_id))
        if not isinstance(raw, dict):
            return None
        # _fresh: resolve_prefabs() always returns a private tree - no second deepcopy needed
        src = resolve_prefabs(raw, prefabs)
        inventory = src.get("image_inventory")
        src = flatten_style(src, self.active_styles.get(item_name), _fresh=True)
        icon = src.get("image_inventory")
        if icon and icon != inventory and inventory and self.database.vpk_readers:
            # Some style tables name textures Valve no longer ships.
            if not self._has_inventory_image(icon):
                src["image_inventory"] = inventory
        return src

    def _has_inventory_image(self, path: str) -> bool:
        index = self._base_index()
        return bool(path) and any(index.resolve(f"panorama/images/{path}{suffix}.vtex")
                                  for suffix in ("_png", "_jpg", ""))

    def _validate_wearable(self, src: dict, original: dict, details: dict) -> str:
        """Validate a resolved hero pick before registering any of its swaps."""
        for field, names in (("item_rarity", self.database.rarities), ("item_quality", self.database.qualities)):
            value = src.get(field)
            if isinstance(value, str) and value.isdecimal() and names.get(value):
                src[field] = names[value]
        token = src.get("item_name")
        if isinstance(token, str) and token.startswith("#") and self.database.localization:
            if not (self.database.localization.get(token[1:]) or self.database.localization_en.get(token[1:])):
                details["warning"] = f"No localization for {token}"
        model = src.get("model_player")
        if not model or not self.database.vpk_readers:
            return ""
        if not isinstance(model, str):
            return "Invalid model_player"
        idx = self._base_index()
        if idx.read(model):
            return ""
        base = original.get("model_player")
        # Older style tables sometimes omit a directory (e.g. definition 6742).
        # Never silently replace a distinct model variant by a different style.
        if (isinstance(base, str) and base != model
                and normalise_path(base).split("/")[-1] == normalise_path(model).split("/")[-1]
                and idx.read(base)):
            src["model_player"] = base
            details["warning"] = f"Style path unavailable, using the item's model: {base}"
            return ""
        return f"Missing or unreadable item model: {model}"

    # ---- stock paths: keep models after a reconnect (technique of Dota2 Mod Manager) ----
    # The server names the STOCK model paths; after a reconnect the client only loads those. So the chosen model is written under
    # the stock path (a file swap) and the model modifier is dropped, instead of pointing items_game at a path that is not loaded.
    def _swap_stock_file(self, stock: str, replacement: str) -> bool:
        # The reader already indexes normalized paths. A single effect should
        # never allocate another dictionary of every path in every archive.
        stock = VPKReader._normalize_path(stock)
        replacement = VPKReader._normalize_path(replacement)
        if not replacement or stock == replacement:
            return False
        readers = self.database.vpk_readers
        if not all(any(name in reader.files for reader in readers) for name in (stock, replacement)):
            return False
        self._swap_pairs[stock] = replacement
        return True

    CURSOR_EXTS = (".cur", ".ani", ".bmp")

    def _cursor_effect_swaps(self, cat: str, src: dict) -> int:
        """
        Cursors: nothing is packed at all - the pack
        is installed as loose files over the game's own cursor folder after the mod pak is
        written (the engine reads its cursors from disk, and a packed copy never wins; see
        cursors.py).
        """
        mods = [v for k, v in (src.get("visuals") or {}).items() if is_modifier_key(k) and isinstance(v, dict)]
        if cat == "cursors":
            self.cursor_pack = _cursor_pack_folder(mods)
            return 0
        if cat == "shaders":
            # post-processing: the game draws the map through one material - the chosen one is written over it
            stock = "materials/dev/deferred_post_process.vmat_c"
            for s in self.database._all_strings(src.get("visuals", {})):
                low = s.lower().replace(".vmat\"", ".vmat")
                cand = low if low.endswith(".vmat_c") else (low + "_c" if low.endswith(".vmat") else "")
                if self._swap_stock_file(stock, cand):
                    return 1
            return 0
        if cat == "emblems":
            ring = "particles/ui_mouseactions/selected_ring.vpcf_c"
            for v in mods:
                if str(v.get("type", "")).lower() == "particle_create":
                    mod_path = normalise_path(str(v.get("modifier") or "")).lower()
                    cand = mod_path if mod_path.endswith("_c") else mod_path + "_c"
                    if self._swap_stock_file(ring, cand):
                        return 1
            return 0
        return 0

    def _prepare_voice(self, cat: str, src: dict) -> str:
        """Bind one native speaker to the slot. Stock event aliases are optional."""
        vis = src.get("visuals") or {}
        if not isinstance(vis, dict):
            return f"Invalid voice modifiers for {VOICE_SLOTS[cat]}"
        speakers = [v for k, v in vis.items() if is_modifier_key(k) and isinstance(v, dict)
                    and str(v.get("type", "")).lower() == "announcer"]
        scripts = pack_scripts_of(speakers)
        spree = cat == "mega_kills"
        if len(speakers) != 1 or len(scripts) != 1 or scripts[0].endswith("_killing_spree.vsndevts") != spree:
            return f"Missing or ambiguous voice modifier for {VOICE_SLOTS[cat]}"
        script = scripts[0]
        stem = soundevents._stem(script)
        asset = "npc_dota_hero_" + stem
        if speakers[0].get("asset") and str(speakers[0]["asset"]).strip().lower() != asset:
            return f"Voice and sound bank do not match for {stem}"
        idx = self._sound_index()
        pack_bytes = idx.script(script)
        if not pack_bytes:
            return f"Missing voice bank for {stem}. The default voice was kept."
        stock = soundevents.STOCK_KILLING_SPREE if spree else soundevents.STOCK_ANNOUNCER
        try:
            bank, stats = soundevents.build_pack_script(idx.script(stock), pack_bytes, script, stock,
                                                       index=idx, native_out=self._generated_sounds)
        except soundevents.VoicePackError as ex:
            return f"{ex}. The default voice was kept."
        except Exception as ex:
            log.warning("Using the native voice alone for %s: %s", script, ex)
        else:
            if bank:
                self._generated_sounds[stock] = bank
                self._voice_stats[cat] = dict(stats, script=script, speaker=asset)

        # The announcer modifier selects the in-match speaker. The other modifiers
        # only preview the pack in the loadout. Keep both, with Valve's key order.
        src["item_slot"] = VOICE_SLOTS[cat]
        speakers[0].update(asset=asset, modifier=script)
        return ""

    def _gem_own_folders(self, short: str, sets: List[str], items: dict, prefabs: dict) -> List[str]:
        """Particle folders of the hero's items that must follow its gem colour as the arcana's own:
        what the user picked for the hero, the other items of every item set those picks (and the
        hero's arcana) belong to, and the effects those particles start in turn. Cosmetics added to
        a set after the fixed table was made are covered this way."""
        names: Set[str] = set()
        hero = f"npc_dota_hero_{short}"
        for key, name in self.active_overrides.items():
            p = key.split("::")
            if len(p) >= 3 and p[0] == "hero" and p[1] == hero and key not in self.disabled:
                names.add(name)
        for k in sets:
            spec = RECOLOR_SETS.get(k) or {}
            if spec.get("name"):
                names.add(spec["name"])
        for members in (getattr(self.database, "item_sets", None) or {}).values():
            if names.intersection(members):
                names.update(members)
        roots: List[str] = []
        for name in names:
            item = self.database.items.get(name)
            raw = items.get(str(item.item_id)) if item else None
            if not isinstance(raw, dict):
                continue
            vis = resolve_prefabs(raw, prefabs).get("visuals")
            if not isinstance(vis, dict):
                continue
            for k, v in vis.items():
                if is_modifier_key(k) and isinstance(v, dict):
                    m = v.get("modifier")
                    if looks_like_resource(m) and ".vpcf" in str(m).lower():
                        roots.append(normalise_path(str(m)))
        if not roots:
            return []
        paths = set(roots)
        try:
            paths.update(prismatic.particle_closure(self._base_index(), roots))
        except Exception as ex:
            log.warning("gem colour: the effects of %s's items were not followed: %s", short, ex)
        return prismatic.own_folders(paths, short)

    def _courier_swaps(self, defaults: List[dict], pick: dict) -> int:
        """The picked courier's models written under the default courier's own paths, in the
        material group the pick wears (see couriers.py). Returns how many files were swapped."""
        vis = pick.get("visuals") or {}
        skin = courier_mod.skin_of(vis)
        idx = self._base_index()
        n = 0
        for default in defaults:
            for old, new in courier_mod.model_pairs(default.get("visuals"), vis):
                old_c, new_c = idx.resolve(old), idx.resolve(new)
                if not (old_c and new_c) or old_c == new_c or old_c in self._swap_pairs:
                    continue
                if not idx.read(new_c):
                    log.warning("courier model %s is not readable: no swap", new_c)
                    continue
                self._swap_pairs[old_c] = new_c
                if skin:
                    self._courier_skins[old_c] = skin
                n += 1
        return n

    def _sound_index(self) -> SoundEventIndex:
        idx = getattr(self, "_sound_index_cache", None)
        if idx is None or idx.readers != tuple(self.database.vpk_readers):
            idx = self._sound_index_cache = SoundEventIndex(self.database.vpk_readers)
        return idx

    def _m(self, item: dict, vis: dict, types=None) -> int:
        self._data_changed = True
        return merge_asset_modifiers(item, vis, types) if types else merge_asset_modifiers(item, vis)

    def _unit_model(self, name: str) -> Optional[str]:
        if not name:
            return None
        m = (getattr(self.database, "hero_models", None) or {}).get(name)
        if isinstance(m, str) and m:
            return m
        units = getattr(self, "_unit_models", None)
        if units is None:
            units = {}
            try:
                for r in self.database.vpk_readers:
                    if "scripts/npc/npc_units.txt" in r.files:
                        raw = (r.extract_to_bytes("scripts/npc/npc_units.txt") or b"").decode("utf-8", "ignore")
                        root = KeyValueParser(raw).parse()
                        root = root.get("DOTAUnits", root)
                        for k, v in root.items():
                            if isinstance(v, dict) and isinstance(v.get("Model"), str):
                                units[k] = v["Model"]
                        break
            except Exception as ex:
                log.warning("npc_units.txt not read: %s", ex)
            self._unit_models = units
        return units.get(name)

    MODEL_TYPES = ("model", "entity_model", "entity_clientside_model")

    @classmethod
    def _is_complex(cls, src: dict) -> bool:
        """
        Items that carry more than a plain model (a bird on the shoulder, attachments, hidden body groups, animations, effects) must keep
        ALL their data: swapping only the model file under the stock path loses how it is attached to the hero.
        """
        vis = src.get("visuals") or {}
        if not isinstance(vis, dict):
            return False
        if any(not is_modifier_key(k) and k not in ("skip_model_combine",) for k in vis):
            return True
        if any(is_modifier_key(k) and isinstance(v, dict) and str(v.get("type", "")).lower() not in cls.MODEL_TYPES for k, v in vis.items()):
            return True
        return any(k in src for k in ("hide_bodygroups", "attachment", "bodygroups", "bodygroup", "attachments"))

    def _prune_model_swaps(self, src: dict, hero: Optional[str] = None) -> dict:
        if not self.config.get("stock_models", True) or self._is_complex(src):
            return src
        vis = src.get("visuals")
        if not isinstance(vis, dict):
            return src
        idx = self._base_index()
        for k in list(vis):
            v = vis[k]
            if not (is_modifier_key(k) and isinstance(v, dict)):
                continue
            if str(v.get("type", "")).lower() not in ("model", "entity_model", "entity_clientside_model"):
                continue
            new = v.get("modifier")
            asset = str(v.get("asset") or "")
            if not looks_like_resource(new):
                continue
            old = asset if ".vmdl" in asset.lower() else self._unit_model(asset or hero or "")
            if not looks_like_resource(old):
                continue
            old_c, new_c = idx.resolve(normalise_path(old)), idx.resolve(normalise_path(new))
            if old_c and new_c and old_c != new_c:
                # the replacement must really be READABLE: a swap registered whose file cannot
                # be extracted would delete the item's own model modifier and then write
                # nothing - the pick would report success and change nothing in game
                if idx.read(new_c):
                    self._swap_pairs[old_c] = new_c
                    del vis[k]                  # the file swap replaces the modifier
                else:
                    log.warning("model swap kept as a modifier: %s is not readable", new_c)
        return src

    def _override_item(self, default: dict, src: dict, hero_scoped: bool, details: Optional[dict] = None) -> dict:
        res = build_override(default, src, hero_scoped=hero_scoped)
        if self.database.vpk_readers:
            # Some legacy wearables still name the default icon (e.g. Algid
            # Falcon Greaves). Only use an exact texture for the chosen model.
            model = normalise_path(src.get("model_player", ""))
            icon = src.get("image_inventory", "")
            original = default.get("image_inventory")
            if icon == original or not self._has_inventory_image(icon):
                candidate = ""
                if hero_scoped and model.startswith("models/items/") and model.endswith(".vmdl"):
                    candidate = "econ/" + model[len("models/"):-len(".vmdl")]
                if candidate != original and self._has_inventory_image(candidate):
                    res["image_inventory"] = candidate
                elif icon and original and self._has_inventory_image(original):
                    # Preserve a working slot image instead of a broken reference.
                    res["image_inventory"] = original
                    if details is not None:
                        details["default_icon"] = True
        if self.config.get("stock_models", True) and not self._is_complex(src):
            stock, paid = default.get("model_player"), src.get("model_player")
            if looks_like_resource(stock) and looks_like_resource(paid) and normalise_path(stock) != normalise_path(paid):
                idx = self._base_index()
                sc, pc = idx.resolve(normalise_path(stock)), idx.resolve(normalise_path(paid))
                if sc and pc and idx.read(pc):
                    # the replacement model must be READABLE too: a swap whose file cannot be
                    # extracted would point the default at the stock path and then write nothing
                    # - the pick would report success and change nothing in game
                    self._swap_pairs[sc] = pc
                    res["model_player"] = stock   # stock path stays; its file now holds the chosen model
                    vis = src.get("visuals") or {}
                    if not any(is_modifier_key(k) and isinstance(v, dict) for k, v in vis.items()):
                        res = stock_display(default, res)
                elif sc and pc:
                    log.warning("model swap skipped: %s is not readable", pc)
        if res != default:
            self._data_changed = True
        return res

    def _stock_files(self) -> Dict[str, bytes]:
        idx, out = self._base_index(), {}
        self._failed_swaps: List[Tuple[str, str]] = []
        for old_c, new_c in self._swap_pairs.items():
            got = idx.read(new_c)
            if got:
                data = got[1]
                skin = getattr(self, "_courier_skins", {}).get(old_c, 0)
                if skin:
                    wearing = courier_mod.with_default_skin(data, skin)
                    if wearing is None:
                        log.warning("courier model %s has no material group %d: its own look stays", new_c, skin)
                    else:
                        data = wearing
                out[old_c] = data
            else:
                # a swap whose file could not be read must be SAID, not silently skipped:
                # the pick whose modifier was pruned for it would do nothing in game
                self._failed_swaps.append((old_c, new_c))
                log.warning("stock swap %s <- %s: the replacement could not be read", old_c, new_c)
        return out

    def _generate_modified_items_game(self) -> Tuple[Optional[bytes], Dict[str, str]]:
        loaded = self._load_items_game()
        if not loaded:
            return None, {}
        data, root, items, prefabs = loaded
        report: List[dict] = []
        hero_models: Dict[str, str] = {}
        self._final_sources: List[Tuple[str, dict, Optional[str]]] = []   # (item, source block, hero short name)
        self._swap_pairs: Dict[str, str] = {}
        self._courier_skins: Dict[str, int] = {}          # stock path -> material group of the picked courier
        self._ring_swapped = False                         # an emblem replaced the selection ring (needs the ring on)
        self._generated_sounds = {}
        self._voice_stats = {}
        self._kinetic_models = {}      # hero models patched for kinetic gems
        kinetic_by_hero: Dict[str, List[dict]] = {}
        kinetic_carriers: Dict[str, List[dict]] = {}    # the models of items that ship the gem
        courier_fx: List[Tuple[str, str, dict]] = []
        courier_ids: List[str] = []
        resolver = self.database.slot_resolver
        # shared between every find_default_ids call of THIS build - the default-entry
        # scan of all ~30k items happens once, not once per catalog pick
        defaults_cache: dict = {}

        # A persona renders its OWN slots (weapon_persona_1 ...), not the hero's base ones: while
        # one is on, a pick for a base slot (weapon, head ...) is written over the persona's
        # DEFAULT PART for that slot instead of the stock default. Mapped up front so the parts
        # the persona brought with it can step aside for the user's own pick of the same slot.
        claim: Dict[str, Dict[str, str]] = {}      # hero -> {persona part slot -> base slot key}
        personas = self._active_personas()
        picks = self.effective_picks()
        for key in picks:
            p = key.split("::")
            if p[0] not in ("hero", "bugged") or len(p) < 3 or key in self.disabled:
                continue
            hero, slot = p[1], p[2]
            if slot in (CARRIER_SLOT, "persona_selector") or is_persona_part_slot(slot):
                continue
            info = personas.get(hero)
            if not info:
                continue
            hit = resolver.persona_slot_ids(hero, slot, info.get("number", 1))
            if hit:
                claim.setdefault(hero, {})[hit[1]] = key

        def record(key, item_name, ids, src, hero=None, extra=None):
            vis = src.get("visuals", {})
            short = hero.replace("npc_dota_hero_", "") if hero else None
            entry = {"key": key, "item": item_name, "targets": ids, "modifiers": modifiers_by_type(vis),
                     "replaces_particles": len(self._swaps(vis, short))}
            if extra:
                entry.update(extra)
            report.append(entry)
            self._final_sources.append((item_name, src, short))

        for key, item_name in picks.items():
            parts = key.split("::")
            kind = parts[0]
            if kind == "kinetic":
                # a kinetic pick is not an item: it names a gem of the game's own registry, and
                # the whole mod for it is the patched model(s) (handled below the loop)
                hero = parts[1] if len(parts) > 1 else ""
                entry = self.database.kinetic_gem(item_name)
                if entry is None or kinetic_mod.is_taunt_gem(entry):
                    report.append({"key": key, "item": item_name,
                                   "error": "this kinetic gem is not in the game's data"})
                    continue
                kinetic_by_hero.setdefault(hero, []).append(entry)
                # the models of the cosmetics the gem shipped inside (the arcana / immortal):
                # the gem's animations live THERE, not in the hero's stock model
                offered = self.database.kinetic_offered_for(hero, item_name) or {}
                for car in (offered.get("carriers") or []):
                    if car.get("model"):
                        kinetic_carriers.setdefault(hero, []).append(car)
                acts = sorted({a for a, _m in entry.get("activities", [])})
                via = offered.get("via", "model")
                record(key, item_name, [], {"visuals": {}}, hero,
                       {"kinetic": ", ".join(acts), "kinetic_via": via,
                        "kinetic_carriers": [c["item"] for c in (offered.get("carriers") or [])]})
                continue
            src = self._source_block(item_name, items, prefabs)
            if src is None:
                report.append({"key": key, "item": item_name, "error": "item not found in items_game"})
                continue
            item = self.database.items.get(item_name)
            extra_info: dict = {}
            if kind in ("hero", "bugged") and item:
                error = self._validate_wearable(src, items[str(item.item_id)], extra_info)
                if error:
                    report.append({"key": key, "item": item_name, "error": error})
                    continue
            src = self._prune_model_swaps(src, parts[1] if kind in ("hero", "bugged", "gem") and len(parts) > 1 else None)

            if kind in ("hero", "bugged") and len(parts) >= 3 and item and item.is_persona and parts[2] in ("persona", "persona_selector", CARRIER_SLOT):
                hero = parts[1]
                pslot = str(src.get("item_slot", "") or "persona_selector")
                ids = resolver.get_default_ids(hero, pslot) or resolver.get_default_ids(hero, "persona_selector")
                note = ""
                for iid in ids:
                    items[iid] = self._override_item(items[iid], src, True, extra_info)
                if not ids:
                    # the hero has no default persona entry: add one for this hero, like choosing the persona in the loadout
                    new_id = self._create_hero_default(items, hero, pslot, src)
                    ids = [new_id]
                    note = f"no default persona slot existed: created one for this hero (#{new_id})"
                model = entity_model(src.get("visuals", {}), hero)
                if model:
                    hero_models[hero] = model
                record(key, item_name, ids, src, hero, dict(extra_info, hero_model=hero_models.get(hero, "")))
                if note:
                    report[-1]["note"] = note

            elif kind in ("hero", "bugged") and len(parts) >= 3:
                hero, slot = parts[1], parts[2]
                if slot == CARRIER_SLOT:
                    ids, used = [], slot
                else:
                    resolved = resolver.resolve_slot(hero, slot) or slot
                    ids, used = resolver.targets_for(hero, resolved)
                note = ""
                pinfo = personas.get(hero) or {}
                if is_persona_part_slot(slot):
                    # a part the persona brought along steps aside when the user picked a replacement
                    # for the same base slot: both would rewrite the same default part item
                    if (pinfo.get("items") or {}).get(key) == item_name and slot in (claim.get(hero) or {}):
                        base = slot.rsplit("_persona_", 1)[0]
                        record(key, item_name, [], src, hero, {"hero_model": hero_models.get(hero, "")})
                        report[-1]["note"] = f"stepped aside: the pick in '{base}' replaces this part"
                        continue
                elif pinfo and ids and slot != "persona_selector":
                    # a persona is on: the pick lands on the persona's default part for this slot
                    hit = resolver.persona_slot_ids(hero, slot, pinfo.get("number", 1))
                    if hit:
                        ids, used = hit
                        note = f"persona on: written over the persona's default part '{used}'"
                if ids:
                    for iid in ids:
                        items[iid] = self._override_item(items[iid], src, True, extra_info)
                    if used != slot and slot != CARRIER_SLOT and not note:
                        note = f"hero has no '{slot}' default - applied through its '{used}' default item"
                else:
                    # no default item for this slot. The old fallback merged the
                    # pick's VISUALS onto the hero's weapon default - the item's own model never
                    # showed, and the pick reported success while doing nothing. A real default
                    # entry for THIS hero+slot is created instead (the same way a persona default
                    # is), so the item is worn outright; the carrier merge survives only as the
                    # last resort (no slot to create for at all).
                    if used and looks_like_loadout_slot(used) and not is_persona_part_slot(used) \
                            and used != CARRIER_SLOT and used not in NON_LOADOUT_SLOTS:
                        try:
                            new_id = self._create_hero_default(items, hero, used, src)
                            ids = [new_id]
                            note = f"no default for '{slot}': created default item #{new_id} for it - the item is worn in its own slot"
                        except Exception as ex:
                            log.warning("default for %s/%s not created: %s", hero, slot, ex)
                    if not ids:
                        carrier = self._taunt_carrier(hero)
                        if carrier:
                            n = self._m(items[carrier], src.get("visuals", {}))
                            ids = [carrier]
                            note = f"no default for '{slot}': {n} modifier(s) attached to default item #{carrier}"
                if ids and item and (item.is_arcana or item.is_persona):
                    model = entity_model(src.get("visuals", {}), hero)
                    if model:
                        hero_models[hero] = model
                record(key, item_name, ids, src, hero, dict(extra_info, hero_model=hero_models.get(hero, "")))
                if not ids:
                    report[-1]["error"] = f"hero has no default item for slot '{slot}' or any other slot"
                elif note:
                    report[-1]["note"] = note

            elif kind == "gem" and len(parts) >= 2:
                # socket gems are no longer applied (only the KINETIC registry
                # gems are, as kinetic:: picks). A gem:: key can only be a leftover of an old
                # save: it is reported and skipped, never built.
                report.append({"key": key, "item": item_name,
                               "error": "socket gems are no longer applied - pick the gem on the Gems tab "
                                        "(kinetics) or set a colour on the palette (Terrorblade / Techies)"})
            elif kind == "cat" and len(parts) >= 3 and parts[1] == "courier_effects":
                courier_fx.append((key, item_name, src))      # attached to the courier itself, after the courier skin is applied

            elif kind == "cat" and len(parts) >= 3:
                cat = parts[1]
                own = items.get(str(item.item_id), {}) if item else {}
                if cat == "team_teleports":
                    pair = self.database._team_teleport(src)
                    if not pair:
                        report.append({"key": key, "item": item_name, "error": "Incomplete teleport effect"})
                        continue
                    # The event item is a tool. Only its two particle modifiers belong to the TP slot.
                    own = {"prefab": "teleport_effect", "item_slot": "teleport_effect"}
                    src = dict(own, player_loadout="1", item_class="dota_item_wearable", visuals=pair)
                mode = self.config.get("default_mode", "auto")
                notes: List[str] = []
                voice_slot = VOICE_SLOTS.get(cat)
                if voice_slot:
                    error = self._prepare_voice(cat, src)
                    if error:
                        report.append({"key": key, "item": item_name, "error": error})
                        continue
                slot_name = str(src.get("item_slot") or own.get("item_slot") or "").strip().lower()
                ownerless = slot_name in OWNERLESS_SLOTS
                # Both voices share prefab "announcer". Match only this channel,
                # even if its default is absent or the other channel was just built.
                lookup = {"item_slot": slot_name} if voice_slot or ownerless else resolve_prefabs(own, prefabs)
                ids = find_default_ids(items, lookup, prefabs, defaults_cache)
                if cat == "couriers":
                    self._courier_swaps([resolve_prefabs(items[i], prefabs) for i in ids], src)
                ring_swapped = False
                if voice_slot:
                    extra_info["voice_source"] = "item"
                    if cat not in self._voice_stats:
                        notes.append("Using the item's native voice. Direct stock calls keep their original audio.")
                elif cat == "emblems" or (cat in ("cursors", "shaders") and mode != "create"):
                    n_sw = self._cursor_effect_swaps(cat, src)
                    if cat == "emblems" and n_sw:
                        ring_swapped = True
                        self._ring_swapped = True
                    if n_sw:
                        notes.append(f"{n_sw} game file(s) swapped (the cursor / effect files themselves)")
                if ring_swapped:
                    # The emblem's aura IS the selection ring now: that ring is drawn for the
                    # player's own selection only. Writing the aura into items_game as well would
                    # put it on every hero that has nothing equipped in that slot - teammates and
                    # enemies included. What the ring cannot carry (an attack effect) still goes
                    # through the item table, from the rest of the emblem's modifiers.
                    rest = _emblem_without_aura(src)
                    if rest is None:
                        record(key, item_name, [], src)
                        report[-1]["note"] = "; ".join(notes + ["drawn on your own selection ring, nobody else's"])
                        continue
                    src = rest
                    notes.append("aura on your own selection ring; the rest through the item table")
                if ownerless and not ids and mode != "create":
                    # the picked item itself becomes the free item of its slot
                    if item and isinstance(items.get(str(item.item_id)), dict):
                        items[str(item.item_id)]["baseitem"] = "1"
                        self._data_changed = True
                        ids = [str(item.item_id)]
                        notes.append("flagged as the free item of its slot")
                elif mode == "create":
                    ids = []                                  # never touch Valve's own defaults
                else:
                    for iid in ids:
                        items[iid] = self._override_item(items[iid], src, False, extra_info)
                carriers: List[str] = []
                emode = self.config.get("effect_mode", "slot")
                if cat in self.EFFECT_CATS and mode != "replace" and emode in ("hero", "both"):
                    carriers = self._all_carriers()
                    n = sum(self._m(items[c], src.get("visuals", {})) for c in carriers)
                    if carriers:
                        notes.append(f"also attached to the main item of {len(carriers)} heroes ({n} modifier(s))")
                want_slot = (cat in self.MODEL_CATS) or (cat in self.EFFECT_CATS and emode in ("slot", "both"))
                if ownerless and ids and mode != "create":
                    want_slot = False                         # nothing to create: the free item exists now
                if (want_slot and mode == "auto") or mode == "create" or (not ids and not carriers):
                    extra = self._create_default(items, resolve_prefabs(own, prefabs), src)
                    if extra:
                        ids = ids + [extra]
                        notes.append(f"created base item #{extra}" + (" next to Valve's default" if len(ids) > 1 else ""))
                if cat == "couriers":
                    courier_ids.extend(ids)
                record(key, item_name, ids + carriers, src, extra=extra_info)
                if notes:
                    report[-1]["note"] = "; ".join(notes)
                if not ids and not carriers:
                    report[-1]["error"] = (f"no default (baseitem) entry found for slot '{src.get('item_slot', '')}' / "
                                           f"prefab '{src.get('prefab', '')}'")

            else:
                report.append({"key": key, "item": item_name, "error": "unknown override kind"})

        for key, item_name, src in courier_fx:
            cids = list(dict.fromkeys(find_default_ids(items, {"prefab": "courier", "item_slot": "courier"}, prefabs, defaults_cache) + courier_ids))
            n = sum(self._m(items[c], src.get("visuals", {})) for c in cids)
            record(key, item_name, cids, src)
            if not cids:
                report[-1]["error"] = "no courier found to attach the effect to"
            elif not n:
                report[-1]["error"] = "this courier effect has nothing to attach"
            else:
                report[-1]["note"] = f"attached to the courier itself ({n} modifier(s)), like a built-in gem"

        # ---- the kinetic gems: the hero's model (and the carrier items' models) with every
        # gem's animations set free in them
        for hero, entries in kinetic_by_hero.items():
            model = (self.database.hero_models or {}).get(hero, "")
            carrier_models = {c.get("model", ""): c.get("model", "") for c in kinetic_carriers.get(hero, ())
                     if c.get("model")}
            try:
                files = kinetic_mod.kinetic_files(self._base_index(), model, entries, carrier_models)
                if not files:
                    # a kinetic pick that changed nothing is NOT "applied" - it
                    # gets the same red-report treatment as every other silent no-op
                    for r in report:
                        if r.get("key", "").startswith(f"kinetic::{hero}::") and not r.get("error"):
                            r["error"] = "nothing to change on this hero (the gem's animations/effects are not in the game files)"
            except Exception as ex:
                log.warning("kinetic %s: %s", hero, ex)
                if not carrier_models:
                    for r in report:
                        if r.get("key", "").startswith(f"kinetic::{hero}::"):
                            r["error"] = f"the hero's model could not be patched: {ex}"
                    continue
                try:            # the stock model is gone, but the gem's own items' models remain
                    files = kinetic_mod.kinetic_files(self._base_index(), "", entries, carrier_models)
                    if not files:
                        # a kinetic pick that changed nothing is NOT "applied" - it
                        # gets the same red-report treatment as every other silent no-op
                        for r in report:
                            if r.get("key", "").startswith(f"kinetic::{hero}::") and not r.get("error"):
                                r["error"] = "nothing to change on this hero (the gem's animations/effects are not in the game files)"
                except Exception:
                    files = {}
            self._kinetic_models.update(files)
            names = ", ".join(sorted({e["name"] for e in entries}))
            note = ""
            if files:
                note = f"{len(files)} model file(s) written under their own paths - " \
                       f"the gem's animations play without the gem ({names})"
            else:
                note = ("the gem's animations are carried by its own item (equip that item for "
                        f"them): {names}") if carrier_models else f"nothing to patch for {names}"
            for r in report:
                if r.get("key", "").startswith(f"kinetic::{hero}::") and not r.get("error"):
                    # an honest no-change error (set above) is never overwritten
                    if not files and not carrier_models:
                        r["error"] = "the hero's model could not be read from the game files"
                    else:
                        r["note"] = note

        # ---- prismatic colours of the user's own choosing: every gem-coloured cosmetic follows
        # (the arcana's own set AND the hero's other gem-coloured items - Span of Sorrow,
        # Scythes of Sorrow ... take the very same colour, like they do from one real gem)
        self._generated_colors = {}
        # the item ids of everything the user picked: a demon form the arcana carries
        # (the Dreadhunt metamorphosis) is hung and recoloured only when its item is on
        # (hoisted out of the loop - it does not change per hero)
        picked_ids = {str(it.item_id) for it in (
            self.database.items.get(n) for n in self.active_overrides.values())
            if it is not None}
        self._gem_extra_own = {}
        for hero, rgb in self.gem_colors.items():
            short = hero.replace("npc_dota_hero_", "")
            sets = hero_sets(short)
            extra_own = self._gem_own_folders(short, sets, items, prefabs)
            self._gem_extra_own[short] = extra_own
            if not sets:
                report.append({"key": f"gemcolor::{short}", "item": "custom colour",
                               "error": "nothing of this hero changes with a gem"})
                continue
            arcana_set = next((k for k in sets if k in prismatic.ARCANA_SETS), "")
            other_sets = [k for k in sets if k != arcana_set]
            files = {}
            failed: List[Tuple[str, str]] = []
            n_colors = 0
            try:
                index = self._base_index()
                if arcana_set:
                    # the d2mm "arcana as the hero's own look": models under the hero's own names,
                    # the ambient particle from the arcana with its own hung on it, everything
                    # baked in the chosen colour - so the colour shows on the DEFAULT set too,
                    # not only on an arcana that was bought and equipped
                    files, failed, n_colors = prismatic.build_arcana(index, arcana_set, rgb, picked_ids, extra_own)
                if other_sets:
                    # one walk over the VPKs for every other gem-coloured set of the hero
                    more, more_failed, more_colors = prismatic.recolor_sets(index, other_sets, rgb, extra_own=extra_own)
                    files.update(more)            # a set's own folder beat the arcana's shared one
                    failed = failed + more_failed
                    n_colors += more_colors
            except Exception as ex:
                log.warning("gem colour %s %s: %s", short, rgb, ex)
                report.append({"key": f"gemcolor::{short}", "item": f"custom colour {rgb[0]},{rgb[1]},{rgb[2]}",
                               "error": f"the colour could not be baked: {ex}"})
                continue
            self._generated_colors.update(files)
            entry = {"key": f"gemcolor::{short}", "item": f"custom colour {rgb[0]},{rgb[1]},{rgb[2]}",
                     "targets": [], "replaces_particles": len(files)}
            if files:
                set_names = [RECOLOR_SETS[k]["name"] for k in sets if k in RECOLOR_SETS]
                note = (f"{len(files)} file(s) recoloured ({n_colors} colours) for: {', '.join(set_names)}")
                if arcana_set:
                    note += "; the arcana's own look put under the hero's names, so it shows without the arcana too"
                if failed:
                    note += f"; {len(failed)} file(s) could not be read, first: {failed[0][0]} ({failed[0][1]})"
                entry["note"] = note
            elif failed:
                entry["error"] = (f"no recolourable files could be read from the game - first problem: "
                                  f"{failed[0][0]} ({failed[0][1]}); {len(failed)} file(s) in all")
            else:
                entry["error"] = "no recolourable files found in the game"
            report.append(entry)

        root["items"] = items
        self.last_report = {"overrides": report}
        if hero_models:
            self._data_changed = True
        if not self._data_changed:
            return b"", {}  # Model-only swaps need no serialization of the entire item database.
        return KeyValueWriter.write_bytes(data), self._patched_hero_files(hero_models)

    def _create_hero_default(self, items: dict, hero: str, slot: str, src: dict) -> str:
        self._data_changed = True
        ids = [int(k) for k in items if str(k).isdigit()]
        new_id = str(max(ids + [0]) + 1)
        base = {"name": f"Default {slot} {hero.replace('npc_dota_hero_', '')}", "prefab": "default_item", "baseitem": "1",
                "item_slot": slot, "used_by_heroes": {hero: "1"}}
        items[new_id] = build_override(base, src, hero_scoped=True)
        return new_id

    def _create_default(self, items: dict, own: dict, src: dict) -> Optional[str]:
        self._data_changed = True
        """Add a baseitem entry (hero-less) for a slot/prefab that has none, filled with the chosen item's data."""
        prefab = str(own.get("prefab", "") or src.get("prefab", "")).strip()
        slot = str(src.get("item_slot", "") or own.get("item_slot", "")).strip()
        if not prefab and not slot:
            return None
        ids = [int(k) for k in items if str(k).isdigit()]
        new_id = str(max(ids + [0]) + 1)
        base = {"name": f"Default {slot or prefab}", "prefab": prefab, "baseitem": "1"}
        if slot:
            base["item_slot"] = slot
        if slot in VOICE_SLOTS.values():
            base["player_loadout"] = "1"
        items[new_id] = build_override(base, src, hero_scoped=False)
        return new_id

    def _swaps(self, visuals: dict, hero_short: Optional[str]) -> List[Tuple[str, str]]:
        """Particle swaps allowed by the 'particle_swap' setting: off | hero (default: only that hero's own) | all."""
        mode = self.config.get("particle_swap", "hero")
        if mode == "off":
            return []
        if mode == "all" or hero_short is None:
            return particle_replacements(visuals)
        return particle_replacements(visuals, only_hero=hero_short)

    def _patched_hero_files(self, hero_models: Dict[str, str]) -> Dict[str, str]:
        """Arcana/persona also swap the hero's base model. {pak path: new text}; handles one-file-per-hero layouts."""
        out: Dict[str, str] = {}
        if not hero_models or not self.config.get("patch_hero_model", True):
            return out
        master = CACHE_DIR / "npc_heroes.txt"
        by_file: Dict[str, List[Tuple[str, str]]] = {}
        for hero, model in hero_models.items():
            src = self.database.hero_files.get(hero)
            by_file.setdefault(src or "scripts/npc/npc_heroes.txt", []).append((hero, model))
        for path, pairs in by_file.items():
            if path == "scripts/npc/npc_heroes.txt":
                if not master.exists():
                    continue
                text = master.read_text(encoding="utf-8", errors="ignore")
            else:
                text = ""
                for reader in self.database.vpk_readers:
                    if path in reader.files:
                        text = (reader.extract_to_bytes(path) or b"").decode("utf-8", errors="ignore")
                        break
                if not text:
                    continue
            data = KeyValueParser(text).parse()
            hroot = data.get("DOTAHeroes", data)
            changed = False
            for hero, model in pairs:
                block = hroot.get(hero)
                if isinstance(block, dict):
                    block["Model"] = model
                    changed = True
            if changed:
                out[path] = KeyValueWriter.write(data)
        return out

    TAUNT_CARRIER_ORDER = ("weapon", "head", "armor", "shoulder", "back", "misc", "offhand_weapon", "arms", "belt")

    def _all_carriers(self) -> List[str]:
        out: List[str] = []
        for h in self.database.slot_resolver.hero_slots:
            c = self._taunt_carrier(h)
            if c and c not in out:
                out.append(c)
        return out

    def _taunt_carrier(self, hero: str) -> Optional[str]:
        res = self.database.slot_resolver
        for slot in self.TAUNT_CARRIER_ORDER:
            ids = res.get_default_ids(hero, slot)
            if ids:
                return ids[0]
        ids = res.all_loadout_ids(hero)
        return ids[0] if ids else None

    # ================================================================== resources
    def _base_index(self) -> BaseIndex:
        if self._build_index is not None:
            return self._build_index
        idx = getattr(self, "_base_index_cache", None)
        if idx is None:
            idx = self._base_index_cache = BaseIndex(self.database.vpk_readers)
        return idx

    def _collect_pack_files(self, progress=None, *, used_bytes=0) -> Dict[str, bytes]:
        """
        Files that must be added to the mod pak:
          * minimal (default): ONLY particle replacements - the new particle is written under the old path.
            Everything else an item references already exists in the game's own paks, so copying it would
            just be junk.
          * full (config pack_mode = "full"): additionally every referenced resource with its dependency
            chain (models -> materials -> textures, particles -> children, `.vsnap` snapshots ...).
        """
        index = self._base_index()
        out: Dict[str, bytes] = {}
        missing_all: Dict[str, List[str]] = {}
        full = self.config.get("pack_mode", "minimal") == "full"
        remaining = self.MAX_PACK_BYTES - used_bytes
        visited: Set[str] = set()
        owners: Dict[str, str] = {}

        for item_name, src, hero_short in self._final_sources:
            vis = src.get("visuals", {})
            paths = self._meaningful_paths(src)
            for old, new in self._swaps(vis, hero_short):
                target = old if old.endswith("_c") else old + "_c"
                available = remaining + len(out.get(target, b""))
                if isinstance(index, BaseIndex) and index.size(new) > available:
                    raise RuntimeError("Replacement exceeds the pack limit")
                got = index.read(new)
                if not got:
                    missing_all.setdefault(item_name, []).append(new)
                    continue
                _, data = got
                remaining = available - len(data)
                if remaining < 0:
                    raise RuntimeError("Replacement exceeds the pack limit")
                out[target] = data
                owners[target] = item_name
                if full:
                    paths.add(new)
            if full:
                files, miss = walk(index, sorted(paths), max_bytes=remaining, visited=visited)
                for p, d in files.items():
                    if p not in out:
                        remaining -= len(d)
                        out[p] = d
                        owners[p] = item_name
                miss = {m for m in miss if not m.endswith(".vmap")}
                if miss:
                    missing_all.setdefault(item_name, []).extend(sorted(miss))
            else:
                for p in sorted(paths):
                    if not p.endswith(".vmap") and index.resolve(p) is None:
                        missing_all.setdefault(item_name, []).append(p)
            if progress:
                progress(f"  {item_name}: {len(out)} files so far")

        total = sum(len(d) for d in out.values())
        if total > self.MAX_PACK_BYTES:
            raise RuntimeError(f"Pack would be {total/1048576:.0f} MB - refusing (set pack_mode to minimal)")
        # the hero's chosen gem colour follows into every packed file: an item's own particles
        # (and the ones its picks swap in under the hero's paths) must take the colour like the
        # files the gem walk reads, or the equipped cosmetics keep their shipped colour while
        # the rest of the hero takes the pick - the Terrorblade / Techies case
        if getattr(self, "gem_colors", None):
            for hero, rgb in self.gem_colors.items():
                short = hero.replace("npc_dota_hero_", "")
                sets = hero_sets(short)
                if sets:
                    n = prismatic.recolor_paths(out, sets, rgb, getattr(self, "_gem_extra_own", {}).get(short, ()))
                    if n:
                        self.last_report.setdefault("gem_colored_pack_files", 0)
                        self.last_report["gem_colored_pack_files"] += n
        self.last_report["pack_mode"] = "full" if full else "minimal"
        self.last_report["packed_files"] = len(out)
        per_item: Dict[str, dict] = {}
        for path, data in out.items():
            stats = per_item.setdefault(owners[path], {"files": 0, "bytes": 0})
            stats["files"] += 1
            stats["bytes"] += len(data)
        self.last_report["pack_items"] = per_item
        self.last_report["missing_references"] = {name: sorted(set(paths)) for name, paths in missing_all.items()}
        return out

    @staticmethod
    def _meaningful_paths(src: dict) -> Set[str]:
        """Paths the game would really load for this item: model_player and the `modifier` of effect modifiers.
        (Icons, portraits, map files and stale Valve entries are not 'missing files' we should worry about.)"""
        out: Set[str] = set()
        mp = src.get("model_player")
        if looks_like_resource(mp):
            out.add(normalise_path(mp))
        vis = src.get("visuals", {})
        if isinstance(vis, dict):
            for k, v in vis.items():
                if is_modifier_key(k) and isinstance(v, dict):
                    t = str(v.get("type", "")).lower()
                    if t in ("particle_create", "particle", "entity_model", "model", "entity_clientside_model",
                             "streak_effect", "weather_effect", "particle_snapshot"):
                        m = v.get("modifier")
                        if looks_like_resource(m):
                            out.add(normalise_path(m))
        return out

    AUTOEXEC_BEGIN = "// >>> Chameleon (managed block, removed on Restore)"
    AUTOEXEC_END = "// <<< Chameleon"
    AUTOEXEC_JOIN = " [added newline]"

    @property
    def autoexec_path(self) -> Path:
        return self.dota_path / "game" / "dota" / "cfg" / "autoexec.cfg"

    def _strip_autoexec_block(self, text: str) -> str:
        if self.AUTOEXEC_BEGIN not in text and self.AUTOEXEC_END not in text:
            return text
        begin = re.escape(self.AUTOEXEC_BEGIN)
        end = re.escape(self.AUTOEXEC_END)
        joined = re.escape(self.AUTOEXEC_JOIN)
        block = re.search(rf"(?ms)^[ \t]*{begin}({joined})?[ \t]*\r?\n.*?^[ \t]*{end}[ \t]*(?:\r?\n|\Z)", text)
        if not block or text.count(self.AUTOEXEC_BEGIN) != 1 or text.count(self.AUTOEXEC_END) != 1:
            raise ValueError("Incomplete or ambiguous Chameleon block in autoexec.cfg")
        start = block.start()
        if block[1] and start and text[start - 1] == "\n":
            start -= 1
        return text[:start] + text[block.end():]

    def _autoexec_block(self) -> str:
        """The one line Chameleon ever keeps in autoexec.cfg: an emblem is drawn on the selection
        ring, and Dota draws that ring only while r_draw_selected_ring is 1."""
        if not getattr(self, "_ring_swapped", False):
            return ""
        return f"{self.AUTOEXEC_BEGIN}\nr_draw_selected_ring 1\n{self.AUTOEXEC_END}\n"

    def write_autoexec(self):
        """Keep the managed block in step with the picks (present with an emblem, gone without)."""
        p = self.autoexec_path
        old = p.read_bytes().decode("latin1") if p.exists() else ""
        clean = self._strip_autoexec_block(old)
        block = self._autoexec_block()
        if block and clean and not clean.endswith("\n"):
            block = "\n" + block.replace(self.AUTOEXEC_BEGIN, self.AUTOEXEC_BEGIN + self.AUTOEXEC_JOIN, 1)
        new = clean + block
        if new == old:
            return
        if new:
            p.parent.mkdir(parents=True, exist_ok=True)
            GameInfoManager._write(p, new)
        elif p.exists():
            p.unlink()

    def remove_autoexec_block(self):
        p = self.autoexec_path
        if not p.exists():
            return
        text = p.read_bytes().decode("latin1")
        clean = self._strip_autoexec_block(text)
        if clean == text:
            return
        if clean:
            GameInfoManager._write(p, clean)
        else:
            p.unlink()

    # Stages shown by the progress bar: (id, weight)
    # models of map units: replacing Valve's default alone did not show in game, an extra base item did
    MODEL_CATS = {"roshan", "ancients", "tormentor", "statues"}
    # effects shown on / around heroes. "slot" (default): a base item in the equipped slot - this is what shows in the Dota
    # loadout and what worked for the map effects / emblems. "hero": attach to the heroes' own main items instead (online).
    EFFECT_CATS = {"emblems", "head_effects", *TELEPORT_CATEGORIES, "blink_effects", "death_effects", "kill_effects",
                   "shaders"}
    CREATE_ALWAYS = MODEL_CATS | EFFECT_CATS

    STAGES = (("scan", 6), ("build", 22), ("resources", 34), ("extras", 12), ("write", 18), ("register", 8))

    @contextmanager
    def _registration_transaction(self, *, restoring=False):
        """Keep small registration files consistent with the previously published archive."""
        monitored = [self.gameinfo.branch_path, self.autoexec_path]
        if self.gameinfo.sign or restoring:
            monitored.append(self.gameinfo.signatures.path)
        before = {p: p.read_bytes() if p.exists() else None for p in monitored}
        try:
            yield
        except Exception:
            for path, original in before.items():
                try:
                    if original is None:
                        path.unlink(missing_ok=True)
                    elif not path.is_file() or path.read_bytes() != original:
                        atomic_write(path, original)
                except OSError:
                    log.exception("Could not roll back %s", path.name)
            raise

    def commit(self, progress_callback=None) -> bool:
        # A startup repair and a manual Apply can otherwise use the same
        # temporary output and mutate each other's list of replacements.
        with self._build_lock:
            self.last_report = {}
            self._build_index = BaseIndex(self.database.vpk_readers, cache_bytes=32 * 1024 * 1024,
                                          max_bytes=self.MAX_PACK_BYTES)
            previous_pack = self.cursor_pack
            success = False
            try:
                success = self._commit(progress_callback)
                return success
            finally:
                if not success:
                    self.cursor_pack = previous_pack
                self._build_index = None
                # The report contains paths/counts. Generated assets belong to this build only.
                self._generated_colors.clear()
                self._generated_sounds.clear()
                self._kinetic_models.clear()
                self._final_sources = []

    def _commit_cursors(self):
        if not self.cursor_pack:
            count = self.cursors.restore()
            if count:
                self.last_report["cursors"] = {"pack": "", "restored": count}
            return
        count, why, warning = self.cursors.install(self.cursor_pack)
        info = self.last_report["cursors"] = {"pack": self.cursor_pack, "files": count}
        if why:
            info["error"] = why
            raise OSError(why)
        if warning:
            info["warning"] = warning
            info["live_pack"] = self.cursors.live_pack()
            self.last_report.setdefault("overrides", []).append(
                {"key": "cat::cursors", "item": self.cursor_pack, "error": warning})
        if not count:
            info["note"] = "already installed - nothing to change"

    def _commit(self, progress_callback=None) -> bool:
        """
        Build ONE pak01_dir.vpk: patched scripts + the few resources the picks need.
        Progress is reported as "@@<percent>|<stage>|<detail>" (the UI draws the stage bar from it) plus plain text.
        """
        total_w = sum(w for _, w in self.STAGES)
        base = {}
        acc = 0
        for sid, w in self.STAGES:
            base[sid] = acc
            acc += w

        def say(msg):
            log.info(msg)
            if progress_callback:
                progress_callback(msg)

        def stage(sid, frac, detail=""):
            w = dict(self.STAGES)[sid]
            pct = int((base[sid] + w * max(0.0, min(1.0, frac))) * 100 / total_w)
            if progress_callback:
                progress_callback(f"@@{pct}|{sid}|{detail}")

        def check_generation():
            signature = self.database._game_signature()
            if self.database.source_signature is not None and signature != self.database.source_signature:
                raise ValueError("Dota 2 changed. Restart Chameleon before applying the mod.")
            return signature

        try:
            generation = check_generation()
            stage("scan", 0, "Preparing")
            self._packed_resources.clear()
            self._data_changed = False
            self.cursor_pack = ""                     # set again by the cursors pick, if any
            self.mod_dir.mkdir(parents=True, exist_ok=True)
            stage("scan", 1, "Preparing")

            stage("build", 0, "Rewriting items_game")
            items_text, extra_scripts = self._generate_modified_items_game()
            if items_text is None:
                self.last_report["error"] = "items_game.txt not available - rebuild the database in Settings"
                say("Error: " + self.last_report["error"])
                return False
            builder = VPKBuilder(max_bytes=self.MAX_PACK_BYTES)
            if self._data_changed:
                builder.add_data(items_text, "scripts/items/items_game.txt")
                for path, text in extra_scripts.items():
                    builder.add_data(text.encode("utf-8"), path)
            else:
                self.last_report["items_game"] = "not needed"      # light mod: only swapped files, no items_game copy
            del items_text, extra_scripts
            stage("build", 1, f"{len(self.last_report.get('overrides', []))} item(s)")

            stock = self._stock_files()
            for pth, data in stock.items():
                builder.add_data(data, pth)
            if stock:
                self.last_report["swapped_files"] = len(stock)   # models, effects ...
            failed_swaps = getattr(self, "_failed_swaps", None) or []
            if failed_swaps:
                # a file swap that could not be read is the difference between "applied" and
                # "silently did nothing": it goes into the report where the UI shows it
                self.last_report["failed_swaps"] = [f"{o} <- {n}" for o, n in failed_swaps]
                for o, n in failed_swaps:
                    self.last_report.setdefault("overrides", []).append(
                        {"key": "swap::" + o, "item": o,
                         "error": f"the replacement file {n} could not be read from the game - the item keeps its own model path"})
            for pth, data in (self._generated_sounds or {}).items():
                builder.add_data(data, pth)
            if self._generated_sounds:
                self.last_report["announcer_scripts"] = sorted(self._generated_sounds)
                self.last_report["voices"] = self._voice_stats.copy()
            if self.pack_resources:
                stage("resources", 0, "Collecting resources")
                files = self._collect_pack_files(used_bytes=builder.total_bytes)
                n = max(1, len(files))
                for i, (vpk_path, data) in enumerate(files.items(), 1):
                    # An unmodified dependency must not cover an explicit model/sound swap.
                    if not builder.contains(vpk_path):
                        builder.add_data(data, vpk_path)
                    if i == n or (100 * i // n) != (100 * (i - 1) // n):
                        stage("resources", i / n, f"{i}/{n} files")
            stage("resources", 1, "Resources ready")
            # the kinetic models and the gem-coloured files go in LAST, after the packed item
            # resources: a later add_data at the same path replaces the earlier one, and the
            # recoloured version must be the one the game loads - the raw item file written
            # here used to cover it, which is why the arcana's own red showed instead of the
            # chosen colour on Terrorblade and Techies
            for pth, data in (getattr(self, "_kinetic_models", None) or {}).items():
                builder.add_data(data, pth)                       # kinetic gems: patched hero models
            if getattr(self, "_kinetic_models", None):
                self.last_report["kinetic_models"] = len(self._kinetic_models)
            for pth, data in getattr(self, "_generated_colors", {}).items():
                builder.add_data(data, pth)
            if getattr(self, "_generated_colors", None):
                self.last_report["gem_colors"] = {h: list(rgb) for h, rgb in self.gem_colors.items()} \
                    if hasattr(self, "gem_colors") else {}
                self.last_report["gem_color_files"] = len(self._generated_colors)

            stage("extras", 0, "River")
            if self.river_color_builder.color:
                if not self.river_color_builder.add_to(builder):
                    self.last_report.setdefault("overrides", []).append(
                        {"key": "river", "item": self.river_color_builder.color, "error": "River material unavailable"})
            stage("extras", 0.4, "River")
            if self.background_builder.background_path:
                added = self.background_builder.add_to(builder, lambda m: stage("extras", 0.5, m),
                                                       int(self.config.get("bg_blur", 0) or 0),
                                                       int(self.config.get("bg_dim", 10) or 0))
                error = self.background_builder.last_error or ("" if added else "Background unavailable")
                self.last_report["background"] = {"replaced": list(self.background_builder.last_replaced), "error": error}
            stage("extras", 0.8, "River")
            stage("extras", 1, "Extras ready")

            if not builder._path_index:
                self.last_report["total_files"] = 0
                raise ValueError("Nothing could be applied. Your previous mod was kept. Use Restore to remove it.")
            stage("write", 0, "Writing the mod file")
            pak = self.pak_path
            with tempfile.TemporaryDirectory(dir=self.mod_dir, prefix=".build-") as work:
                staged = Path(work) / pak.name
                builder.build_standalone(staged)
                VPKReader(staged).verify_standalone()
                stage("write", 1, "Mod file written")
                stage("register", 0, "Registering in gameinfo")
                if check_generation() != generation:
                    raise ValueError("Dota 2 changed during the build. Restart Chameleon.")
                # The previous archive stays live until both registration and
                # autoexec succeed. A locked target must not leave new settings behind.
                off = Path(str(pak) + ".off")
                if pak.exists() and off.exists():
                    raise OSError("Conflicting enabled and paused archives. Keep only the intended copy.")
                with self._registration_transaction(), self.cursors.transaction():
                    if not self.gameinfo.inject_vpk():
                        raise OSError("Could not register gameinfo_branchspecific.gi")
                    self.write_autoexec()
                    self._commit_cursors()
                    if check_generation() != generation:
                        raise ValueError("Game changed before publication. Restart Chameleon.")
                    resumed = off.exists()
                    if resumed:
                        off.rename(pak)
                    try:
                        os.replace(staged, pak)
                    except OSError:
                        if resumed:
                            pak.rename(off)
                        raise
            problems = sum(bool(r.get("error")) for r in self.last_report.get("overrides", []))
            problems += bool(self.last_report.get("background", {}).get("error"))
            self.last_report.update(total_files=len(builder._path_index), total_bytes=builder.total_bytes,
                                    installation=self.cursors.installation, problems=problems)
            self.last_report.setdefault("packed_files", 0)
            if self.river_color_builder.color:
                self.last_report["river"] = self.river_color_builder.color
            try:
                atomic_write(CACHE_DIR / "last_build_report.json",
                             json.dumps(self.last_report, indent=2, default=str).encode("utf-8"))
            except OSError as exc:
                log.warning("Cannot persist the build report: %s", exc)
            msg = f"Done! {pak.name}: {len(builder._path_index)} files."
            if problems:
                msg = f"Partial build: {problems} change(s) could not be applied - see Settings > Build report."
            self.config["applied_sig"] = generation
            self._save_last_state()
            stage("register", 1, "Done")
            say(msg)
            return True
        except Exception as e:
            self.last_report["error"] = str(e)
            log.error("Commit error: %s", e, exc_info=True)
            if progress_callback:
                progress_callback(f"Error: {e}")
            return False

    # ---- the picks survive a restart (and a Dota update can re-apply them on its own) ----
    def _save_last_state(self):
        """Everything the user picked, into the config: after a restart the queue is not empty,
        and a Dota update can be answered with one automatic re-apply of the same picks."""
        try:
            self.config["last_state"] = {
                "overrides": dict(self.active_overrides),
                "styles": dict(self.active_styles),
                "gem_colors": {h: list(rgb) for h, rgb in self.gem_colors.items()},
                "disabled": sorted(self.disabled),
                "river_color": self.river_color_builder.color or "",
                "background": self.background_builder.background_path or "",
                "cursor_pack": self.cursor_pack,
            }
        except Exception:
            pass

    def load_last_state(self) -> bool:
        """Use the same migration rules as named presets after a Dota update."""
        try:
            state = self.config.get("last_state")
            if not isinstance(state, dict) or not restore_selection(self, state, startup=True):
                return False
            pack = state.get("cursor_pack")
            if isinstance(pack, str) and pack and pack in self.cursors.pack_folders():
                self.cursor_pack = pack
            return True
        except Exception as exc:
            log.warning("Last state not restored: %s", exc, exc_info=True)
            return False

    def repair_registration(self) -> bool:
        """
        A Dota update replaces gameinfo_branchspecific.gi with Valve's own - our SearchPaths
        lines vanish and the whole mod silently stops loading ("everything fell off", most often
        right after an update or in the next ranked match). When the pak is still there, putting
        the lines back is all it takes - no rebuild, nothing else touched.
        """
        try:
            if self.pak_path.exists() and not self.gameinfo.is_injected():
                if self.gameinfo.inject_vpk():
                    log.info("gameinfo registration repaired (a Dota update had wiped it)")
                    return True
            elif Path(str(self.pak_path) + ".off").exists() and not self.gameinfo.is_injected():
                # switched off on purpose: the signatures patch is still taken off, which is right
                return False
        except Exception as ex:
            log.warning("gameinfo repair failed: %s", ex)
        return False

    def restore(self) -> bool:
        with self._build_lock:
            self.last_restore_error = ""
            try:
                paused = Path(str(self.pak_path) + ".off")
                if self.pak_path.exists() and paused.exists():
                    raise OSError("Conflicting enabled and paused archives. Keep only the intended copy.")
                with self._registration_transaction(restoring=True), self.cursors.transaction():
                    if not self.gameinfo.remove_vpk():
                        raise OSError("Could not unregister the mod")
                    self.remove_autoexec_block()
                    self.cursors.restore()
                    (paused if paused.exists() else self.pak_path).unlink(missing_ok=True)
            except (OSError, ValueError) as exc:
                self.last_restore_error = str(exc)
                log.error("Restore failed: %s", exc)
                return False
            try:
                if self.mod_dir.exists() and not any(self.mod_dir.iterdir()):
                    self.mod_dir.rmdir()
            except OSError as exc:
                log.warning("Cannot remove the empty mod directory: %s", exc)
            self.config.pop("applied_sig", None)
            self.active_overrides.clear()
            self.active_styles.clear()
            self.disabled.clear()
            self.persona_parts.clear()
            self.gem_colors.clear()
            self._generated_colors = {}
            self._generated_sounds = {}
            self._kinetic_models = {}
            self.river_color_builder.clear()
            self.background_builder.clear()
            self._packed_resources.clear()
            self.cursor_pack = ""
            self.config.pop("last_state", None)
            return True
