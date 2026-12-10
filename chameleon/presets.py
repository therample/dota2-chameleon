from .common import *
# ==============================================================================
# PRESET MANAGER
# ==============================================================================

def _safe_name(name) -> str:
    """A preset name goes into a FILE NAME - path separators, "..", drives and the
    characters Windows forbids must never reach it (a name like `../../x` used to write
    outside the presets folder, and `a:b` failed to save at all)."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:80]

class PresetManager:
    def __init__(self):
        PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    def save_preset(self, name, overrides, settings=None, river_color="", background=None, gem_colors=None):
        name = _safe_name(name)
        if not name:
            return False
        preset = {"name": name, "version": 2, "overrides": overrides, "settings": settings or {}, "river_color": river_color,
                  "background": background or {}, "gem_colors": gem_colors or {}, "created": datetime.now().isoformat()}
        (PRESETS_DIR / f"{name}.json").write_text(json.dumps(preset, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    def load_preset(self, name):
        p = PRESETS_DIR / f"{_safe_name(name)}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    def list_presets(self):
        return [p.stem for p in PRESETS_DIR.glob("*.json")]
    def delete_preset(self, name):
        p = PRESETS_DIR / f"{_safe_name(name)}.json"
        if p.exists(): p.unlink(); return True
        return False

