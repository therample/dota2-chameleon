"""
Courier models under the default courier's own paths.

The server names a courier by its own item table, where the default courier is the donkey, so a
match only loads the donkey's model paths. A courier picked in Chameleon therefore has to be
written under those stock paths (a file swap), exactly like the community courier mods do it;
pointing items_game at the picked courier's own path is not enough in a ranked match, where the
courier then shows up as the plain donkey with only the particles on it.

A courier item lists its models as asset modifiers of type ``courier`` (ground) and
``courier_flying``. The default courier carries the same two kinds, so every model of the pick is
paired with the default's model of the same kind (and the same ``asset``, when it names one).
"""
from typing import Dict, List, Optional, Tuple

from .itemdef import is_modifier_key, looks_like_resource, normalise_path
from .kv3bin import KV3Error, kv3_read, kv3_write, resource_data, resource_replace

MODEL_TYPES = ("courier", "courier_flying")


def models_of(visuals) -> Dict[str, str]:
    """{"type|asset": model path} of a courier item's model modifiers (first one wins)."""
    out: Dict[str, str] = {}
    if not isinstance(visuals, dict):
        return out
    for key, mod in visuals.items():
        if not is_modifier_key(key) or not isinstance(mod, dict):
            continue
        kind = str(mod.get("type", "")).lower()
        path = mod.get("modifier")
        if kind in MODEL_TYPES and looks_like_resource(path):
            out.setdefault(f"{kind}|{str(mod.get('asset') or '').lower()}", normalise_path(path))
    return out


def skin_of(visuals) -> int:
    """The material group a courier item wears (`skin` in its visuals); 0 is the model's own."""
    if not isinstance(visuals, dict):
        return 0
    try:
        return max(0, int(float(str(visuals.get("skin", 0)).strip() or 0)))
    except ValueError:
        return 0


def model_pairs(default_visuals, pick_visuals) -> List[Tuple[str, str]]:
    """(stock path, picked path) for every model of the pick the default courier has a place for."""
    stock = models_of(default_visuals)
    pick = models_of(pick_visuals)
    pairs: List[Tuple[str, str]] = []
    for key, new in pick.items():
        old = stock.get(key)
        if old is None:                                   # the default names no asset: match by kind
            kind = key.split("|", 1)[0]
            old = next((p for k, p in stock.items() if k.split("|", 1)[0] == kind), None)
        if old and old.lower() != new.lower() and (old, new) not in pairs:
            pairs.append((old, new))
    return pairs


def with_default_skin(file: bytes, skin: int) -> Optional[bytes]:
    """The compiled model with material group `skin` moved to the front, which is the group the
    game wears when nothing asks for another. None when the model has no such group."""
    if skin <= 0:
        return file
    try:
        kv = kv3_read(resource_data(file, "DATA", 0))
        groups = kv.root.get("m_materialGroups")
        if groups is None or groups.kind != "array" or skin >= len(groups.items):
            return None
        keys = [k for k, _ in kv.root.members]
        count = len(groups.items)
        groups.items.insert(0, groups.items.pop(skin))
        # kv3_write writes the whole tree anew: the in-place encoder patches values where they
        # stand and would not see the groups change places
        out = resource_replace(file, "DATA", 0, kv3_write(kv))
        # a model is never shipped unless it reads back with the same keys and the same groups
        back = kv3_read(resource_data(out, "DATA", 0))
        again = back.root.get("m_materialGroups")
        if [k for k, _ in back.root.members] != keys or again is None or len(again.items) != count:
            return None
        return out
    except (KV3Error, ValueError, IndexError, KeyError):
        return None
