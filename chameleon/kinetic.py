"""
The game's REAL kinetic gems, parsed the way Dota itself keeps them (d2mm's
crates/mm-core/src/item_builder/item_builder_kinetic.rs).

items_game.txt holds a TOP-LEVEL "asset_modifiers" block - a registry of every kinetic gem the
game knows: each entry has a name ("Silent Ripper"), a loc_key for the name the game shows, and
child blocks of type "activity" whose `modifier` is the activity modifier the gem switches on and
whose `asset` is the one activity it changes (empty = every activity). Nothing in the table says
WHICH HERO a gem belongs to: the hero's own compiled model carries the answer - its sequences
(the ASEQ / ANIM blocks) list activity modifiers on the animations the gem unlocks. So:

  * gem_registry() reads the table out of the parsed items_game;
  * model_modifiers() collects the activity modifiers a compiled .vmdl_c really carries;
  * a gem is offered for a hero only when the hero's model has at least one of its modifiers -
    which is why kinetic gems "exist not for every hero, and not all of them change something":
    the model is the source of truth, no name guessing;
  * applying one is a pure FILE swap (the d2pornfx way that holds in every match mode, ranked
    included): the hero's own model with the modifier taken off its animations - they become the
    ones the model plays - written under the model's own path. No items_game edit is needed.

Gems that only change a TAUNT are left out: a taunt plays only while one is equipped, so its gem
is junk in a default-item manager (that is where the "random taunts" came from).

No gem->hero name table is kept either: a table is a second thing to forget on every Dota
patch, and it never fixed the offer anyway. The hero's own model is the only source of truth;
when it cannot be read yet the caller passes None and nothing is offered (never everything to
everyone), and the failed read is retried rather than cached as empty.
"""
from typing import Dict, Iterable, List, Optional, Set

from .kv import kv_base
from .kv3bin import KV3Error, kv3_read, resource_blocks, resource_data
from .prismatic import as_model

# how a gem sits on a hero: {"name", "token", "activities": [(activity or "ALL", modifier)]}
Gem = dict


def _activity_of(asset: str) -> str:
    """`asset` names the one activity a modifier changes; empty means every one of them."""
    a = (asset or "").strip()
    return a if a else "ALL"


def gem_registry(root: dict) -> Dict[str, Gem]:
    """
    Every kinetic gem of items_game's top-level "asset_modifiers" registry, by lower-case name.
    `root` is the parsed items_game root (the "items_game" block). A gem without a name or
    without a single activity modifier is not a kinetic gem and stays out.
    """
    out: Dict[str, Gem] = {}
    table = root.get("asset_modifiers") if isinstance(root, dict) else None
    if not isinstance(table, dict):
        return out
    for _key, entry in table.items():
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name", "") or "").strip()
        if not name:
            continue
        activities: List[tuple] = []
        for k, v in entry.items():
            if not isinstance(v, dict) or kv_base(k) != "asset_modifier":
                continue
            if str(v.get("type", "")).lower() != "activity":
                continue
            modifier = str(v.get("modifier", "") or "").strip()
            if not modifier:
                continue
            activities.append((_activity_of(str(v.get("asset", "") or "")), modifier))
        if activities:
            out[name.lower()] = {"name": name, "token": str(entry.get("loc_key", "") or ""),
                                 "activities": activities}
    return out


def registry_entry_for(label: str, registry: Dict[str, Gem]) -> Optional[Gem]:
    """
    The registry gem behind a socket-gem item's name: the game names those items
    "Kinetic: <Gem Name>" (any spelling of the colon and the word), so the gem's own name is
    looked up whole - never as a substring, which is what made random items match.
    """
    low = str(label or "").strip().lower()
    if not low:
        return None
    for marker in ("kinetic:", "kinetic gem:", "kinetic gem", "kinetic"):
        if low.startswith(marker):
            low = low[len(marker):].strip()
            break
    low = low.strip(' "\'"')
    if not low:
        return None
    gem = registry.get(low)
    if gem is not None:
        return gem
    # underscores instead of spaces (registry names are "silent_ripper")
    return registry.get(low.replace(" ", "_"))


# ------------------------------------------------------------------ the hero's model
SEQ_LISTS = (("ASEQ", "m_localS1SeqDescArray"), ("ANIM", "m_animArray"))


def model_modifiers(data: bytes) -> Set[str]:
    """
    The activity modifiers a compiled model carries: every name in a sequence's activity array
    that is not an activity itself (ACT_*). These are the gem-gated animations the model holds -
    a kinetic gem works on this hero only when one of its modifiers is in here.
    """
    out: Set[str] = set()
    try:
        names = {b[0] for b in resource_blocks(data)}
    except KV3Error:
        return out
    for block, key in SEQ_LISTS:
        if block not in names:
            continue
        try:
            kv = kv3_read(resource_data(data, block, 0))
        except KV3Error:
            continue
        arr = kv.root.get(key)
        if arr is None or arr.kind != "array":
            continue
        for seq in arr.items:
            acts = seq.get("m_activityArray")
            if acts is None or acts.kind != "array":
                continue
            for a in acts.items:
                nm = a.get("m_name")
                nm = nm.s if nm is not None and nm.kind == "string" else ""
                if nm and not nm.startswith("ACT_"):
                    out.add(nm)
    return out


def gem_modifiers(gem: Gem) -> Set[str]:
    """Every activity modifier a gem switches on."""
    return {m for _act, m in gem.get("activities", [])}


def gem_supported(gem: Gem, hero_modifier_names: Set[str]) -> bool:
    """A gem changes something on a hero only when the hero's model holds one of its modifiers."""
    return bool(gem_modifiers(gem) & hero_modifier_names)


def is_taunt_gem(gem: Gem) -> bool:
    """A gem whose every activity is a taunt: it plays only while a taunt is equipped, so it is
    not offered (the "random taunts" that used to appear among the gems)."""
    acts = gem.get("activities") or []
    return bool(acts) and all("taunt" in act.lower() for act, _m in acts)


def apply_to_model(model: bytes, gem: Gem) -> bytes:
    """
    The hero's model with the gem's animations made the ones it plays: each modifier taken off
    the sequences that need it (as_model, d2mm's play_without). Written under the model's own
    path, this is the whole mod for a kinetic gem - no items_game entry, nothing else to load.
    """
    out = model
    for _act, modifier in gem.get("activities", []):
        out = as_model(out, modifier)
    return out


def localized_name(gem: Gem, localization: Dict[str, str]) -> str:
    """The gem's name as the game shows it: its loc_key when the tokens have it, else its own
    name with the underscores spoken and the first letter up."""
    token = (gem.get("token") or "").strip()
    if token:
        tok = token[1:] if token.startswith("#") else token
        got = localization.get(tok, "")
        if got:
            return got
    raw = gem.get("name") or ""
    spaced = raw.replace("_", " ").strip()
    return (spaced[:1].upper() + spaced[1:]) if spaced else "kinetic gem"


def hero_kinetics(modifiers_of_hero: Optional[Set[str]], registry: Dict[str, Gem],
                  localization: Dict[str, str], hero_short: str = "") -> List[dict]:
    """
    The kinetics a hero really has, ready for the interface: sorted by name, each with the
    gem's display name and the activities it changes (["ALL"] or the ACT_ names), so the card
    can say WHAT it changes - a stance, a spell's cast, a taunt-free idle. A gem is offered
    only when the hero's model carries one of its modifiers; `modifiers_of_hero` may be None
    (the model could not be read yet), in which case nothing is offered rather than everything
    to everyone - the read is retried, not cached as empty.
    """
    mine_all = modifiers_of_hero if modifiers_of_hero is not None else set()
    out: List[dict] = []
    for key, gem in registry.items():
        if is_taunt_gem(gem):
            continue                       # a taunt-only gem never plays without an equipped taunt
        mine = [(act, m) for act, m in gem.get("activities", []) if m in mine_all]
        if not mine:
            continue
        acts = sorted({act for act, _m in mine})
        out.append({
            "name": f"kinetic-{key}", "gem_key": key,
            "display_name": localized_name(gem, localization),
            "activities": acts,
            "modifiers": sorted({m for _a, m in mine}),
        })
    out.sort(key=lambda g: g["display_name"].lower())
    return out


def kinetic_files(index, hero_model: str, gems: Iterable[Gem]) -> Dict[str, bytes]:
    """
    The hero's model, patched for every gem, under its own path (the mod pak's whole content
    for a kinetic pick). `index` is a deps.BaseIndex; `hero_model` the model's logical path.
    """
    got = index.read(hero_model)
    if not got:
        raise KV3Error(f"kinetic: the hero's model {hero_model} is not in the game files")
    real, data = got
    for gem in gems:
        data = apply_to_model(data, gem)
    return {real: data}
