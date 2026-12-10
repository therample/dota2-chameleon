#!/usr/bin/env python3
"""Entry point:  python run.py"""
import os

# Set BEFORE any Qt import so the flag is guaranteed to reach Chromium's render process:
# native window-occlusion tracking repaints the whole frameless view from black in a loop
# on some Windows systems. Details in chameleon/window.py.
_parts = [p for p in os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").split() if p]
if not any("CalculateNativeWinOcclusion" in p for p in _parts):
    _merged = False
    for _i, _p in enumerate(_parts):
        if _p.startswith("--disable-features="):
            _parts[_i] = _p + ",CalculateNativeWinOcclusion"
            _merged = True
            break
    if not _merged:
        _parts.append("--disable-features=CalculateNativeWinOcclusion")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(_parts)

from chameleon.window import main

if __name__ == "__main__":
    main()
