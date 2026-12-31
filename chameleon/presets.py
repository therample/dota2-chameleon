import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from .common import PRESETS_DIR, log
# ==============================================================================
# PRESET MANAGER
# ==============================================================================

def preset_name(name) -> str:
    """A preset name goes into a FILE NAME - path separators, "..", drives and the
    characters Windows forbids must never reach it (a name like `../../x` used to write
    outside the presets folder, and `a:b` failed to save at all)."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    s = s[:80].rstrip(" .")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", s.partition(".")[0], re.IGNORECASE):
        return ""
    return s


class PresetManager:
    def __init__(self):
        PRESETS_DIR.mkdir(parents=True, exist_ok=True)

    def save_preset(self, name, overrides, settings=None, river_color="", background=None, gem_colors=None):
        requested = name
        name = preset_name(name)
        if not name or (requested != name and (PRESETS_DIR / f"{name}.json").exists()):
            return False
        preset = {"name": name, "version": 2, "overrides": overrides, "settings": settings or {}, "river_color": river_color,
                  "background": background or {}, "gem_colors": gem_colors or {}, "created": datetime.now().isoformat()}
        # A failed write must not damage the last saved copy.
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=PRESETS_DIR, delete=False) as out:
                temp = Path(out.name)
                json.dump(preset, out, indent=2, ensure_ascii=False)
            os.replace(temp, PRESETS_DIR / f"{name}.json")
            return True
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Could not save preset %s: %s", name, exc)
            return False
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    @staticmethod
    def _existing(name):
        # An imported file may legitimately contain two spaces or a longer name.
        # Never turn the requested file into a different, sanitized neighbour.
        if (not isinstance(name, str) or not name or name in (".", "..")
                or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)):
            return None
        p = PRESETS_DIR / f"{name}.json"
        try:
            if p.is_file() and not p.is_symlink() and p.resolve().parent == PRESETS_DIR.resolve():
                return p
        except (OSError, ValueError, RuntimeError):
            pass
        return None

    def load_preset(self, name):
        p = self._existing(name)
        if p is None:
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, RecursionError) as exc:
            log.warning("Could not read preset %s: %s", name, exc)
            return None
        return data if isinstance(data, dict) else None

    def list_presets(self):
        return sorted((p.stem for p in PRESETS_DIR.glob("*.json") if p.is_file() and not p.is_symlink()),
                      key=str.casefold)

    def delete_preset(self, name):
        p = self._existing(name)
        if p is None:
            return False
        try:
            p.unlink()
            return True
        except OSError as exc:
            log.warning("Could not remove preset %s: %s", name, exc)
            return False

