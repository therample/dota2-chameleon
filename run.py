#!/usr/bin/env python3
"""Entry point:  python run.py"""
from chameleon import chromium

chromium.configure()          # before any Qt import: the switches have to reach the render process

from chameleon.window import main  # noqa: E402

if __name__ == "__main__":
    main()
