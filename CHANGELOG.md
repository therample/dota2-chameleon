# Changelog

## 16.2.3

Close Dota 2, save your preset and click **Restore** in the old version before upgrading. This matters especially for cursor packs. Load the preset in 16.2.3, click **Apply** and review **Settings → Last result**.

### Item names, rarity and VPKs

- Stock-path model swaps now carry over the selected item's name token, rarity, quality, type and description. Metadata updates also work when the icon stays the same. The game resolves existing localization tokens.
- The builder checks the current game files, item cache, parsed snapshot, complete item IDs and the staged VPK before publication. A failed or empty build preserves the previous mod. Partial builds identify skipped changes and the report separates VPK entries from collected dependencies.
- Disabled persona selectors no longer influence slot selection. Missing required style models are reported. Automatic reapplication includes independent background, river and colour selections.

### Recovery and performance

- Cursor backups belong to each installation. Restore checks file contents and preserves external edits. Publication failures roll back registration and loose cursor changes. The config parser preserves user commands and ignores braces in comments.
- Imported preset filenames keep their identity. Invalid selections, damaged catalog entries, truncated KV3 resources and temporary audio read failures now have explicit recovery paths.
- Builds share dependency reads and serialize item data in batches. Thumbnails, web URLs and sound banks have bounded caches. The interface releases temporary gallery data, combines progress updates and runs previews and cache maintenance off the window thread.
- Discord retries release their event loops. Closing the window lets active workers finish safely. Settings cannot change build options mid-build.

## 16.2.2

Close Dota 2, load your preset in the new version and click **Apply** again. Use the default items in both voice slots in Dota 2.

- Announcer and mega-kill picks now put the chosen in-match speaker, name, icon and previews on their separate default slots. Dota keeps its own response rules. Direct sound calls retain every standard event name and the duration of the selected voice lines.
- Disabled entries in older presets can no longer displace the active announcer or mega-kill pack. If the selected bank is unreadable or has no matching recordings, the build report explains why the default voice was kept.
- Voice previews now use the stream offset stored in the sound file. Embedded bytes that resemble audio tags no longer cut off the start of a line.
- Model swaps now update inventory icons while retaining the original model paths for reconnects. Styled items use the selected style's icon when available. The build report flags missing artwork when a slot keeps its original icon.
- Seasonal teleports no longer overwrite the multikill banner when both items use the same prefab.

## 16.2.1

### Memory and responsiveness

- The loading screen gallery now renders the visible rows and a small margin. Scrolling, switching sections and changing card size release offscreen elements. The first batch appears while the page opens.
- Encoded icons have bounded caches in Python and the browser. The browser releases obsolete image URLs and cancels pending requests for cards that left the page.
- A packed VPK index replaces per-file metadata dictionaries. Effect swaps and kinetic model lookups reuse that index. The catalog cache loads and saves in batches and continues to accept legacy records.
- Large PNGs are encoded in strips. Video detection reads a bounded header. Completed builds release generated assets.

### Reliability

- Closing during catalog loading exits cleanly. Repeated clicks during a build no longer replace the pending selection.
- A failed archive replacement rolls back registration files. Cursor backups survive filename case changes. Removing the managed autoexec block preserves the original line ending.
- Invalid profiles suspend automatic game changes and are backed up when the installation is selected again. Invalid catalog records are rebuilt from game data.
- Archive extraction validates bounds and checksums before publishing. Failed video conversions no longer populate the cache with partial files.
- WebEngine limits access to local files and remote content. External links and downloaded icon data are checked before use.

### Windows release

- The one-file build omits unused PDF and Pillow plugins. The required QtWebEngine components and license notices are retained.
- Windows CI checks dependencies, Python and JavaScript syntax, offline tests and packaging.

Existing presets and settings are supported. The first launch after upgrading rebuilds the catalog once.

## 16.2.0

### Stability and packaging

- Settings are validated and saved atomically. Manual game folders take priority. Item language can be selected independently. Manual launch parameters, presets and conflicting launch flags stay in sync.
- A paused mod stays paused across restarts. Resuming restores a missing search path after a game update and leaves the archive paused if another manager owns the search paths.
- Apply stages the archive and restores registration and autoexec changes on replacement failure. Restore keeps unrelated files and tracks loose cursor files created by Chameleon.
- VPK reads validate directory bounds, preload bytes, external segments and per-entry CRC32. Full packing uses Source 2 external references when available and preserves explicit replacements. Fixed compact KV3 constant edits.
- The item cache refreshes after cleanup. New profiles leave the legacy integrity-file option off. Existing settings are preserved.
- The Windows x64 build includes version metadata, third-party notices and a consistent set of Lucide controls.

### Catalog, sound and interface

- The home banner combines three local Dota 2 loading screens with one catalog action. The showcase prioritizes different heroes and gives long names a second line.
- Catalog groups, card sizes and settings can be changed with the keyboard. Switching languages preserves the selection badge.
- Large YCoCg game textures use bounded NumPy batches when available, with the original decoder as a fallback.
- Fixed flashes on primary and secondary controls. The audio and favorites buttons keep light icons on their dark backing.
- Next line only appears for announcers and mega-kills with a valid recording position. Stopping music no longer opens voice controls.
- Team and regular teleports share a catalog entry with separate tabs. Presets show up to five previews.
- Old unavailable selections remain removable. Startup offers a folder picker if the database cannot load.
- Bundled Manrope and Unbounded with the interface so Cyrillic and Latin text retain their fonts offline.
- Hero pages use the hero's own localized slot labels, with separate groups for persona parts and numbered ability effects. The game still receives the original slot identifiers.
- Choose courier effects with colour-coded text buttons. Dark Carnival Ward, Blade of Cruel Reprisal and Pudgette arms stay selectable without a substitute image when their artwork is missing.
- The Effects tab now includes team teleports with matching start and end particles. Identical pairs appear once. Choosing a team teleport replaces the previous teleport selection.
- Announcer and mega-kill packs include native events, response rules and matching extra takes. Each channel uses a single speaker. The preview has a recording counter and a next button. The build report distinguishes events from rules that can trigger them in a match.
- Home shortcuts share a four-column grid. Hero attribute filters use Dota's own icons. Page transitions keep the current page visible while the next one loads. Settings include an optional software renderer for Windows graphics issues.
- Large wallpaper thumbnails are generated off the UI thread. The icon cache respects the selected image field. VPK builds stream their contents and preserve the previous archive if a replacement fails.

## 16.1.0

Four in-game fixes, a rebuilt page transition and a cleanup pass. No parser change: the database cache of 16.0.x keeps working.

### Fixed - in game
- **Attack effect of the Enigmatic Emblem of the Diretide (all four colours) was lost** after the emblem moved to the selection ring: the ring carries the aura only. The attack effect (`diretide_effect`) still goes through the item table, the aura and the loadout-only copies do not.
- **Emblem on teammates and enemies.** An emblem was written into the item table as well as onto the selection ring; the item table's free items are shared by every hero with nothing equipped in that slot, so everyone showed it. An emblem now replaces the selection ring only (drawn for your own selection) and leaves the item table alone. `r_draw_selected_ring 1` is kept in the managed `autoexec.cfg` block while an emblem is picked and removed on Restore. If the effect cannot be put on the ring, the old item-table route is still used.
- **Courier with effects but without its skin.** In a match the server names the default courier, so only the default courier's model paths are loaded. A picked courier's models (`courier`, `courier_flying`) are now written under those paths, the way courier mods do it, in the material group (`skin`) the pick wears.
- **Multikill banners.** The slot has no free item of its own, so the picked banner is flagged as the free item of its slot (as d2mm does) instead of getting a made-up "Default" copy.
- **Wrong colour on newer items of a gem-coloured set (Terrorblade and others).** The fixed table of folders left out cosmetics added to the set later; their own colours stayed. The folders of the effects of the items you wear on the hero, of the other items of their item sets, and of the effects those start, now follow the gem colour as the arcana's own.

### Fixed - catalog (checked against the current items_game.txt, 26,809 items)
- Four league / compendium couriers (Snaggletooth Jerry, The Gama Brothers, Pudgling, Hyeonmu) were hidden because their wearable type contains the word "league" or "compendium"; for slots that are catalog entries by themselves the type no longer blocks them.
- "Test of the Basilisk Lord" (loading screen and the five set items) was hidden by a filter meant for Valve's internal test entries; only real test entries are internal now.

### Improved - speed
- Prefab resolution (27,000 items on every database build) copies the parsed tree with a plain recursion instead of `copy.deepcopy`, and merges in place instead of copying at every level.

### Improved - interface
- Page change rebuilt: the new page is rendered while invisible, then fades in with one short slide while the old one fades out (0.2 s / 0.1 s). Before, the page was shown with its previous content and re-rendered under a running animation, which was the flashing and the layer overlap.
- Per-card entry animations are gone; permanent GPU layers on every page are gone (layers exist only while a page animates).
- Web fonts load without blocking the first paint; hot elements (buttons, chips, hero cards, navigation, search) animate named properties instead of `all`; calmer hover scale on cards.
- One loading-screen definition instead of three stacked overrides; Chromium switches live in one module (`chameleon/chromium.py`) and also stop background painting pauses of the frameless window.

### Code
- Removed unused variables, a bare `except`, a duplicated import and stale comments.
- The test suite and its CI workflow are no longer part of the repository.

## 16.0.8

Interface and startup fixes. No parser change: the database cache of 16.0.7 keeps working.

### Fixed
- Pages no longer replay their entry animations on every re-render (search typing, category and slot switches).
- Page navigation plays a single directional slide instead of a full-page fade.
- A hero page animates only on its first visit.
- The native window frame is set up once, not on every restore from minimize, so the window no longer flashes on un-minimize.
- A maximized window keeps its edges inside the screen (client-area inset while maximized).
- Startup without a detected Steam still loads the Dota folder chosen in Settings.
- A Dota folder chosen in Settings loads the database immediately, without a restart.
- Favorites of non-hero items (couriers, weather packs) are picked in their real category.
- The window hides before the exit restore, instead of freezing for seconds.
- The status pill no longer re-reads `gameinfo_branchspecific.gi` and stats the mod pak on every click; the answer is memoized for two seconds.
- Removed dead settings keys (`hud_scale`, `minimap_scale`) and dead code (`syncGliders` stub, `sel3_old`, an unreachable branch in `IconManager.request`).

## 16.0.7

The parser now reads `items_game.txt` as current Dota writes it: every cosmetic is back on the hero pages, kinetic gems are complete, only real arcanas are in the Arcana group, and a cold parse is about twice as fast. The database cache format is stamped, so the cache is rebuilt once on the first launch of this version.

### Fixed - game data
- Numbered item blocks parse with or without the historical `items_game` / `items` root wrappers.
- Pre-2016 weapons are back: items without a slot take the historical prefab default ("weapon").
- Cosmetics that ship a taunt animation (Eminence of Ristul, Tomo'kan Incarnate Armor, Bloodfeather Frock) show again; an `ACT_DOTA_TAUNT` asset modifier is an animation, not a taunt item.
- Slotless arcanas and personas reach their lists; arcanas are classified before the slot gates.
- Arcana classification is strict: prefab `arcana`, or `wearable` with the arcana rarity. Team-effect tools and arcana-rarity bundles stay out.
- Multi-hero wearables (shared mounts, companions) show under every hero that can wear them, through the database cache too.
- An arcana counts whatever field its picture sits in (`image_inventory`, `image_browser`, `image_large`).
- Ability effect and effigy slots (`ability_effects_1..9`, `ambient_effects`, `hero_effigy`, persona variants) get their own loadout groups.
- The updater refreshes the cached `items_game.txt`, `npc_heroes.txt` and the name files after a Dota update.
- Preset names are sanitized before they become file names.

### Kinetic gems
- The registry reads the current schema (numbered modifier blocks, any dict child with type `activity`).
- A hero keeps its gems even when its compiled model cannot be read: a gem is also offered when the hero's own items carry the gem's activity modifier, or the gem's activity asset names the hero.
- Every kinetic card uses the game's own Kinetic Gem art (`econ/sockets/gem_animation`), with the same art embedded as fallback.
- The gem-to-hero table is corrected (`death_protest` is Necrophos', `moth` is Death Prophet's).
- Only kinetic gems are offered; prismatic / ethereal / unusual socket gems change nothing as a file mod. `gem::` picks from old presets are reported as skipped.
- Gem colours stay limited to Terrorblade and Techies (the heroes whose files read a gem's colour); the palette counts as gem content.

### Fixed - apply
- A pick in a slot without a default item is really worn: a default entry is created for that hero and slot.
- A file swap whose replacement model cannot be read is not registered; a swap that fails at write time is dropped from the build and named in the build report.
- A build that could not apply something shows a red toast pointing at the build report.

### Fixed - interface
- The in-page icon cache grew 700 to 4000, so icons no longer fall out during a long session.
- `--disable-features=CalculateNativeWinOcclusion` is set in `run.py` and `window.py` to stop the whole-window flicker on Windows.
- A hero page no longer flashes a second time on the hero's first visit (the kinetic answer updates the Gems badge in place).

### Performance
- Cold `items_game` parse is about 1.6x faster (compiled-regex tokenizer; prefab resolve skipped when the file has no `prefabs` section).
- A rebuild start parses the file once instead of twice (10.6 s to 6.9 s on a 49 MB file).
- The database cache is read once per start instead of twice.
- The parsed `items_game` tree is snapshotted in memory and on disk, keyed to the file's mtime and size, so the first Apply of a session does not re-parse.
- A hero's kinetic answer is computed once and kept across starts in a small cache file; the hero's model is read by a background worker, never on the click itself.
- The cache write retries its atomic rename, so a scanner holding the fresh file on Windows cannot drop the cache.
- VPK tree parse about 3.7x faster; LZ4 decompression about 4.1x; colour cell writes about 12x; catalog picks up to 10x.

### Changed
- The version number is the same in every file again (`version`, the app, pyproject, both READMEs); the window header carries a build date.

## 16.0.6

### Changed
- The Telegram banner is a quiet card, built like every other card; the light sweep, the online-dot ping and the drifting flight paths are gone.

## 16.0.5

### Changed
- The Telegram banner wears the real logo (round Telegram-blue badge, glossy top light) and a calmer card design.

## 16.0.4

Persona parts: the game gives every persona its own slots, and picks now land where the persona reads them. The tinted-pictures setting is gone (the fix always runs). The version number is the same in every file again.

### Added
- Persona part slots (`weapon_persona_1`, `head_persona_1`, ...) with their default part items; a pick for a base slot is written over the persona's default part while a persona is on; persona part items are slot items of the hero's persona groups; the persona's own set steps aside for the user's pick; a second persona uses its own `_persona_2` slots.

### Changed
- Empty states are cards (search icon, title, hint) across the hero grid, hero page, catalog and favorites.
- The Telegram channel is a card under the home banner; the new-version pill is easier to notice and follows the interface language.

## 16.0.3

### Fixed
- Icons that came out green or dark yellow: the YCoCg detector accepts scale bytes above 4 (RGB565-rounded), requires the brightness picture in alpha and a round trip in range; measured on 61 real YCoCg textures and 3769 real game icons with zero wrong conversions.
- The metadata look accepts the algorithm name as raw bytes anywhere in the file, and the pixel look backs it up for RGBA8888, BGRA8888 and BC7.
- Icon cache bumped (v9).

## 16.0.2

### Fixed
- Yellow icons: the YCoCg conversion is now found three ways (parsed SpecialDependencies, the algorithm name as bytes, the pixel signature), and the undo runs for RGBA8888 / BGRA8888 / BC7 too.
- BC7 pictures take the same display-rect crop as every other format.
- The item picture cache from 16.0.1 is not reused.

## 16.0.1

### Fixed
- Catalog icons no longer come out grey: the YCoCg undo follows ValveResourceFormat's channel layout, and the conversion is applied only when the compiler steps name "Image YCoCg Conversion".
- Packed (LZ4/zstd) textures decode again (compressed mip sizes live in extra data type 4, indexed by mip level; mip 0 found by walking the mip chain).
- Web icons load faster: the plan starts at the item's own listing page; pauses are 700 ms for the market and 120 ms for the picture CDN; hero portraits in Steam-only mode fall back to the game's own files.
- The window is opaque now (the transparent-page artefact on Windows drivers is gone); the build-progress bar and the hero-banner sheen no longer animate while hidden.
- The item picture cache from earlier versions is not reused.

## 16.0.0

Everything since 15.6 in one release.

### Added
- Prismatic colours of your own choosing, baked into every gem-coloured cosmetic of the hero.
- Kinetic gems read the way the game keeps them; applying one is a pure file swap.
- Announcers and mega-kills really change the voice; cursors are replaced for real (loose files in the engine's own format, packed-only packs read from the game's VPKs).
- Menu background that follows the game (binary-KV3 layer: `kv3bin.py`, `soundevents.py`, `prismatic.py`); a picture works without ffmpeg; blur and darkening sliders.
- Personas that are a set of items; picks survive a restart and repair themselves after a Dota update.
- Monochrome rarity by default, real Dota 2 colours one switch away.
- `python -m chameleon.diagnose "<Dota folder>" --icons` developer tool.

### Changed
- Start with a saved database is about 35% faster; a first read about 35% faster.
- Calmer interface: nothing animates forever, only the first cards of a grid animate in, icon and build threads yield the window thread between steps.
- Heroes from the Steam CDN, items from the game files as the picture defaults; web icons come from sources that answer, asked in the clean size first.
- Grey / yellow / noisy game icons decode as pictures; missing icons fall back to the web.

## 15.6

### Changed
- One install method (own folder + gameinfo + signatures); the language-folder method is removed.
- Settings controls are animated segmented controls; sliders have a filled track.
- Every item has an on/off switch, and there is a "Remove the mod from the game" button.

### Fixed
- Menu background written from classic Panorama containers; no more "layout changed" error.
- Items with attachments keep all their data instead of a model-only swap.
- Skins stacking on the same default item: a new pick replaces an older one.
- Skin filter matches whole words; gem colour passes to the hero's chosen items.

## 15.5

### Added
- Menu background back (video or picture, blur and darkening sliders, follows Dota updates).
- Mod switch (pause the mod without removing it).
- Effects list from the game's own files; multikill banners and item ability effects.
- Listen button on music packs and announcers.
- Special file swaps: announcer script, post-processing material, selection ring, cursor files.
- Update check and optional web pictures for items.

### Fixed
- Hero pictures: game files first, Steam as backup.
- Chests, tools and other slotless items are not shown as cosmetics.
- Gems offered only for heroes they belong to.
- Presets no longer contain `gems` / `frostbloom` / `background_path`; old files still load.

## 15.4

### Added
- Menu background, native method (reads Dota's own dashboard layout).
- Keep models after reconnect (chosen models written under stock paths).
- Item effects, courier effects, Discord status (`pypresence`).
- Install into the language folder (default at the time); the custom folder stayed available.

### Fixed
- Music packs listed for all heroes; arcana decided by rarity / prefab only; duplicated items share a picture; `None` values never reach the interface.
- Prismatic / ethereal / kinetic / unusual gems offered for arcanas without effect data.

### Removed
- Taunts and heroic statues (renamed back into the game data later; see 16.0.0).

## 15.3

### Fixed
- Music packs recognised by the music folders that exist in the game files.
- Icons: an item's own folder is searched for its picture; pictures from other folders are never used.
- Bigger loading screen; two-column Settings page.

### Removed
- Fonts, the Item effects tab and the Kill effects tab.

## 15.2

### Fixed
- Emblems, map effects and other effects back in the equipped slots (attach to hero items is an option).
- Personas found more ways and chosen as the hero's persona; music detection by every text of an item.

### Added
- Item effects tab, Home-page counters, clearer progress window.

## 15.1

### Fixed
- Hero pictures from Steam first, game as backup; items no longer hidden by the colour filter.
- Music without chests, bundles and keys; gems only where they change something; wider matching for blink / kill / teleport / head / death / courier effects.
- Emblems and hero effects in online matches (attached to the heroes' own items).

### Changed
- A calmer, simpler look; README and troubleshooting written for users.

## 15.0

### Added
- New interface: cinematic loading screen, apply progress card, no-lag page filling, toolbars with search / sort / card size, keyboard shortcuts.
- Gems tab for heroes whose arcana has gems.
- New catalog categories (head / teleport / blink / death / kill effects, courier effects, statues, map effects, emblems) detected from the game data.
- Settings: icon sources, base items, background method.
- Launch presets page.

### Fixed
- Yellow and yellow-green cast detection; icon cache keyed to the settings profile; background accepts any video or still picture through ffmpeg.

## 14.5

### Fixed
- Yellow hero icons rejected in favour of the CDN portrait.
- Fonts renamed to the target family (name IDs 1/2/4/6/16/17, `fsType`).
- Background converted to VP9 / yuv420p / no audio with ffmpeg, with a clear error without it.
- River, music, screen shaders, base-item creation for effigy / emblem / ancient / tormentor.

### Changed
- Prefab resolution memoised; the game's signature stored at Apply time; update banner.

## 14.4

### Added
- Home page with featured skins; staged progress overlay; `dota.signatures` support (reversible, backup on first use); fonts; icon statistics; jsdom UI test in CI; repository files (README EN/RU, docs, templates, CONTRIBUTING, SECURITY, LICENSE).

### Fixed
- Icon fallback no longer resolves unrelated textures; catalog page load; white blob in the corner; river uses the game's own water materials; custom menu background like BackgroundChanger / dota2-minify; a hero's loadout is any non-system slot.

## 14.3

### Added
- Grouped catalog (World / Units & buildings / Items / Interface / Sound) with counts, search, favorites; categories detected from the game data, `diagnose --categories` prints unmapped names; one pick per (category, prefab).

### Fixed
- Towers, creeps, cursors, HUD skins, kill streak effects; announcer defaults found by their modifiers; weather through the default item (555) instead of an `cl_weather` autoexec line; taunts attached to the hero's main default item; `#base` includes in hero files; ability-particle swaps limited to the chosen hero; localized style names.

## 14.2

Language, frostbloom / background pages, icon fixes, tooltip and logo fixes.

## 14.1

Repeated `asset_modifier` keys preserved (root cause of missing effects), style flattening, slots, icons, report.

## 14.0

Modular rewrite, single `pak01_dir.vpk`, reversible gameinfo patch.
