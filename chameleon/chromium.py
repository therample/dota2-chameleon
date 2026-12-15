"""Chromium switches that must be in place before QtWebEngine starts its render process.

Imported before any Qt module (run.py) and again by window.py for the case it is imported first.
No Qt import here.
"""
import os

# CalculateNativeWinOcclusion keeps re-deciding that a frameless window is hidden or shown again
# and every decision repaints the whole page from black: the full-screen flicker on Windows.
# The two backgrounding switches stop the renderer from pausing painting in the same situations.
_DISABLED_FEATURES = ("CalculateNativeWinOcclusion",)
_SWITCHES = ("--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding")


def configure() -> None:
    parts = [p for p in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split() if p]
    for i, p in enumerate(parts):
        if p.startswith("--disable-features="):
            have = p.split("=", 1)[1].split(",")
            parts[i] = "--disable-features=" + ",".join(have + [f for f in _DISABLED_FEATURES if f not in have])
            break
    else:
        parts.append("--disable-features=" + ",".join(_DISABLED_FEATURES))
    parts += [s for s in _SWITCHES if s not in parts]
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(parts)
