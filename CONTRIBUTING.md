# Contributing to Chameleon

Start with [the architecture](docs/ARCHITECTURE.md) and [the build instructions](docs/BuildCommand.txt). The release uses Windows x64, CPython 3.15.2 and the pinned wheels in `requirements-build.txt`. Run PowerShell from the project root.

```powershell
py -3.15 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements-build.txt
& $python -m pip install vpk==1.4.0 mypy ruff
& $python -m pip check
& $python -m unittest discover -s tests -v
& $python -m mypy --ignore-missing-imports chameleon run.py
& $python -m ruff check --select E9,F63,F7,F82,B012,B014,B015,B018,B023 chameleon tests build_hooks run.py
```

Run `& $python run.py` for the desktop app. It can detect the installed game and restore an active mod on exit. Use a disposable installation and profile for tests that change game files. Setting `CHAMELEON_HOME` isolates the profile only.

## Optional tests

Set `$env:CHAMELEON_TEST_DOTA` to the Dota 2 root containing `game`. The game tests use temporary profiles and read local archives. Set `$env:CHAMELEON_TEST_UI = '1'` as well for Qt WebEngine interaction tests. Set `$env:CHAMELEON_TEST_FONTS = '1'` for a live Google Fonts check. Repeat the unittest command, then review the skip count. Node.js is useful for `node --check` on each JS file. It is not required by the app.

## Changes

- Reproduce a catalog issue with [the inspector](docs/DEVELOPERS.md). Keep missing artwork separate from missing items. Add tests for overlap and saved selections.
- Keep parsing and VPK work independent of the window. Register new interface modules in `chameleon/ui/index.html` and update both language tables in `strings.js`.
- Follow the 24-unit Lucide grid, 1.75 stroke and round caps for controls. Keep the game artwork and license notices.
- Include test results, limitations and a screenshot for visible changes. Keep profiles, logs, game archives, credentials and build outputs out of Git.
