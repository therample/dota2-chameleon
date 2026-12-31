<p align="center">
  <a href="README.md" lang="ru">Русский</a> &nbsp; / &nbsp; <strong>English</strong>
</p>

<h1 align="center">
  <img src="docs/assets/banner.svg" width="100%" alt="Chameleon · Dota 2">
</h1>

<p align="center">
  <strong>Custom loadouts for Dota 2</strong><br>
  Choose hero cosmetics, map effects and sound packs from your local game files.
</p>

<p align="center">
  <a href="https://github.com/therample/dota2-chameleon/releases/latest"><img src="docs/assets/windows.svg" width="152" alt="Download for Windows x64"></a>&nbsp;<a href="CHANGELOG.md"><img src="docs/assets/release.svg" width="108" alt="Chameleon 16.2.3 changelog"></a>
</p>

<p align="center">
  <a href="ANTIVIRUS_notice_en.md">SHA-256</a> &nbsp; · &nbsp;
  <a href="TROUBLESHOOTING.md">Help</a> &nbsp; · &nbsp;
  <a href="LICENSE">GPL-3.0+</a>
</p>

<details>
<summary><strong>Preview the app</strong></summary>

![Chameleon 16.2.0 home screen in Russian](docs/assets/interface.png)

</details>

# <a name="quick-start"></a><img src="docs/assets/sections/start.en.svg" width="100%" height="72" alt="Quick start">

**Windows 10/11 x64** · Steam · Dota 2

Chameleon writes your selection to a separate VPK. Changes are local and your account inventory stays the same.

## 1. Download and run

Close Dota 2. If you're upgrading, save your loadout in **Presets** and click **Restore** in the old version.

Download `Chameleon-16.2.3-win-x64.exe` and the matching `.sha256` file from the [same release](https://github.com/therample/dota2-chameleon/releases/latest). [Check the checksum](ANTIVIRUS_notice_en.md) and run the EXE.

## 2. Build your loadout

Wait for the catalog to load. If Chameleon can't find Dota 2, select the installation folder containing `game\dota\pak01_dir.vpk`.

- Pick the interface language in **Settings**. Item names have a separate language setting that takes effect after a restart.
- Choose items in **Heroes** and **Catalog**. Disable unwanted changes in **Selected**.
- Save your loadout in **Presets** to reuse it later.

## 3. Apply your changes

After upgrading, load your saved preset. To use a custom announcer and mega-kills, equip the default items in both Dota 2 slots. They will show the names and icons of your picks once you apply the loadout.

Click **Apply** and review **Settings → Last result**. In 16.2.3, a model swap at the stock path carries over the selected item's name and rarity along with any available icon. The installed game's localization files supply the name.

For a partial build, check the report for skipped items and styles. If nothing could be applied, the previous mod stays in place. Restart Chameleon after a game update before rebuilding. Click **Launch** to send the current launch parameters to Steam.

> **By default, exiting Chameleon removes the mod and clears the current selection.** Keep Chameleon open until the game closes or turn off **Restore on exit**. Saved presets remain available.

# <a name="features"></a><img src="docs/assets/sections/features.en.svg" width="100%" height="72" alt="Features">

| Section | What you can do |
|:---|:---|
| **Heroes** | Choose items by slot, persona parts, supported styles, gems and effects. |
| **Catalog** | Customize couriers, courier effects, wards, terrain, weather, the HUD and teleports. Choose announcer and mega-kill packs independently, step through their lines and preview music. |
| **World** | Set a river color or menu background. Use PNG, JPEG or VP9 WebM up to 14 MB. Video conversion needs external [FFmpeg](https://ffmpeg.org/). |
| **Settings** | Pick image sources, resource packing, rendering and update behavior. Use the mod switch to pause an installed mod. |
| **Launch** | Save launch parameters separately from item presets. Manual edits take effect immediately. |

<details>
<summary><strong>Requirements, mod size and image sources</strong></summary>

- The app needs write access to the game installation and space for temporary extraction, the cache and the mod. The minimum window size is 1000 × 640 logical pixels. The EXE includes Python.

- **Minimal packing** adds replacements. **Full packing** also copies resolved dependencies and uses more space.
- For local artwork, choose the game as the image source for both heroes and items.
- If the catalog is already loaded, restart Chameleon after changing the game folder. Switching renderers also requires a restart.

</details>

# <a name="restore-and-limitations"></a><img src="docs/assets/sections/restore.en.svg" width="100%" height="72" alt="Restore and limitations">

To remove the mod manually, close the game and click **Restore**. Do this before removing the EXE.

- The catalog depends on the game build. Some entries lack artwork, models or usable recordings. An event in a voice pack may never trigger in a match.
- Changes targeting the same slot or file can conflict. Regular and team teleports are mutually exclusive. Avoid running multiple mod managers together.
- The legacy `dota.signatures` option defaults to off for new profiles. Existing choices are preserved. Leave it off. Client integrity checks and online compatibility cannot be guaranteed. If the client rejects the changes, restore the mod and verify game files through Steam.

<details>
<summary><strong>Which files does Chameleon change?</strong></summary>

Chameleon writes `game\chameleon_tool\pak01_dir.vpk` and edits `gameinfo_branchspecific.gi`. Some effects use a managed `autoexec.cfg` section. Cursor packs use separate files with backups. Settings and backups are stored in `%USERPROFILE%\.chameleon`.

[More on local files and network use](SECURITY.md)

</details>

# <a name="build-from-source"></a><img src="docs/assets/sections/build.en.svg" width="100%" height="72" alt="Build from source">

From the repository root in PowerShell with Python 3.15 x64, follow the [clean build commands](docs/BuildCommand.txt). They create a virtual environment and an EXE in `dist/`. After installing the dependencies, run the app from source with the following command.

```powershell
.\.venv\Scripts\python.exe run.py
```

[Development and tests](CONTRIBUTING.md) · [Third-party notices](THIRD_PARTY.md) · [GPL-3.0-or-later license](LICENSE)

---

Chameleon is an independent project. Dota 2 and its game content belong to Valve and their respective rights holders.
