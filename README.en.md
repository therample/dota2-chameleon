[Русский](README.md) · **English**

# Chameleon 16.2.0

Build a local Dota 2 cosmetic loadout from the files already installed on your PC. Chameleon reads the catalog, displays game artwork and writes selected replacements to a separate VPK. Your account inventory stays unchanged.

[Download for Windows x64](https://github.com/therample/dota2-chameleon/releases/latest) · [Changelog](CHANGELOG.md) · [Help](TROUBLESHOOTING.md)

![Chameleon 16.2.0 home screen in Russian](docs/assets/interface.png)

## Getting started

You need Windows 10 or 11 x64, Steam, Dota 2, write access to the game installation and space for temporary extraction, the cache and the mod. The minimum window size is 1000 × 640 logical pixels. The executable includes Python.

1. Close Dota 2. If upgrading, save your selection in **Presets** and click **Restore** in the old version.
2. Download `Chameleon-16.2.0-win-x64.exe` and the matching `.sha256` file from the same release. [Check the checksum](ANTIVIRUS_notice_en.md), then run the EXE from a normal folder.
3. Wait for the game files to load. If prompted, select the Dota 2 installation folder containing `game\dota\pak01_dir.vpk`.
4. In **Settings**, choose the interface language. Item names have a separate language setting that takes effect after a restart.
5. Pick items in **Heroes** and **Catalog**. Disable unwanted changes in **Selected**. Save the loadout in **Presets** if you want to use it again.
6. Click **Apply**, wait for completion and review **Settings → Last result**. **Launch** sends the current launch parameters to Steam.

> **By default, exiting Chameleon removes the mod and clears the current selection.** Keep Chameleon open until the game closes or turn off **Restore on exit**. Saved presets remain available. To uninstall, close Dota 2 and click **Restore** before removing the EXE.

## Features and settings

| Section | What you can do |
|---|---|
| Heroes | Choose slot items, persona parts, supported styles, gems and effects. |
| Catalog | Customize couriers, courier effects, wards, terrain, weather, the HUD and regular or team teleports. Preview music and step through announcer and mega-kill lines. |
| World | Set a river color or menu background. Use PNG or JPEG for a still image. Video conversion needs external [FFmpeg](https://ffmpeg.org/). Without it, use VP9 WebM up to 14 MB. |
| Settings | Pick image sources, resource packing, rendering and update behavior. Use the mod switch to pause an installed mod. |
| Launch | Save launch parameters separately from item presets. Manual edits take effect immediately. |

Minimal packing adds replacements. Full packing also copies resolved dependencies and uses more space. Restart after changing the game folder for a loaded catalog or switching renderers. For local artwork, choose the game as the image source for both heroes and items.

## Limitations

- The catalog depends on the game build. Some entries lack artwork, models or usable recordings. An event in a voice pack may never trigger in a match.
- Changes targeting the same slot or file can conflict. Regular and team teleports are mutually exclusive. Avoid running multiple mod managers together.
- Chameleon writes `game\chameleon_tool\pak01_dir.vpk` and edits `gameinfo_branchspecific.gi`. Some effects use a managed `autoexec.cfg` section. Cursor packs use separate files with backups. Settings and backups are stored in `%USERPROFILE%\.chameleon`.
- The legacy `dota.signatures` option defaults to off for new profiles. Existing choices are preserved. Leave it off. Client integrity checks and online compatibility cannot be guaranteed. If the client rejects the changes, restore the mod and verify game files through Steam.

## Build and licenses

From the repository root in PowerShell with Python 3.15 x64, follow the [clean build commands](docs/BuildCommand.txt). They create a virtual environment and an EXE in `dist/`. Once dependencies are installed, use `.\.venv\Scripts\python.exe run.py` to run the source.

[Development and tests](CONTRIBUTING.md) · [Local files and network use](SECURITY.md) · [GPL-3.0-or-later](LICENSE) · [Third-party notices](THIRD_PARTY.md)

Chameleon is an independent project. Dota 2 and its game content belong to Valve and their respective rights holders.
