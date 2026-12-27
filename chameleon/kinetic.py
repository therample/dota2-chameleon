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

A gem->hero table rides with the app after all (GEM_HEROES below) - one more offer source
besides the hero's compiled model, the carrier items and the gem's own ACT_ assets; gems the
table does not know still come through those three. The model stays the first source of
truth: when it cannot be read yet the caller passes None and nothing is offered through it,
and the failed read is retried rather than cached as empty.
"""
from typing import Dict, Iterable, List, Optional, Set

from .kv3bin import KV3Error, kv3_read, resource_blocks, resource_data
from .prismatic import as_model

# how a gem sits on a hero: {"name", "token", "activities": [(activity or "ALL", modifier)]}
Gem = dict

# an activity that names one hero's own ability: ACT_DOTA_<HERO>_<REST>. The token is the hero
# ("ACT_DOTA_SLARK_POUNCE" -> slark); generic ones (ACT_DOTA_IDLE, ACT_DOTA_CAST_ABILITY_1,
# ACT_DOTA_LOADOUT ...) name no hero. Used ONLY against the hero names the database really has.
import re as _re
_ACT_NAMED = _re.compile(r"^ACT_DOTA_([A-Z0-9]+?)_[A-Z0-9]+$")

# The game's kinetic gems that change no animation of their own: their asset_modifiers
# entries carry particle / ability_icon children instead (Puck's Reminiscence orbs,
# Kunkka's Divine Anchor, Juggernaut's Bladekeeper effects ...). ONLY these are taken as
# gems - the other ~100 icon/particle entries of asset_modifiers are the own art of
# ordinary cosmetics (Harlequin, Azure Constellation ...) and stay out: the Gems tab
# shows kinetic gems only, never that junk again.
EFFECT_GEMS = frozenset((
    "dc_bladekeeper_crit", "dc_bladekeeper_bladefury", "dc_bladekeeper_omnislash",
    "crucible_illuminance", "northlight_illuminance",
    "mark_divine_anchor", "torrent_divine_anchor", "tidebringer_divine_anchor",
    "epitaphic_bonds_trap", "timberthaw_chakram",
    "reminiscence_orb", "reminiscence_ambient", "reminiscence_rift", "reminiscence_dreamcoil",
))

# The hero each registry gem belongs to, short internal tokens ("doom_bringer" for
# npc_dota_hero_doom_bringer). The game's own economy data says this nowhere in
# items_game (a gem ships inside one hero's cosmetic, but the registry entry names
# neither the hero nor the item), so the mapping rides with the app - built once from the
# game's own gem catalogue. Gems missing here still get offered through the other three
# sources (the hero's compiled model, carrier items, the gem's own ACT_ activity assets).
GEM_HEROES = {
    "dc_centaur_double_edge": ("centaur",), "telebolt": ("rattletrap",),
    "impatient_maiden": ("crystal_maiden",), "glacier": ("crystal_maiden",),
    # "death_protest" is the Scythe of Twin Deaths' own gem (that Necrophos weapon's
    # internal name is death_protest_weapon) - Necrophos, NOT Death Prophet: the old name guess
    # put the hero's gem on a hero that never ships it. "moth" is the Fluttering Mortis' gem
    # (the Acherontia immortal, its loc token is the hero's own name Krobelus).
    "death_protest": ("necrolyte",), "moth": ("death_prophet",),
    "pyre": ("doom_bringer",), "eyeoffetizu": ("doom_bringer",),
    "f2p_doom": ("doom_bringer",), "burning_fiend": ("doom_bringer",),
    "swordonshoulder": ("dragon_knight",), "es_prosperity": ("ember_spirit",),
    "triumphant_timelord": ("faceless_void",), "odachi": ("juggernaut",),
    "obeisance_of_the_keeper": ("keeper_of_the_light",), "bladebiter": ("kunkka",),
    "deadwinter_soul": ("lich",), "twister": ("lina",), "everlasting_array": ("lina",),
    "lucentyr": ("luna",), "red_moon": ("lycan",),
    "turbulent_teleport": ("furion",), "when_nature_attacks": ("furion",),
    "serene_honor": ("phantom_lancer",), "dagger_twirl": ("queenofpain",),
    "trapper": ("pudge",), "fishstick": ("pudge",), "emp": ("skywrath_mage",),
    "mgc": ("sniper",), "silent_ripper": ("slark",), "ss_fortune": ("storm_spirit",),
    "fear": ("sven",), "wraith_spin": ("skeleton_king",), "salvaged_sword": ("skeleton_king",),
    "windy": ("windrunner",), "dizzying_punch": ("tusk",), "bot": ("tinker",),
    "abysm": ("terrorblade",), "glory": ("warlock",), "lodestar": ("enchantress",),
    "dc_bladekeeper_crit": ("juggernaut",), "dc_bladekeeper_bladefury": ("juggernaut",),
    "dc_bladekeeper_omnislash": ("juggernaut",),
    "crucible_illuminance": ("keeper_of_the_light",),
    "northlight_illuminance": ("keeper_of_the_light",),
    "mark_divine_anchor": ("kunkka",), "torrent_divine_anchor": ("kunkka",),
    "tidebringer_divine_anchor": ("kunkka",),
    "epitaphic_bonds_trap": ("templar_assassin",), "timberthaw_chakram": ("shredder",),
    "reminiscence_orb": ("puck",), "reminiscence_ambient": ("puck",),
    "reminiscence_rift": ("puck",), "reminiscence_dreamcoil": ("puck",),
}

# What the game itself calls each gem (the economy display names the client shows) - the
# registry's own names are file-ish ("eyeoffetizu", "f2p_doom"), and the loc tokens need
# the game's localization files, which not every machine has. First choice stays the loc
# token when the tokens are loaded; this answers when they are not.
GEM_DISPLAY = {
    "silent_ripper": "Pounce of the Silent Ripper", "pyre": "Flames of the Pyre",
    "eyeoffetizu": "Pits of Omoz", "odachi": "Fireborn Assault",
    "bladebiter": "Bladebiter's Strike", "deadwinter_soul": "Deadwinter's Soul",
    "death_protest": "Twin Deaths' Haunting", "moth": "Krobelus",
    "dizzying_punch": "Dizzying Punch!",
    "wraith_spin": "Wraith Spin", "serene_honor": "Serene Honor",
    "red_moon": "Red Moon", "turbulent_teleport": "Turbulent Teleport",
    "dagger_twirl": "Allure of the Succubus", "impatient_maiden": "Impatient Maiden",
    "obeisance_of_the_keeper": "Obeisance of the Keeper",
    "when_nature_attacks": "When Nature Attacks", "twister": "Twister",
    "salvaged_sword": "Salvaged Sword", "triumphant_timelord": "Triumphant Timelord",
    "ss_fortune": "Good Fortune Remnants", "es_prosperity": "Prosperity Remnants",
    "swordonshoulder": "The Knight's Repose", "abysm": "Fractal Horns",
    "lucentyr": "Liveliness of Lucentyr", "f2p_doom": "Crown of Hells!",
    "fear": "Free to Fear", "bot": "Booties of Travel!", "telebolt": "Teleboltin'!",
    "mgc": "Muh Keen Gun", "windy": "Sylvan Cascade!",
    "everlasting_array": "Everlasting Array", "fishstick": "Crow's Feet",
    "glacier": "Yulsaria's Glacier", "emp": "Empyrean", "burning_fiend": "Dominator's Stance",
    "trapper": "Trapper's Treachery", "dc_centaur_double_edge": "Stallion's Double Edge",
    "dc_bladekeeper_crit": "Bladekeeper's Blade Dance",
    "dc_bladekeeper_bladefury": "Bladekeeper's Bladefury",
    "dc_bladekeeper_omnislash": "Bladekeeper's Omnislash",
    "crucible_illuminance": "Crucible of Light Illuminance",
    "northlight_illuminance": "Northlight Illuminance",
    "mark_divine_anchor": "Mark of the Divine Anchor",
    "torrent_divine_anchor": "Torrent of the Divine Anchor",
    "tidebringer_divine_anchor": "Tidebringer of the Divine Anchor",
    "epitaphic_bonds_trap": "Epitaphic Trap", "timberthaw_chakram": "Timberthaw Chakram",
    "reminiscence_orb": "Orb of Reminiscence", "reminiscence_ambient": "Ambience of Reminiscence",
    "reminiscence_rift": "Rift of Reminiscence", "reminiscence_dreamcoil": "Dreamcoil of Reminiscence",
}


def asset_hero_tokens(gem: Gem) -> Set[str]:
    """Hero short-name candidates a gem's own activity assets name ("slark" for
    ACT_DOTA_SLARK_POUNCE). A candidate, not an answer: the caller keeps only the names
    that are real heroes of the database."""
    out: Set[str] = set()
    for act, _m in gem.get("activities", []):
        m = _ACT_NAMED.match(str(act or "").upper())
        if m:
            out.add(m.group(1).lower())
    return out


def _activity_of(asset: str) -> str:
    """`asset` names the one activity a modifier changes; empty means every one of them."""
    a = (asset or "").strip()
    return a if a else "ALL"


def gem_registry(root: dict) -> Dict[str, Gem]:
    """
    Every kinetic gem of items_game's top-level "asset_modifiers" registry, by lower-case name.
    `root` is the parsed items_game root (the "items_game" block). A gem without a name or
    without a single activity modifier is not a kinetic gem and stays out. Entries of
    EFFECT_GEMS whose children are particle/ability_icon swaps are gems too - everything
    else non-activity stays out.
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
        name_l = name.lower()
        activities: List[tuple] = []
        effects: List[tuple] = []
        for k, v in entry.items():
            if not isinstance(v, dict):
                continue
            # the current schema numbers the modifier blocks of an entry ("0", "1" ...);
            # the 2015 schema repeated the "asset_modifier" key instead. A dict child with
            # type "activity" is a modifier block in both shapes - the numbered form used to
            # match nothing, which quietly emptied the registry (0 gems for every hero).
            vt = str(v.get("type", "")).lower()
            if vt == "activity":
                modifier = str(v.get("modifier", "") or "").strip()
                if not modifier:
                    continue
                activities.append((_activity_of(str(v.get("asset", "") or "")), modifier))
            elif name_l in EFFECT_GEMS and vt in ("particle", "ability_icon"):
                a = str(v.get("asset", "") or "").strip()
                m = str(v.get("modifier", "") or "").strip()
                if a and m:
                    effects.append((vt, a, m))
        if activities:
            out[name_l] = {"name": name, "token": str(entry.get("loc_key", "") or ""),
                           "activities": activities, "effects": effects}
        elif name_l in EFFECT_GEMS and effects:
            out[name_l] = {"name": name, "token": str(entry.get("loc_key", "") or ""),
                           "activities": [], "effects": effects}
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
                name_node = a.get("m_name")
                nm = name_node.s if name_node is not None and name_node.kind == "string" else ""
                if nm and not nm.startswith("ACT_"):
                    out.add(nm)
    return out


def gem_modifiers(gem: Gem) -> Set[str]:
    """Every activity modifier a gem switches on."""
    return {m for _act, m in gem.get("activities", [])}


def effect_summary(gem: Gem) -> List[str]:
    """One short line per non-activity change of a gem: what it swaps and where."""
    out: List[str] = []
    for kind, asset, _m in gem.get("effects", []):
        if kind == "particle":
            out.append("particles: " + str(asset).rsplit("/", 1)[-1].replace(".vpcf", ""))
        else:
            out.append("icon: " + str(asset))
    return sorted(set(out))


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


def _particle_real(index, logical: str):
    """(real VPK path, bytes) of a particle file, by the path the data names."""
    p = str(logical or "")
    for cand in (p if p.endswith((".vpcf", ".vpcf_c")) else p + ".vpcf_c", p + ".vpcf"):
        got = index.read(cand)
        if got and got[1]:
            return got
    return None


def _icon_real(index, logical: str):
    """(real VPK path, bytes) of an ability-icon texture, by the name the data gives."""
    p = str(logical or "")
    if not p:
        return None
    for cand in ("panorama/images/abilities/" + p + "_png.vtex_c",
                 "panorama/images/abilities/" + p + "_png.png",
                 "panorama/images/abilities/" + p + ".png"):
        got = index.read(cand)
        if got and got[1]:
            return got
    return None


def effect_files(index, gem: Gem) -> Dict[str, bytes]:
    """
    The file swaps an icon/particle gem is. Every effect child names the DEFAULT asset the
    game loads (`asset`: the hero's stock particle .vpcf, the ability's stock icon texture)
    and its REPLACEMENT (`modifier`: the cosmetic's own file). The mod writes the
    replacement's bytes under the default's real path - the same unconditional swap the
    activity gems do to models. A child whose files are not both readable is skipped
    (a pak never contains half a swap); when every child is skipped the gem changes
    nothing and the caller reports that honestly.
    """
    out: Dict[str, bytes] = {}
    for kind, asset, modifier in gem.get("effects", []):
        try:
            if kind == "particle":
                src = _particle_real(index, modifier)
                dst = _particle_real(index, asset)
            else:
                src = _icon_real(index, modifier)
                dst = _icon_real(index, asset)
        except Exception:
            continue
        if src and dst and dst[0] != src[0]:
            out.setdefault(dst[0], src[1])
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
    disp = GEM_DISPLAY.get(str(gem.get("name", "") or "").lower())
    if disp:
        return disp
    raw = gem.get("name") or ""
    spaced = raw.replace("_", " ").strip()
    return (spaced[:1].upper() + spaced[1:]) if spaced else "kinetic gem"


def hero_kinetics(modifiers_of_hero: Optional[Set[str]], registry: Dict[str, Gem],
                  localization: Dict[str, str], hero_short: str = "",
                  carriers: Optional[Dict[str, List[dict]]] = None,
                  hero_tokens: Optional[Set[str]] = None) -> List[dict]:
    """
    The kinetics a hero really has, ready for the interface: sorted by name, each with the
    gem's display name and the activities it changes (["ALL"] or the ACT_ names), so the card
    can say WHAT it changes - a stance, a spell's cast, a taunt-free idle.

    A gem is offered when ANY of the four data sources ties it to the hero:
      * the hero's own compiled model carries one of its modifiers (`modifiers_of_hero`, may be
        None when the model could not be read yet - the read is retried, never cached as empty);
      * an item the hero wears carries the gem's activity modifier (`carriers`: [{item, model}] -
        the gem shipped inside that cosmetic, e.g. Terrorblade's arcana gem "abysm");
      * the gem's own activity asset names the hero (ACT_DOTA_SLARK_POUNCE -> slark), when
        `hero_tokens` holds the real hero short names to accept (never a bare substring guess);
      * the built-in gem->hero table (GEM_HEROES) names it - the game's own gem catalogue.
    A gem that only changes a TAUNT is never offered: a taunt plays only while one is equipped.
    """
    mine_all = modifiers_of_hero if modifiers_of_hero is not None else set()
    hero_tokens = hero_tokens or set()
    out: List[dict] = []
    for key, gem in registry.items():
        if is_taunt_gem(gem):
            continue                       # a taunt-only gem never plays without an equipped taunt
        mine = [(act, m) for act, m in gem.get("activities", []) if m in mine_all]
        car = (carriers or {}).get(key) or []
        by_asset = hero_short and hero_short in asset_hero_tokens(gem) & hero_tokens
        by_table = bool(hero_short) and hero_short in GEM_HEROES.get(key, ())
        if not mine and not car and not by_asset and not by_table:
            continue
        acts = sorted({act for act, _m in mine}) or sorted({act for act, _m in gem.get("activities", [])})
        if not acts:
            acts = effect_summary(gem)
        entry = {
            "name": f"kinetic-{key}", "gem_key": key,
            "display_name": localized_name(gem, localization),
            "activities": acts,
            "modifiers": sorted({m for _a, m in mine} or {m for _a, m in gem.get("activities", [])}),
            "carriers": car,
        }
        if mine:
            entry["via"] = "model"
        elif car:
            entry["via"] = "item"
        elif by_asset:
            entry["via"] = "asset"
        else:
            entry["via"] = "table"
        out.append(entry)
    out.sort(key=lambda g: g["display_name"].lower())
    return out


def kinetic_files(index, hero_model: str, gems: Iterable[Gem], extra_models: Optional[Dict[str, str]] = None) -> Dict[str, bytes]:
    """
    The hero's model, patched for every gem, under its own path (the mod pak's whole content
    for a kinetic pick) - plus the file swaps of the icon/particle gems: each effect child
    writes the cosmetic's own particle/icon over the stock path the game loads. `index` is a
    deps.BaseIndex; `hero_model` the model's logical path. `extra_models` maps the models of
    items that ship the gem (the arcana / immortal the kinetic came inside - {display:
    logical path}): they are patched the same way, under their own paths, because the gem's
    animations live THERE (the hero's stock model never had them). A gem set with no activity
    needs no hero model at all - the effect swaps alone are its mod. A model that does not
    really change is not written at all.
    """
    out: Dict[str, bytes] = {}
    need_model = any(gem.get("activities") for gem in gems)
    for logical in (([hero_model] if (hero_model and need_model) else []) + list((extra_models or {}).values())):
        if not logical:
            continue
        got = index.read(logical)
        if not got:
            if logical == hero_model:
                raise KV3Error(f"kinetic: the hero's model {hero_model} is not in the game files")
            continue                        # a carrier model that is gone: nothing to patch there
        real, data = got
        patched = data
        for gem in gems:
            patched = apply_to_model(patched, gem)
        if patched != data:
            out[real] = patched
    for gem in gems:                                   # icon/particle swaps need no model
        if gem.get("effects"):
            for real, data in effect_files(index, gem).items():
                out[real] = data
    return out
