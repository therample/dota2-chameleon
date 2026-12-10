# For developers

This page is for people who want to look inside Chameleon, run the tests or add something. Normal users do not need it.

## How it works

1. **Read** – `items_game.txt`, hero files and the language files are read from the game's VPK archives.
2. **Choose** – every choice is stored as an override: `hero::<hero>::<slot>`, `taunt::<hero>`, `gem::<hero>::socket`,
   `cat::<category>::<prefab>`.
3. **Build** – the game equips *default* items, so a default item keeps its identity (id, name, slot, hero) and takes everything
   else from the chosen item. Effects live in repeated `asset_modifier` blocks (the parser keeps every one). Style and
   ability-slot gating keys are flattened so the effects work on the default item.
4. **Write** – one `pak01_dir.vpk` in the mod folder (`items_game.txt`, hero files, replaced particles / river / menu files).
5. **Register** – the folder is added to `gameinfo_branchspecific.gi`; one line is added to `dota.signatures` (switch in Settings).
   Restore removes both and the folder.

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
Music packs are recognised by the folders under `soundevents/music` that exist in the game files (`Database.music_ids`).

## Files

| Path | Responsibility |
|---|---|
| `run.py` | entry point |
| `chameleon/common.py` | constants, paths, logging, default settings |
| `chameleon/qt.py` | the only PySide6 import of the core (the core runs without Qt) |
| `chameleon/vpk_io.py` | VPK reader / writer |
| `chameleon/kv.py` | KeyValues parser that keeps repeated keys |
| `chameleon/itemdef.py` | prefab merge, style flatten, override building, default discovery |
| `chameleon/slots.py` | a hero's real slots |
| `chameleon/database.py` | items, heroes (`#base` files), names, category rules, gems |
| `chameleon/deps.py` | follows references of compiled resources |
| `chameleon/applier.py` | builds the mod (`commit` / `restore`), progress stages, report |
| `chameleon/extras.py` | river, menu background (ffmpeg) |
| `chameleon/gameinfo.py`, `signatures.py` | reversible registration |
| `chameleon/vtex.py`, `iconsrc.py`, `icons.py` | texture decoder, icon lookup, icon manager |
| `chameleon/bridge.py`, `window.py` | Qt ⇄ page bridge, window |
| `chameleon/ui/index.html` | the whole interface |
| `chameleon/diagnose.py` | command line inspector |
| `tests/` | tests on a synthetic Dota install, plus the real page in jsdom |

## Tests

```
pip install -r requirements.txt
cd tests/ui && npm install && cd ../..
python -W ignore -m unittest discover -s tests -v
```

No Dota 2 install is needed: the tests build a small fake one. The UI test loads the real `index.html` in jsdom against data
from the real Python bridge.

## Building the Windows executable

The release `Chameleon.exe` is a standard PyInstaller one-file build - no UPX, no third-party
packers (see [ANTIVIRUS_notice_en.md](../ANTIVIRUS_notice_en.md) for what that means):

```
pyinstaller --clean --noconfirm --onefile --console --hide-console hide-early --noupx --icon=changer.ico --name=Chameleon --add-data "chameleon\ui;chameleon\ui" run.py
```

Put the version in `--name` (for example `Chameleon16.0.8`) when shipping a build; the
`version` file in the repository root is what the update check reads.

## Inspecting your own game

```
python -m chameleon.diagnose "<dota path>" "<item name>"      # what the data holds for an item (+ icon format)
python -m chameleon.diagnose "<dota path>" --categories       # which prefab / slot names go to which category
python -m chameleon.diagnose "<dota path>" --find music       # every item that mentions a word, and what became of it
```

If a category looks empty, send the output of `--categories` (lines marked `UNMAPPED`) or `--find <word>` in an issue: the real
names are exactly what a new rule needs.

## What is checked and what is not

Checked by tests: parsing and writing of repeated keys, every modifier reaching the pack, slots of heroes with many extra slots,
`#base` hero files, VPK files read back by the reference `vpk` library, the texture decoder (288 real compiled textures and a
Pillow cross-check), fonts renamed to the target family, ffmpeg conversion of videos and pictures, the signature line, the real
page in jsdom.

Not checked (needs a real Dota 2): how every category looks in game, announcer and music sound, online matchmaking with the
signature line, Roshan / ancient / tormentor models.


## Implementation notes
- One install method: own folder + `gameinfo_branchspecific.gi` + one `dota.signatures` line (`gameinfo.py`, `signatures.py`).
- `panorama.py`: `build(path, text)` writes classic `REDI`+`DATA` containers from recorded templates (only the 4-byte CRC at offset 104 depends on the text);
  the tests compare `menu_files()` byte for byte with a reference writer. Menu background = last-match dashboard background with the scene hidden,
  our `MoviePanel` (blur through `blur: gaussian(n)`) and a dim panel; video at `d2chameleon/menu_background.webm`.
- Stock paths (`stock_models`): simple items (a plain model) are written under the stock model path; "complex" items (effects, animations, attachments,
  body groups) keep all their data (`SkinApplier._is_complex`). If nothing else changes, `items_game` is not written.
- `SkinApplier.disabled`: override keys that are left out of the build; `_drop_overlaps` removes older picks that hit the same default item.
- `webicons.py` builds the web ask plan for an item's picture (the wiki's own file under every spelling, then the wiki
  article's lead picture through the MediaWiki API, then the Steam market's art) and keeps the disk memory of hits and
  misses. The fetching itself is `icons.py`'s `_WebFetch` on Qt's `QNetworkAccessManager` - the wiki's Cloudflare
  403-blocks python-requests, Qt passes (the hero portraits have always come through it); one ask at a time, spaced out,
  a miss remembered for a week.
- `rpc.py` (Discord status), `updater.py` (`version` file vs GitHub), `preview.py` (audio from `.vsnd_c`).
