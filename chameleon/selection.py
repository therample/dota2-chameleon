"""Migrate saved picks through the same slot and category rules as an interactive pick."""
from __future__ import annotations

from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from .common import TELEPORT_CATEGORIES, log

VOICE_SLOTS = {"announcers": "announcer", "mega_kills": "mega_kills"}

if TYPE_CHECKING:
    from .applier import SkinApplier
    from .database import SkinDatabase


@dataclass(frozen=True)
class SavedSelection:
    """The same fields appear at different nesting levels in presets and last_state."""
    picks: dict
    styles: dict
    disabled: frozenset
    colors: dict
    background: str
    river: str

    @classmethod
    def parse(cls, state) -> SavedSelection | None:
        if not isinstance(state, dict) or not any(field in state for field in (
                "overrides", "gem_colors", "background", "river_color", "background_path")):
            return None
        settings = state.get("settings", {})
        if not isinstance(settings, dict):
            return None
        picks = state.get("overrides", {})
        styles = settings.get("styles", state.get("styles", {}))
        disabled = settings.get("disabled", state.get("disabled", []))
        colors = state.get("gem_colors", {})
        bg = state.get("background", {})
        path = bg.get("path", state.get("background_path", "")) if isinstance(bg, dict) else bg
        river = state.get("river_color", "")
        if (not isinstance(picks, dict) or not isinstance(styles, dict) or not isinstance(colors, dict)
                or not isinstance(disabled, list) or not isinstance(path, str) or "\0" in path
                or not isinstance(river, str) or any(not isinstance(n, str) for n in picks.values())
                or ("overrides" not in state and not (path or river or colors))):
            return None
        return cls(picks, styles, frozenset(k for k in disabled if isinstance(k, str)),
                   colors, path, "" if river == "default" else river)


def exclusive_categories(category: str) -> tuple[str, ...]:
    if category in TELEPORT_CATEGORIES:
        return TELEPORT_CATEGORIES
    if category == "courier_effects" or category in VOICE_SLOTS:
        return (category,)
    return ()


def unavailable_pick(db: SkinDatabase, key: str, name: str) -> bool:
    """Saved cosmetics can refer to removed or internal definitions. Kinetics use another registry."""
    if not key.startswith(("hero::", "cat::")):
        return False
    item = db.items.get(name)
    return item is None or db.is_system_item(item)


def _restore_pick(ap: SkinApplier, key: str, name: str, disabled: bool) -> str:
    """Return the current key. An item can have moved to another slot or category."""
    parts = key.split("::")
    if len(parts) < 2 or not parts[1]:
        return ""
    kind, owner = parts[:2]
    if kind == "kinetic" and ap.apply_kinetic(owner, name):
        return f"kinetic::{owner}::{name}"
    if kind == "gem" and ap.apply_gem(owner, name):
        return next(reversed(ap.active_overrides))
    db = ap.database
    item = db.items.get(name)
    if not item:
        return ""
    if kind == "bugged" and ap.apply_bugged_item(owner, name):
        return next((k for k, n in ap.active_overrides.items()
                     if k.startswith(f"bugged::{owner}::") and n == name), "")
    if kind not in ("cat", "hero"):
        return ""
    category = next((c for c, items in db.categories.items() if name in items), "")
    if category:
        # Older versions could keep several picks for one effect. An enabled
        # pick takes precedence, then the most recently inserted valid pick.
        group = exclusive_categories(category)
        if disabled and group and any(ap.category_of_key(k) in group and k not in ap.disabled
                                      for k in ap.active_overrides):
            return ""
        if ap.apply_category(category, name):
            return ap._cat_key(category, item)
    elif kind == "hero" and owner in db.heroes:
        if owner not in (item.used_by_heroes_all or [item.used_by_hero]):
            return ""
        slot = parts[2] if len(parts) > 2 else ""
        if ap.apply_hero_skin(owner, name, slot):
            return next((k for k, n in ap.active_overrides.items()
                         if k.startswith(f"hero::{owner}::") and n == name), "")
    return ""


def restore_selection(ap: SkinApplier, state: dict, *, startup: bool = False) -> bool:
    """Read both last_state and preset v1/v2. Never partially replace the live queue."""
    selection = SavedSelection.parse(state)
    if selection is None:
        return False
    # Share immutable game data and resolved resources, but stage all mutable
    # selection containers separately until the whole file has been validated.
    staged = copy(ap)
    staged.active_overrides = {}
    staged.active_styles = {}
    staged.gem_colors = {}
    staged.disabled = set()
    staged.persona_parts = {}
    staged.river_color_builder = copy(ap.river_color_builder)
    staged.background_builder = copy(ap.background_builder)
    aliases = getattr(ap.database, "catalog_aliases", {})
    muted = selection.disabled
    unavailable = {}
    for key, old in selection.picks.items():
        if not isinstance(key, str) or not isinstance(old, str):
            continue
        name = aliases.get(old, old)
        if unavailable_pick(ap.database, key, name):
            parts = key.split("::")
            if name.strip() and len(parts) == 3 and all(parts):
                unavailable[key] = name
            continue
        new_key = _restore_pick(staged, key, name, key in muted)
        if new_key and key in muted:
            staged.disabled.add(new_key)
    for old, sid in selection.styles.items():
        try:
            staged.apply_style(aliases.get(old, old), int(sid))
        except (TypeError, ValueError, OverflowError):
            log.warning("Ignored invalid saved style for %s", old)
    for hero, rgb in selection.colors.items():
        if isinstance(rgb, (list, tuple)) and len(rgb) == 3:
            staged.apply_gem_color(hero, rgb)
    if selection.river:
        staged.set_river_color(selection.river)
        if not staged.river_color_builder.color:
            log.warning("Unknown river material: %s", selection.river)
            return False
    else:
        staged.river_color_builder.clear()
    if selection.background:
        media = Path(selection.background)
        builder = staged.background_builder
        try:
            ready = (media.suffix.lower() in builder.IMAGE_EXTS + builder.VIDEO_EXTS
                     and media.is_file() and 0 < media.stat().st_size <= 3 * builder.MAX_BYTES)
        except OSError:
            ready = False
        if not ready:
            if not (staged.active_overrides or staged.gem_colors or staged.river_color_builder.color or startup):
                return False
            log.warning("Saved background unavailable. Other picks can still be used.")
    staged.set_background(selection.background)
    if (selection.picks or selection.colors or selection.river) and not (
            staged.active_overrides or staged.gem_colors or staged.river_color_builder.color
            or selection.background or (startup and unavailable)):
        # A preset with no usable content must not replace the live queue.
        # On startup the saved queue itself can contain only obsolete rows.
        return False
    # Keep obsolete rows removable without letting one overwrite a valid pick
    # that migrated to the same slot. They can never be packed or re-enabled.
    for key, name in unavailable.items():
        if key not in staged.active_overrides:
            staged.active_overrides[key] = name
            staged.disabled.add(key)
    ap.active_overrides = staged.active_overrides
    ap.active_styles = staged.active_styles
    ap.persona_parts = staged.persona_parts
    ap.gem_colors = staged.gem_colors
    ap.disabled = staged.disabled.intersection(staged.active_overrides)
    ap.river_color_builder = staged.river_color_builder
    ap.background_builder = staged.background_builder
    return True
