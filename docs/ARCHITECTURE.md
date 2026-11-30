# Architecture

```
Game VPKs ──► database.py ──► picks (active_overrides) ──► applier.py ──► pak01_dir.vpk ──► gameinfo + dota.signatures
              (items, slots,    hero::<hero>::<slot>        itemdef.py     scripts/items/items_game.txt
               categories)      taunt::<hero>               extras.py      + replaced resources
                                cat::<category>::<prefab>
                                kinetic::<hero>::<gem>
```

* **kv.py** keeps repeated keys (`"asset_modifier"` appears many times in `visuals`). A plain dict would keep only the last.
* **itemdef.py** is pure logic: prefab resolution, style flattening, `build_override`, default discovery
  (`find_default_ids`: slot → prefab → `(type, asset)` signature), particle swaps scoped per hero.
* **slots.py** – a hero's loadout is the union of its default-item slots and the real cosmetic slots of its items.
* **applier.py** – `commit()` reports progress as `@@<percent>|<stage>|<detail>`; the bridge turns it into a Qt signal.
* **extras.py** – river (game water materials), main-menu background (the game's own three layouts patched
  through panorama.py, plus your video/picture under `d2chameleon/`).
* **cursors.py** – cursor packs as LOOSE files over `game/dota/resource/cursor/` (the engine reads its cursors
  from disk, no pak): a real `.ani` + every `_vsz` `.bmp` size is built from the pack's picture, with backups
  and restore. A pack whose folder is not on disk is read from the game's own VPKs, and the pack Dota itself
  keeps live (the one equipped in the game, whose own bytes sit over the stock files) is recognised - installing
  another pack over it returns the warning that explains why the chosen one would not show.
* **soundevents.py / prismatic.py** – the pack-voice file swaps (stock event scripts are never written) and the
  prismatic colour baking, including d2mm's "arcana as the hero's own look" for Terrorblade and Techies
  (models under the hero's names, the ambient particle with the arcana's own as children, the demon forms
  hung when their items are picked, everything baked). A colour reaches EVERY gem-coloured set of the hero
  (`hero_sets` / `recolor_sets`: one walk over the VPKs, a file under two sets takes the closer one).
* **signatures.py** – appends/removes exactly one line in `dota.signatures`.
* **kinetic.py** – the game's REAL kinetic gems: items_game's top-level `asset_modifiers` registry
  (name, loc_key, activity modifiers - d2mm's item_builder_kinetic.rs) read by `gem_registry()`;
  which hero a gem belongs to is answered by the hero's compiled model (`model_modifiers()` -
  the sequences' activity arrays), never by name guessing; a taunt-only gem is never offered or
  applied. Applying one is a pure file swap: the hero's model with the modifier freed
  (`as_model` from prismatic.py) under the model's own path - no items_game edit at all.
* **vtex.py** – `.vtex_c` decoder (DXT1/DXT5/RGBA/BGRA/I8/IA88/LZ4/embedded PNG-JPEG); mips are stored
  smallest-first, so mip 0's compressed size is the LAST entry of the sizes list.
