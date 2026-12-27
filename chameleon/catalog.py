"""Presentation rules for item definitions. Never remove dependencies from items_game."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .models import SkinItem


_INTERNAL_TEST = re.compile(r"^test(_|\s*\d|$|\s+item\b)")
_HIDDEN_PREFABS = frozenset({"default_item", "bundle", "base", "fountain"})
_AMBIENT_SLOT = re.compile(r"ambient_effects(?:_persona_\d+)?$")
_PLACEHOLDER = "econ/testitem_slot_empty"


def enabled_heroes(raw: dict) -> list[str]:
    """Some blocks have modifier children or disabled entries mixed into the bindings."""
    bindings = raw.get("used_by_heroes")
    if not isinstance(bindings, dict):
        return []
    return [hero for hero, value in bindings.items() if isinstance(hero, str) and hero and str(value) == "1"]


def hidden_reason(item: SkinItem, hidden_slots: set[tuple[str, str]]) -> str:
    """A positive structural reason is required. Absence of translations or art never suffices."""
    raw = item.raw_item_data or {}
    prefab = item.prefab.lower()
    if not item.name.strip() or ("name" in raw and (not isinstance(raw["name"], str) or not raw["name"].strip())):
        return "missing_name"
    if str(raw.get("baseitem", "")) == "1" or _HIDDEN_PREFABS.intersection(prefab.split()):
        return "default_or_container"
    if any(str(raw.get(k, "")) == "1" for k in ("internal_only", "is_test_item", "developer_only")):
        return "internal_flag"
    name = item.name.lower()
    if name.startswith(("default ", "default_", "npc_dota", "deprecated", "unused")) or _INTERNAL_TEST.match(name):
        return "reserved_definition"
    if not item.used_by_hero or prefab != "wearable":
        return ""
    visuals = raw.get("visuals")
    if not isinstance(visuals, dict):
        visuals = {}
    if not item.model_player:
        if (_AMBIENT_SLOT.fullmatch(item.item_slot) and not item.styles
                and str(raw.get("hide_in_store")) == "1" and not raw.get("player_loadout")
                and item.icon_path == _PLACEHOLDER):
            owners = item.used_by_heroes_all or [item.used_by_hero]
            if all((owner, item.item_slot) in hidden_slots for owner in owners):
                types = {str(mod.get("type")) for mod in visuals.values() if isinstance(mod, dict)}
                if types and types <= {"particle", "particle_create", "particle_snapshot"}:
                    return "hidden_ambient"
        # Legacy set parts with a default hero thumbnail and no renderable payload.
        # Keep their keys and set links for saved selections and related cosmetics.
        if (not visuals and str(item.icon_path).startswith("econ/heroes/")
                and not (item.styles or item.visual_assets or raw.get("asset_modifiers")
                         or raw.get("attached_particle_effects") or item.is_persona or item.is_arcana)):
            return "empty_visuals"
    elif (str(raw.get("hide_in_store")) == "1" and item.icon_path == _PLACEHOLDER
          and item.rarity == "common" and not item.styles and not raw.get("player_loadout")
          and not raw.get("event_id") and not item.is_persona and not item.is_arcana):
        # Minigame props and hero debut/patch-page presentation models. Seasonal
        # costumes have their own payload and event_id even when using this icon.
        if item.model_player.startswith("models/events/"):
            return "event_prop"
        if item.model_player.startswith("models/heroes/") and re.search(
                r"_(?:debut|duel)\.vmdl$", item.model_player):
            return "presentation_model"
    return ""


def loading_screen_key(item: SkinItem) -> tuple | None:
    """Collapse only equal, single-purpose screen replacements, never sets with variant styles."""
    raw = item.raw_item_data
    visuals = raw.get("visuals")
    if not isinstance(visuals, dict) or len(visuals) != 1 or item.styles or item.model_player:
        return None
    mod = next(iter(visuals.values()))
    if (not isinstance(mod, dict) or mod.get("type") != "loading_screen"
            or not mod.get("modifier") or not mod.get("asset")
            or any(not isinstance(value, str) for value in mod.values())):
        return None
    return tuple(sorted(mod.items()))


def loading_screen_rank(item: SkinItem) -> tuple:
    """Prefer a real screen slot and store entry over its technical twin, then stable ID."""
    return (item.item_slot != "loading_screen", bool(item.used_by_hero),
            str(item.raw_item_data.get("hide_in_store")) == "1", item.icon_path == _PLACEHOLDER, item.item_id)


def display_label(text: str, fallback: str) -> str:
    """Clean broken technical labels, retaining case and artist tags such as NS_ART."""
    label = text.strip() if isinstance(text, str) else ""
    if not label or label.startswith("#"):
        label = fallback.strip()
    if re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+){2,}", label):
        return label.replace("_", " ").capitalize()
    return re.sub(r"(?<=[a-z])_(?=[a-z])", " ", label)
