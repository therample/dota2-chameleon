#!/usr/bin/env python3
"""
Chameleon — Dota 2 Skin Changer & Customizer
"""

import os, sys, json, re, struct, zlib, shutil, time, copy, random, math, threading, subprocess, ctypes, fnmatch, base64, webbrowser
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any, Set
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
import logging

requests: Any
try:
    import requests
except ImportError:  # only needed for CDN icon download
    requests = None


if sys.platform == "win32":
    import winreg, ctypes.wintypes
    # pythonw and windowed builds have no attached console.
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")

APP_NAME = "Chameleon"
APP_VERSION = "16.2.0"
# The layout of chameleon_data.json / the rules that fill it. Bumped when the same app version
# would otherwise keep serving items parsed by an older rule set (arcana flags, kinetic offering,
# slot maps ...): a mismatch forces one clean re-parse on the next start.
CACHE_FORMAT = "16.2.0-catalog-7"

CONFIG_DIR = Path(os.environ.get("CHAMELEON_HOME") or (Path.home() / ".chameleon"))
CONFIG_FILE = CONFIG_DIR / "config.json"
PRESETS_DIR = CONFIG_DIR / "presets"
BACKUP_DIR = CONFIG_DIR / "backups"
CACHE_DIR = CONFIG_DIR / "cache"
LOG_FILE = CONFIG_DIR / "chameleon.log"
DATA_DIR = CONFIG_DIR / "data"
ICONS_DIR = DATA_DIR / "icons"
DATA_FILE = DATA_DIR / "chameleon_data.json"
MOD_FOLDER_NAME = "chameleon_tool"

for d in [CONFIG_DIR, PRESETS_DIR, BACKUP_DIR, CACHE_DIR, DATA_DIR, ICONS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

TELEPORT_CATEGORIES = ("teleport_effects", "team_teleports")

DEFAULT_CONFIG = {
    "dota_path": "", "steam_path": "", "language": "en", "item_language": "english",
    "auto_restore_on_exit": True, "pack_resources": True, "pack_mode": "minimal",
    "patch_hero_model": True, "patch_signatures": False, "stock_models": True,
    "particle_swap": "hero", "default_mode": "auto", "effect_mode": "slot",
    "icon_field": "inventory", "icon_source": "cdn", "show_rarity_colors": False,
    "bg_blur": 0, "bg_dim": 10, "check_updates": True, "apply_count": 0, "star_hidden": False, "icon_item_source": "game",  "ui_density": "m", "discord_rpc": True,
    "launch_parameters": "-novid", "launch_preset": "Default", "launch_presets": [], "favorites": [],
    "auto_reapply": True, "software_rendering": False, "teleport_tab": TELEPORT_CATEGORIES[0],
}
# keys that are written at run time and must survive a save
RUNTIME_KEYS = {"applied_sig", "last_state"}
CHOICES = {
    "language": ("en", "ru"), "pack_mode": ("minimal", "full"),
    "default_mode": ("auto", "create", "replace"), "effect_mode": ("slot", "hero", "both"),
    "particle_swap": ("hero", "all", "off"), "icon_field": ("inventory", "auto", "preview"),
    "icon_source": ("game", "auto", "cdn"), "icon_item_source": ("game", "auto", "web"),
    "ui_density": ("s", "m", "l"), "teleport_tab": TELEPORT_CATEGORIES,
}
SWITCHES = {key for key, default in DEFAULT_CONFIG.items() if isinstance(default, bool)} - {"star_hidden"}



def clean_config(cfg: dict) -> dict:
    """Keep supported settings and upgrade older profiles without losing their last selection."""
    allowed = set(DEFAULT_CONFIG) | RUNTIME_KEYS
    out = {k: v for k, v in cfg.items() if k in allowed} if isinstance(cfg, dict) else {}
    for key, value in list(out.items()):
        default = DEFAULT_CONFIG.get(key, {} if key == "last_state" else "")
        if type(value) is not type(default) or (key in CHOICES and value not in CHOICES[key]):
            del out[key]
    for key, limit in (("bg_blur", 30), ("bg_dim", 90), ("apply_count", 2**31 - 1)):
        if key in out:
            out[key] = max(0, min(limit, out[key]))
    if "launch_presets" in out:
        out["launch_presets"] = [
            {"name": p["name"], "params": p["params"]} for p in out["launch_presets"]
            if isinstance(p, dict) and isinstance(p.get("name"), str)
            and p["name"].strip() and isinstance(p.get("params"), str)
        ]
    if "favorites" in out:
        out["favorites"] = list(dict.fromkeys(n for n in out["favorites"] if isinstance(n, str) and n))
    if "item_language" in out and not re.fullmatch(r"[a-z_]{3,20}", str(out["item_language"])):
        out.pop("item_language")
    if out.get("teleport_tab") not in TELEPORT_CATEGORIES:
        # Older profiles had no subtab. Prefer the one containing the last saved pick.
        state = out.get("last_state")
        picks = state.get("overrides") if isinstance(state, dict) else None
        out["teleport_tab"] = TELEPORT_CATEGORIES[0]
        if isinstance(picks, dict):
            for key in reversed(picks):
                parts = str(key).split("::")
                if len(parts) >= 2 and parts[0] == "cat" and parts[1] in TELEPORT_CATEGORIES:
                    out["teleport_tab"] = parts[1]
                    break
    return out

RIVER_COLORS = {
    "default": "", "blue": "0.2 0.4 0.8", "red": "0.8 0.2 0.2", "green": "0.2 0.8 0.3",
    "purple": "0.6 0.2 0.8", "orange": "0.9 0.5 0.1", "white": "0.9 0.9 0.9",
    "black": "0.05 0.05 0.05", "gold": "0.8 0.7 0.2", "cyan": "0.1 0.8 0.9",
    "pink": "0.9 0.4 0.7", "crimson": "0.7 0.1 0.2", "teal": "0.1 0.6 0.5",
    "magenta": "0.8 0.1 0.8", "toxic_green": "0.3 0.9 0.1", "blood_red": "0.6 0.05 0.05",
    "ice_blue": "0.5 0.8 0.9", "lava_orange": "0.9 0.3 0.0"
}

CDN_BASE = "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/"

_handlers: list[logging.Handler] = [logging.FileHandler(str(LOG_FILE), encoding="utf-8")]
if sys.stderr is not None:
    _handlers.append(logging.StreamHandler())
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", handlers=_handlers)
log = logging.getLogger(APP_NAME)

