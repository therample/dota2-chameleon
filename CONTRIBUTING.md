# Contributing

Thanks for helping! The project is small on purpose: a Qt window + one HTML file, a pure-Python core that is testable
without Dota 2 and without Qt.

## Setup
```bash
pip install -r requirements.txt
python run.py
```

## Ground rules
1. **Don't guess game data.** If a category or slot name is unknown, make it visible (build report,
   `diagnose --categories`) instead of inventing a path.
2. **Keep the core Qt-free.** Only `qt.py`, `icons.py`, `bridge.py`, `window.py` import PySide6.
3. **UI changes** go in `chameleon/ui/index.html` (single file).
4. One icon family: 24px grid, 1.75 stroke, round caps. No filled/mixed styles.
5. Check a change against a real `items_game.txt` (`python -m chameleon.diagnose --categories`) before sending it.

## Adding a catalog category
Add a rule in `database.py::CATEGORY_RULES` (and the id to `CATEGORY_GROUPS`), a translation in `index.html`
(`TR.en` / `TR.ru`, key = category id).
