# Changelog

## 16.0.6

The Telegram banner keeps the real logo but drops the show.

### Changed
- **The Telegram banner is a quiet card again.** It is built from the same recipe as every other
  card in the app (panel gradient, hairline border, 12px radius, the soft shadow the stats wear),
  and the round Telegram-blue badge with the white plane is its only accent. The handle pill is an
  ordinary chip that hints blue on hover; the card lifts a pixel and its border picks up a faint
  blue tint - that is the whole hover.
- **Nothing moves on its own anymore.** The light sweep, the online-dot ping, the drifting flight
  paths and the ghost plane are gone: after the one fadeIn the card is completely still.

## 16.0.5

The Telegram banner gets the real logo and a proper card design.

### Changed
- **The Telegram banner wears the real logo.** The generic stroke paper plane is replaced by the
  actual Telegram mark: a filled white plane, optically centered and sized like the official logo,
  on a round Telegram-blue badge with a glossy top light - plus a green "online" dot with a soft
  ping, the way messengers show a live channel.
- **The card is calmer and richer at once.** Behind the handle, three thin flight-path curves
  drift slightly on hover (a tiny ghost plane flies the topmost one), and a slow light sweep runs
  across the glass every few seconds. The @chameleontool pill is frosted glass with a blue border
  and fills with Telegram blue when you point at the card; the plane leans forward and the arrow
  slides right at the same time. Still one click to t.me/chameleontool, still a real keyboard-
  focusable button with a focus ring.

## 16.0.4

Persona parts: the game gives every persona its own slots, and picks now land where the
persona actually reads them. The tinted-pictures setting is gone - the fix just always runs.
The empty states and the Telegram banner are proper design now, and the version number is the
same in every file again.

### Added
- **Persona parts.** A persona is not one big item: the game gives it its own copy of the hero's
  slots (`weapon_persona_1`, `head_persona_1` ... - DOTASlotType_t 40-77), each with a DEFAULT
  part item (`Pudge Persona Weapon` #696 and friends), and an item equipped in such a slot
  overrides the persona's own look for that part (npc_heroes.txt: "persona_selector should be
  after persona item slots, so that those item slots can override its asset modifiers").
  - While a persona is on, a pick for a base slot (a regular sword for `weapon`) is written
    over the persona's DEFAULT PART for that slot instead of the stock default the persona
    never renders - find what the default part of the slot is called, rewrite it with the
    chosen item. Without a persona, picks keep going to the stock defaults exactly as before.
  - Persona part items (The Toy Butcher's `Velveteen Vanquisher - Weapon`, the Invoker Kid's
    parts, the Automaton pieces) are now slot items of the hero's `Weapon (persona)` groups,
    not entries in the Personas row; picking one overrides that slot's default part directly.
  - The parts a persona brings with it (its set) land in their persona slots, and step aside
    for the user's own pick of the same slot - never over it.
  - The persona's number is read from its selector (`"type" "persona" "persona" "1"`), so a
    hero's second persona redirects to its own `_persona_2` slots.

### Changed
- **Empty states are cards now, not bare grey lines.** "Nothing found" (the hero grid, a hero's page
  and the catalog searches) shows a search icon in a soft circle, a bold title and a hint - try another
  spelling or clear the search and the filters. "Nothing available for this hero" explains that swappable
  items appear as Dota adds new cosmetics; the catalog's "nothing in your game files" hint and the
  favorites placeholder got the same look.
- **The Telegram channel is a banner now.** The old news line - small grey text inside the home banner -
  is replaced by a proper card right under it: a Telegram-blue badge with a paper plane, "News and updates",
  a one-line hint and a bright @chameleontool pill. The whole card is a link to t.me/chameleontool.
- **The new-version pill** ("a Chameleon update is out") got a download icon, a friendlier sentence
  and a soft glow, so it is easier to notice. It also stopped sitting right on the page title, and now
  follows the interface language even when the update answer arrives before the language is loaded.

### Fixed
- **The version number is the same in every file again.** The previous build shipped three different
  numbers at once (the window title said 16.0.3, the title-bar placeholder 16.0.1, the package 16.1.0);
  the `version` file, the app, pyproject and both READMEs now all say 16.0.4.

### Removed
- **The "Fix tinted hero pictures" setting.** The tinted-picture fix is part of the decoder
  since 16.0.3 and has no reason to be optional: the switch is gone and the fix always runs.

## 16.0.3

The green and dark-yellow stragglers: the last icons the previous detectors misjudged.

### Fixed
- **Icons that came out green or dark yellow.** Both are the same bug - a YCoCg texture decoded
  without its conversion undone (the raw channels read olive/dark-yellow, or outright green when
  the original artwork is green-heavy). The pixel-level detector was rebuilt around three
  signatures a real YCoCg texture cannot hide: the scale byte in the blue channel (a multiple of
  8, or 5-to-8-bit replicated once DXT's RGB565 rounding has been over it - the old test only
  accepted multiples of 8 and lost every scale above 4), the brightness picture in alpha, and a
  round trip that must come back a real in-range picture - glow and gradient artwork that wears
  the first two signatures fails the third, so a real icon is never converted by mistake.
  Measured on 61 real YCoCg textures and 3769 real game icons: 60/61 caught (the last one by its
  edit info), zero icons converted wrongly.
- The metadata look also accepts the algorithm name as raw bytes anywhere in the file, so an edit
  info stored the newer RED2/KV3 way - whose structure is not walkable - still gets caught when
  its string heap survived; and the pixel look now backs the metadata up for RGBA8888, BGRA8888
  and BC7 textures too, the way ValveResourceFormat undoes the conversion for every format.
- Icon cache bumped again (v9): pictures decoded by 16.0.2 are not reused.

## 16.0.2

One more release for the pictures: the icons that were still coming out yellow.

### Fixed
- **Yellow icons are pictures now.** A YCoCg texture that the previous fix did not recognise - because its
  edit info names the conversion with other words around the algorithm's name, or sits after the pixels, or
  is broken outright - still decoded without the conversion being undone, which is exactly the olive/yellow
  garbage look. The conversion is now found three ways: the edit info's SpecialDependencies are parsed the
  way ValveResourceFormat reads them (any spelling, anywhere in the file); the algorithm's name is searched
  as bytes when the edit info is too broken to walk; and as the last resort the pixels themselves are
  examined - blue holding only the scale byte (a handful of values, all multiples of 8, all dim), alpha
  holding the brightness, red/green pivoting around 128. Measured against the game's own icons and against
  gold, courier, ward and glow artwork: the signature never fires on a real picture.
- The YCoCg undo also runs for RGBA8888 / BGRA8888 / BC7 textures that name the conversion, not only DXT5
  (ValveResourceFormat applies it whatever the format), and BC7 pictures now take the same display-rect
  crop every other format takes.
- The item picture cache from 16.0.1 is not reused (the detection is not the same), so a yellow picture
  cannot survive the update.

## 16.0.1

A bug-fix release for the three things that were still wrong with the pictures and the window.

### Fixed
- **Catalog icons no longer come out grey.** The YCoCg undo read the red and blue channels of a decoded
  texture in each other's place, so every DXT5 icon the compiler had colour-converted (announcer packs, effects,
  many couriers and wards) lost its colour and showed as a washed-out grey version of itself. The channels now
  follow ValveResourceFormat's layout (Co in red, Cg in green, the scale in blue, the brightness in alpha), and the
  conversion is only applied when the file's own compiler steps name "Image YCoCg Conversion" - matched whole, not
  by a fragment.
- **Packed (LZ4/zstd) textures decode again.** The compressed mip sizes live in extra data type 4
  (COMPRESSED_MIP_SIZE); the code read type 3, which is METADATA - so a packed texture's sizes were never found
  (its compressed bytes were read as pixels: noise) and a texture with METADATA could break the header parse
  outright (no icon at all). The sizes are now indexed by mip level the way the format defines, zstd-packed mips
  are decompressed too, and mip 0 is found by walking the mip chain instead of guessing from the end of the file.
- **Web icons load instead of feeling dead.** The market's old JSON search endpoint is gone (404 to everything),
  so the first ask of every item was a wasted second; the plan now starts at the item's own listing page. The
  pause between asks is 700 ms for the market's rate-limited pages and 120 ms for the picture CDN (which has no
  such limit) - a grid of icons fills several times faster. Hero portraits in *Steam only* mode now fall back to
  the game's own files when the CDN cannot be reached, instead of showing nothing.
- **The window no longer flickers or shows garbage.** The transparent web page over a translucent frameless
  window is the classic QtWebEngine artefact: on many Windows drivers the page's alpha channel comes back with
  junk, and random blocks flash or show whatever is behind the window. The window and the page are now opaque
  (the same near-black tone), which also calms resizing. The build-progress bar no longer animates while it is
  hidden, and the hero banner's moving sheen and the titlebar's pulsing logo are gone (they never stopped
  repainting).
- The item picture cache from an earlier version is not reused after these changes (the decoder is not the same),
  so grey or noisy pictures cannot survive the update.

## 16.0.0

Everything since 15.6 in one release: gem colours and kinetics, real announcer and cursor replacement, a menu background that follows
the game, a binary-KV3 layer, a much more reliable picture lookup - and a polished, faster, calmer interface.

### New
- **Prismatic colours of your own choosing.** Every hero whose arcana is gem-coloured (Terrorblade, Techies ...) gets a colour palette
  (five rows of six, one family per row). The colour is baked into the hero's files and reaches the arcana AND every gem-coloured
  cosmetic of the hero, also on the default set, not only on a bought arcana.
- **Kinetic gems, read the way the game keeps them.** The registry in `items_game.txt` tells which hero has which kinetic; applying one is
  a pure file swap (the hero's own model with the modifier taken off). A hero keeps its kinetics, and a socket gem the registry knows routes the same way.
- **Announcers and mega-kills really change the voice.** The pack's sound is written the way the working mods do it, found in the voice packs the game ships.
- **Cursors are replaced for real**: loose files in the engine's own format; a pack that Dota itself keeps equipped is detected and said out loud;
  a pack missing from the game folder is read from the game's own VPKs.
- **Menu background that follows the game.** The layouts are read and written through a binary-KV3 layer (`kv3bin.py`, `soundevents.py`,
  `prismatic.py`), so a Dota update no longer breaks it. A picture works as a background even without ffmpeg (Qt crops it to 16:9, 1080p);
  blur and darkening sliders.
- **Personas that are a set of items**, not one big item: the other parts of the set that belong to the hero go on together with the persona selector and leave with it; your own pick of a slot always wins.
- **Your picks survive a restart**, and a Dota update that wipes the registration repairs itself.
- **Monochrome rarity by default**; the real Dota 2 rarity colours are one switch away (Settings).
- `python -m chameleon.diagnose "<Dota folder>" --icons`: where pictures are found for your game and which items have none (a developer tool; no button in Settings).
- **A GitHub-star card** (badge, title, one main button, two quiet ones) after the 2nd successful build and then every 4th; "Don't ask again" silences it for good.

### Faster
- **Start with a saved database is about 35 % faster** (3.9 s -> 2.4 s on a 20 000-item test game): the slot map and the gem registry are saved with
  the database instead of re-parsing the 9 MB `items_game` every start. A first read is about 35 % faster too (7.2 s -> 4.6 s): the cache is written with
  the C JSON encoder, and atomically, so a half-written file can never be read.
- Icons are no longer re-encoded on every request (the scaled picture is kept), and hero pages ask the catalog once per item, not once per slot.

### Interface
- **Calmer, steadier window.** Nothing animates forever any more: the starry background is painted once (a canvas that redraws every frame kept the whole window
  repainting), the empty-tile shimmer and the logo/banner loops are gone, tiles no longer get a compositor layer each, and only the first cards of a grid animate in.
  The page change stays the familiar one (the old page slides out, the new one in, by the distance between the tabs). Icon and build threads give the window thread
  the CPU between steps, so scrolling and the progress card stay smooth.
- The style buttons of a card stay inside the card; the S / M / L size switch changes at once and every toolbar follows it; the Gems tab has no explanatory paragraph.
- **Even spacing** on one scale, depth on panels and buttons, soft blur on things that float over the content, focus rings for the keyboard, calmer scrollbars.
- **Clearer wording** in Russian and English: the long hints say what a setting does; texts of removed features are gone. The Home page keeps its description.
- The progress card no longer freezes while a build runs: the build lets the window thread run after every step.

### Pictures
- **Heroes from the Steam CDN, items from the game files** are the defaults. **Web icons come from sources that answer**: the Steam Market JSON search first (only an exact name is trusted; "too many requests" makes Chameleon wait instead
  of marking the item missing; a refusing endpoint is skipped after three tries), then the listing page, the search page and Liquipedia. The item's English name is used.
  Pictures are asked in the clean size first (colours and transparency as they are; the washed-out grey look came from the filled size) and a 1-pixel or empty answer is never stored.
- **Game icons**: grey icons are pictures again (embedded PNG on NUL padding, LZ4 with several mips, DXT5 with yellow tones, any compiler layout); an item that points
  at a renamed folder is found under its other spellings or by its unique file name (never by a guess between two). Missing icons fall back to the web.
- Tinted hero pictures are caught for embedded PNG and plain `.png` files too.
- Heroic statues and kill effects are no longer catalog tabs (kill-streak effects stay in *Effects*).

### Fixed
- Terrorblade and Techies cosmetics take the gem colour (an item's own files are packed after the colour walk, so the shipped orange no longer wins).
- Gems for Terrorblade / Techies are offered; random taunt gems are gone; taunts are out of the "Featured" picks.
- `#base "heroes/..."` includes in hero files (arcana / persona models) are read at the top level; a legal empty localisation value no longer stops the parser.
- The prismatic bake works again (the zstd bug), the cursor report no longer crashes a build, the menu background no longer dies with "kv3: a lane ran out".
- Music preview: packs swap the default sound events; previews use the pack's own sounds.

## 15.6

### Changed
- **One install method again**: the stable one (own folder + gameinfo + signatures). The language-folder method, its folder setting and the
  files-only experiment are removed.
- **Settings controls**: choices (language, icon sources, special items, effects …) are animated segmented controls with a sliding highlight;
  sliders have a filled track and react when you press and drag them.
- **Selected tab**: every item has its own on/off switch (off = left out of the next build, not removed) and there is a clear
  "Remove the mod from the game" button. The status pill at the top is a plain label again.
- Music preview and the favorite star are always visible, in one stable row on the card. Tab changes slide by a distance that follows how far
  the tabs are from each other. The sort "selected first" and the "selected only" filter are removed.
- Removed: *Item effects* tab, item-ability effects and the separate kill-effects category (kill-streak effects stay in *Effects*).

### Fixed
- **Menu background**: the layouts are now written from classic Panorama containers that are byte-identical to a reference writer; nothing is
  read from Dota's own (newer, unreadable) files, so the "layout changed" error is gone. Blur and darkening still work.
- **Items with attachments** (an immortal with a bird on the shoulder, hidden body groups, animations, effects) keep ALL their data instead of
  a model-only file swap, so they stay attached to the hero.
- **Skins stacking** on the same default item: a new pick now replaces an older one that lands on the same item.
- **Skin filter** works on whole words (no more "key" in "Monkey").
- **Gems**: a chosen gem's colour is passed on to the hero's chosen items (the style that matches the gem: Abysm, Summer Warmth …).
- Audio preview: a neutral announcer line instead of "… are battlecup champions", more tolerant audio detection.

### New
- **Item pictures source**: game files, Steam's web servers (searched by the item's name), or both. Web lookups are cached and spaced out.
- A friendly request for a **GitHub star** after a few successful builds (can be dismissed for good).

## 15.5

### New
- **Menu background is back** (the way the d2mm menu mod does it): your video or picture plays behind the main menu, with **blur** and
  **darkening** sliders. Dota's own layouts are read from your game, so it follows updates. Video is cut to 30 s / about 12 MB.
- **Language folder is now files only**: nothing of Valve's files is edited (no gameinfo, no signatures, no items_game). Chosen models
  replace the default ones. Real language folders only (`russian`, `koreana`, `schinese`; `lv`, `addons`, `english` are not offered).
  The **custom folder** method stays the stable way for everything else (gameinfo + signatures).
- **Mod switch**: pause the mod without removing it (the pak is renamed to `*.vpk.off`). Click the status pill at the top.
- **Effects**: the list is now the game's own effect list (Frostbloom, Snowdrift, Gold Drop, Ethereal Flame …) plus seasonal / courier ambient
  effect files. New: **multikill banners**, **item ability effects**; kill-streak effects moved into *Effects*.
- **Listen** button on music packs and announcers (when the game has a readable sound file).
- **Special file swaps**: announcer script, post-processing material (shaders), selection ring (emblems), cursor files.
- **Update check** (`version` file in the repository root vs GitHub) with a download link. Optional **web pictures for items**.
- Discord status has more lively texts ("Dressing Phantom Lancer", "Looking at 25 mods").

### Fixed
- Hero pictures: the previous order is back (game files first, Steam as the backup).
- Chests, tools, style unlocks and other items without a slot (the "None" cases, e.g. Juggernaut) are not shown as cosmetics; taunt items are
  filtered by their data, not only by slot. Arcanas without a picture are no longer listed as arcanas.
- "Arc Warden BP 2021 Ambient Fx" and other hero ambients are not emblems.
- Gems: offered only for heroes they belong to (tied by id / particle path, or the hero has items that change with that gem); colour tags like
  244,31,42 are shown on the card. Applying a gem switches on the hero's own gem-dependent modifiers.
- Presets no longer contain `gems` / `frostbloom` / `background_path`; old files still load.

### Not done yet
- Choosing the colour of a Prismatic gem, HUD size, rank medal and hero level visuals (they need Valve's resource compiler or knowledge of
  files that could not be checked here).

## 15.4

### New
- **Install into the language folder** (default): the mod goes to `game/dota_<language>/pakNN_dir.vpk` next to Dota's own language files
  (never over Valve's `pak01_dir.vpk`), no gameinfo edit, no signature line. Launch adds the matching `-language` option. The old
  custom folder is still available (Settings → *Where the mod is installed*; its folder name is configurable).
- **Menu background, native method**: Dota's own dashboard layout is read from your game and pointed at a layout of ours that plays the
  video; nothing is downloaded and it follows Dota updates. The video is prepared at about 12 MB and at most 30 seconds (bigger files
  give a black menu).
- **Keep models after reconnect**: chosen models are written under the game's own file names (stock paths) instead of pointing the item
  data at a path that is not loaded after a reconnect. A model-only pick needs no `items_game` at all, so the mod is a few MB, not tens.
- **Experimental: files only** switch – the mod is built from file swaps only.
- **Item effects** (hero page): ready-made pure effects that exist in the game (Frostbloom, glows, smoke, lava, sands …) on any slot.
- **Courier effects** are attached to the courier itself (like a built-in gem). Kill effects and kill-streak effects are back.
- **Discord status** (optional, `pypresence`): shows what you do in Chameleon; switch in Settings.
- Interface look updated (Manrope / Unbounded, compact loading screen, new sidebar tooltips).

### Fixed
- Music: most packs are listed for all heroes in the game data and were wrongly treated as hero items; now all are shown.
- Items parsed as arcana only because of their effects; arcana is now decided by rarity / prefab only.
- Items listed twice by the game: the copy without a picture uses the picture of its twin. Icons are keyed by item id, so long names and
  names with `'` no longer break them. `None` values never reach the interface.
- Gems: Prismatic / Ethereal / Kinetic / Unusual gems are offered for Terrorblade, Techies and other arcanas even without effect data.
- Old settings (fonts, HUD scale, item language …) are removed from the config file.

### Removed
- Taunts (they only play when a taunt is already equipped) and heroic statues.

## 15.3

### Removed
- **Fonts** (the font changer), the **Item effects** tab and the **Kill effects** tab.

### Fixed
- **Music**: music packs are now recognised by the music folders that really exist in your game files (for example `valve_ti7_01`):
  any item that points at one of them is a music pack, whatever its name or slot says. Treasure chests and bundles stay out.
- **Icons**: when an item lists an old or slightly different picture name, Chameleon now looks inside that item's own folder and
  takes the only picture there, or the closest name. Pictures from other folders are never used, which is what showed strange icons.
- **Settings** page: the panels now flow in two columns, so there is no half-empty space next to a tall block.
- **Loading screen**: bigger and nicer – a large animated logo, a wide progress bar, the step name and a percentage.

## 15.2

### Fixed
- **Emblems, map effects (shaders) and other effects** are back in the equipped slots of Dota, as before. Attaching them to hero items
  (it looked attached, came with a delay and sank under the map) is now only an option: Settings → *Emblems and effects on heroes*.
- **Personas**: more personas are found (by slot, name or persona modifier), and a persona is now chosen as the hero's persona itself,
  not as a gear slot. If the hero has no persona slot yet, one is added for that hero only.
- **Music**: every text of an item is checked (for example an icon path with "music" in it), so packs whose type says nothing are
  found. Treasure chests and bundles stay out. Two items with the same name no longer replace each other, which could hide
  a lot of a category.
- **Settings** page is laid out evenly in two equal columns with aligned controls.

### Added
- **Item effects** (new tab on every hero page): put Frostbloom, unusual-style effects, gem glows and similar particles on any item
  slot of a hero. One effect per slot, explicit choice, easy to remove.
- Counters (heroes, items, selected) are back on the Home page.
- Livelier look again: particles, soft glow, zoom on hover over cards, an animated logo (it draws itself, glows and wiggles on hover).
  The loading screen stays quiet and shows the animated logo.
- A clearer progress window again, with "Step 3 of 6".

### Removed
- The "Item names language" setting.

## 15.1

### Fixed
- **Hero pictures** now come from Steam first (always the right picture) and from the game as a backup. Item pictures come only from the
  game (the Steam source never had them). Items are no longer hidden by the colour filter.
- **Music** no longer includes treasure chests, bundles and keys. Music packs are also found when their name and slot say nothing
  but their sound points to a music track.
- **Gems**: only gems that really change something are offered (stat-only gems were clutter). They are matched to a hero by id,
  by name or by the hero's effect files; a hero with an arcana but no match gets all effect gems.
- **Blink, kill, teleport, head, death and courier effects** are found with wider matching.
- **Emblems and hero effects in online matches**: they are attached to the heroes' own items (a base item created only for you
  never reached online matches). Roshan, ancients, tormentors and statues get an extra base item. Settings → *Special items*.

### Changed
- A calmer, simpler look: no particles, no glow, no counters; a quiet loading screen; a compact progress window with
  "Step 3 of 6". All texts are written for everyday users.
- README and troubleshooting are written for users; developer notes moved to `docs/DEVELOPERS.md`.

## 15.0

### New UI
- **Cinematic loading screen**: shield drawn stroke by stroke, orbiting rings, converging star field, letter-by-letter title,
  real progress that follows what the backend is doing (files → names → items → heroes → catalog → cache) and a burst when ready.
- **Apply progress card**: progress ring + bar, six-step timeline (Prepare → Rewrite → Resources → Extras → Write → Register) with
  check marks, live detail ("12/40 files"), elapsed time, success and error states.
- **No lag**: big tabs are filled in small frames (a 420-card category paints its first cards instantly), selecting an item patches
  the card in place instead of rebuilding the page, searches are debounced, the page-wide MutationObserver is gone.
- Toolbar on every hero tab and catalog tab: **search, sort (A–Z / rarity / selected first), card size S/M/L, selected only**.
- Apply button shows how many things are selected; Ctrl+Enter applies; `/` focuses search; Esc goes back.

### Gems (Terrorblade, Techies …)
- Heroes whose arcana has gems get a **Gems** tab (by the gem's hero, by the hero's particle paths in the gem, or by an arcana that
  mentions sockets). One gem per hero; its modifiers are attached to the hero's main item and its particle swap is written under
  the hero's own particle path.

### New categories (from real `diagnose --categories` output)
Head / teleport / blink / death / kill effects, courier effects, heroic statues, map effects (= map shaders), emblems.
New **Effects** group in the catalog.

### Settings
- **Icons**: item icon source (own icon / auto / preview), where icons come from (game files / Steam CDN / auto), yellow-green cast
  fix, clear icon cache, statistics. The default is *own icon only* - it never shows a hero preview in place of an item.
- **Base items** (Roshan, ancients, tormentors, emblems, effects …): *Auto* replaces Valve's default AND creates a base item
  (what worked in game), *Replace* or *Create only*.
- **Background method**: Layout (BackgroundChanger) or replacing the game's own menu videos.

### Fixed
- Yellow **and yellow-green** cast detection (pure green and orange pictures are not flagged); the CDN replaces rejected pictures.
- Icons: the disk cache name contains the settings profile, so a setting change never shows icons made under another one.
- **Background**: any video or a **still picture** (PNG/JPG/WebP) - converted to VP9 / yuv420p / no audio / even size / ≤1080p / ≤30 fps
  with ffmpeg (a picture becomes a looping clip). Without ffmpeg only a VP9 WebM is accepted.
- **Roshan / ancients / tormentors / emblems**: base item is created next to (or instead of) the default.
- **Couriers**: the default is also found by its model modifier when its slot/prefab names differ.
- **Music**: found by prefab, slot, type, modifier type, and (last resort) by its own name; `diagnose --find music` shows what
  happened to every music-like item.
- Catalog items (effects, statues, emblems …) no longer also appear as hero cosmetics.

### Tools
- `python -m chameleon.diagnose "<dota>" --find <word>`: every item mentioning a word and what became of it.

## 14.5

### Fixed
- **Yellow hero icons**: a decoded hero picture with a yellow/olive cast is rejected and the CDN portrait is used instead
  (item icons are never filtered - real gold items stay gold). Icon cache bumped (`v4_`).
- **Fonts did nothing**: Panorama asks for a font *family name*. The replacement is now renamed (name IDs 1/2/4/6/16/17 and
  `fsType`) to the target's own names, like dota2-minify's Custom Fonts. Works for game fonts and your own `.ttf/.otf`.
- **Background = black screen**: Panorama only plays VP9 / yuv420p / no audio. With ffmpeg installed any video
  (`.mp4 .webm .mov .mkv .avi .gif`) is converted that way (cached); without ffmpeg only a VP9 WebM is accepted and every
  other file is refused with an explanation instead of silently producing a black screen.
- **River not always applied**: every non-vial water material under `materials/water/` is now replaced, not only
  `water_generic_*`.
- **Music "almost empty"**: music is detected by prefab/slot/type/modifier type (`music`, `soundtrack`), and catalog items are
  no longer hidden just because their name is missing in the localization (they get a readable name instead).
- **Screen shaders**: found by prefab/slot/type keywords, modifier type, `.vpost` files and any string pointing at
  post-processing / `/correction/` data.
- **Build report: "no default baseitem" for effigy / emblem, ancient, tormentor**: when Valve's data has no default for a
  slot/prefab, Chameleon creates a base item for it (noted in the report) instead of failing.

### Changed
- Attribute icons and the attribute filter are gone.
- Less dependent on game patches: prefab resolution is memoised (12k items parse in well under a second of Python work),
  the game's signature is stored at Apply time and a banner appears when Dota was updated ("click here to Apply again").
- UI: card spotlight, tilt on featured skins, count-up stats, drifting banner shine, update banner.

## 14.4

### Fixed
- **Icons**: the "file name only" fallback could resolve many different items to one unrelated (gold) texture. It now
  requires the same folder + name. A CDN fallback (Steam) fills what the game files don't have. Texture layout was
  verified on 288 real compiled textures (all decode, mip layout exact); BC1/BC3 cross-checked with Pillow.
- **Catalog page did not load** (a missing `S.regCat` state variable threw inside the card renderer).
- **White blob bottom-left**: the resize handle shared the `.sw` class with the settings switch.
- Star / tick / tag overlays now live inside the image box (star top-right, tick bottom-right).
- **River colour**: uses the game's own water materials (`water_dota_*` / `water_econ_dota_*`) over the default river
  (`water_generic_*`). No more byte-patching.
- **Custom main-menu background**: done like BackgroundChanger / dota2-minify (layout files + your `.webm` at
  `panorama/videos/zxc/zxc.webm`); layout files are downloaded on request.
- **Slots**: a hero's loadout is any non-system slot - nothing is hidden because of an unexpected name.
- Emblems and effigies are one category and the search is wider; shaders are found by keyword, modifier type and `.vpost`.

### Added
- **Home** page with random featured skins; search inside a hero and in every catalog tab.
- **Staged progress overlay** (Prepare / Rewrite / Resources / Extras / Write / Register).
- **dota.signatures** support (one reversible line, switch in Settings, backup on first use).
- **Fonts**: game fonts or your own `.ttf/.otf`, validated.
- Icon statistics in Settings; real-UI test (jsdom) in CI.
- GitHub repo files: README (EN/RU), docs, issue/PR templates, CI, CONTRIBUTING, SECURITY, LICENSE.

### Removed
- Frostbloom, Terrorblade/Techies gems, kill banners, high fives, ranged attacks, creep deny, effect packs,
  river in the catalog, the built-in game video backgrounds (own background only), the HUD scale settings.

## 14.3

### New catalog (Catalog tab, grouped)
World (weather, terrain, river, screen shaders) / Units & buildings (towers, creeps, ancients, Roshan, tormentors) /
Items (wards, couriers, emblems, gems, effigies) / Interface (HUD skins, cursors, loading screens, versus screens,
fonts) / Kill effects (kill streak, kill banners, high fives, ranged attacks, creep deny, effect packs) /
Sound (music, mega-kills, announcers). Counts per category, search, sort-stable cards, **Favorites** (star on any card,
Favorites tab).
- Categories are detected from the game DATA by prefab/slot/type name. Names confirmed from real community data:
  `diretowers`/`radianttowers`, `direcreeps`, `cursor_pack`, `hud_skin`, `streak_effect`, `weather` (default id 555),
  `terrain`. The rest use keyword rules; `python -m chameleon.diagnose <dota> --categories` prints every name found and
  marks `UNMAPPED` ones so a rule can be added without guessing.
- One pick per (category, prefab): Dire and Radiant towers/creeps can both be set.
- Defaults (baseitem) are targets, never listed as choices.

### Fixed
- **Towers** (prefab was `diretowers`, not `tower`), creeps, cursors, HUD skins, kill streak effects.
- **Announcers / mega-kills**: the default entry is now also found by its `(type, asset)` modifiers, so unusual default
  names/prefabs no longer make the replacement silently miss.
- **Weather "only one / buggy"**: an old `cl_weather 1` autoexec line pinned snow. Removed; weather works through the
  default weather item (555) like the community patcher.
- **Taunts**: heroes have no default taunt item; the taunt's `activity` modifiers are now attached to the hero's main
  default item (reported in the build report).
- **Missing default weapon**: slots come from default items AND cosmetics, and an item for a slot without default is
  applied through the related default (weapon -> offhand) with a note in the report.
- **Arcanas that "did nothing"**: if the slot has no target, the arcana's effects/animations/model swap are attached to
  the hero's main item instead of being dropped.
- **Hero attributes / names**: newer Dota splits heroes into one file each (`#base` includes in npc_heroes.txt); those
  are now read, so attributes (and the filter), models and the arcana model swap work.
- **Particles changed on other heroes**: ability-particle swaps are now limited to the chosen hero's own particles
  (Settings: Hero only / All / Off); gems are bound to their own hero (no more global gem injection).
- **Style names**: tokens are shown as readable text (localized), raw internal names become "Style N".
- Backgrounds: builtin game backgrounds + your own `.webm`, validation, and the exact replaced files in the report.
- Frostbloom: effects come from the game data (items named Frostbloom), attached to a chosen hero slot.
- Icons: new decoder + correct VPK paths; cache bumped so wrongly decoded icons are never reused. BC1/BC3 decoding
  is checked against Pillow's independent decoder.

### UI
- Old black/white look and shield logo; tooltips fixed (sidebar above the page); attributes drawn as black/white shapes.
- Titlebar logo, stat tiles, page headers; EN/RU interface language and item-name language in Settings.
- **Staged progress bar**: Prepare > Rewrite > Resources > Extras > Write > Register with percent and detail.
- **Launch presets** page: built-in presets, quick flags, your own presets, used by the Launch button.
- **Fonts** (game fonts only): replace one game font with another, or use one for all.
- Removed the HUD / minimap scale settings and the `autoexec` writing (cosmetics only).
- Snappier: debounced search, `content-visibility` cards, no animation replay when picking items.

## 14.2
Language, frostbloom/background pages, icon fixes, tooltip/logo fixes.

## 14.1
Repeated `asset_modifier` keys preserved (root cause of missing effects), style flattening, slots, icons, report.

## 14.0
Modular rewrite, single `pak01_dir.vpk`, reversible gameinfo patch.
