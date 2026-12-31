from .common import *
from .atomic import atomic_output
from .itemdef import resolve_prefabs, flatten_style, style_ids, style_blocks, modifiers_by_type, fallback_slot
from .itemdef import looks_like_loadout_slot, is_modifier_key, is_persona_part_slot
from .kv import kv_base
from .vpk_io import *
from .kv import *
from .slots import *
from .models import *
from .resolver import *
from .extras import *
from . import kinetic
from .catalog import enabled_heroes, hidden_reason, loading_screen_key, loading_screen_rank, display_label
# ==============================================================================
# SKIN DATABASE
# ==============================================================================

# Keep one valid JSON document for old clients. Line breaks bound the lifetime
# of the Unicode buffers used by the C encoder and decoder.
_ITEMS_START = b',"items":{\n'


def _cached_item(name: str, item_data: dict, strings: dict[str, str]) -> SkinItem:
    if not isinstance(item_data, dict):
        raise ValueError(f"Invalid cached item: {name}")
    used_by_all = item_data.get("used_by_heroes", [])
    if isinstance(used_by_all, str):  # legacy single-owner records
        used_by_all = [used_by_all] if used_by_all else []
    if (not isinstance(item_data.get("raw_item_data"), dict)
            or type(item_data.get("id")) is not int
            or any(not isinstance(item_data.get(k, ""), str)
                   for k in ("item_slot", "item_type", "quality", "icon_path", "category"))
            or not isinstance(item_data.get("styles", []), list)
            or not isinstance(item_data.get("ability_overrides", []), list)
            or not isinstance(item_data.get("prefab"), str)
            or not isinstance(item_data.get("model_player"), str)
            or not isinstance(item_data.get("rarity", ""), str)
            or not isinstance(item_data.get("icons", {}), dict)
            or not isinstance(used_by_all, list)
            or any(not isinstance(hero, str) for hero in used_by_all)):
        raise ValueError(f"Invalid cached item: {name}")
    styles = []
    for sd in item_data.get("styles", []):
        if (not isinstance(sd, dict) or type(sd.get("style_id")) is not int
                or not isinstance(sd.get("name", ""), str)):
            raise ValueError(f"Invalid cached style: {name}")
        styles.append(StyleDefinition(
            style_id=sd.get("style_id", 0), name=sd.get("name", ""),
            model_player=sd.get("model_player", ""), asset=sd.get("asset", ""),
            particles=sd.get("particles", []), models=sd.get("models", []),
            materials=sd.get("materials", []), textures=sd.get("textures", []),
            icons=sd.get("icons", []),
            raw_data=sd.get("raw_data", {}),
        ))
    ability_overrides: list[AbilityOverride] = []
    for ao in item_data.get("ability_overrides", []):
        ability_overrides.append(AbilityOverride(
            ability_id=ao.get("ability_id", ""), icon=ao.get("icon", ""),
            particles=ao.get("particles", []), projectiles=ao.get("projectiles", []),
            sounds=ao.get("sounds", []), cast_effect=ao.get("cast_effect", ""),
            hit_effect=ao.get("hit_effect", ""), modifier_effect=ao.get("modifier_effect", ""),
            raw_data=ao.get("raw_data", {}),
        ))
    for field in ("item_type", "item_slot", "prefab", "rarity", "quality", "category", "class_name"):
        value = item_data.get(field)
        if isinstance(value, str) and value:
            item_data[field] = strings.setdefault(value, value)
    used_by_all = [strings.setdefault(hero, hero) for hero in used_by_all]
    used_by_hero = used_by_all[0] if used_by_all else ""
    return SkinItem(
        item_id=item_data.get("id", 0), name=name,
        prefab=item_data.get("prefab", ""), rarity=item_data.get("rarity", ""),
        used_by_hero=used_by_hero, used_by_heroes_all=used_by_all, visual_assets=item_data.get("visual_assets", []),
        is_arcana=item_data.get("is_arcana", False), is_persona=item_data.get("is_persona", False),
        is_immortal=item_data.get("is_immortal", False), is_bugged=item_data.get("is_bugged", False),
        icon_path=item_data.get("icon_path", ""), particle_effect=item_data.get("particle_effect", ""),
        item_slot=canonical_slot(item_data.get("item_slot")), item_type=item_data.get("item_type", ""),
        quality=item_data.get("quality", ""), category=item_data.get("category", ""),
        slots=item_data.get("slots", []),
        model_paths=item_data.get("model_paths", []),
        material_paths=item_data.get("material_paths", []),
        particle_paths=item_data.get("particle_paths", []),
        animation_paths=item_data.get("animation_paths", []),
        texture_paths=item_data.get("texture_paths", []),
        sound_paths=item_data.get("sound_paths", []),
        model_player=item_data.get("model_player", ""),
        styles=styles, ability_overrides=ability_overrides,
        icons=item_data.get("icons", {}),
        asset_modifiers=item_data.get("asset_modifiers", []),
        is_loading_screen=item_data.get("is_loading_screen", False),
        is_effigy=item_data.get("is_effigy", False), is_music=item_data.get("is_music", False),
        is_tower=item_data.get("is_tower", False), is_base=item_data.get("is_base", False),
        is_fountain=item_data.get("is_fountain", False), is_gem=item_data.get("is_gem", False),
        gem_type=item_data.get("gem_type", ""), gem_particle=item_data.get("gem_particle", ""),
        gem_color=item_data.get("gem_color", ""), socketable_slots=item_data.get("socketable_slots", []),
        terrain_type=item_data.get("terrain_type", ""),
        terrain_resource_path=item_data.get("terrain_resource_path", ""),
        weather_particle_path=item_data.get("weather_particle_path", ""),
        courier_model_path=item_data.get("courier_model_path", ""),
        is_announcer=item_data.get("is_announcer", False),
        is_mega_kills=item_data.get("is_mega_kills", False),
        def_index=item_data.get("def_index", ""), class_name=item_data.get("class_name", ""),
        internal_name=item_data.get("internal_name", ""), localized_name=item_data.get("localized_name", ""),
        raw_item_data=item_data.get("raw_item_data", {}),
    )


def _read_catalog(path: Path, *, decode_items: bool = False) -> dict:
    with path.open("rb") as stream:
        header = stream.readline()
        if not header.endswith(_ITEMS_START):
            del header
            stream.seek(0)
            return json.load(stream)
        data = json.loads(header[:-len(_ITEMS_START)] + b"}")
        # No need to parse tens of thousands of obsolete records on upgrade.
        meta = data.get("meta")
        if decode_items and isinstance(meta, dict) and (
            meta.get("version") != APP_VERSION or meta.get("cache_format") != CACHE_FORMAT
        ):
            return data
        items: dict = {}
        strings: dict[str, str] = {}
        for line in stream:
            if line == b"}}":
                data["items"] = items
                return data
            if items:
                if not line.startswith(b","):
                    raise ValueError("Missing catalog separator")
                line = line[1:]
            batch = json.loads(b"{" + line + b"}")
            if decode_items:
                # Convert each batch before reading more. Never retain a second
                # catalog of intermediate JSON dictionaries alongside SkinItems.
                for name, record in batch.items():
                    items[name] = _cached_item(name, record, strings)
            else:
                items.update(batch)
        raise ValueError("Truncated catalog")


def _encode_catalog(value: dict) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class SkinDatabase:
    def __init__(self, dota_path: Path):
        self.dota_path = dota_path
        self.game_dir = dota_path / "game" / "dota"
        self.vpk_readers: List[VPKReader] = []
        self.items: Dict[str, SkinItem] = {}
        self.heroes: Dict[str, dict] = {}
        self.hero_models: Dict[str, str] = {}
        self.wards: Dict[str, SkinItem] = {}
        self.couriers: Dict[str, SkinItem] = {}
        self.weather_effects: Dict[str, SkinItem] = {}
        self.terrain_effects: Dict[str, SkinItem] = {}
        self.taunts: Dict[str, SkinItem] = {}
        self.gems: Dict[str, SkinItem] = {}
        self.bugged_items: Dict[str, SkinItem] = {}
        self.rarities: Dict[str, str] = {}
        self.qualities: Dict[str, str] = {}
        self.music_packs: Dict[str, SkinItem] = {}
        self.loading_screens: Dict[str, SkinItem] = {}
        self.effigies: Dict[str, SkinItem] = {}
        self.tower_skins: Dict[str, SkinItem] = {}
        self.announcers: Dict[str, SkinItem] = {}
        self.mega_kills: Dict[str, SkinItem] = {}
        self.resource_resolver: Optional[ResourceResolver] = None
        # the game's real kinetic gems (items_game's top-level asset_modifiers registry), and the
        # activity modifiers each hero's model carries (lazy: one model read per hero, cached)
        self.kinetic_registry: Dict[str, dict] = {}
        self._kinetic_modifiers: Dict[str, Set[str]] = {}
        self._kinetic_lock = threading.Lock()   # one writer of the modifiers file at a time
        self._items_game_data: Optional[dict] = None
        self._asset_modifiers_table: dict = {}
        self._cached_slot_map: Optional[dict] = None
        self._showcase_pool: list[SkinItem]
        self.item_sets: Dict[str, List[str]] = {}
        self.slot_resolver = DynamicSlotResolver()
        self.localization: Dict[str, str] = {}
        self.localization_en: Dict[str, str] = {}
        self.item_language = "english"
        self.hero_files: Dict[str, str] = {}
        self.categories: Dict[str, Dict[str, SkinItem]] = {}
        self.catalog_aliases: dict[str, str] = {}
        self.catalog_search_aliases: dict[str, list[str]] = {}
        self.filter_reasons: dict[str, str] = {}
        self._hero_picks: dict[str, list[SkinItem]] = {}
        self.visible_count = 0
        self.source_signature: Optional[str] = None
        self._loading_signature: Optional[str] = None
        self._languages: Optional[List[str]] = None

    def initialize(self, progress_callback=None) -> bool:
        generation = self._game_signature()
        if self.source_signature is not None and generation != self.source_signature:
            self._reset_catalog()
        self._loading_signature = generation
        if not self._initialize(progress_callback):
            return False
        if self._game_signature() != generation:
            log.error("Game updated while loading the catalog. Restart Chameleon.")
            return False
        self.source_signature = generation
        return True

    def _reset_catalog(self):
        language = self.item_language
        generation = self._loading_signature
        self.__init__(self.dota_path)
        self.item_language = language
        self._loading_signature = generation

    def _initialize(self, progress_callback=None) -> bool:
        data = None
        if DATA_FILE.exists():
            try:
                data = _read_catalog(DATA_FILE, decode_items=True)
                if not isinstance(data, dict):
                    data = None
            except (OSError, ValueError, RecursionError, TypeError, AttributeError) as exc:
                log.warning("Cannot read catalog, rebuilding: %s", exc)
                data = None
            if data is not None and not isinstance(data.get("meta"), dict):
                data = None
            if data is not None:
                # Game and schema can both change on the same launch.
                if data["meta"].get("game_sig") != self._game_signature():
                    for stale in (CACHE_DIR / "items_game.txt", CACHE_DIR / "npc_heroes.txt",
                                  CACHE_DIR / "items_game_snapshot.bin", CACHE_DIR / "kinetic_modifiers.json"):
                        try:
                            stale.unlink(missing_ok=True)
                        except OSError as exc:
                            log.warning("Could not invalidate %s: %s", stale.name, exc)
                    log.info("Game files changed (Dota update), rebuilding the catalog.")
                    data = None
            if data is not None:
                if data.get("meta", {}).get("version") != APP_VERSION:
                    log.info("App version changed, clearing database cache.")
                    data = None
                elif data.get("meta", {}).get("cache_format", "") != CACHE_FORMAT:
                    # same app version, new parse rules (arcana flags, kinetic offering, slot maps):
                    # the old cache would keep every old mistake alive - rebuild once
                    log.info("Database format changed, clearing database cache.")
                    data = None
                elif data.get("meta", {}).get("item_language", "english") != self.item_language:
                    log.info("Item language changed, clearing database cache.")
                    data = None
                elif not all(isinstance(data.get(key), dict) for key in ("items", "heroes", "labels", "labels_en", "slot_map")):
                    data = None
                elif (data["meta"].get("total_items") != len(data["items"])
                      or data["meta"].get("total_heroes") != len(data["heroes"])):
                    data = None
                elif data["items"]:
                    first_item = next(iter(data["items"].values()))
                    if not isinstance(first_item, SkinItem) and (not isinstance(first_item, dict) or "raw_item_data" not in first_item):
                        log.info("Cache missing raw_item_data, rebuilding.")
                        data = None
        if data is not None:
            if progress_callback: progress_callback("Loading cached database...")
            try:
                self._ensure_vpks_loaded()
                if self._load_from_json(data) and self.items and self.heroes:
                    data = None
                    if not self._ensure_items_game_in_cache():
                        log.error("Current items_game.txt unavailable")
                        return False
                    self._parse_localization()
                    self._parse_hero_models()
                    self._load_kinetic_modifiers()
                    self._build_dynamic_slot_map()
                    self._categorize_items()
                    self.resource_resolver = ResourceResolver(self.vpk_readers)
                    log.info("Database JSON loaded")
                    return True
            except (TypeError, ValueError, AttributeError, LookupError, RecursionError) as exc:
                log.warning("Invalid cached catalog, rebuilding from game files: %s", exc)
            self._reset_catalog()
            data = None
        if progress_callback: progress_callback("Parsing game files...")
        return self._parse_from_vpk(progress_callback)

    def _game_signature(self) -> str:
        """size+mtime of the game's own paks: changes when Dota updates."""
        try:
            parts = []
            for p in sorted(self.dota_path.glob("game/dota*/pak01_dir.vpk")):
                st = p.stat()
                parts.append(f"{p.parent.name}/{p.name}:{st.st_size}:{st.st_mtime_ns}")
            return "|".join(parts)
        except OSError:
            return ""

    def _ensure_vpks_loaded(self):
        if self.vpk_readers: return
        if not self.game_dir.exists(): return
        # the game's own paks first (biggest first), then every LANGUAGE folder's voice pak:
        # Dota ships the announcer / mega-kill voice and the pack sound-event scripts in
        # game/dota_<lang>/pak01_dir.vpk, not in the main pak - without those readers the pack's
        # sounds are invisible and a voice swap silently matched nothing (d2mm mounts the same
        # folder through the game's own search paths).
        vpk_files = sorted(self.game_dir.glob("*_dir.vpk"), key=lambda p: p.stat().st_size, reverse=True)
        for folder in sorted(self.dota_path.glob("game/dota_*")):
            if not folder.is_dir() or folder.name == self.game_dir.name:
                continue
            vpk_files.extend(sorted(folder.glob("pak01_dir.vpk")))
        for vpk_path in vpk_files:
            reader = VPKReader(vpk_path)
            if reader.files: self.vpk_readers.append(reader)
        log.info(f"Loaded {len(self.vpk_readers)} VPK readers")

    def _ensure_items_game_in_cache(self, *, refresh=False) -> bool:
        self._ensure_vpks_loaded()
        cache = CACHE_DIR / "items_game.txt"
        path = "scripts/items/items_game.txt"
        for reader in self.vpk_readers:
            entry = reader.files.get(path)
            if entry is not None:
                if not refresh and cache.is_file() and cache.stat().st_size == entry["length"] + len(entry["preload"]):
                    with cache.open("rb") as src:
                        crc = 0
                        for chunk in iter(lambda: src.read(1024 * 1024), b""):
                            crc = zlib.crc32(chunk, crc)
                    if crc == entry["crc"]:
                        return True
                return reader.extract_file(path, cache)
        return False

    def _load_tokens(self, lang: str, domain: str = "dota") -> Dict[str, str]:
        """Read a Valve token dictionary from the current archive, including the item-specific table."""
        path = f"resource/localization/{domain}_{lang}.txt"
        raw = next((reader.extract_to_bytes(path) for reader in self.vpk_readers if path in reader.files), None)
        if not raw:
            return {}
        for enc in ("utf-8-sig", "utf-16"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                text = ""
        if not text:
            text = raw.decode("utf-8", errors="ignore")
        data = KeyValueParser(text).parse()
        root = data.get("lang", data)
        tokens = root.get("Tokens", {}) if isinstance(root, dict) else {}
        return {k: v for k, v in tokens.items() if isinstance(v, str)} if isinstance(tokens, dict) else {}

    def available_languages(self) -> List[str]:
        """Languages that ship with the game (dota_<lang>.txt present)."""
        self._ensure_vpks_loaded()
        if self._languages is not None:
            return self._languages.copy()
        langs = set()
        for reader in self.vpk_readers:
            for fp in reader.files:
                if "resource/localization/dota_" not in fp:
                    continue
                m = re.search(r"resource/localization/dota_([a-z_]+)\.txt$", fp)
                if m:
                    langs.add(m.group(1))
        if self.vpk_readers:
            self._languages = sorted(langs)
        return sorted(langs)

    def _parse_localization(self):
        if self.localization: return
        self._ensure_vpks_loaded()
        if not self.vpk_readers: return
        try:
            tokens = self._load_tokens("english")
            tokens.update(self._load_tokens("english", "items"))
            # the ENGLISH tokens on their own: the web icon sources (the market, the wiki) are
            # English-only, so a localized name must never be sent there
            self.localization_en = tokens.copy() if self.item_language != "english" else tokens
            if self.item_language and self.item_language != "english":
                over = self._load_tokens(self.item_language)
                over.update(self._load_tokens(self.item_language, "items"))
                tokens.update({k: v for k, v in over.items() if v})      # english stays as fallback
                log.info("Overlaid %d '%s' tokens", len(over), self.item_language)
            self.localization = tokens
            log.info(f"Loaded {len(self.localization)} localization tokens")
        except Exception as e:
            log.error(f"Error parsing localization: {e}")

    def _retain_catalog_labels(self):
        """Style names are already resolved. Cache only the tokens still queried at runtime."""
        keys = {str((it.raw_item_data or {}).get("item_name", "")).lstrip("#") for it in self.items.values()}
        keys.update(str(g.get("token", "")).lstrip("#") for g in self.kinetic_registry.values())
        keys.update(k for k in self.localization_en if k.lower().startswith("loadoutslot_"))
        self.localization = {k: v for k, v in self.localization.items() if k in keys}
        self.localization_en = (self.localization if self.item_language == "english" else
                                {k: v for k, v in self.localization_en.items() if k in keys})

    def _load_slot_labels(self, root):
        resolver = self.slot_resolver
        resolver.read_slot_text(root)
        needed = set(resolver.tokens.values())
        # Item names can stay English while the UI switches language instantly.
        # Read only short slot/ability labels, never tooltips or descriptions.
        for code, language in (("en", "english"), ("ru", "russian")):
            labels = {}
            for source in ("dota", "abilities"):
                if source == "dota" and code == "en" and self.localization_en:
                    labels.update((k.lower(), v) for k, v in self.localization_en.items()
                                  if k.lower().startswith("loadoutslot_"))
                    continue
                path = f"resource/localization/{source}_{language}.txt"
                for reader in self.vpk_readers:
                    if path not in reader.files:
                        continue
                    raw = reader.extract_to_bytes(path) or b""
                    for key, text in re.findall(rb'^[ \t]*"((?:LoadoutSlot_|DOTA_Tooltip_ability_)\w+)"[ \t]+"([^"\r\n]+)"',
                                                raw, re.I | re.M):
                        key = key.decode("ascii").lower()
                        if key in needed or key.startswith("loadoutslot_"):
                            labels[key] = text.decode("utf-8", errors="replace")
                    break
            resolver.labels[code] = labels

    def _parse_hero_models(self, root=None):
        """Extracts Model paths for each hero from npc_heroes.txt. A cache file that exists but
        reads into nothing (a broken extraction of an older run) is re-extracted, not trusted:
        an empty hero_models table quietly cost every hero its kinetic gems."""
        heroes_path = CACHE_DIR / "npc_heroes.txt"
        if not heroes_path.exists() or heroes_path.stat().st_size < 200:
            self._ensure_vpks_loaded()
            if not self.vpk_readers: return
            heroes_file = None
            for reader in self.vpk_readers:
                heroes_file = reader.find_file("npc_heroes.txt")
                if heroes_file: break
            if heroes_file:
                for reader in self.vpk_readers:
                    if heroes_file.lower() in reader.files:
                        reader.extract_file(heroes_file, CACHE_DIR / "npc_heroes.txt")
                        break
        
        if not heroes_path.exists(): return
        
        try:
            if root is None:
                root = self._merged_hero_root(heroes_path.read_text(encoding="utf-8", errors="ignore"))
            if not root: return

            self.hero_models.clear()
            for hero_name, hero_data in root.items():
                if not isinstance(hero_data, dict): continue
                if hero_name in ("Version", "npc_dota_hero_base"): continue
                model = hero_data.get("Model", "") or hero_data.get("model", "")
                if model:
                    self.hero_models[hero_name] = model.lower()
            log.info(f"Hero models parsed: {len(self.hero_models)}")
            self._load_slot_labels(root)
        except Exception as e:
            log.error(f"Error parsing hero models: {e}")

    def _build_dynamic_slot_map(self):
        cached = getattr(self, "_cached_slot_map", None)
        if cached:                                        # saved with the database: no re-parse on every start
            self.slot_resolver.hero_slots = {h: {canonical_slot(s): list(ids) for s, ids in sl.items()}
                                             for h, sl in cached.items()}
            self._cached_slot_map = None
            return
        # the items parse a moment earlier already produced this exact tree.
        # Reading and re-parsing the whole multi-MB items_game.txt a SECOND time here was
        # the single biggest cost of a rebuild start - half the "it loads longer" feel.
        if self._items_game_data:
            try:
                self.slot_resolver.build_from_items_game(self._items_game_data)
                return
            except Exception as e:
                log.error(f"Error building dynamic slot map: {e}")
        items_path = CACHE_DIR / "items_game.txt"
        if not items_path.exists(): return
        try:
            content = items_path.read_text(encoding="utf-8", errors="ignore")
            parser = KeyValueParser(content)
            data = parser.parse()
            self.slot_resolver.build_from_items_game(data)
        except Exception as e: log.error(f"Error building dynamic slot map: {e}")

    def _load_from_json(self, data=None) -> bool:
        try:
            if data is None:
                data = _read_catalog(DATA_FILE, decode_items=True)
            self.rarities = data.get("rarities", {})
            self.qualities = data.get("qualities", {})
            self._asset_modifiers_table = data.get("asset_modifiers_table") or {}
            self._cached_slot_map = data.get("slot_map") or {}
            for slots in self._cached_slot_map.values():
                if not isinstance(slots, dict) or any(not isinstance(ids, list) or
                        any(not isinstance(i, str) or not i.isdecimal() for i in ids) for ids in slots.values()):
                    return False
            self.item_sets = data.get("item_sets") or {}
            if (not isinstance(self.item_sets, dict) or not isinstance(self._asset_modifiers_table, dict)
                    or any(not isinstance(names, list) or not all(isinstance(n, str) for n in names)
                           for names in self.item_sets.values())):
                return False
            self.localization = data.get("labels") or {}
            self.localization_en = data.get("labels_en") or self.localization
            for table in (self.localization, self.localization_en, self.rarities, self.qualities):
                if not isinstance(table, dict) or any(not isinstance(v, str) for v in table.values()):
                    return False
            strings: dict[str, str] = {}
            for name, item_data in data.get("items", {}).items():
                self.items[name] = (item_data if isinstance(item_data, SkinItem)
                                    else _cached_item(name, item_data, strings))
            for hero_name, hero_data in data.get("heroes", {}).items():
                if (not isinstance(hero_data, dict) or not isinstance(hero_data.get("items"), list)
                        or any(not isinstance(n, str) for n in hero_data["items"])
                        or any(not isinstance(hero_data.get(k, ""), str)
                               for k in ("display_name", "attribute", "icon_path"))):
                    return False
                self.heroes[hero_name] = {
                    "name": hero_name, "display_name": hero_data.get("display_name", hero_name),
                    "attribute": hero_data.get("attribute", ""), "items": hero_data.get("items", []),
                    "icon_path": hero_data.get("icon_path", ""),
                }
            log.info(f"Database loaded from JSON: {len(self.items)} items, {len(self.heroes)} heroes")
            return True
        except Exception as e:
            log.error(f"JSON load error: {e}")
            return False

    def _parse_from_vpk(self, progress_callback=None) -> bool:
        try:
            if progress_callback: progress_callback("Loading VPK files...")
            self._ensure_vpks_loaded()
            if not self.vpk_readers: return False
            if not self._ensure_items_game_in_cache(refresh=True):
                log.error("Cannot read scripts/items/items_game.txt from the game")
                return False
            if progress_callback: progress_callback("Parsing localization...")
            self._parse_localization()          # BEFORE items: item and style names are resolved while parsing
            if progress_callback: progress_callback("Parsing items_game.txt...")
            content = (CACHE_DIR / "items_game.txt").read_text(encoding="utf-8", errors="ignore")
            self._parse_items_game(content)
            del content
            if not self.items:
                log.error("No valid items in the game data")
                return False
            heroes_file = None
            for reader in self.vpk_readers:
                heroes_file = reader.find_file("npc_heroes.txt")
                if heroes_file: break
            if heroes_file:
                for reader in self.vpk_readers:
                    if heroes_file.lower() in reader.files:
                        if not reader.extract_file(heroes_file, CACHE_DIR / "npc_heroes.txt"):
                            return False
                        break
                content = (CACHE_DIR / "npc_heroes.txt").read_text(encoding="utf-8", errors="ignore")
                hero_root = self._parse_heroes(content)
            else:
                hero_root = None
                self._parse_heroes_from_items()
            if not self.heroes:
                log.error("No heroes in the game data")
                return False
            if progress_callback: progress_callback("Parsing hero models...")
            self._parse_hero_models(hero_root)
            self._load_kinetic_modifiers()           # a Dota update invalidates them (game_sig)
            if progress_callback: progress_callback("Categorizing items...")
            self._build_dynamic_slot_map()
            self._categorize_items()
            self._retain_catalog_labels()
            self._items_game_data = None
            if progress_callback: progress_callback("Saving database cache...")
            self._save_json()
            self.resource_resolver = ResourceResolver(self.vpk_readers)
            log.info(f"Database ready: {len(self.items)} items, {len(self.heroes)} heroes")
            return True
        except InterruptedError:
            raise
        except Exception as e:
            log.error(f"VPK parse error: {e}", exc_info=True)
            return False

    def _parse_heroes_from_items(self):
        self.heroes.clear()
        for name, item in self.items.items():
            for hero in self._item_heroes(item):
                if hero not in self.heroes and "npc_dota_hero_" in hero and "test" not in hero.lower() and "base" not in hero.lower() and "dummy" not in hero.lower():
                    short_name = hero.replace("npc_dota_hero_", "")
                    display_name = short_name.replace("_", " ").title()
                    self.heroes[hero] = {"name": hero, "display_name": display_name, "attribute": "", "items": []}
        for name, item in self.items.items():
            for hero in self._item_heroes(item):
                if hero in self.heroes:
                    self.heroes[hero]["items"].append(name)

    def _parse_items_game(self, content: str):
        parser = KeyValueParser(content)
        data = parser.parse()
        self._items_game_data = data
        root = data.get("items_game", data)
        if not isinstance(root, dict): root = {}
        # the REAL kinetic gems: the top-level asset_modifiers registry (see kinetic.py)
        self.kinetic_registry = kinetic.gem_registry(root)
        self.item_sets = {}
        sets = root.get("item_sets")
        if isinstance(sets, dict):
            for sname, sv in sets.items():
                its = sv.get("items") if isinstance(sv, dict) else None
                if isinstance(its, dict):
                    self.item_sets[str(sname)] = [str(k) for k in its]
        self._asset_modifiers_table = root["asset_modifiers"] if isinstance(root.get("asset_modifiers"), dict) else {}
        items = root.get("items", {})
        if not isinstance(items, dict): return
        if not items:
            # A trimmed / hand-edited items_game.txt can lack the "items_game"/"items"
            # wrappers: the item blocks then sit directly at the root, next to their
            # sibling sections (real case: a 49 MB file cut at item 735 so it fits an
            # upload - with the wrappers gone the old code parsed 0 of its 26k items).
            # Numeric root blocks are items; named ones are the sections.
            orphans = {k: v for k, v in root.items() if k.isdigit() and isinstance(v, dict)}
            if orphans:
                items = orphans
        
        for section, table in (("rarities", self.rarities), ("qualities", self.qualities)):
            records = root.get(section)
            if isinstance(records, dict):
                for key, info in records.items():
                    if not isinstance(info, dict):
                        continue
                    label = info.get("name") or key
                    if isinstance(label, str) and label.strip() and not label.isdecimal():
                        table[key] = label.lower()
                        if str(info.get("value", "")).isdecimal():
                            table[str(info["value"])] = label.lower()
        
        count = 0
        prefabs_data = root.get("prefabs", {})
        _pcache: dict = {}
        for item_id_str, item_data in items.items():
            if not isinstance(item_data, dict): continue
            try: item_id = int(item_id_str)
            except ValueError: continue
            # inherit everything the item's prefab(s) define (item_slot, rarity, visuals ...)
            if str(item_data.get("prefab", "")).strip():
                if prefabs_data:
                    item_data = resolve_prefabs(item_data, prefabs_data, 0, _pcache)
                # 2026 schema: no "prefabs" section any more, so the old wearables whose
                # slot came from the prefab have none - give them exactly what the prefab
                # declared ("weapon"), or they vanish from every hero page. Skipping the
                # resolve when there is nothing to inherit also skips its per-item deepcopy:
                # 26k of them were the second-biggest cost of a cold parse (the item block
                # is already a private tree of the parser, so it is stored as-is either way).
                fb_slot = fallback_slot(item_data)
                if fb_slot:
                    item_data["item_slot"] = fb_slot
            
            prefab = item_data.get("prefab", "")
            if not isinstance(prefab, str):
                log.warning("Skipping malformed prefab in item %s", item_id)
                continue
            prefab_lower = prefab.lower()
            
            if prefab_lower in ("base", "fountain"):
                continue
                
            name = item_data.get("name")
            if not isinstance(name, str) or not name.strip():
                # Keep the raw record for dependencies without offering an invented item name.
                name = f"item_{item_id}"
                item_data.setdefault("name", "")
            rarity = item_data.get("item_rarity", "") or item_data.get("rarity", "")
            if isinstance(rarity, str) and rarity.isdigit(): rarity = self.rarities.get(rarity, "")
            rarity_lower = str(rarity).lower()
            quality = item_data.get("item_quality", "") or item_data.get("quality", "")
            if isinstance(quality, str) and quality.isdigit(): quality = self.qualities.get(quality, "")

            item_slot = canonical_slot(item_data.get("item_slot"))
            slots = []
            if item_slot: slots.append(item_slot)
            am_data = item_data.get("asset_modifiers", {})
            if isinstance(am_data, dict):
                for _, am in am_data.items():
                    if isinstance(am, dict):
                        mod_slot = am.get("slot", "")
                        if mod_slot and mod_slot not in slots: slots.append(mod_slot)

            if item_slot == "taunt" or prefab_lower == "taunt":
                item_type = "taunt"
            elif prefab_lower == "arcana":
                item_type = "arcana"
            elif prefab_lower == "persona" or self._persona_like(item_data, prefab_lower, item_slot):
                item_type = "persona"
            elif prefab_lower == "courier" or item_slot == "courier":
                item_type = "courier"
            elif prefab_lower == "ward" or item_slot == "ward":
                item_type = "ward"
            elif prefab_lower == "bundle":
                item_type = "bundle"
            elif prefab_lower == "loading_screen" or item_slot == "loading_screen":
                item_type = "loading_screen"
            elif prefab_lower == "effigy":
                item_type = "effigy"
            elif prefab_lower == "music" or item_slot == "music":
                item_type = "music"
            elif prefab_lower in ("terrain", "landscape") or item_slot == "terrain":
                item_type = "terrain"
            elif prefab_lower == "weather" or item_slot == "weather":
                item_type = "weather"
            elif prefab_lower == "tower" or item_slot == "tower_skin":
                item_type = "tower"
            elif prefab_lower == "announcer" or item_slot == "announcer":
                item_type = "announcer"
            elif prefab_lower == "mega_kills" or item_slot == "kill_streak":
                item_type = "mega_kills"
            elif prefab_lower in ("gem", "kinetic", "prismatic", "ethereal", "unusual",
                                  "frozen", "autograph", "polarity", "ascendant"):
                item_type = "gem"
            elif prefab_lower == "default_item":
                item_type = "default"
            else:
                item_type = "wearable"

            category = "hero_cosmetic"
            if item_type in ("ward", "courier", "loading_screen", "effigy", "music", "terrain", "weather", "taunt", "tower", "announcer", "mega_kills", "gem"): 
                category = item_type
            elif prefab_lower == "bundle": 
                category = "bundle"
                
            icons = {}
            icon_path = (item_data.get("image_inventory", "") or item_data.get("image_browser", "") or 
                         item_data.get("icon", "") or item_data.get("image_inventory_wide", "") or 
                         item_data.get("image_large", "") or item_data.get("image_store", ""))
            if icon_path: icons["item"] = icon_path
            hero_icon = item_data.get("hero_icon", "") or item_data.get("image_hero", "")
            if hero_icon: icons["hero"] = hero_icon
            portrait = item_data.get("portrait", "") or item_data.get("image_portrait", "")
            if portrait: icons["portrait"] = portrait
            
            used_by_all = enabled_heroes(item_data)
            used_by = used_by_all[0] if used_by_all else ""
                        
            model_player = item_data.get("model_player", "") or item_data.get("model", "")
            visuals = []
            model_paths = []
            material_paths = []
            particle_paths = []
            animation_paths = []
            texture_paths = []
            sound_paths = []
            particle_effect = ""
            terrain_type = item_data.get("terrain_type", "") or item_data.get("terrain", "")
            terrain_resource_path = ""
            weather_particle_path = ""
            courier_model_path = ""
            
            if model_player:
                model_paths.append(model_player)
                visuals.append(model_player)
                if prefab_lower == "courier" or item_slot == "courier": courier_model_path = model_player
                
            visuals_data = item_data.get("visuals", {})
            if isinstance(visuals_data, dict):
                for _, ve in visuals_data.items():
                    if not isinstance(ve, dict): continue
                    ve_type = ve.get("type", "")
                    for field_key, field_val in ve.items():
                        if not isinstance(field_val, str) or not field_val or field_key == "type":
                            continue
                        if field_key in ("asset", "model_player", "model"):
                            visuals.append(field_val); model_paths.append(field_val)
                        elif field_key == "particle":
                            visuals.append(field_val); particle_paths.append(field_val)
                            if not particle_effect: particle_effect = field_val
                            if prefab_lower == "weather": weather_particle_path = field_val
                        elif field_key == "terrain":
                            visuals.append(f"terrain:{field_val}"); terrain_type = field_val; terrain_resource_path = field_val
                        elif field_key == "animation":
                            animation_paths.append(field_val); visuals.append(field_val)
                        elif field_key in ("material", "texture"):
                            material_paths.append(field_val); texture_paths.append(field_val); visuals.append(field_val)
                        elif field_key == "sound":
                            sound_paths.append(field_val); visuals.append(field_val)
                    # asset_modifier: `asset` is what is replaced, `modifier` is the replacement
                    mod_val = ve.get("modifier", "")
                    if isinstance(mod_val, str) and "/" in mod_val:
                        ml = mod_val.lower()
                        visuals.append(mod_val)
                        if ".vmdl" in ml: model_paths.append(mod_val)
                        elif ".vpcf" in ml:
                            particle_paths.append(mod_val)
                            if not particle_effect: particle_effect = mod_val
                            if prefab_lower == "weather": weather_particle_path = mod_val
                        elif ".vsnd" in ml: sound_paths.append(mod_val)
                        elif ".vanim" in ml: animation_paths.append(mod_val)
                        elif ".vmat" in ml: material_paths.append(mod_val)
                    if ve_type == "terrain":
                        t = ve.get("value", "")
                        if t:
                            terrain_type = t; visuals.append(f"terrain:{t}"); terrain_resource_path = t
                            
            particle_data = item_data.get("attached_particle_effects", {})
            if isinstance(particle_data, dict):
                for _, pe in particle_data.items():
                    if isinstance(pe, dict):
                        particle = pe.get("particle", "")
                        if particle:
                            visuals.append(particle); particle_paths.append(particle)
                            if not particle_effect: particle_effect = particle
                            if prefab_lower == "weather": weather_particle_path = particle
                            
            style_defs = []
            styles_data = style_blocks(item_data)
            if styles_data:
                for style_id_str, sd in styles_data.items():
                    style_id = int(style_id_str)
                    style_name = self._style_title(sd.get("name", ""), style_id)
                    style_model = sd.get("model_player", "")
                    style_asset = sd.get("asset", "")
                    style_particles = []
                    style_models = []
                    style_materials = []
                    style_textures = []
                    style_icons = []
                    if style_model: style_models.append(style_model)
                    if style_asset: style_models.append(style_asset)
                    style_visuals = sd.get("visuals", {})
                    if isinstance(style_visuals, dict):
                        for _, sve in style_visuals.items():
                            if isinstance(sve, dict):
                                sv_asset = sve.get("asset", "") or sve.get("model_player", "") or sve.get("model", "")
                                sv_particle = sve.get("particle", "")
                                sv_material = sve.get("material", "")
                                sv_texture = sve.get("texture", "")
                                sv_icon = sve.get("icon", "")
                                sv_animation = sve.get("animation", "")
                                if sv_asset: style_models.append(sv_asset)
                                if sv_particle: style_particles.append(sv_particle)
                                if sv_material: style_materials.append(sv_material)
                                if sv_texture: style_textures.append(sv_texture)
                                if sv_icon: style_icons.append(sv_icon)
                                if sv_animation: style_models.append(sv_animation)
                    style_am = sd.get("asset_modifiers", {})
                    if isinstance(style_am, dict):
                        for _, sam in style_am.items():
                            if isinstance(sam, dict):
                                sam_type = sam.get("type", "")
                                sam_asset = sam.get("asset", "") or sam.get("model_player", "") or sam.get("model", "")
                                sam_particle = sam.get("particle", "")
                                if sam_type == "particle" and sam_asset and not sam_particle:
                                    sam_particle = sam_asset; sam_asset = ""
                                if sam_asset: style_models.append(sam_asset)
                                if sam_particle: style_particles.append(sam_particle)
                                if sam_type == "icon" and sam_asset: style_icons.append(sam_asset)
                    style_def = StyleDefinition(
                        style_id=style_id, name=style_name, model_player=style_model, asset=style_asset,
                        particles=style_particles, models=style_models, materials=style_materials,
                        textures=style_textures, icons=style_icons, raw_data=sd   # no deepcopy - item_data is a fresh private tree from resolve_prefabs()
                    )
                    model_paths.extend(style_models)
                    particle_paths.extend(style_particles)
                    material_paths.extend(style_materials)
                    texture_paths.extend(style_textures)
                    style_defs.append(style_def)
                    
            asset_mods = []
            am_data = item_data.get("asset_modifiers", {})
            if isinstance(am_data, dict):
                for _, am in am_data.items():
                    if not isinstance(am, dict): continue
                    mod_type = am.get("type", "")
                    mod_asset = am.get("asset", "") or am.get("model_player", "") or am.get("model", "")
                    mod_particle = am.get("particle", "")
                    mod_slot = am.get("slot", "")
                    mod_icon = am.get("icon", "")
                    if mod_type == "particle" and mod_asset and not mod_particle:
                        mod_particle = mod_asset; mod_asset = ""
                    mod_entry = {"type": mod_type, "slot": mod_slot}
                    if mod_asset:
                        mod_entry["asset"] = mod_asset; model_paths.append(mod_asset); visuals.append(mod_asset)
                    if mod_particle:
                        mod_entry["particle"] = mod_particle; particle_paths.append(mod_particle); visuals.append(mod_particle)
                        if not particle_effect: particle_effect = mod_particle
                    if mod_icon:
                        mod_entry["icon"] = mod_icon; icons["ability"] = mod_icon
                    if mod_entry: asset_mods.append(mod_entry)
                    
            ability_overrides: list[AbilityOverride] = []
            if isinstance(am_data, dict):
                for _, am in am_data.items():
                    if not isinstance(am, dict): continue
                    am_type = am.get("type", "").lower()
                    am_ability = am.get("ability", "") or am.get("ability_id", "")
                    if am_type in ("ability_icon", "icon", "ability_effect", "ability_particle", "ability_projectile", "ability_modifier", "ability_override"):
                        override = None
                        for ao in ability_overrides:
                            if ao.ability_id == am_ability: override = ao; break
                        if not override:
                            override = AbilityOverride(ability_id=am_ability)
                            ability_overrides.append(override)
                        am_asset = am.get("asset", "") or am.get("model_player", "") or am.get("model", "")
                        am_particle = am.get("particle", "")
                        if am_type in ("ability_icon", "icon"):
                            override.icon = am_asset
                            if am_asset: icons["ability"] = am_asset
                        elif am_type == "ability_particle":
                            if am_particle: override.particles.append(am_particle); particle_paths.append(am_particle)
                        elif am_type == "ability_projectile":
                            if am_particle: override.projectiles.append(am_particle); particle_paths.append(am_particle)
                        elif am_type == "ability_modifier":
                            if am_particle: override.modifier_effect = am_particle; particle_paths.append(am_particle)
                        elif am_type == "ability_effect":
                            if am_particle: override.particles.append(am_particle); particle_paths.append(am_particle)
                            if am_asset: override.cast_effect = am_asset

            visuals_data_check = item_data.get("visuals", {})
            if isinstance(visuals_data_check, dict):
                for _, ve in visuals_data_check.items():
                    if isinstance(ve, dict):
                        ve_type = ve.get("type", "").lower()
                        ve_ability = ve.get("ability", "") or ve.get("ability_id", "")
                        ve_asset = ve.get("asset", "") or ve.get("model_player", "")
                        ve_particle = ve.get("particle", "")
                        if ve_type == "ability_icon" and not ve_ability:
                            # Current items_game stores ability -> replacement in asset -> modifier.
                            ve_ability = ve_asset
                            ve_asset = ve.get("modifier", "")
                        if ve_type in ("ability_icon", "icon") and ve_ability and ve_asset:
                            override = None
                            for ao in ability_overrides:
                                if ao.ability_id == ve_ability: override = ao; break
                            if not override:
                                override = AbilityOverride(ability_id=ve_ability)
                                ability_overrides.append(override)
                            # Prefer the base style when several variants are declared.
                            if not override.icon or str(ve.get("style", "0")) == "0":
                                override.icon = ve_asset
                                icons["ability"] = ve_asset
                        elif ve_type == "ability_particle" and ve_ability:
                            override = None
                            for ao in ability_overrides:
                                if ao.ability_id == ve_ability: override = ao; break
                            if not override:
                                override = AbilityOverride(ability_id=ve_ability)
                                ability_overrides.append(override)
                            if ve_particle:
                                override.particles.append(ve_particle); particle_paths.append(ve_particle)

            # items_game stores the rarity as the bare key ("arcana"), the localized token is "rarity_arcana".
            # the rarity alone is NOT enough. Real arcana-rarity entries that are
            # not arcanas kept landing in the Arcana group: the "In-Game Effects <team>" TOOLs
            # (30 of them in the 2026 file), arcana BUNDLES (containers), loading screens and
            # courier arcs. An arcana is a WEARABLE the hero puts on - "prefab" "arcana", or
            # "wearable" with the arcana rarity; everything else keeps its own kind.
            _pf_tokens = set(prefab_lower.split())
            _rarity_arcana = rarity_lower.replace("rarity_", "") == "arcana"
            is_arcana = ("arcana" in _pf_tokens or _rarity_arcana) and bool(
                ("arcana" in _pf_tokens and item_type in ("arcana", "wearable"))
                or ("wearable" in _pf_tokens and item_type == "wearable")
            )
            is_persona = (prefab_lower == "persona" or item_type == "persona" or self._persona_like(item_data, prefab_lower, item_slot))
            is_immortal = "immortal" in rarity_lower
            
            bugged_qualities = {"strange", "genuine", "vintage", "haunted", "collectors", 
                                "corrupted", "ascendant", "exalted", "frozen", "cursed",
                                "merciless", "unusual"}
            quality_lower = str(quality).lower() if quality else ""
            is_bugged = quality_lower in bugged_qualities
            
            is_loading_screen = prefab_lower == "loading_screen" or item_type == "loading_screen"
            is_effigy = prefab_lower == "effigy" or item_type == "effigy"
            is_music = prefab_lower == "music" or item_type == "music"
            is_tower = prefab_lower == "tower" or item_type == "tower"
            is_base = prefab_lower == "base"
            is_fountain = prefab_lower == "fountain"
            is_announcer = prefab_lower == "announcer" or item_type == "announcer"
            is_mega_kills = prefab_lower == "mega_kills" or item_type == "mega_kills"
            is_gem = False                      # gem sockets are not supported any more
            gem_type = ""
            gem_particle = particle_effect
            gem_color = ""

            socketable_slots = []
            sockets_data = item_data.get("socket", {}) or item_data.get("sockets", {})
            if isinstance(sockets_data, dict):
                for _, sd in sockets_data.items():
                    if isinstance(sd, dict):
                        slot = sd.get("slot", "")
                        if slot: socketable_slots.append(slot)
                        
            def_index = item_data.get("def_index", str(item_id))
            class_name = item_data.get("class", "")
            internal_name = name
            loc_token = str(item_data.get("item_name", "") or name)
            localized_name = display_label(self.localization.get(loc_token.lstrip("#"), ""), name)
            
            model_paths = list(dict.fromkeys(model_paths))
            material_paths = list(dict.fromkeys(material_paths))
            particle_paths = list(dict.fromkeys(particle_paths))
            animation_paths = list(dict.fromkeys(animation_paths))
            texture_paths = list(dict.fromkeys(texture_paths))
            sound_paths = list(dict.fromkeys(sound_paths))
            
            if name in self.items:                      # same internal name twice: keep both (they used to overwrite each other)
                name = f"{name} #{item_id}"
                internal_name = name
            self.items[name] = SkinItem(
                item_id=item_id, name=name, prefab=prefab, rarity=rarity, used_by_hero=used_by,
                used_by_heroes_all=used_by_all,
                visual_assets=visuals, is_arcana=is_arcana, is_persona=is_persona,
                is_immortal=is_immortal, is_bugged=is_bugged, icon_path=icon_path,
                particle_effect=particle_effect, item_slot=item_slot, item_type=item_type,
                quality=quality, category=category, slots=slots,
                model_paths=model_paths, material_paths=material_paths,
                particle_paths=particle_paths, animation_paths=animation_paths,
                texture_paths=texture_paths, sound_paths=sound_paths,
                model_player=model_player, styles=style_defs, ability_overrides=ability_overrides,
                icons=icons, asset_modifiers=asset_mods,
                is_loading_screen=is_loading_screen, is_effigy=is_effigy, is_music=is_music,
                is_tower=is_tower, is_base=is_base, is_fountain=is_fountain,
                is_gem=is_gem, gem_type=gem_type, gem_particle=gem_particle, gem_color=gem_color,
                socketable_slots=socketable_slots, terrain_type=terrain_type,
                terrain_resource_path=terrain_resource_path, weather_particle_path=weather_particle_path,
                courier_model_path=courier_model_path, is_announcer=is_announcer, is_mega_kills=is_mega_kills,
                raw_item_data=item_data,   # no second deepcopy - resolve_prefabs() already returned a fresh private tree (this halves the parse time and memory of a cold database build)
                def_index=def_index, class_name=class_name,
                internal_name=internal_name, localized_name=localized_name,
            )
            count += 1
        log.info(f"Parsed {count} items from items_game.txt")

    def _style_title(self, raw, style_id: int) -> str:
        """Readable style name: localized token, or the plain text, or "Style N"."""
        raw = str(raw or "").strip()
        if raw.startswith("#"):
            loc = self.localization.get(raw[1:], "")
            if loc:
                return loc
            raw = ""
        if raw and not re.fullmatch(r"[A-Za-z_]*_[A-Za-z0-9_]+", raw):
            return raw
        if raw:
            loc = self.localization.get(raw, "")
            if loc:
                return loc
        prefix = "Стиль" if self.item_language == "russian" else "Style"
        return f"{prefix} {int(style_id) + 1}"

    def _merged_hero_root(self, content: str) -> dict:
        """
        npc_heroes.txt, with `#base "heroes/<file>.txt"` includes expanded. Newer Dota versions keep one file per hero;
        without this the master file has no hero blocks, so attributes/models were empty (attribute filter dead).
        `self.hero_files[hero]` remembers which pak file a hero came from (needed to patch its model).

        The `#base` lines sit at the TOP LEVEL of the master file (current layout, followed by a small
        "DOTAHeroes" { "Version" } block); older layouts keep them INSIDE the DOTAHeroes block. Both places
        are expanded - reading only the DOTAHeroes block lost every hero of a current install, which is why
        arcana/persona hero models never reached the mod.
        """
        data = KeyValueParser(content).parse()
        if not isinstance(data, dict):
            return {}
        own = data.get("DOTAHeroes")
        sources = [data] + ([own] if isinstance(own, dict) else [])
        merged: dict = {}
        self.hero_files = {}

        def expand_base(rel_value: str):
            rel = rel_value.replace("\\", "/").lstrip("/")
            path = rel.lower() if rel.lower().startswith("scripts/") else ("scripts/npc/" + rel.lower())
            raw = None
            for reader in self.vpk_readers:
                if path in reader.files:
                    raw = reader.extract_to_bytes(path)
                    break
            if not raw:
                return
            sub = KeyValueParser(raw.decode("utf-8", errors="ignore")).parse()
            subroot = sub.get("DOTAHeroes", sub)
            if not isinstance(subroot, dict):
                return
            for hk, hv in subroot.items():
                if isinstance(hv, dict):
                    merged[hk] = hv
                    self.hero_files[hk] = path

        for block in sources:
            for k, v in block.items():
                if kv_base(k) in ("#base", "#include") and isinstance(v, str):
                    expand_base(v)
                elif k == "DOTAHeroes":
                    continue                    # handled as its own source above
                else:
                    merged.setdefault(k, v)
        return merged

    @staticmethod
    def _item_heroes(item: SkinItem) -> List[str]:
        """Every hero an item belongs to: the parse keeps the whole used_by_heroes block, so a
        multi-hero wearable (shared mounts, companions) reaches every hero's list."""
        heroes = list(getattr(item, "used_by_heroes_all", None) or [])
        if item.used_by_hero and item.used_by_hero not in heroes:
            heroes.append(item.used_by_hero)          # older caches carry only the primary
        return heroes

    def _parse_heroes(self, content: str):
        root = self._merged_hero_root(content)
        for hero_name, hero_data in root.items():
            if hero_name in ("Version", "npc_dota_hero_base") or not isinstance(hero_data, dict): continue
            if any(kw in hero_name.lower() for kw in ["test", "dummy", "base", "tutorial"]): continue
            display_name = hero_data.get("workshop_guide_name", "")
            if not display_name: display_name = hero_name.replace("npc_dota_hero_", "").replace("_", " ").title()
            url = hero_data.get("url", "")
            if url: display_name = url.split("/")[-1].replace("_", " ").title()
            primary_attr = hero_data.get("AttributePrimary", "")
            attr_letter = ""
            if "AGILITY" in primary_attr: attr_letter = "agi"
            elif "STRENGTH" in primary_attr: attr_letter = "str"
            elif "INTELLECT" in primary_attr or "INTELLIGENCE" in primary_attr: attr_letter = "int"
            elif "ALL" in primary_attr: attr_letter = "uni"
            short_name = hero_name.replace("npc_dota_hero_", "")
            self.heroes[hero_name] = {"name": hero_name, "display_name": display_name, "attribute": attr_letter, "icon_path": f"panorama/images/heroes/{short_name}.png", "items": []}
        if len(self.heroes) == 0:
            self._parse_heroes_from_items()
        else:
            for name, item in self.items.items():
                for hero in self._item_heroes(item):
                    if hero not in self.heroes:
                        if "npc_dota_hero_" in hero and "test" not in hero.lower() and "dummy" not in hero.lower():
                            short_name = hero.replace("npc_dota_hero_", "")
                            display_name = short_name.replace("_", " ").title()
                            self.heroes[hero] = {"name": hero, "display_name": display_name, "attribute": "", "items": []}
            for name, item in self.items.items():
                for hero in self._item_heroes(item):
                    if hero in self.heroes:
                        self.heroes[hero]["items"].append(name)

        return root

    # ------------------------------------------------------------------ category engine
    # Rules are matched against the prefab-resolved item: prefab tokens, item_slot, item_type_name and name.
    # Known real values (taken from community patcher data): towers `diretowers`/`radianttowers`, creeps `direcreeps`,
    # cursors `cursor_pack`, HUD `hud_skin`, kill streak `streak_effect`, weather `weather`, terrain `terrain`.
    # Categories whose real names I could not verify use keyword rules; `python -m chameleon.diagnose --categories`
    # prints every prefab/slot/type name found in the data so a rule can be added without guessing.
    CATEGORY_GROUPS = [
        ("world", ["weather", "terrain", "shaders"]),
        ("units", ["towers", "creeps", "ancients", "roshan", "tormentor"]),
        ("items", ["wards", "couriers", "courier_effects", "pets", "emblems"]),
        ("effects", ["head_effects", "teleport_effects", "team_teleports", "blink_effects", "death_effects", "streak", "multikill_banners"]),
        ("interface", ["hud", "cursors", "loadings", "versus"]),
        ("sound", ["music", "mega_kills", "announcers"]),
    ]
    # categories whose items may carry used_by_heroes and still belong in the (hero-less) catalog
    HERO_AGNOSTIC = {"head_effects", "teleport_effects", "blink_effects", "death_effects",
                     "courier_effects", "gems", "shaders"}
    # (category, field, mode, tokens)   field: prefab | slot | type | any ; mode: eq | has | end
    CATEGORY_RULES = [
        # names taken from real `diagnose --categories` output
        ("head_effects", "any", "has", ("head_effect", "headeffect")),
        ("courier_effects", "any", "has", ("courier_effect", "couriereffect")),
        ("death_effects", "any", "has", ("death_effect", "deatheffect")),
        ("streak", "any", "has", ("streak_effect", "killstreak", "kill_streak")),
        ("shaders", "any", "has", ("map_effect", "mapeffect")),
        ("teleport_effects", "any", "has", ("teleport_effect", "teleporteffect")),
        ("blink_effects", "any", "has", ("blink_effect", "blinkeffect")),
        ("gems", "prefab", "eq", ("socket_gem",)),
        ("weather", "any", "eq", ("weather",)),
        ("terrain", "any", "eq", ("terrain", "landscape")),
        ("shaders", "any", "has", ("shader", "screen_effect", "screeneffect", "color_filter", "colorfilter", "colorcorrection",
                                   "color_correction", "screen_filter", "post_process", "postprocess", "postfx", "screen_fx")),
        ("towers", "prefab", "end", ("towers", "tower")),
        ("towers", "slot", "eq", ("tower_skin",)),
        ("creeps", "prefab", "end", ("creeps",)),
        ("creeps", "any", "has", ("lane_creep", "siege_creep", "siegecreep")),
        ("ancients", "prefab", "has", ("ancient",)),
        ("roshan", "any", "has", ("roshan",)),
        ("tormentor", "any", "has", ("tormentor", "miniboss")),
        ("emblems", "any", "has", ("emblem", "effigy", "ambient_effect", "ground_effect", "aura_effect")),
        ("wards", "prefab", "has", ("ward_observer", "ward_sentry", "ward")),
        ("wards", "slot", "eq", ("ward",)),
        ("couriers", "any", "eq", ("courier",)),
        ("hud", "any", "eq", ("hud_skin",)),
        ("cursors", "any", "eq", ("cursor_pack",)),
        ("loadings", "any", "eq", ("loading_screen",)),
        ("versus", "any", "has", ("versus",)),
        ("music", "any", "has", ("music", "soundtrack")),
        ("multikill_banners", "any", "has", ("multikill", "multi_kill", "kill_banner", "killbanner")),
        # a mega-kills pack also carries prefab "announcer": check its own slot AND its name before
        # the plain announcer rule can claim it (real data: "Mega-Kills: Axe", prefab announcer, slot mega_kills)
        ("mega_kills", "any", "has", ("mega_kill", "megakill")),
        ("mega_kills", "name", "has", ("mega-kill", "mega kill", "megakill", "mega_kill")),
        ("announcers", "any", "eq", ("announcer",)),
    ]
    # things that are containers / tools / gifts, never skins: treasure chests, bundles, keys ... (they often have "music" in the name)
    # whole WORDS of the prefab / type name that mark an item as no skin (chests, tools, tickets ...). Whole words, not substrings:
    # "key" must not hit "Monkey", "pass" not "Compass", "pin" not "Spinning".
    NOT_A_SKIN = ("treasure", "chest", "bundle", "crate", "key", "tool", "gift", "coupon", "tip", "pass", "ticket", "league", "emoticon",
                  "sticker", "pennant", "showcase", "recipe", "consumable", "capsule", "collectors", "charm", "lure", "trophy",
                  "dye", "egg", "unlock", "booster", "subscription", "compendium", "player_card", "fan_item", "ability_icon")
    # the words that STILL block a bare-prefab "wearable" item by its TYPE token.
    # Every word dropped here (charm, chest, key, keys, trophy, egg ...) is a TYPE REAL COSMETICS
    # carry in every real items_game checked (2015 / 2023 / 2026): the Snake Charm, Honored Charm,
    # Good Luck Charm, Chest, Chest and Leg Armor, Key(s), Trophy, Egg wearable types - real
    # skins, not tools. "treasure" stays: a treasure CHEST never has the wearable prefab alone.
    WEARABLE_TYPE_BLOCKED = ("treasure", "crate", "capsule", "coupon", "gift", "consumable",
                             "recipe", "booster", "compendium", "player_card", "sticker",
                             "pennant", "emoticon", "showcase", "collectors", "lure", "dye",
                             "unlock", "subscription", "league", "pass", "ticket", "tip",
                             "fan_item", "ability_icon", "bundle", "tool")
    _WORDS = re.compile(r"[^a-z0-9]+")
    # Slots whose items are catalog entries by their slot alone: the wearable TYPE of such an item
    # may carry a word of the block list ("League Courier", "Compendium Courier") without making it a tool
    CATALOG_SLOTS = frozenset({"courier", "ward", "loading_screen", "hud_skin", "cursor_pack", "music", "weather",
                               "terrain", "announcer", "mega_kills", "versus_screen", "emblem", "multikill_banner",
                               "kill_effect", "streak_effect"})

    @classmethod
    def _skin_blocked(cls, values) -> bool:
        for v in values:
            v = str(v).lower()
            words = set(cls._WORDS.split(v))
            if any((t in words) if "_" not in t else (t in v) for t in cls.NOT_A_SKIN):
                return True
        return False

    # modifier `type`s / resource extensions that identify a category regardless of how Valve named the prefab
    MODIFIER_HINTS = [("music", ("music", "soundtrack")),
                      ("shaders", ("screen_shader", "color_correction", "colorcorrection", "post_process", "screen_effect", "map_shader", "shader")),
                      ("emblems", ("emblem", "effigy", "ambient_effect"))]
    EXT_HINTS = [("shaders", (".vpost",))]
    # any string inside the item (not just modifiers) that points at post-processing / colour-correction data
    PATH_HINTS = [("shaders", (".vpost", "/correction/", "color_correction", "/postprocessing/", "colorcorrection"))]

    def persona_parts(self, hero: str, persona_name: str) -> List[str]:
        """
        A persona that is a SET, not one big item: the other cosmetics of the same set that belong to this hero and sit in a normal slot
        (they are put on together with the persona selector).
        """
        out: List[str] = []
        for names in (getattr(self, "item_sets", None) or {}).values():
            if persona_name not in names:
                continue
            for n in names:
                it = self.items.get(n)
                if not it or n == persona_name or n in out or it.is_persona or it.is_arcana:
                    continue
                if hero not in ((it.raw_item_data or {}).get("used_by_heroes") or {}) and it.used_by_hero != hero:
                    continue
                if (looks_like_loadout_slot(it.item_slot) or is_persona_part_slot(it.item_slot)) and not self._not_a_skin(it) and not self._is_taunt(it):
                    out.append(n)
        return out

    def persona_number(self, item_name: str) -> int:
        """Which persona of the hero this selector turns on (1, 2 ...). The persona asset modifier
        carries the number ("type" "persona" / "persona" "1"); anything unreadable means the first
        persona - which is also the only one the game currently ships."""
        it = self.items.get(item_name)
        vis = ((getattr(it, "raw_item_data", None) or {}).get("visuals") or {}) if it else {}
        for mod in kv_children(vis, "asset_modifier"):
            if isinstance(mod, dict) and str(mod.get("type", "")).lower() == "persona":
                try:
                    return max(1, int(str(mod.get("persona", "1") or "1")))
                except ValueError:
                    return 1
        return 1

    def _not_a_skin(self, item: SkinItem) -> bool:
        raw = item.raw_item_data or {}
        typ = str(raw.get("item_type_name", "")).lower().replace("#dota_wearabletype_", "")
        pf = [p for p in str(item.prefab).lower().split() if p not in ("wearable", "default_item")]
        if pf:
            return self._skin_blocked(pf + [typ])
        # an item whose whole prefab is "wearable" is the game's own declaration
        # that this IS a cosmetic, so only the words no real wearable type ever carries may
        # block it (WEARABLE_TYPE_BLOCKED above). The full tool list used to be applied to the
        # TYPE token too, and quietly hid real skins from their hero pages: Rattlebite, Lovebear,
        # Egg of the Stormcrow, Fortune's Coin, Chest of the Renegade, Trophy of the Wolf
        # Hunter, Armor of the Witch Hunter, Key of the Gatekeeper, Thundergod's Bare Chest,
        # Skull of the Bone Ruins (all of them prefab "wearable", type Charm / Chest / Key /
        # Trophy / Egg). A real tool never has the bare wearable prefab: treasure chests,
        # keys, charms, eggs are prefab "tool" - and a fake "wearable" treasure still trips
        # the "treasure" word below.
        words = set(self._WORDS.split(typ))
        return any((t in words) if "_" not in t else (t in typ) for t in self.WEARABLE_TYPE_BLOCKED)

    def _is_taunt(self, item: SkinItem) -> bool:
        raw = item.raw_item_data or {}
        if item.item_type == "taunt" or str(item.item_slot).lower() == "taunt" or "taunt" in str(item.prefab).lower():
            return True
        if "taunt" in str(raw.get("item_type_name", "")).lower():
            return True
        # NOT scanning visuals for ACT_DOTA_TAUNT any more : that asset modifier is
        # how a real cosmetic ships its CUSTOM TAUNT ANIMATION - the QoP arcana Eminence of
        # Ristul, Tomo'kan Incarnate Armor, Bloodfeather Frock, off-hand weapons ... were all
        # misread as taunt items and hidden from their hero pages. Every real taunt of the
        # 2026 schema (all 123) says "taunt" in its slot / prefab / type, checked above.
        return False

    @staticmethod
    def _is_hero_bound(raw: dict) -> bool:
        return 0 < len(enabled_heroes(raw)) <= 5

    @staticmethod
    def _persona_like(raw: dict, prefab: str, slot: str) -> bool:
        """Personas are not always prefab "persona": also by slot, type, name token or a persona modifier. Hero items only.
        A persona PART slot (weapon_persona_1) is never a persona: the item there swaps one part
        of a persona that is already on - it belongs in the hero's slots, not among the personas."""
        if not (isinstance(raw.get("used_by_heroes"), dict) and raw.get("used_by_heroes")):
            return False
        if is_persona_part_slot(slot):
            return False                      # a part of a persona, whatever its name or prefab says
        typ = str(raw.get("item_type_name", "")).lower()
        if "persona" in prefab or "persona" in str(slot).lower() or "persona" in typ:
            return "default" not in prefab
        tok = f"{raw.get('item_name', '')} {raw.get('name', '')}".lower()
        if "persona" in tok:
            return True
        vis = raw.get("visuals", {})
        if isinstance(vis, dict):
            for v in vis.values():
                if isinstance(v, dict) and ("persona" in str(v.get("type", "")).lower() or "persona" in str(v.get("asset", "")).lower()):
                    return True
        return False

    @staticmethod
    def _rule_hit(values, mode, tokens) -> bool:
        for v in values:
            if not v:
                continue
            v = v.lower()
            for t in tokens:
                if (mode == "eq" and v == t) or (mode == "has" and t in v) or (mode == "end" and v.endswith(t)):
                    return True
        return False

    def music_ids(self) -> Set[str]:
        """Names of the music packs that really exist in the game files (folders under soundevents/music and sounds/music)."""
        if getattr(self, "_music_ids", None) is None:
            ids: Set[str] = set()
            for reader in self.vpk_readers:
                for fp in reader.files:
                    m = re.match(r"^(?:soundevents|sounds)/music/([^/]+)/", fp)
                    if m and len(m.group(1)) >= 5:
                        ids.add(m.group(1).lower())
            self._music_ids = ids
        return self._music_ids

    def _team_teleport(self, raw) -> Optional[dict]:
        """Only paired event effects. Compendium tools with unrelated rewards are excluded."""
        visuals = raw.get("visuals")
        if not isinstance(visuals, dict) or len(visuals) != 2 or raw.get("used_by_heroes"):
            return None
        phases = set()
        variants = set()
        corrected = {}
        for key, mod in visuals.items():
            if not isinstance(mod, dict) or mod.get("type") != "particle" or mod.get("criteria"):
                return None
            src = str(mod.get("asset", ""))
            match = re.fullmatch(r"particles/items2_fx/teleport_(start|end)\.vpcf", src)
            dest = str(mod.get("modifier", ""))
            if not match or not dest.startswith(("particles/econ/events/", "particles/events/")):
                return None
            phase = match[1]
            if phase == "end" and "/ti6_teams/teleport_start_" in dest:
                # The two TI6 faction entries point at the start twice. Require the matching end particle.
                dest = dest.replace("/teleport_start_", "/teleport_end_")
            if f"/teleport_{phase}_" not in dest or not dest.endswith(".vpcf"):
                return None
            if not all(any(p + "_c" in reader.files for reader in self.vpk_readers) for p in (src, dest)):
                return None
            phases.add(phase)
            variants.add(dest.replace(f"teleport_{phase}_", "teleport_"))
            corrected[key] = dict(mod, modifier=dest)
        return corrected if phases == {"start", "end"} and len(variants) == 1 else None

    def category_of(self, item: SkinItem) -> Optional[str]:
        raw = item.raw_item_data or {}
        prefabs = [p for p in str(item.prefab).lower().split() if p not in ("wearable", "default_item")]
        slot = str(item.item_slot or "").lower()
        if prefabs == ["tool"] and slot == "none" and self._team_teleport(raw):
            return "team_teleports"
        typ = str(raw.get("item_type_name", "")).lower().replace("#dota_wearabletype_", "")
        if self._skin_blocked(prefabs + ([] if slot in self.CATALOG_SLOTS else [typ])):
            return None                         # a treasure chest / bundle / key is not a skin, whatever its name says
        if slot == "pet_effigy":
            # An effigy of a hero is static. A pet supplies a separate model and follows its owner.
            visuals = raw.get("visuals")
            if isinstance(visuals, dict) and any(isinstance(v, dict) and v.get("type") == "pet"
                                                 and v.get("asset") for v in visuals.values()):
                return "pets"
            return None
        # Localized captions are not classification evidence. A translated name
        # must not turn a regular announcer or wearable into a different pack.
        name_lower = item.name.lower()
        field = {"prefab": prefabs, "slot": [slot], "type": [typ],
                 "any": prefabs + [slot, typ], "name": [name_lower]}
        for cat, fld, mode, tokens in self.CATEGORY_RULES:
            if self._rule_hit(field[fld], mode, tokens):
                if cat == "emblems" and self._is_hero_bound(raw):
                    return None
                return cat
        # data-driven fallback: what the item's modifiers / files really are
        vis = raw.get("visuals", {}) if isinstance(raw.get("visuals", {}), dict) else {}
        types = [str(v.get("type", "")).lower() for k, v in vis.items() if isinstance(v, dict)]
        paths = [str(v.get("modifier", "")).lower() for k, v in vis.items() if isinstance(v, dict)]
        for cat, toks in self.MODIFIER_HINTS:
            if any(t in ty for ty in types for t in toks):
                return cat
        for cat, exts in self.EXT_HINTS:
            if any(p.endswith(exts) or any(e in p for e in exts) for p in paths):
                return cat
        # the item's every string is collected ONCE and shared by the path hints
        # and the music fallback (it used to be walked twice per uncategorized item)
        strings_lower: Optional[List[str]] = None

        def _strings() -> List[str]:
            nonlocal strings_lower
            if strings_lower is None:
                strings_lower = [v.lower() for v in self._all_strings(raw)]
            return strings_lower
        for cat, toks in self.PATH_HINTS:
            if any(t in sv for sv in _strings() for t in toks):
                return cat
        if not self._is_hero_bound(raw):
            # music packs whose prefab/slot say nothing: look at EVERY string of the item (icon path "econ/music/...",
            # name token, sound event). Treasure chests / bundles were already excluded above.
            low = _strings()
            ids = self.music_ids()
            # a modifier / name that equals the folder of a real music pack in the game files is the surest sign of a music pack
            if ids and any(sv in ids or sv.rsplit("/", 1)[-1] in ids for sv in low):
                return "music"
            # otherwise any string that says music (icon path "econ/music/...", name token ...), never a treasure chest
            if any(("music" in sv or "soundtrack" in sv) for sv in low) and not any(("treasure" in sv or "chest" in sv) for sv in low[:6]):
                return "music"
        return None

    @staticmethod
    def _all_strings(node, out=None):
        out = [] if out is None else out
        if isinstance(node, dict):
            for v in node.values():
                SkinDatabase._all_strings(v, out)
        elif isinstance(node, str):
            out.append(node)
        return out

    def _alias(self, old: SkinItem, target: SkinItem, reason: str) -> None:
        """Keep old item keys readable for selections, favourites and search."""
        self.catalog_aliases[old.name] = target.name
        self.filter_reasons[old.name] = reason
        names = self.catalog_search_aliases.setdefault(target.name, [])
        for label in (old.name, old.localized_name):
            if label and label not in names:
                names.append(label)

    def _index_hero_choices(self):
        """One source of truth for hero cards, counters, the showcase and the CLI."""
        visible = {name for category, group in self.categories.items() if category != "gems" for name in group}
        self._hero_picks.clear()
        for hero, data in self.heroes.items():
            picks = self._hero_picks[hero] = []
            for name in data["items"]:
                item = self.items.get(name)
                if (not item or name in self.filter_reasons or name in self._catalog_names
                        or hero not in self._item_heroes(item)):
                    continue
                if self._is_taunt(item) or self._not_a_skin(item):
                    continue
                slot = self.resolve_slot(hero, item.item_slot)
                if not (item.is_arcana or item.is_persona):
                    if (not slot or slot in NON_LOADOUT_SLOTS or slot in {"none", "null"}
                            or not (slot in self.slot_resolver.hero_slots.get(hero, {})
                                    or looks_like_loadout_slot(slot))):
                        continue
                picks.append(item)
                visible.add(name)
        self.visible_count = len(visible)

    def _categorize_items(self):
        self.categories = {c: {} for _, cs in self.CATEGORY_GROUPS for c in cs}
        self.categories["gems"] = {}                    # internal registry, not a catalog tab
        self._catalog_names_cache = None
        self.teleport_labels = {}
        teleport_pairs = {}
        screens = {}
        self.filter_reasons.clear()
        self.catalog_aliases.clear()
        self.catalog_search_aliases.clear()
        self.__dict__.pop("_showcase_pool", None)
        self.taunts.clear()
        self.bugged_items.clear()

        for name, item in self.items.items():
            raw = item.raw_item_data or {}
            if raw.get("courier_wearable") and not raw.get("image_inventory"):
                item.icon_path = ""
            if item.is_bugged:
                self.bugged_items[name] = item
            reason = hidden_reason(item, self.slot_resolver.hidden_slots)
            if reason:
                self.filter_reasons[name] = reason
                continue
            if self._is_taunt(item):
                self.taunts[name] = item
                continue
            cat = self.category_of(item)
            if not cat:
                continue
            if cat == "gems":
                # Socket metadata can name a hero and slot (Invoker's Magus Apex Hair)
                # but is never a wearable. Preserve the registry for gem lookup.
                self.categories[cat][name] = item
                self.filter_reasons[name] = "socket_component"
                continue
            if cat == "loadings":
                # Some screens still carry a hero and slot copied from a set.
                # A single loading-screen modifier describes their entire payload.
                key = loading_screen_key(item)
                if key:
                    screens.setdefault(key, []).append(item)
                    continue
            if cat not in self.HERO_AGNOSTIC and self._is_hero_bound(raw):
                continue
            if cat == "team_teleports":
                pair = tuple(sorted(v["modifier"] for v in self._team_teleport(raw).values()))
                label = name.removeprefix("In-Game Effects ")
                if pair in teleport_pairs:
                    primary = teleport_pairs[pair]
                    self.teleport_labels[primary.name] += " / " + label
                    self._alias(item, primary, "duplicate_teleport")
                    continue
                teleport_pairs[pair] = item
                self.teleport_labels[name] = label
            self.categories[cat][name] = item

        for variants in screens.values():
            primary = min(variants, key=loading_screen_rank)
            self.categories["loadings"][primary.name] = primary
            for other in variants:
                if other is not primary:
                    self._alias(other, primary, "duplicate_loading_screen")
        self._index_hero_choices()
        c = self.categories
        # legacy views other modules still read
        self.wards, self.couriers = c["wards"], c["couriers"]
        self.weather_effects, self.terrain_effects = c["weather"], c["terrain"]
        self.music_packs, self.loading_screens, self.effigies = c["music"], c["loadings"], c["emblems"]
        self.tower_skins, self.announcers, self.mega_kills = c["towers"], c["announcers"], c["mega_kills"]
        self.gems = c["gems"]
        log.info("Categories: " + ", ".join(f"{k}={len(v)}" for k, v in c.items() if v))

    # ------------------------------------------------------------------ gems (Terrorblade / Techies arcana ...)
    @staticmethod
    def _has_effect(item: SkinItem) -> bool:
        vis = (item.raw_item_data or {}).get("visuals", {})
        return isinstance(vis, dict) and any(is_modifier_key(k) and isinstance(v, dict) for k, v in vis.items())

    @staticmethod
    def _colour_gem(g: SkinItem) -> bool:
        hay = f"{g.name} {g.localized_name} {(g.raw_item_data or {}).get('item_type_name', '')}".lower()
        return any(w in hay for w in ("prismatic", "ethereal", "kinetic", "unusual"))

    @staticmethod
    def _is_taunt_gem_item(g: SkinItem) -> bool:
        """A socket gem that only changes a TAUNT: the game lists them like any other gem
        ("Kinetic: Techies Taunt ..."), but a taunt plays only while one is equipped - offering
        such a gem only put random taunts in the list."""
        raw = g.raw_item_data or {}
        hay = f"{g.name} {g.localized_name or ''} {raw.get('item_type_name', '')}".lower()
        if "taunt" in hay:
            return True
        vis = raw.get("visuals", {})
        if isinstance(vis, dict):
            for k, v in vis.items():
                if not (is_modifier_key(k) and isinstance(v, dict)):
                    continue
                asset = f"{v.get('asset', '')} {v.get('modifier', '')}".lower()
                if "act_dota_taunt" in asset or "taunt" in asset:
                    return True
        return False

    def _gem_heroes(self, gem: SkinItem) -> Set[str]:
        raw = gem.raw_item_data or {}
        heroes: Set[str] = set()
        ub = raw.get("used_by_heroes")
        if isinstance(ub, dict):
            heroes |= set(ub)
        blob = " ".join(self._all_strings(raw.get("visuals", {}))).lower()
        label = f"{gem.name} {gem.localized_name}".lower()
        for h, hd in self.heroes.items():
            short = h.replace("npc_dota_hero_", "")
            disp = str(hd.get("display_name", "")).lower()
            # whole words only: a substring match is what made gems of OTHER heroes appear
            # ("techies" inside "antechnies", "void" inside "avoidance" ...)
            words = set(re.findall(r"[a-z0-9]+", label))
            if (f"hero_{short}" in blob or f"/{short}/" in blob or short in words
                    or (len(disp) > 4 and re.search(r"\b" + re.escape(disp) + r"\b", label))):
                heroes.add(h)
        return heroes

    def _ensure_kinetic_registry(self):
        """The gem registry from the parsed items_game, or the cached one (JSON-loaded database)."""
        if self.kinetic_registry:
            return
        table = getattr(self, "_asset_modifiers_table", None)
        if table:
            self.kinetic_registry = kinetic.gem_registry({"asset_modifiers": table})
            return
        if self._items_game_data:
            root = self._items_game_data.get("items_game", self._items_game_data)
            self.kinetic_registry = kinetic.gem_registry(root if isinstance(root, dict) else {})
            return
        path = CACHE_DIR / "items_game.txt"
        if path.exists():
            try:
                self._parse_items_registry_only(path.read_text(encoding="utf-8", errors="ignore"))
            except Exception as ex:
                log.warning("kinetic registry not read: %s", ex)

    def _parse_items_registry_only(self, content: str):
        data = KeyValueParser(content).parse()
        root = data.get("items_game", data)
        self.kinetic_registry = kinetic.gem_registry(root if isinstance(root, dict) else {})

    def _hero_model_modifiers(self, hero_name: str) -> Optional[Set[str]]:
        """
        The activity modifiers the hero's own compiled model carries - the animations the game's
        kinetic gems unlock. This is what says a kinetic gem 'exists' for a hero (items_game's
        registry never says whose a gem is), so a read that could not happen must not be
        remembered as "the hero has none": an unknown (None) stays out of the cache and the
        next call tries again (the VPKs may still be loading). The model is found by its exact
        path and by its lower-case spelling - a plain "path in reader.files" is the look-up that
        used to come back empty and quietly cost a hero its kinetics.
        """
        got = self._kinetic_modifiers.get(hero_name)
        if got is not None:
            return got
        out: Optional[Set[str]] = None
        model = (self.hero_models or {}).get(hero_name, "")
        if model and self.vpk_readers:
            path = VPKReader._normalize_path(model)
            if not path.endswith("_c"):
                path += "_c"
            raw = b""
            for reader in self.vpk_readers:            # the exact path first, like the game loads it
                if path in reader.files:
                    raw = reader.extract_to_bytes(path) or b""
                    if raw:
                        break
            if raw:
                try:
                    out = kinetic.model_modifiers(raw)
                except Exception as ex:
                    log.warning("kinetic: %s's model could not be parsed: %s", hero_name, ex)
                    out = None
        if out is None:
            return None                               # unknown: never cached, retried next time
        with self._kinetic_lock:
            self._kinetic_modifiers[hero_name] = out
        self._persist_kinetic_modifiers()             # the answer outlives this run
        return out

    def _load_kinetic_modifiers(self):
        """Yesterday's model answers, when the game files have not changed since.
        A hero's first click of a session is the one slow one (a multi-MB compiled model pulled
        out of the VPKs); with this file the next session starts warm for every hero."""
        sig = self._game_signature()
        if not sig:
            return                                # no game dir: nothing the file vouches for
        try:
            path = CACHE_DIR / "kinetic_modifiers.json"
            if not path.exists():
                return
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("game_sig") != sig:
                return                                # Dota updated: the models changed, recompute
            loaded = 0
            for hero, mods in (data.get("mods") or {}).items():
                self._kinetic_modifiers.setdefault(hero, set(mods))
                loaded += 1
            if loaded:
                log.info(f"Kinetic modifiers from cache: {loaded} heroes")
        except Exception:
            pass                                      # a broken file only costs a lazy recompute

    def _persist_kinetic_modifiers(self):
        """The computed modifiers as a small JSON beside the cache (a few KB, one write per
        hero). Best effort: the file is an optimization, never a dependency."""
        sig = self._game_signature()
        if not sig:
            return                                # no game dir: nothing worth remembering
        with self._kinetic_lock:
            try:
                snapshot = {h: sorted(m) for h, m in self._kinetic_modifiers.items()}
                payload = {"game_sig": sig, "mods": snapshot}
                path = CACHE_DIR / "kinetic_modifiers.json"
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                               encoding="utf-8")
                tmp.replace(path)
            except Exception:
                pass

    def _hero_tokens(self) -> Set[str]:
        """Every hero's short name ("slark"), the tokens a gem's activity asset may name."""
        got = getattr(self, "_hero_tokens_cache", None)
        if got is None:
            got = self._hero_tokens_cache = {h.replace("npc_dota_hero_", "") for h in self.heroes}
        return got

    def gem_carriers(self) -> Dict[str, Dict[str, List[dict]]]:
        """
        The items that ship a kinetic gem's activity modifier, from the item data alone:
        {gem_key: {hero_name: [{"item": display name, "name": internal name, "model": logical model path}]}}.
        Keyed by the registry gem, case-insensitively via the modifier (the registry's own
        key, not the modifier string - the two differ in case ("MGC" vs "mgc") and sometimes
        in kind (dc_centaur_double_edge has modifier "unbroken"), and the offer looks gems
        up by their registry key). A cosmetic that carries an activity modifier IS the gem's
        home in the data (Terrorblade's arcana carries "abysm" - the gem Fractal Horns
        shipped with; Kunkka's BladeBiter carries "bladebiter") - this is the second source
        of truth after the hero's compiled model, and it needs no VPK read at all. Lazy: one
        walk over the items, cached in memory (raw_item_data survives the JSON cache, so
        this works after a cache load too).
        """
        got = getattr(self, "_gem_carriers_cache", None)
        if got is not None:
            return got
        self._ensure_kinetic_registry()
        mods_to_key: Dict[str, str] = {}
        for key, gem in self.kinetic_registry.items():
            for _a, m in gem.get("activities", []):
                mods_to_key[str(m).strip().lower()] = key
        registry_mods = set(mods_to_key)
        out: Dict[str, Dict[str, List[dict]]] = {}
        if registry_mods:
            from .itemdef import entity_model as _entity_model
            for it in self.items.values():
                raw = it.raw_item_data or {}
                vis = raw.get("visuals")
                if not isinstance(vis, dict):
                    continue
                heroes = [h for h in (it.used_by_heroes_all or ([it.used_by_hero] if it.used_by_hero else []))
                          if h in self.heroes]
                if not heroes:
                    continue
                found: Set[str] = set()
                for k, v in vis.items():
                    if not (is_modifier_key(k) and isinstance(v, dict)):
                        continue
                    if str(v.get("type", "")).lower() != "activity":
                        continue
                    mod = str(v.get("modifier", "")).strip()
                    if mod and mod.lower() in registry_mods:
                        found.add(mod)
                for mod in found:
                    gkey = mods_to_key.get(mod.lower())
                    if gkey is None:
                        continue
                    slot = out.setdefault(gkey, {})
                    for hero in heroes:
                        lst = slot.setdefault(hero, [])
                        if any(c["name"] == it.name for c in lst):
                            continue
                        model = it.model_player or ""
                        if not model:
                            model = _entity_model(vis, heroes[0])
                        lst.append({"item": it.localized_name or it.name, "name": it.name,
                                    "model": model})
        self._gem_carriers_cache = out
        return out

    def hero_kinetics(self, hero_name: str, want_model: bool = True) -> List[dict]:
        """The kinetic gems this hero really has (see kinetic.hero_kinetics): the hero's own
        compiled model is the first source of truth, the items that ship the gem's modifier
        are the second, and the gem's own activity assets (ACT_DOTA_SLARK_POUNCE) the third -
        a model that could not be read no longer leaves the hero without its gems.

        want_model=False (a hero page's first answer) never reads the model: a multi-MB
        VPK extract on the window thread froze the whole interface for seconds on every
        first click. The page answers at once from the
        memory/disk cache and the other sources, and the bridge's kinetic worker hands the
        model's own gems in later via kineticsReady (see bridge._kick_kinetics)."""
        self._ensure_kinetic_registry()
        if not self.kinetic_registry:
            return []
        carriers = {}
        try:
            for key, per_hero in self.gem_carriers().items():
                if hero_name in per_hero:
                    carriers[key] = per_hero[hero_name]
        except Exception as ex:
            log.warning("gem carriers not read: %s", ex)
        mods = self._kinetic_modifiers.get(hero_name)
        if mods is None and want_model:
            mods = self._hero_model_modifiers(hero_name)
        return kinetic.hero_kinetics(mods, self.kinetic_registry,
                                    self.localization,
                                    hero_name.replace("npc_dota_hero_", ""),
                                    carriers, self._hero_tokens())

    def kinetic_gem(self, gem_key: str) -> Optional[dict]:
        """A registry gem by its key ('rampant') or its pick name ('kinetic-rampant')."""
        self._ensure_kinetic_registry()
        key = str(gem_key or "").lower()
        if key.startswith("kinetic-"):
            key = key[len("kinetic-"):]
        return self.kinetic_registry.get(key)

    def kinetic_offered_for(self, hero_name: str, pick_name: str) -> Optional[dict]:
        """The offering entry of one kinetic gem for one hero (None when the hero does not have
        it). The three data sources are the same hero_kinetics() reads - so what the Gems tab
        offers and what the applier accepts can never disagree again."""
        key = str(pick_name or "").lower()
        if key.startswith("kinetic-"):
            key = key[len("kinetic-"):]
        for entry in self.hero_kinetics(hero_name):
            if entry.get("name") == pick_name or entry.get("gem_key") == key:
                return entry
        return None

    def english_name(self, item: SkinItem) -> str:
        """
        The item's ENGLISH display name - what the Steam market and the Dota wiki know it by.
        The interface language may be anything, but the web picture sources are English-only,
        which is why a localized name never found an icon there.
        """
        raw = item.raw_item_data or {}
        token = str(raw.get("item_name", "") or "")
        if token.startswith("#"):
            got = self.localization_en.get(token[1:], "")
            if got:
                return got
            got = self.localization.get(token[1:], "")
            if got:
                return got
        loc = item.localized_name or ""
        return loc if loc and not loc.startswith("#") else item.name

    def effect_gems(self) -> List[SkinItem]:
        """All gems that actually change something (stat-only gems have no modifiers and are never offered)."""
        return sorted((g for g in self.categories.get("gems", {}).values() if self._has_effect(g) or self._colour_gem(g)),
                      key=lambda g: g.localized_name or g.name)


    GEM_WORDS = ("kinetic", "prismatic", "ethereal", "unusual")

    def gem_word(self, g: SkinItem) -> str:
        hay = f"{g.name} {g.localized_name} {(g.raw_item_data or {}).get('item_type_name', '')}".lower()
        return next((w for w in self.GEM_WORDS if w in hay), "")

    def hero_gem_mods(self, hero_name: str, word: str) -> Dict[str, dict]:
        """Modifiers of the hero's own items that mention the gem word (kinetic animations, prismatic / ethereal effects).
        Taunt modifiers are never taken: they play only while a taunt is equipped."""
        out: Dict[str, dict] = {}
        for iname in (self.heroes.get(hero_name) or {}).get("items", []):
            it = self.items.get(iname)
            vis = ((it.raw_item_data or {}).get("visuals", {})) if it else {}
            if not isinstance(vis, dict):
                continue
            for k, v in vis.items():
                # str(v) instead of json.dumps(v) - the same substring answer
                # (word is ASCII: kinetic/prismatic/ethereal/unusual) without building a JSON document
                if not (is_modifier_key(k) and isinstance(v, dict) and word in str(v).lower()):
                    continue
                asset = f"{v.get('asset', '')} {v.get('modifier', '')}".lower()
                if "taunt" in asset:
                    continue                       # a taunt animation never plays from a default item
                out["asset_modifier\x01%d" % len(out)] = v
        return out

    COLOR_TAG = re.compile(r"\b(\d{1,3}),\s?(\d{1,3}),\s?(\d{1,3})\b")

    def gem_color(self, g: SkinItem) -> str:
        """Legacy / prismatic gems carry their colour as an r,g,b tag; shown on the card so colours can be told apart."""
        for s in self._all_strings(g.raw_item_data or {}) + [g.name, g.localized_name or ""]:
            m = self.COLOR_TAG.search(s)
            if m and all(int(x) <= 255 for x in m.groups()):
                return ",".join(m.groups())
        return ""

    def get_hero_gems(self, hero_name: str) -> List[SkinItem]:
        """
        only KINETIC gems are offered - the one gem type the app can really make work
        (the hero's own model, patched to play the gem's animations). Prismatic / ethereal /
        unusual socket gems change nothing as a file mod, so they are not offered any more; a
        hero's own colour is the palette card (prismatic.py), and only the heroes whose files can
        take a colour have it. A kinetic gem is offered when it is tied to the hero (id / particle
        path) or the hero's own items change with that gem's word; a taunt-only gem never is.
        """
        if not hasattr(self, "_gem_support"):
            self._gem_support: dict[tuple[str, str, str], bool] = {}
        out = []
        for g in self.categories.get("gems", {}).values():
            if self._is_taunt_gem_item(g):
                continue                       # a gem that only changes a taunt is not offered
            if self.gem_word(g) != "kinetic":
                continue                       # every other gem type is not implemented as a mod yet
            key = (hero_name, "kinetic", g.name)
            if key not in self._gem_support:
                self._gem_support[key] = (hero_name in self._gem_heroes(g)
                                           or bool(self.hero_gem_mods(hero_name, "kinetic")))
            if self._gem_support[key]:
                out.append(g)
        return sorted(out, key=lambda g: g.localized_name or g.name)

    def _hero_has_arcana(self, hero_name: str) -> bool:
        """The hero owns a real arcana (what a Prismatic / Ethereal / Kinetic gem sockets into)."""
        if not hasattr(self, "_arcana_heroes"):
            arcana: Set[str] = set()
            for it in self.items.values():
                if it.is_arcana and it.used_by_hero and it.used_by_hero in self.heroes:
                    if it.icon_path or self.sibling_icon(it):
                        arcana.add(it.used_by_hero)
            self._arcana_heroes = arcana
        return hero_name in self._arcana_heroes

    def sibling_icon(self, item: SkinItem) -> str:
        """Icon of another item with the same name (the game lists some items twice, one copy without a picture)."""
        if not hasattr(self, "_icon_by_name"):
            idx: Dict[str, str] = {}
            for it in self.items.values():
                p = str((it.raw_item_data or {}).get("image_inventory") or "")
                if p and p != "None":
                    idx.setdefault(re.sub(r" #\d+$", "", it.name), p)
            self._icon_by_name = idx
        return self._icon_by_name.get(re.sub(r" #\d+$", "", item.name), "")

    def category_items(self, cat: str) -> Dict[str, SkinItem]:
        if cat == "taunts":
            return self.taunts
        if cat == "bugged":
            return self.bugged_items
        return getattr(self, "categories", {}).get(cat, {})

    def _save_json(self):
        generation = self._game_signature()
        if self._loading_signature is not None and generation != self._loading_signature:
            log.warning("Game updated during catalog generation, discarding the cache")
            return
        database = {
            "meta": {"item_language": self.item_language, "game_sig": generation, "generated": datetime.now().isoformat(), "total_items": len(self.items), "total_heroes": len(self.heroes), "version": APP_VERSION, "cache_format": CACHE_FORMAT},
            "rarities": self.rarities, "qualities": self.qualities, "heroes": self.heroes,
            "asset_modifiers_table": getattr(self, "_asset_modifiers_table", None) or {},
            "item_sets": getattr(self, "item_sets", None) or {},
            "slot_map": self.slot_resolver.hero_slots,
            "labels": self.localization,
            "labels_en": self.localization_en if self.item_language != "english" else {},
        }
        try:
            with atomic_output(DATA_FILE, retries=3) as stream:
                stream.write(_encode_catalog(database)[:-1] + _ITEMS_START)
                batch = {}
                for name, item in self.items.items():
                    batch[name] = self._cache_record(item)
                    if len(batch) == 128:
                        stream.write(_encode_catalog(batch)[1:-1] + b"\n")
                        batch.clear()
                        if name != next(reversed(self.items)):
                            stream.write(b",")
                if batch:
                    stream.write(_encode_catalog(batch)[1:-1] + b"\n")
                stream.write(b"}}")
            log.info("Database saved: %s", DATA_FILE)
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Cannot save catalog, using data in memory: %s", exc)

    @staticmethod
    def _cache_record(item: SkinItem) -> dict:
        record = {
            "id": item.item_id, "prefab": item.prefab, "rarity": item.rarity, "icon_path": item.icon_path,
            "used_by_heroes": list(dict.fromkeys(item.used_by_heroes_all or ([item.used_by_hero] if item.used_by_hero else []))),
            "visual_assets": item.visual_assets, "is_arcana": item.is_arcana, "is_persona": item.is_persona,
            "is_immortal": item.is_immortal, "is_bugged": item.is_bugged, "particle_effect": item.particle_effect,
            "item_slot": item.item_slot, "item_type": getattr(item, 'item_type', ''), "quality": getattr(item, 'quality', ''),
            "category": getattr(item, 'category', ''), "slots": getattr(item, 'slots', []),
            "model_paths": item.model_paths, "material_paths": item.material_paths, "particle_paths": item.particle_paths,
            "animation_paths": item.animation_paths, "texture_paths": getattr(item, 'texture_paths', []),
            "sound_paths": getattr(item, 'sound_paths', []), "model_player": item.model_player,
            "styles": [{"style_id": s.style_id, "name": s.name, "model_player": s.model_player, "asset": s.asset, "particles": s.particles, "models": s.models, "materials": s.materials, "textures": s.textures, "icons": s.icons, "raw_data": s.raw_data} for s in item.styles],
            "ability_overrides": [{"ability_id": ao.ability_id, "icon": ao.icon, "particles": ao.particles, "projectiles": ao.projectiles, "sounds": ao.sounds, "cast_effect": ao.cast_effect, "hit_effect": ao.hit_effect, "modifier_effect": ao.modifier_effect, "raw_data": ao.raw_data} for ao in item.ability_overrides],
            "icons": getattr(item, 'icons', {}), "asset_modifiers": item.asset_modifiers,
            "is_loading_screen": item.is_loading_screen, "is_effigy": item.is_effigy, "is_music": item.is_music,
            "is_tower": item.is_tower, "is_base": item.is_base, "is_fountain": item.is_fountain,
            "is_gem": item.is_gem, "gem_type": item.gem_type, "gem_particle": item.gem_particle, "gem_color": item.gem_color,
            "socketable_slots": item.socketable_slots, "terrain_type": item.terrain_type,
            "terrain_resource_path": item.terrain_resource_path, "weather_particle_path": item.weather_particle_path,
            "courier_model_path": item.courier_model_path, "is_announcer": item.is_announcer, "is_mega_kills": item.is_mega_kills,
            "def_index": getattr(item, 'def_index', ''), "class_name": getattr(item, 'class_name', ''),
            "internal_name": getattr(item, 'internal_name', ''), "localized_name": getattr(item, 'localized_name', ''),
            "raw_item_data": item.raw_item_data,
        }
        # _load_from_json supplies defaults for optional fields, including old full records.
        return {key: value for key, value in record.items()
                if value or key in ("id", "prefab", "model_player", "raw_item_data")}

    def get_hero_skins(self, hero_name: str) -> List[SkinItem]:
        return self._hero_picks.get(hero_name, []).copy()

    @property
    def _catalog_names(self) -> frozenset:
        """Every item name that sits in a catalog category (gems aside). Cached: the hero page
        asked it once per item, and the categories do not change while the app runs."""
        cached = getattr(self, "_catalog_names_cache", None)
        if cached is None:
            cached = self._catalog_names_cache = frozenset(
                name for cat, items in self.categories.items() if cat != "gems" for name in items)
        return cached

    def is_system_item(self, item: SkinItem, strict: bool = True) -> bool:
        """The old strict argument is kept for callers. Language and missing artwork never hide a pick."""
        return item.name in self.filter_reasons or bool(hidden_reason(item, self.slot_resolver.hidden_slots))

    def get_hero_catalog(self, hero_name: str, language: str = "en", *, include_socket_gems=True) -> dict:
        """
        Everything for one hero, grouped by what it IS (never by name fragments):
          slots     -> ordered [{slot, title, items}]: the hero's default-item slots PLUS every real loadout slot
                       that has cosmetics (so a hero with only an offhand default still shows "weapon")
          arcanas / personas / taunts -> [items]
        """
        out: dict[str, list] = {"slots": [], "arcanas": [], "personas": [], "taunts": [], "gems": [], "kinetics": []}
        hero = self.heroes.get(hero_name)
        if not hero:
            return out
        by_slot: Dict[str, list] = {}
        for item in self._hero_picks.get(hero_name, ()):
            if item.is_persona:
                out["personas"].append(item)
            elif item.is_arcana:
                out["arcanas"].append(item)
            else:
                slot = self.resolve_slot(hero_name, item.item_slot)
                if slot:
                    by_slot.setdefault(slot, []).append(item)
        for slot in sorted(by_slot, key=slot_sort_key):
            if by_slot[slot]:
                out["slots"].append({"slot": slot, "title": self.slot_resolver.title(hero_name, slot, language),
                                     "items": by_slot[slot]})
        if include_socket_gems:
            out["gems"] = self.get_hero_gems(hero_name)
        # instant answer, never the multi-MB model read on the window thread: the model's
        # own gems arrive later via bridge.kineticsReady (the worker reads one model per
        # OPENED hero, off the window thread)
        out["kinetics"] = self.hero_kinetics(hero_name, want_model=False)
        return out

    def showcase_items(self) -> List[SkinItem]:
        """
        The pool the Home page showcase draws from: wearable hero cosmetics of the top
        rarities (arcanas, personas, immortals, legendaries, ancients). Taunts, couriers,
        wards, loading screens, gems, music and the rest of the side content are NOT skins
        and never make it in.
        """
        if hasattr(self, "_showcase_pool"):
            return self._showcase_pool.copy()
        picks = {it.name: it for group in self._hero_picks.values() for it in group}
        self._showcase_pool = [
            item for item in picks.values()
            if item.is_arcana or item.is_persona or
            item.rarity.lower().removeprefix("rarity_") in ("immortal", "legendary", "ancient")
        ]
        return self._showcase_pool.copy()

    def get_item(self, item_name: str) -> Optional[SkinItem]:
        return self.items.get(item_name)

    def resolve_slot(self, hero_name: str, requested_slot: str) -> Optional[str]:
        return self.slot_resolver.resolve_slot(hero_name, requested_slot)

    def get_hero_slots(self, hero_name: str) -> Dict[str, str]:
        return self.slot_resolver.get_hero_slots(hero_name)

    def get_arcana_base_slot(self, hero_name: str, item_data: Optional[dict] = None) -> str:
        return self.slot_resolver.get_arcana_base_slot(hero_name, item_data)

