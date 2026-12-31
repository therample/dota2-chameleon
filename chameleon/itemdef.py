"""
Qt-free logic that turns "I want item X" into "this is what the game's items_game must contain".

Why it works the way it does (checked against real item blocks used by the community patchers):
  * The game equips DEFAULT items. To show another item you rewrite the default item's block with the
    wanted item's data, keeping only the default item's identity (id/name/prefab/slot/heroes/baseitem).
  * Effects live in `visuals` as REPEATED "asset_modifier" blocks (see kv.py: duplicates are preserved).
  * A modifier may carry "style" (only valid for that style) and
    "apply_when_equipped_in_ability_effects_slot" (only valid in the ability-effects slot). Once the data is
    copied onto a default item neither condition can ever be true, so the effect would silently vanish.
    `flatten_style()` therefore keeps the chosen style's modifiers and removes the gating keys.
  * "particle" modifiers (asset -> modifier) replace an existing particle; the robust way, used by the
    community patchers, is ALSO to place the new particle under the old path (`particle_replacements`).
"""
import copy
import re
from typing import Dict, List, Optional, Set, Tuple

from .kv import DUP_SEP, kv_base, kv_set_unique

_MOD_KEY = re.compile(r"^asset_modifier\d*$")

# A persona part slot: 'weapon_persona_1', 'head_persona_2' ... - one swappable part of a
# persona that is already on. The game gives every persona its own copy of the hero's slots
# (DOTASlotType_t: weapon_persona_1 = 40 ... persona_selector = 116), and an item equipped
# there overrides the persona's own look for that part (npc_heroes.txt: "persona_selector
# should be after persona item slots, so that those item slots can override its asset
# modifiers"). It is NOT a persona of its own - the persona selector is.
_PERSONA_PART_SLOT = re.compile(r"^[a-z0-9_]+_persona_\d+$")


def is_persona_part_slot(slot: str) -> bool:
    return bool(_PERSONA_PART_SLOT.match(str(slot or "").lower().strip()))


# Slots the game gives no free (baseitem) entry of their own: the picked item itself is flagged as the free one.
OWNERLESS_SLOTS = frozenset({"multikill_banner", "pet_effigy"})


def is_modifier_key(key) -> bool:
    """`asset_modifier` (repeated) and the older numbered form `asset_modifier0`, `asset_modifier1` ..."""
    return isinstance(key, str) and bool(_MOD_KEY.match(kv_base(key)))


# Keys that identify the DEFAULT item and are never taken from the source item.
HERO_IDENTITY_KEYS = {"name", "prefab", "item_slot", "used_by_heroes", "baseitem"}
GLOBAL_IDENTITY_KEYS = {"name", "prefab", "item_slot", "baseitem", "item_class", "player_loadout",
                        "used_by_heroes"}

GATING_KEYS = ("apply_when_equipped_in_ability_effects_slot",)

RESOURCE_EXTS = (".vpcf", ".vmdl", ".vmat", ".vtex", ".vanim", ".vagrp", ".vsnd", ".vsndevts",
                 ".vsnap", ".vmesh", ".vphys", ".vseq", ".vmorf", ".vmap", ".vpost", ".vsndstck")


# ------------------------------------------------------------------ prefabs
def _clone(v):
    """Copy of a parsed KeyValues tree. It holds only dicts and strings, so a plain recursion is
    several times cheaper than copy.deepcopy (the memo bookkeeping is what dominates there)."""
    if isinstance(v, dict):
        return {k: _clone(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clone(x) for x in v]
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return copy.deepcopy(v)


def _merge_into(out: dict, over: dict) -> None:
    for k, v in over.items():
        if DUP_SEP in k or is_modifier_key(k):
            kv_set_unique(out, kv_base(k), _clone(v))
        elif k in out and isinstance(out[k], dict) and isinstance(v, dict):
            _merge_into(out[k], v)
        else:
            out[k] = _clone(v)


def _merge(base: dict, over: dict) -> dict:
    """Deep merge `over` on top of `base`. Repeated keys (asset_modifier ...) are appended, not replaced."""
    out = _clone(base)
    _merge_into(out, over)
    return out


def resolve_prefabs(item: dict, prefabs: dict, _depth: int = 0, _cache: Optional[dict] = None) -> dict:
    """Item data with everything inherited from its `prefab`(s) filled in (the item's own keys win).
    Pass the same `_cache` dict for many items: resolved prefabs are computed once (big speed-up on 30k items)."""
    if not isinstance(item, dict):
        return {}
    names = str(item.get("prefab", "")).split()
    if not names or not isinstance(prefabs, dict) or _depth > 8:
        return _clone(item)
    if not any(prefabs.get(n) for n in names):
        # none of the named prefabs exists: nothing to inherit, so a plain copy is exactly
        # what the merge machinery would return - at a fraction of its cost
        return _clone(item)
    key = " ".join(names)
    base = _cache.get(key) if _cache is not None else None
    if base is None:
        base = {}
        for n in names:
            pf = prefabs.get(n)
            if isinstance(pf, dict):
                base = _merge(base, resolve_prefabs(pf, prefabs, _depth + 1, _cache))
        if _cache is not None:
            _cache[key] = base
    return _merge(base, item)


# ------------------------------------------------------------------ styles
def _style_tokens(value) -> Set[str]:
    return set(re.findall(r"\d+", str(value)))


def style_blocks(item: dict) -> Dict[str, dict]:
    """Keep the catalog and build paths on the same style table and ordering."""
    vis = item.get("visuals") if isinstance(item, dict) else None
    styles = vis.get("styles") if isinstance(vis, dict) else None
    if not isinstance(styles, dict) or not styles:
        styles = item.get("styles") if isinstance(item, dict) else None
    if not isinstance(styles, dict):
        return {}
    valid = (k for k, v in styles.items() if isinstance(k, str) and k.isdecimal() and isinstance(v, dict))
    return {k: styles[k] for k in sorted(valid, key=int)}


def style_ids(item: dict) -> List[str]:
    return list(style_blocks(item))


def flatten_style(src: dict, style_id: Optional[int], _fresh: bool = False) -> dict:
    """
    Return a (deep) copy of `src` whose visuals contain only what applies to the chosen style
    (default: the lowest style, which is what the game shows when nothing is chosen), with the
    "style" / ability-slot gating keys removed so the modifiers apply on the default item.

    `_fresh=True` may be passed when `src` is known to be a private, freshly built dict
    (the result of resolve_prefabs() is always a new tree): the copy is then skipped, which
    halves the work on the apply path (resolve_prefabs already built a private tree). The
    default behavior is unchanged for every other caller.
    """
    out = src if _fresh else copy.deepcopy(src)
    styles = style_blocks(out)
    vis = out.get("visuals")
    if styles and not isinstance(vis, dict):
        vis = out["visuals"] = {}
    if not isinstance(vis, dict):
        return out
    sid = str(style_id) if style_id is not None else "0"
    if styles and sid not in styles:
        sid = next(iter(styles))

    for k, v in list(vis.items()):
        if not isinstance(v, dict) or not is_modifier_key(k):
            continue
        if "style" in v:
            if sid not in _style_tokens(v["style"]):
                del vis[k]
                continue
            v.pop("style", None)
        for g in GATING_KEYS:
            v.pop(g, None)

    if styles:
        chosen = styles.get(sid)
        if isinstance(chosen, dict):
            # Once styles are flattened Dota cannot follow the style's icon index.
            # It indexes alternate_icons, and need not equal the style number.
            icons = vis.get("alternate_icons")
            if "alternate_icon" in chosen and isinstance(icons, dict):
                icon = icons.get(str(chosen["alternate_icon"]))
                path = icon.get("icon_path") if isinstance(icon, dict) else None
                if isinstance(path, str) and path.strip():
                    out["image_inventory"] = path.strip()
            for key, val in chosen.items():
                if key in ("name", "icon", "alternate_icon", "unlock"):
                    continue
                if key == "model_player" and isinstance(val, str):
                    out["model_player"] = val
                elif is_modifier_key(key) and isinstance(val, dict):
                    kv_set_unique(vis, "asset_modifier", copy.deepcopy(val))
                elif isinstance(val, str):
                    vis[key] = val                     # e.g. "skin"
        vis.pop("styles", None)
        out.pop("styles", None)
    return out


# ------------------------------------------------------------------ override
def stock_display(default: dict, selected: dict) -> dict:
    """Keep the slot's identity, attachment rules and stock model path.

    The display fields belong to the resolved style even if its texture is
    identical to the slot's. Never carry the previous item's flavour text.
    """
    out = default.copy()
    for key in ("image_inventory", "item_name", "item_rarity", "item_quality",
                "item_type_name", "item_description"):
        value = selected.get(key)
        if isinstance(value, str) and value.strip() and value.strip() != "#":
            out[key] = value
        elif key == "item_description" and selected.get("item_name") != default.get("item_name"):
            out.pop(key, None)
    return out


def build_override(default_item: dict, source: dict, hero_scoped: bool = True) -> dict:
    """Default item identity + everything else from `source`."""
    keep_keys = HERO_IDENTITY_KEYS if hero_scoped else GLOBAL_IDENTITY_KEYS
    result = {k: copy.deepcopy(v) for k, v in default_item.items() if k in keep_keys}
    for k, v in source.items():
        if k in keep_keys:
            continue
        result[k] = copy.deepcopy(v)
    return result


def _is_default_entry(d: dict) -> bool:
    return (str(d.get("baseitem", "")) == "1" or "default_item" in str(d.get("prefab", "")).split()
            or str(d.get("name", "")).lower().startswith("default"))


def find_default_ids(items: dict, source: dict, prefabs: Optional[dict] = None,
                     _cache: Optional[dict] = None) -> List[str]:
    """
    Default (baseitem) entries a NON-hero item (weather, terrain, ward, courier, tower, announcer, music ...)
    must replace. Real example: weather is item 555 "Default Weather" (baseitem 1, prefab weather, slot weather).
    Order of attempts: same slot -> same prefab -> same slot/prefab on any "Default ..." item.
    Hero-specific defaults (used_by_heroes) are never returned here.

    `_cache` (an optional dict owned by the caller, e.g. the applier's build) keeps the
    default-entry scan between calls: the old code walked all ~30k items twice per catalog pick,
    resolving prefabs without the shared cache each time. The cache auto-invalidates when items
    are added (len(items) changes) or the items dict is a different object. Slot / prefab of a
    cached entry stay valid because build_override() preserves the default item's identity keys.
    """
    slot = str(source.get("item_slot", "")).strip()
    # "misc" covers unrelated slots. A banner promoted to a base item earlier
    # in this build must never become the default for a seasonal teleport.
    prefab_names = set(str(source.get("prefab", "")).split()) - {"default_item", "wearable", "misc"}

    cands = None
    if _cache is not None:
        got = _cache.get("defaults")
        if got is not None and got[0] == len(items) and got[1] == id(items):
            cands = got[2]
    if cands is None:
        pcache = _cache.setdefault("prefabs", {}) if _cache is not None else None
        cands = []
        for iid, d in items.items():
            if not isinstance(d, dict) or not _is_default_entry(d):
                continue
            ub = d.get("used_by_heroes")
            if isinstance(ub, dict) and ub:
                continue
            full = resolve_prefabs(d, prefabs, 0, pcache) if prefabs and not d.get("item_slot") else d
            cands.append((iid, str(full.get("item_slot", "")).strip(),
                          set(str(d.get("prefab", "")).split())))
        if _cache is not None:
            _cache["defaults"] = (len(items), id(items), cands)

    sig = modifier_signature(source.get("visuals", {}))
    by_sig: List[str] = []
    if sig:
        for iid, _slot, _pf in cands:
            d = items.get(iid)
            if d is not None and modifier_signature(d.get("visuals", {})) & sig:
                by_sig.append(iid)
    for pred in (
        lambda c: slot and c[1] == slot and str(items.get(c[0], {}).get("baseitem", "")) == "1",
        lambda c: slot and c[1] == slot,
        lambda c: prefab_names and (c[2] & prefab_names) and str(items.get(c[0], {}).get("baseitem", "")) == "1",
        lambda c: prefab_names and (c[2] & prefab_names),
    ):
        found = [c[0] for c in cands if pred(c)]
        if found:
            # also catch defaults that use the same (type, asset) modifiers but another slot/prefab name
            # (announcers, mega-kills, killstreak ... are not named consistently in the data)
            return found + [i for i in by_sig if i not in found]
    return by_sig


# ------------------------------------------------------------------ slot families
COSMETIC_TOKENS = {"weapon", "offhand", "head", "shoulder", "shoulders", "back", "arms", "armor", "belt", "neck",
                   "gloves", "legs", "misc", "bracer", "hands", "ambient", "accessory", "tail", "shapeshift",
                   "costume", "mask", "wings", "bag", "cape", "hat"}

# The 2026 schema no longer carries the "prefabs" section: the items that used to INHERIT
# their slot from the "wearable" / "default_item" prefab (which declared item_slot "weapon")
# now have no slot anywhere in the file. That is every pre-2016 weapon (a third of QoP's
# cosmetics alone), several arcana (PA's Manifold Paradox) and every old default weapon.
_PREFAB_DEFAULT_SLOT = frozenset({"wearable", "default_item"})


def fallback_slot(item: dict) -> str:
    """The slot an item with no item_slot of its own inherits - exactly what its prefab
    declared before Valve removed the prefabs section ("weapon" for wearable/default_item).
    '' when the item names other prefabs too (bundle, loading_screen ...): then the slot
    must come from somewhere real, never from this fallback."""
    if not isinstance(item, dict) or str(item.get("item_slot", "")).strip():
        return ""
    tokens = set(str(item.get("prefab", "")).lower().split())
    if tokens and tokens <= _PREFAB_DEFAULT_SLOT:
        return "weapon"
    return ""


# words that mark a slot as something other than a hero loadout slot.
# NOT "ability_effects" / "effigy": those are REAL loadout slots of the current game
# (npc_heroes.txt ItemSlots: "ability_effects_1" ... "ability_effects_9", "ambient_effects",
# "hero_effigy" and their _persona_N variants) - see looks_like_loadout_slot below.
NOT_LOADOUT_TOKENS = ("hud", "cursor", "courier", "ward", "announcer", "music", "weather", "terrain", "tower", "loading",
                      "emoticon", "taunt", "persona", "bundle", "kill", "streak", "shader",
                      "versus", "river", "roshan", "tormentor", "creep", "ancient", "emblem", "high_five", "highfive", "statue")

# real hero loadout slots of the current game whose names CONTAIN a non-loadout token
# ("ability_effects_1" contains "ability_effects", "hero_effigy" contains "effigy"):
# the numbered ability-effect slots and the hero's own effigy slot are cosmetic slots of
# the hero, exactly like weapon/head (checked against the 2026 npc_heroes ItemSlots)
_LOADOUT_SLOT_EXACT = frozenset({"hero_effigy", "hero_base"})
_ABILITY_EFFECT_SLOT = re.compile(r"^ability_effects(_\d+)?$")


def looks_like_loadout_slot(slot: str) -> bool:
    """Any non-empty slot name that is not one of the known non-loadout kinds counts (never hide a real hero slot).
    A persona part slot counts as a loadout slot too: it is a real slot - the loadout the persona wears.
    The numbered ability-effect slots (ability_effects_1 ...) and the hero effigy slot are loadout
    slots as well: every current hero's ItemSlots block declares them."""
    s = str(slot).lower().strip()
    if is_persona_part_slot(s):
        return True                      # 'weapon_persona_1' is a loadout slot despite the word 'persona'
    if s in _LOADOUT_SLOT_EXACT or _ABILITY_EFFECT_SLOT.match(s):
        return True                      # 'ability_effects_2', 'hero_effigy' - real cosmetic slots of the hero
    return bool(s) and not any(t in s for t in NOT_LOADOUT_TOKENS)


def family_fallback(slot: str, available: List[str]) -> Optional[str]:
    """
    A hero without a default item for `slot` (e.g. only an offhand weapon exists): pick the default slot of the
    same family (shared token such as "weapon"). Returns None when nothing is related.
    """
    want = set(str(slot).lower().split("_")) - {"alt", "2", "secondary", "accessory"}
    best, best_score = None, 0
    for cand in available:
        have = set(cand.lower().split("_")) - {"alt", "2", "secondary", "accessory"}
        score = len(want & have)
        if score > best_score:
            best, best_score = cand, score
    return best


def modifier_signature(visuals: dict) -> Set[Tuple[str, str]]:
    """{(type, asset)} of every modifier that has BOTH - e.g. ("announcer", "announcer"), ("streak_effect", "top_bar_lvl1")."""
    sig: Set[Tuple[str, str]] = set()
    if isinstance(visuals, dict):
        for k, v in visuals.items():
            if is_modifier_key(k) and isinstance(v, dict) and v.get("type") and v.get("asset"):
                t = str(v["type"]).lower()
                if t in ("announcer", "streak_effect", "hud_skin", "cursor_pack", "soundscape", "weather", "music",
                         "entity_clientside_model", "map_override", "weather_effect", "mega_kills", "killstreak",
                         "entity_model", "model", "courier", "particle_create"):
                    sig.add((t, str(v["asset"]).lower()))
    return sig


def merge_asset_modifiers(item: dict, src_visuals: dict, types: Optional[Set[str]] = None) -> int:
    """Append every asset_modifier of `src_visuals` (optionally only `types`) to `item["visuals"]`. Returns count."""
    n = 0
    if not isinstance(src_visuals, dict):
        return 0
    vis = item.get("visuals")
    if not isinstance(vis, dict):
        vis = item["visuals"] = {}
    for k, v in src_visuals.items():
        if not is_modifier_key(k) or not isinstance(v, dict):
            continue
        if types and str(v.get("type", "")).lower() not in types:
            continue
        clean = copy.deepcopy(v)
        clean.pop("style", None)
        for g in GATING_KEYS:
            clean.pop(g, None)
        kv_set_unique(vis, "asset_modifier", clean)
        n += 1
    return n


# ------------------------------------------------------------------ resource paths
RESOURCE_ROOTS = ("particles/", "models/", "materials/", "sounds/", "soundevents/", "scripts/", "panorama/",
                  "resource/", "maps/", "shaders/", "textures/")


def looks_like_resource(s) -> bool:
    if not isinstance(s, str) or "/" not in s:
        return False
    low = s.lower().replace("\\", "/").lstrip("/")
    return low.startswith(RESOURCE_ROOTS) and any(ext in low for ext in RESOURCE_EXTS)


def normalise_path(p: str | None) -> str:
    if not isinstance(p, str):
        return ""
    p = p.replace("\\", "/").strip().lower()
    for pre in ("s2r://", "resource:"):
        if p.startswith(pre):
            p = p[len(pre):]
    return p.lstrip("/")


def collect_paths(node, out: Optional[Set[str]] = None) -> Set[str]:
    """Every resource-looking string anywhere in an item block (no key-name guessing)."""
    out = set() if out is None else out
    if isinstance(node, dict):
        for v in node.values():
            collect_paths(v, out)
    elif looks_like_resource(node):
        out.add(normalise_path(node))
    return out


def particle_replacements(visuals: dict, only_hero: Optional[str] = None) -> List[Tuple[str, str]]:
    """
    (old_path, new_path) for every `particle` modifier - the community 'rename the file' technique.
    With `only_hero` ("sniper") a swap is kept only when the OLD particle belongs to that hero, so choosing an item
    for one hero can never change another hero's (or a shared) particle.
    """
    pairs = []
    if not isinstance(visuals, dict):
        return pairs
    for k, v in visuals.items():
        if not is_modifier_key(k) or not isinstance(v, dict):
            continue
        if str(v.get("type", "")).lower() != "particle":
            continue
        a, m = v.get("asset", ""), v.get("modifier", "")
        if isinstance(a, str) and isinstance(m, str) and ".vpcf" in a.lower() and ".vpcf" in m.lower():
            old = normalise_path(a)
            if only_hero and f"hero_{only_hero.lower()}" not in old and f"/{only_hero.lower()}/" not in old:
                continue
            pairs.append((old, normalise_path(m)))
    return pairs


def modifiers_by_type(visuals: dict) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    if isinstance(visuals, dict):
        for k, v in visuals.items():
            if is_modifier_key(k) and isinstance(v, dict):
                t = str(v.get("type", "?"))
                counts[t] = counts.get(t, 0) + 1
    return counts


def entity_model(visuals: dict, hero_name: str) -> str:
    """The `entity_model` modifier (asset = hero, modifier = replacement model)."""
    fallback = ""
    if isinstance(visuals, dict):
        for k, v in visuals.items():
            if not is_modifier_key(k) or not isinstance(v, dict):
                continue
            if str(v.get("type", "")).lower() != "entity_model":
                continue
            mod = v.get("modifier", "") or v.get("model", "")
            if not isinstance(mod, str) or not mod:
                continue
            if v.get("asset") == hero_name:
                return mod
            fallback = fallback or mod
    return fallback


# ------------------------------------------------------------------ adding effects to a default item
def add_particle_modifier(item: dict, particle_path: str, extra: Optional[dict] = None) -> None:
    """Attach a particle to an item the way the game expects: a repeated `asset_modifier` in `visuals`
    (the old code wrote an `attached_particle_effects` key that the game never reads)."""
    vis = item.get("visuals")
    if not isinstance(vis, dict):
        vis = item["visuals"] = {}
    mod = {"type": "particle_create", "modifier": normalise_path(particle_path)}
    if extra:
        mod.update(extra)
    kv_set_unique(vis, "asset_modifier", mod)


def copy_particle_modifiers(src_visuals: dict, item: dict) -> int:
    """Copy every `particle_create` modifier from a source `visuals` block onto `item`. Returns the count."""
    n = 0
    if not isinstance(src_visuals, dict):
        return 0
    for k, v in src_visuals.items():
        if is_modifier_key(k) and isinstance(v, dict) and str(v.get("type", "")).lower() == "particle_create":
            vis = item.get("visuals")
            if not isinstance(vis, dict):
                vis = item["visuals"] = {}
            clean = copy.deepcopy(v)
            clean.pop("style", None)
            for g in GATING_KEYS:
                clean.pop(g, None)
            kv_set_unique(vis, "asset_modifier", clean)
            n += 1
    return n
