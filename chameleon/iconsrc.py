"""Qt-free icon lookup inside the game's VPKs (so it can be unit-tested)."""
import re
from typing import Tuple, Dict, List, Optional

from .vtex import decode_vtex_c

_STRIP_PREFIXES = ("s2r://", "panorama://", "file://")

_EXACT_ONLY = {
    "econ/items/wards/dark_carnival_ward/dark_carnival_ward",
    "econ/items/pudge_cute/pudgette_arms/pudgette_arms",
    "econ/items/phantom_assassin/armor_reprisal_weapon/armor_reprisal_weapon",
}


def missing_item_art(path, readers):
    """Recheck the real path on every game update, never substitute another item."""
    return (_clean(path) in _EXACT_ONLY and
            not any(c in reader.files for c in candidates_from_inventory_path(path) for reader in readers))


def attribute_icons(readers):
    """The four 45px textures used in the Dota hero picker."""
    source = IconSource(readers)
    icons = {}
    for key, name in (("str", "strength"), ("agi", "agility"), ("int", "intelligence"), ("uni", "all")):
        path = f"panorama/images/primary_attribute_icons/primary_attribute_icon_{name}_psd.vtex_c"
        image = source._decode(path)
        if not looks_like_stub(image):
            icons[key] = image
    return icons


def _clean(path: str) -> str:
    p = (path or "").replace("\\", "/").strip().lower()
    for pre in _STRIP_PREFIXES:
        if p.startswith(pre):
            p = p[len(pre):]
    p = p.lstrip("/")
    if p.startswith("panorama/images/"):
        p = p[len("panorama/images/"):]
    elif p.startswith("images/"):
        p = p[len("images/"):]
    for suf in ("_png.vtex_c", "_jpg.vtex_c", ".vtex_c", "_png.png", "_jpg.jpg", ".png", ".jpg", ".vtex", "_png", "_jpg"):
        if p.endswith(suf):
            p = p[:-len(suf)]
            break
    return p


def _name_variants(base: str) -> List[str]:
    """The spellings of an icon's path that are worth a try (d2mm's picture_at): the path as the
    table names it, without a trailing digit (Valve renamed pictures and left the table pointing
    at the old spelling), and under the item folder's own name (a folder that holds one picture
    named after itself)."""
    out = [base]
    if base[-1].isdigit():
        out.append(base[:-1])
    dir_, _, _stem = base.rpartition("/")
    if dir_:
        folder = dir_.rsplit("/", 1)[-1]
        if folder:
            out.append(f"{dir_}/{folder}")
    return list(dict.fromkeys(out))


def candidates_from_inventory_path(icon_path: str) -> List[str]:
    """
    items_game's `image_inventory` is "econ/items/ursa/x/x" - NO extension. In the VPK the file is
    panorama/images/econ/items/ursa/x/x_png.vtex_c  (this is the lookup the old code never tried).
    A name ending in a digit is also tried without it, and the folder's own name too (d2mm's
    picture_at). Newer icons live under econ/items_v2/ with the same spelling, so every variant
    is tried there as well - only after the folders the table itself names.
    """
    base = _clean(icon_path)
    if not base:
        return []
    out: List[str] = []
    for b in _name_variants(base):
        for suffix in ("_png", "_jpg", ""):
            out.append(f"panorama/images/{b}{suffix}.vtex_c")
    if base.startswith("econ/items/"):
        for b in _name_variants("econ/items_v2/" + base[len("econ/items/"):]):
            for suffix in ("_png", ""):
                out.append(f"panorama/images/{b}{suffix}.vtex_c")
    return list(dict.fromkeys(out))


def hero_candidates(short_name: str, portrait: bool = False) -> List[str]:
    sn = short_name.lower()
    if portrait:
        # Keep lookup strict to the selection folder: never return a square icon.
        return [
            f"panorama/images/heroes/selection/npc_dota_hero_{sn}_png.vtex_c",
            f"panorama/images/heroes/selection/{sn}_png.vtex_c",
            f"panorama/images/heroes/selection/npc_dota_hero_{sn}_jpg.vtex_c",
            f"panorama/images/heroes/selection/{sn}_jpg.vtex_c",
        ]
    return [f"panorama/images/heroes/{sn}_png.vtex_c", f"panorama/images/heroes/npc_dota_hero_{sn}_png.vtex_c",
            f"panorama/images/heroes/selection/npc_dota_hero_{sn}_png.vtex_c", f"panorama/images/heroes/icons/{sn}_png.vtex_c",
            f"panorama/images/heroes/crops/{sn}_png.vtex_c"]


def looks_like_stub(png: Optional[bytes]) -> bool:
    """A picture that is no picture: empty, a few bytes, or a tiny image (a 1x1 placeholder, a 16x16 fallback)."""
    if not png or len(png) < 120:
        return True
    if png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) >= 24:
        w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
        return w < 24 or h < 24
    return False


def choose_icon_path(raw: dict, mode: str, fallback: str = "") -> str:
    """
    Which of the item's image fields is used as its icon.
      inventory (default): `image_inventory` ONLY - the item's own icon. Never falls back to a preview picture.
      auto:                image_inventory, then the other fields (can show a hero preview when there is no own icon).
      preview:             the big preview pictures first (hero wearing the item), then the own icon.
    """
    raw = raw or {}
    inv = str(raw.get("image_inventory") or "")
    preview = str(raw.get("image_large") or raw.get("image_store") or raw.get("image_inventory_wide")
                  or raw.get("image_browser") or "")
    others = str(raw.get("image_browser") or raw.get("icon") or raw.get("image_inventory_wide")
                 or raw.get("image_large") or raw.get("image_store") or "")
    if mode == "inventory":
        return inv
    if mode == "preview":
        return preview or inv
    return inv or others or fallback


class IconSource:
    def __init__(self, readers):
        self.readers = readers
        self._by_basename: Optional[Dict[str, List[Tuple[str, str]]]] = None

    def _find(self, path: str):
        for r in self.readers:
            if path in r.files:
                return r
        return None

    def _folder_index(self) -> Dict[str, List[Tuple[str, str]]]:
        """folder -> [(file stem without _png/_jpg, full path)] for every picture in the game files."""
        if self._by_basename is None:
            idx: Dict[str, List[Tuple[str, str]]] = {}
            stems: Dict[str, List[str]] = {}
            for r in self.readers:
                for p in r.files:
                    if p.startswith("panorama/images/") and p.endswith(".vtex_c"):
                        folder, _, name = p[:-len(".vtex_c")].rpartition("/")
                        for suf in ("_png", "_jpg"):
                            if name.endswith(suf):
                                name = name[:-len(suf)]
                        idx.setdefault(folder, []).append((name, p))
                        if folder.startswith("panorama/images/econ/"):
                            stems.setdefault(name, []).append(p)
            self._by_basename = idx
            self._by_stem = {k: v[0] for k, v in stems.items() if len(v) == 1}
        return self._by_basename

    def _stem_pick(self, base: str) -> Optional[str]:
        """Last resort: the file name alone, but only when exactly one picture in all of econ/ has it (never a guess between two)."""
        self._folder_index()
        stem = base.rsplit("/", 1)[-1].lower()
        for suf in ("_png", "_jpg"):
            if stem.endswith(suf):
                stem = stem[:-len(suf)]
        return (getattr(self, "_by_stem", None) or {}).get(stem) if len(stem) >= 12 else None

    def explain(self, icon_path: str) -> dict:
        """What happens for one item: the paths tried, which of them exist, the one used and whether it decodes (for the icon check)."""
        base = _clean(icon_path)
        tried = candidates_from_inventory_path(icon_path)
        found = [c for c in tried if any(c in r.files for r in self.readers)]
        out = {"icon_path": base, "tried": tried, "exist": found, "used": "", "how": "", "decodes": False}
        for how, pick in self._paths(found, base):
            out["used"], out["how"] = pick, how
            out["decodes"] = not looks_like_stub(self._decode(pick))
            if out["decodes"]:
                break
        return out

    def _same_folder_pick(self, base: str) -> Optional[str]:
        """
        The listed icon name can be old or slightly different from the real file (renamed files are common). Items live in their
        own folder, so look INSIDE that exact folder: the only picture there, or the closest name. Pictures from other
        folders are never used (that is what showed strange icons).
        """
        folder, _, stem = ("panorama/images/" + base).rpartition("/")
        files = self._folder_index().get(folder)
        if not files:
            return None
        if len(files) == 1:
            return files[0][1]
        import difflib
        best, score = None, 0.0
        for name, path in files:
            r = difflib.SequenceMatcher(None, stem, name).ratio() + (0.15 if "icon" in name else 0.0)
            if r > score:
                best, score = path, r
        return best if score >= 0.62 else None

    def _decode(self, path: str) -> Optional[bytes]:
        r = self._find(path)
        if r is None:
            return None
        raw = r.extract_to_bytes(path)
        if not raw:
            return None
        if raw[:4] == b"\x89PNG":
            return raw
        return decode_vtex_c(raw)

    def _paths(self, candidates, folder_base):
        for c in candidates:
            yield "exact", c
        if "/" not in folder_base or folder_base in _EXACT_ONLY:
            return
        folders = [folder_base]
        if folder_base.startswith("econ/items/"):        # the newer copy of the same folder
            folders.append("econ/items_v2/" + folder_base[len("econ/items/"):])
        for base in folders:
            hit = self._same_folder_pick(base)
            if hit:
                yield "same folder", hit
        hit = self._stem_pick(folder_base)
        if hit:
            yield "same file name", hit

    def load(self, candidates: List[str], folder_base: str = "") -> Optional[bytes]:
        for _, path in self._paths(candidates, folder_base):
            png = self._decode(path)
            if not looks_like_stub(png):
                return png
        return None

    def item_icon(self, icon_path: str, item_short: str = "", reject_cast: bool = False) -> Optional[bytes]:
        base = _clean(icon_path)
        return self.load(candidates_from_inventory_path(icon_path), base)

    def hero_icon(self, short_name: str, reject_cast: bool = True) -> Optional[bytes]:
        # Default compact hero image.
        return self.load(hero_candidates(short_name))

    def hero_portrait_icon(self, short_name: str) -> Optional[bytes]:
        # Tall selection portrait, extracted from the same mounted game VPKs.
        return self.load(hero_candidates(short_name, portrait=True))
