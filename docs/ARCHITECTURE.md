# Architecture

```
Game VPKs ──► database.py ──► picks (active_overrides) ──► applier.py ──► pak01_dir.vpk ──► gameinfo (managed block)
              (items, slots,    hero::<hero>::<slot>        itemdef.py     scripts/items/items_game.txt
               categories)      gem::<hero>::socket         extras.py      + replaced resources
                                cat::<category>::<prefab>
                                kinetic::<hero>::<gem>
```

* **kv.py** keeps repeated keys (`"asset_modifier"` appears many times in `visuals`). A plain dict would keep only the last.
* **itemdef.py** is pure logic: prefab resolution, style flattening, `build_override`, default discovery
  (`find_default_ids`: slot → prefab → `(type, asset)` signature), particle swaps scoped per hero.
* **slots.py** – a hero's loadout is the union of its default-item slots and the real cosmetic slots of its items.
* **catalog.py** identifies internal components, aliases and valid owners. The database keeps raw definitions separate from the [visible catalog](CATEGORIES.md).
* **chromium.py** assembles the local CSS and JS files listed in `ui/index.html`. Shared control surfaces live in `theme.css`, motion in `motion.css` and `motion.js`. The bridge supplies game data to the page over WebChannel. See [fonts](fonts.md).
* **applier.py** – `commit()` reports progress as `@@<percent>|<stage>|<detail>`; the bridge turns it into a Qt signal.
* **extras.py** – river (game water materials), main-menu background (the game's own three layouts patched
  through panorama.py, plus your video/picture under `d2chameleon/`).
* **cursors.py** – cursor packs as LOOSE files over `game/dota/resource/cursor/` (the engine reads its cursors
  from disk, no pak): a real `.ani` + every `_vsz` `.bmp` size is built from the pack's picture, with backups
  and restore. A pack whose folder is not on disk is read from the game's own VPKs, and the pack Dota itself
  keeps live (the one equipped in the game, whose own bytes sit over the stock files) is recognised - installing
  another pack over it returns the warning that explains why the chosen one would not show.
* **itemdef.py** resolves a style's `alternate_icon` against its icon table before flattening the style. **applier.py** writes the inventory image even when a model uses a stock path. Where a declared texture is missing it tries the exact model path, then preserves a working slot icon and records `default_icon` in the report.
* **applier.py** keeps the selected speaker and its previews on the matching base item. **soundevents.py** reads the original response rules to match equivalent direct calls. Each stock bank keeps its own event names and uses the original audio for unmatched calls. A missing event in a pack can reuse another take of the same line if all its conditions match. The rules and recordings remain in the game VPKs.
* **prismatic.py** handles colour baking, including d2mm's "arcana as the hero's own look" for Terrorblade and Techies
  (models under the hero's names, the ambient particle with the arcana's own as children, the demon forms
  hung when their items are picked, everything baked). A colour reaches EVERY gem-coloured set of the hero
  (`hero_sets` / `recolor_sets`: one walk over the VPKs, a file under two sets takes the closer one).
* **gameinfo.py** marks its own search paths, checks conflicts and preserves the surrounding bytes. The legacy **signatures.py** option defaults to off on a new profile.
* **selection.py** migrates overrides, conflicts, styles, disabled entries and gem colors for presets and the last applied selection.
* **vpk_io.py** reads VPK v1/v2 and streams a standalone v2 archive. **kv3bin.py** handles Source 2 blocks and **deps.py** follows external references for full packing.
* **kinetic.py** – the game's REAL kinetic gems: items_game's top-level `asset_modifiers` registry
  (name, loc_key, activity modifiers - d2mm's item_builder_kinetic.rs) read by `gem_registry()`;
  which hero a gem belongs to is answered by the hero's compiled model (`model_modifiers()` -
  the sequences' activity arrays), never by name guessing; a taunt-only gem is never offered or
  applied. Applying one is a pure file swap: the hero's model with the modifier freed
  (`as_model` from prismatic.py) under the model's own path - no items_game edit at all.
* **vtex.py** – `.vtex_c` decoder (DXT1/DXT5/RGBA/BGRA/I8/IA88/LZ4/embedded PNG-JPEG); mips are stored
  smallest-first, so mip 0's compressed size is the LAST entry of the sizes list.


## Building and restoring a mod

The loader captures the game archive generation. The builder checks it again before reading and publishing, validates the cached text against the VPK entry CRC and verifies the checksum of its parsed snapshot. A strict KeyValues read must return a complete item tree with the catalog IDs. A changed installation requires a fresh catalog. This build uses `scripts/items/items_game.txt` when item definitions change. It reuses the game's localization tokens and does not ship replacement language dictionaries.

For a simple wearable, `stock_display` keeps the default ID, internal name, slot, owners and attachment rules. It copies the resolved style's display token, rarity, quality, type, description and available inventory image independently of the model file swap. Complex items keep their visual modifiers. A missing required model skips the affected pick and appears in **Last result**.

The builder checks the staged VPK v2 directory, entry ranges, CRCs and three MD5 fields before registration. A failed or empty build leaves the last archive in place. A partial build lists the skipped changes. The report in `cache/last_build_report.json` distinguishes total archive entries from collected dependencies. It is reused only for the matching installation.

Registration and loose cursor writes are rolled back together on handled publication, pause, resume or restore errors. Cursor manifests in `backups/cursor/<installation digest>/installed.json` track original and installed file digests. Restore refuses to overwrite an external change. A legacy manifest without an installation identifier must be handled in its original installation.

## Resource lifetime

The VPK directory stores normalized UTF-8 paths, binary entry metadata and 32-bit offsets in separate packed buffers. A hash lookup always compares the complete path, even during table growth. Only requested entries become Python dictionaries. Archive scans decode at most 1,024 paths per batch. Streaming extraction verifies the CRC before replacing the destination. The cache remains ordinary JSON. New writers separate batches with line breaks to limit temporary buffers and retain support for older profiles.

The loading screen grid mounts the visible rows and a short margin. One measurement pass accounts for style buttons and density changes. The UI releases object URLs on eviction or cache reset. The Python cache bounds encoded images to 16 MiB and the browser cache bounds PNG blobs to 12 MiB. These limits exclude decoded textures and browser internals.

The loader prepares the language list and cursor index before handing the catalog and builder to Qt. A serial worker handles previews, cache sizing and cleanup. New preview requests supersede older ones. Web and game thumbnails share a decoder. The disk cache keys include the texture identity and source generation. The PNG budget is 256 MiB with a 30-day age limit, and the URL cache has its own 2 MiB limit. A reset invalidates queued and in-flight writes.

Dependency walks share a visited set, a 32 MiB read cache and a 1 GiB payload budget per build. The sound bank cache holds up to 16 MiB. Binary KV3 readers bound the decoded bytes and node count. The KeyValues parser scans unescaped text in runs. Nested blocks share a write buffer that flushes before the next key once it reaches 2,048 lines.

The Qt thread publishes completed builds and saves the updated selection. Closing during loading cancels at a stage boundary. The window stays alive until its workers exit. A damaged profile suspends automatic game changes until the user chooses the installation and the original settings have been backed up.
