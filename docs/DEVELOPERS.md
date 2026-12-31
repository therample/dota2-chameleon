# For developers

This page is for people who want to look inside Chameleon, or add something. Normal users do not need it.

## How it works

1. **Read** – `items_game.txt`, hero files and the language files are read from the game's VPK archives.
2. **Choose** – every choice is stored as an override: `hero::<hero>::<slot>`, `gem::<hero>::socket`,
   `cat::<category>::<prefab>`.
3. **Build** – the default slot retains its ID, internal name and owner. Resolve prefabs and the selected style before copying display fields. Simple stock-path swaps use `stock_display`. Complex items retain their effects in repeated `asset_modifier` blocks.
4. **Write** – stage and validate one `pak01_dir.vpk` in the mod folder. Include `scripts/items/items_game.txt` only if definitions change. File-only overrides can omit it. See [build checks and resource limits](ARCHITECTURE.md#building-and-restoring-a-mod).
5. **Register** – add a marked search path in `gameinfo_branchspecific.gi`. The legacy integrity-file option defaults to off for new profiles. Restore removes managed files, leaves unrelated files alone and clears the active selection.

Effects and units without a default item: by default a **base item is created in the equipped slot** (this is what shows in the Dota
loadout and what worked for emblems and map effects). Setting `effect_mode`: `slot` (default), `hero` (attach the effect to the main
default item of every hero – works with other players but can look attached) or `both`. Map units (Roshan, ancients, tormentors, statues)
get an extra base item. `default_mode`: `auto`, `replace`, `create`.

Personas are chosen in their own slot (`persona_selector`); when a hero has no persona default, one is created for that hero only.
Every persona also brings its own part slots (`weapon_persona_1`, `head_persona_1` ... - one per swappable part,
each holding that part's DEFAULT item, e.g. Pudge's `Pudge Persona Weapon` #696). While a persona is on, a pick for a
base slot is redirected onto that slot's persona default part - the persona model does not render the hero's base slots.
The persona's number (1, 2 ...) comes from its selector's `"type" "persona"` asset modifier, so a second persona uses its
own `_persona_2` slots.
Music packs are recognised by the folders under `soundevents/music` that exist in the game files (`SkinDatabase.music_ids`).

## Files

| Path | Responsibility |
|---|---|
| `run.py` | entry point |
| `chameleon/common.py` | constants, paths, logging, default settings |
| `chameleon/qt.py` | shared Qt imports for the window and bridge |
| `chameleon/vpk_io.py` | VPK reader / writer |
| `chameleon/kv.py` | KeyValues parser that keeps repeated keys |
| `chameleon/itemdef.py` | prefab merge, style flatten, override building, default discovery |
| `chameleon/slots.py` | a hero's real slots |
| `chameleon/database.py` | items, heroes (`#base` files), names, category rules, gems |
| `chameleon/deps.py`, `kv3bin.py` | Resource blocks, KV3 and external references |
| `chameleon/selection.py`, `catalog.py` | selection migration and catalog visibility |
| `chameleon/applier.py` | builds the mod (`commit` / `restore`), progress stages, report |
| `chameleon/extras.py` | river, Qt still images, optional FFmpeg video conversion |
| `chameleon/gameinfo.py`, `cursors.py` | registration, cleanup and cursor backups |
| `chameleon/vtex.py`, `iconsrc.py`, `icons.py` | texture decoder, icon lookup, icon manager |
| `chameleon/bridge.py`, `window.py` | Qt ⇄ page bridge, window |
| `chameleon/jobs.py`, `cleanup.py` | cancellable previews, cache size and maintenance |
| `chameleon/rpc.py` | optional Discord worker and IPC event loop |
| `chameleon/ui/` | HTML shell, page scripts, translations, styles and bundled fonts |
| `chameleon/diagnose.py` | command line inspector |

## Building the Windows executable

Follow [BuildCommand.txt](BuildCommand.txt) in a fresh Windows x64 environment. [Chameleon.spec](../Chameleon.spec) reads `version`, checks `pyproject.toml` and `APP_VERSION`, writes PE metadata, includes the window icon, local UI, bundled fonts and notices, and builds a single windowed EXE without UPX. A Qt hook keeps native dependencies without collecting the QML tools. See [third-party notices](../THIRD_PARTY.md).

Before publishing, run [the tests](../CONTRIBUTING.md) and open a copy of the EXE outside the source tree. Use an isolated profile and a disposable game folder for changes. Verify settings after restarting, read the generated archive independently and compare restored game files with their originals. The updater compares the embedded version with the root `version` on GitHub main and offers the latest release page.

## Inspecting a local installation

With the virtual environment active and `$env:CHAMELEON_TEST_DOTA` pointing at the installation root, run

```powershell
python -m chameleon.diagnose "$env:CHAMELEON_TEST_DOTA" --audit
python -m chameleon.diagnose "$env:CHAMELEON_TEST_DOTA" --categories
python -m chameleon.diagnose "$env:CHAMELEON_TEST_DOTA" --find music
python -m chameleon.diagnose "$env:CHAMELEON_TEST_DOTA" --icons 350
```

`--icons` writes `icon_report.txt` in the working directory. Counts vary by game build. Before filing an issue, redact local paths and send only relevant rows, item IDs, category and expected behavior.
