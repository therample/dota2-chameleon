# Security and privacy

Chameleon 16.2.3 runs locally with the current user's permissions. Use a standard Windows account. The application reads installed game archives. Applying a selection creates a mod under `game/chameleon_tool` and registers it in `gameinfo_branchspecific.gi`. A selection can also change a marked section of `autoexec.cfg` and loose cursor files. The legacy integrity-file option defaults to off for new profiles. Existing profiles keep their setting. Restore before uninstalling or switching installations.

## Data on disk

Cursor backups in `backups/cursor/` are grouped by a digest of the installation path. Chameleon compares the installed and original file digests before restoring them. If a file changed outside Chameleon, keep both copies and inspect the conflict. Before upgrading, use **Restore** in the old version on the original installation. Older cursor manifests have no installation identifier.

`%USERPROFILE%\.chameleon` holds configuration, favorites, presets, backups, logs, the local catalog and cached files. The advanced `CHAMELEON_HOME` environment variable overrides this location. Protect the profile as you would other application data. Back it up before troubleshooting. Keep backups until the game has been restored.

## Network features

- Update checks read the public `version` file on GitHub and offer a link to Releases. Installation is manual.
- Hero and item artwork can use Steam, the Steam Community Market and the Dota 2 wiki, depending on image settings. Searches can include the item name.
- The interface ships with local fonts. It may fetch pinned WOFF2 subsets from Google Fonts in the background. See [font cache details](docs/fonts.md).
- Discord Rich Presence can share current activity through the local Discord client. Turn it off in Settings to opt out. Project links open in the system browser.

## Reporting a problem

Use [GitHub's private security reporting page](https://github.com/therample/dota2-chameleon/security/advisories/new) if enabled. Otherwise ask the maintainer for a private contact channel without posting sensitive details. Include the release version, steps, impact and a minimal example. Redact personal paths, account identifiers and launch parameters. Avoid sharing profiles, backups, game archives or full logs publicly.
