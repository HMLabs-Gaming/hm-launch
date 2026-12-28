# HM Launch

**Your Minecraft Java instances, modpacks and screenshots in one place.**

HM Launch is a free, open-source Minecraft: Java Edition launcher for Windows, based on the Modrinth App. It brings the familiar Modrinth experience to a cleaner, customizable launcher without in-app ads or optional analytics.

[Download for Windows](https://github.com/HMLabs-Gaming/hm-launch/releases/latest) | [All releases](https://github.com/HMLabs-Gaming/hm-launch/releases) | [Website](https://hmlabs.eu/launch/)

## Features

- **Discover and play:** Browse Modrinth mods, modpacks, resource packs, and shaders directly in the launcher.
- **Manage your instances:** Keep different Minecraft versions, mod loaders, and modpacks organized in one library.
- **Make it yours:** Choose your accent color, theme, and whether to show the hosting section.
- **Less clutter:** No in-app advertising, news feed, Modrinth+ promotions, or optional app analytics.
- **Stay connected:** Manage your skins, screenshots, and friends, with HM Launch Discord Rich Presence.
- **Independent installation:** Use HM Launch alongside the official Modrinth App without sharing their local profiles or settings.
- **Stay up to date:** HM Launch checks for signed updates from its own GitHub releases.

CurseForge integration is in development and requires an authorized API key before it can be enabled for public use.

## Download

HM Launch currently supports **Windows x64**.

1. Open the [latest GitHub release](https://github.com/HMLabs-Gaming/hm-launch/releases/latest).
2. Download the `-windows-x64-setup.exe` installer and run it.
3. Sign in with your Minecraft account and start playing.

The installer is not Authenticode-signed, so Windows SmartScreen may display a warning. Release assets include SHA-256 checksums, the corresponding source code, and a Tauri update signature for in-app updates.

## Development

HM Launch follows stable releases of the Modrinth App and applies a maintained set of changes. GitHub Actions builds and tests each update before publication. Source archives and build instructions accompany releases.

For local builds and maintenance, see the [maintainer guide](https://github.com/HMLabs-Gaming/hm-launch/blob/hm-control/docs/MAINTENANCE.md).

<details>
<summary>Build from source</summary>

Use Windows x64, Python 3.11+, Git, MSVC with the Windows SDK, JDK 17, and the upstream Node, pnpm and Rust versions. From the control directory, run the commands below for the reviewed baseline (see `baseline.json` for its tag and SHA):

```powershell
$baseline = Get-Content baseline.json -Raw | ConvertFrom-Json
python -B scripts/test_pipeline.py
python -B scripts/prepare.py upstream $baseline.tag $baseline.sha --fetch
python -B scripts/verify.py upstream $baseline.tag $baseline.sha
./scripts/build.ps1 -Source upstream -Tag $baseline.tag -Sha $baseline.sha
```

</details>

## License and credits

HM Launch is an independent fork of the [Modrinth App](https://github.com/modrinth/code), licensed under GPL-3.0-only. Thanks to the Modrinth team and all upstream contributors. See the upstream license and copying notices in the corresponding source archive for details about separately licensed assets.

HM Launch is maintained by [HMLabs](https://hmlabs.eu/) and is not affiliated with or endorsed by Modrinth, Mojang, or Microsoft.
