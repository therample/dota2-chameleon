import re

from .common import *
from .catalog import enabled_heroes
from .itemdef import (resolve_prefabs, family_fallback, looks_like_loadout_slot,
                      is_persona_part_slot, fallback_slot)

# ==============================================================================
# SLOT RESOLVER
#
# A hero's loadout slots are exactly the `item_slot` values of its DEFAULT items in items_game.
# Heroes differ a lot (Invoker, Lone Druid, Lycan, Meepo, Io ... have many extra slots such as
# "weapon_alt", "head_accessory", "back_accessory", "misc", "shapeshift" ...), so slots are never
# merged or renamed: an item belongs to the slot named in its own `item_slot`, and that slot exists for
# the hero if (and only if) the hero has a default item for it.
# ==============================================================================

# slots that are not part of a hero's visible loadout.
# NOTE: "ability_effects" is NOT here: the numbered ability-effect slots (ability_effects_1 ...)
# are real cosmetic slots of the current heroes (npc_heroes.txt ItemSlots), so their items belong
# on the hero page under their own group, exactly like weapon/head.
NON_LOADOUT_SLOTS = {"taunt", "courier", "ward", "weather", "terrain", "music", "tower_skin", "announcer",
                     "kill_streak", "mega_kills", "loading_screen", "emoticon", "hud_skin", "cursor_pack",
                     "persona_selector", "bundle", "pet_effigy"}

SLOT_ORDER = ["weapon", "offhand_weapon", "head", "shoulder", "back", "arms", "armor", "belt", "neck",
              "gloves", "legs", "misc"]

# only used when an item names a slot the hero has no default item for (data quirks, old items)
_FALLBACK = {"offhand": "offhand_weapon", "shoulders": "shoulder", "hands": "gloves", "waist": "belt",
             "boots": "legs", "feet": "legs", "helmet": "head", "hat": "head", "mask": "head",
             "cape": "back", "cloak": "back", "chest": "armor"}

# A few legacy defaults have no ItemSlots entry, or share a generic label
# even though the default model describes a distinct part. Never change its id.
_PARTS = {
    "tiny": {"armor": ("Body", "Тело"), "arms": ("Left arm", "Левая рука"),
             "offhand_weapon": ("Right arm", "Правая рука"), "weapon": ("Tree", "Дерево")},
    "axe": {"armor": ("Shoulder guard", "Наплечник")},
    "alchemist": {"armor": ("Saddle", "Седло"), "body_head": ("Ogre head", "Голова огра")},
    "keeper_of_the_light": {"armor": ("Mount armor", "Броня скакуна")},
    "snapfire": {"armor": ("Throne", "Трон")},
    "techies": {"arms": ("Remote Mines", "Дистанционные мины")},
    "gyrocopter": {"ability2": ("Homing Missile", "Самонаводящаяся ракета"),
                   "back": ("Chassis", "Корпус")},
}


def canonical_slot(slot: str | None) -> str:
    return str(slot or "").strip().lower()


def slot_title(slot: str) -> str:
    """'weapon' -> 'Weapon'. A persona part slot keeps its own title, so the hero's two loadouts
    (the base one and the persona's) never read as the same thing."""
    s = str(slot).replace("_", " ").strip().capitalize()
    m = re.match(r"^(.*) persona (\d+)$", s)
    if m:
        base = (m.group(1) or "part").strip()
        return f"{base} (persona)" if m.group(2) == "1" else f"{base} (persona {m.group(2)})"
    return s


def slot_sort_key(slot: str):
    base = slot
    return (SLOT_ORDER.index(base) if base in SLOT_ORDER else len(SLOT_ORDER), slot)


class DynamicSlotResolver:
    def __init__(self):
        self.hero_slots: Dict[str, Dict[str, List[str]]] = {}
        self.tokens = {}
        self.hidden_slots: set[tuple[str, str]] = set()
        self.labels = {}

    def read_slot_text(self, hero_root: dict):
        self.tokens.clear()
        self.hidden_slots.clear()
        for hero, data in hero_root.items():
            slots = data.get("ItemSlots") if isinstance(data, dict) else None
            if not isinstance(slots, dict):
                continue
            for entry in slots.values():
                if not isinstance(entry, dict):
                    continue
                slot = canonical_slot(entry.get("SlotName"))
                if slot and str(entry.get("DisplayInLoadout", "1")) == "0":
                    self.hidden_slots.add((hero, slot))
                token = str(entry.get("SlotText") or "").strip()
                if slot and token:
                    self.tokens[hero, slot] = (token[1:] if token.startswith("#") else
                                               "DOTA_Tooltip_ability_" + token).lower()

    def title(self, hero: str, slot: str, language="en") -> str:
        slot = canonical_slot(slot)
        token = self.tokens.get((hero, slot), "")
        part = _PARTS.get(hero.removeprefix("npc_dota_hero_"), {}).get(slot)
        if part and (not token or token in {"loadoutslot_" + slot, "loadoutslot_head"}
                     or token not in self.labels.get("en", {})):
            return part[int(language == "ru")]
        labels = self.labels.get(language, {})
        english = self.labels.get("en", {})
        persona = re.search(r"_persona_(\d+)$", slot)
        base = slot[:persona.start()] if persona else slot
        for key in (token, "loadoutslot_" + base):
            title = labels.get(key) or english.get(key)
            if title and title != "N/A":
                if persona and not re.search(r"persona|личност", title, re.I):
                    suffix = "личность" if language == "ru" else "persona"
                    if persona[1] != "1":
                        suffix += " " + persona[1]
                    title += f" ({suffix})"
                return title
        return slot_title(slot)

    def build_from_items_game(self, items_data: dict):
        self.hero_slots.clear()
        root = items_data.get("items_game", items_data)
        items = root.get("items", {})
        prefabs = root.get("prefabs", {})
        if not isinstance(items, dict):
            return
        if not items:
            # trimmed / hand-edited items_game.txt without the "items_game"/"items"
            # wrappers: numeric root blocks are the items (see database._parse_items_game)
            orphans = {k: v for k, v in root.items() if k.isdigit() and isinstance(v, dict)}
            if orphans:
                items = orphans
        for item_id, d in items.items():
            if not isinstance(d, dict):
                continue
            is_default = ("default_item" in str(d.get("prefab", "")).split()
                          or str(d.get("baseitem", "")) == "1")
            if not is_default:
                continue
            full = d if d.get("item_slot") and d.get("used_by_heroes") else resolve_prefabs(d, prefabs)
            slot = canonical_slot(full.get("item_slot"))
            if not slot:
                # 2026 schema has no prefabs section: an old default weapon whose slot came
                # from the prefab would leave the hero without its weapon slot
                slot = fallback_slot(full)
            if not slot:
                continue
            for hero in enabled_heroes(full):
                self.hero_slots.setdefault(hero, {}).setdefault(slot, []).append(item_id)
        log.info("Slot map: %d heroes, %d distinct slots", len(self.hero_slots),
                 len({s for h in self.hero_slots.values() for s in h}))

    # slot name -> first default item id (kept for older callers)
    def get_hero_slots(self, hero_name: str) -> Dict[str, str]:
        return {s: ids[0] for s, ids in self.hero_slots.get(hero_name, {}).items() if ids}

    def get_default_ids(self, hero_name: str, slot: str) -> List[str]:
        return list(self.hero_slots.get(hero_name, {}).get(canonical_slot(slot), []))

    def persona_slot_ids(self, hero_name: str, slot: str, persona_no: int = 1):
        """(default item ids, slot) of the persona counterpart of a base loadout slot: 'weapon'
        while persona 1 is on becomes 'weapon_persona_1' - the slot whose default item is the
        persona's own part for it. None when the hero's persona has no such part (nothing to
        redirect a pick to)."""
        slot = canonical_slot(slot)
        if not slot or slot == "persona_selector" or is_persona_part_slot(slot):
            return None
        have = self.hero_slots.get(hero_name) or {}
        no = max(1, int(persona_no or 1))
        for cand in (f"{slot}_persona_{no}", f"{slot}_persona_1", f"{slot}_persona_2"):
            if have.get(cand):
                return list(have[cand]), cand
        return None

    def loadout_slots(self, hero_name: str) -> List[str]:
        slots = [s for s in self.hero_slots.get(hero_name, {}) if s not in NON_LOADOUT_SLOTS]
        return sorted(slots, key=slot_sort_key)

    def resolve_slot(self, hero_name: str, requested_slot: str) -> Optional[str]:
        """
        Slot an item of this hero belongs to. A slot the hero has no default item for is still accepted when it is
        a real loadout slot (weapon, head, misc ...): the build step then falls back to a related default
        (see targets_for) or reports clearly that there is no target. Non-loadout names (hud_skin_slot ...) -> None.
        """
        requested_slot = canonical_slot(requested_slot)
        have = self.hero_slots.get(hero_name)
        if not have:
            return requested_slot
        if requested_slot in have:
            return requested_slot
        alt = _FALLBACK.get(requested_slot)
        if alt and alt in have:
            return alt
        if requested_slot not in NON_LOADOUT_SLOTS and looks_like_loadout_slot(requested_slot):
            return requested_slot
        return None

    def targets_for(self, hero_name: str, slot: str):
        """(default item ids, slot actually used). Exact slot first, then the same family, else ([], slot)."""
        slot = canonical_slot(slot)
        have = self.hero_slots.get(hero_name, {})
        if have.get(slot):
            return list(have[slot]), slot
        if is_persona_part_slot(slot) or slot.startswith("ability_effects"):
            return [], slot
        loadout = [s for s in have if s not in NON_LOADOUT_SLOTS and not is_persona_part_slot(s)]
        alt = family_fallback(slot, loadout)
        if alt and have.get(alt):
            return list(have[alt]), alt
        return [], slot

    def all_loadout_ids(self, hero_name: str) -> List[str]:
        out: List[str] = []
        for s in self.loadout_slots(hero_name):
            out += self.hero_slots[hero_name][s]
        return out

    def get_arcana_base_slot(self, hero_name: str, item_data: Optional[dict] = None) -> str:
        if item_data and item_data.get("item_slot"):
            return canonical_slot(item_data["item_slot"])
        slots = self.loadout_slots(hero_name)
        for preferred in ("weapon", "head", "armor", "offhand_weapon"):
            if preferred in slots:
                return preferred
        return slots[0] if slots else "weapon"
