"""Chromium switches that must be in place before QtWebEngine starts its render process.

Imported before any Qt module (run.py) and again by window.py for the case it is imported first.
No Qt import here.
"""
import base64
import json
import logging
import os
import re
from pathlib import Path

# CalculateNativeWinOcclusion keeps re-deciding that a frameless window is hidden or shown again
# and every decision repaints the whole page from black: the full-screen flicker on Windows.
# The two backgrounding switches stop the renderer from pausing painting in the same situations.
_DISABLED_FEATURES = ("CalculateNativeWinOcclusion",)
_SWITCHES = ("--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding")
_INCLUDE = re.compile(r"<!--\s*include:\s*([\w-]+(?:\.[\w-]+)*\.(?:css|js))\s*-->")


def _read_interface(ui: Path) -> str:
    """Only expand direct CSS and JS siblings of index.html in one pass."""
    html = (ui / "index.html").read_text(encoding="utf-8")
    return _INCLUDE.sub(lambda match: (ui / match[1]).read_text(encoding="utf-8"), html)


def interface_html(*, font_cache: Path | None = None) -> str:
    """Keep the qrc origin for WebChannel and stored preferences. No network access by default."""
    ui = Path(__file__).parent / "ui"
    html = _read_interface(ui)
    for family in ("Manrope", "Unbounded"):
        path = f"fonts/{family}.woff2"
        try:
            encoded = base64.b64encode((ui / path).read_bytes()).decode("ascii")
        except OSError as exc:
            logging.getLogger("Chameleon").warning("Cannot load %s: %s", path, exc)
            continue
        html = html.replace(f'url("{path}")', f'url("data:font/woff2;base64,{encoded}")')
    if font_cache is not None:
        from .webfonts import session_styles
        styles = session_styles(font_cache)
        if styles:
            html = html.replace("</style>", f"\n{styles}\n</style>", 1)
    return html


def configure() -> None:
    # Texture conversion uses element-wise NumPy operations, never threaded BLAS.
    # Respect an explicit tuning choice, including when launched from a development shell.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    parts = [p for p in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split() if p]
    for i, p in enumerate(parts):
        if p.startswith("--disable-features="):
            have = p.split("=", 1)[1].split(",")
            parts[i] = "--disable-features=" + ",".join(have + [f for f in _DISABLED_FEATURES if f not in have])
            break
    else:
        parts.append("--disable-features=" + ",".join(_DISABLED_FEATURES))
    parts += [s for s in _SWITCHES if s not in parts]
    profile = Path(os.environ.get("CHAMELEON_HOME") or (Path.home() / ".chameleon"))
    try:
        settings = json.loads((profile / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    if isinstance(settings, dict) and settings.get("software_rendering") is True and "--disable-gpu" not in parts:
        parts.append("--disable-gpu")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(parts)
