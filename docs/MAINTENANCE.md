# HM Launch maintenance guide

For maintainers only. The public release pipeline is live. This guide includes historical one-time setup instructions and local reproduction commands; do not re-run the initial setup on the existing repository. The active workflow and baseline manifest are authoritative for current versions, paths and release gates.


This directory is the entire control tree for **hm-control**. HM Launch is an independent HMLabs fork of Modrinth App. The reviewed baseline is [Modrinth App v0.25.1](https://github.com/modrinth/code/releases/tag/v0.25.1), commit `40db6f53103793ff08b8b725e09094a7091bba91`. The app uses GPL-3.0-only. See the upstream LICENSE and COPYING files for exceptions and trademark notices.

## Review and activation

The local review copy lives under `target/hm-control`, outside the tracked Phase-1 tree. Copy this directory to a **new empty directory outside the upstream checkout** before advancing. Keep all 76 changes on `hm-launch/phase-1`. The fourteen ordered patches, baseline manifest, scripts, README, .gitattributes and the single workflow are the only control files. Include hidden files. Never copy the upstream .github directory into this tree.

The initial setup below is retained for reference. It has already been completed: hm-control is the default branch and signed releases are active. Do not repeat initial setup on the live repository. Disable Actions under Settings > Actions > General before the first push. Check the existing workflows and disable inherited workflows individually. Do not copy upstream workflows or any .git directory. In a separate empty directory containing only this control tree, create an independent root history.

```powershell
git init -b hm-control
git remote add origin https://github.com/HMLabs-Gaming/hm-launch.git
git add .gitattributes .github/workflows/hm-launch.yml README.md baseline.json patches scripts
git diff --cached --stat
git ls-files .github/workflows
git commit -m "Prepare HM Launch Windows release automation"
git push -u origin hm-control
```

Before committing, check that the only listed workflow is `.github/workflows/hm-launch.yml`. Set **hm-control** as the GitHub default branch after review. Protect it against unreviewed changes and restrict write access. After switching, allow GitHub-owned actions pinned to full commit SHAs and set the default token to read-only. Disable write tokens and secret access for fork PRs. Keep both publication variables unset. Enable Actions only after verifying the default branch, the old workflows and the new workflow. The separate signing job uses HM_TAURI_SIGNING_KEY. The build never receives it. No personal token or CurseForge secret is required. Only the default branch supplies scheduled workflows. The control workflow has no push or pull request trigger. Avoid pushing or dispatching upstream branches and tags. A default-branch change alone does not disable old push-triggered workflows on other refs. Keep the upstream checkout and official tags out of the fork's automation history. No force push or branch reset is needed.

## Release gates

The compatibility job runs on a separate fresh GitHub-hosted Windows VM. It verifies the artifact and the pinned official Modrinth App 0.25.1 installer, then checks the two uninstall records, concurrent windows and separate profile directories. It reinstalls HM Launch and removes it, checking that the official executable, database, modrinth protocol and .mrpack associations survive. No user login is involved. A failing compatibility test blocks publication.

- Every hour at minute 17 UTC the workflow checks the official release list. It accepts published, stable Modrinth App releases with exact vX.Y.Z tags, compares versions numerically and resolves annotated tags to commits. It fails on a moved baseline, an unsafe ref or a mismatch between the API and Git fetch. A published HM release skips that version. A draft, prerelease or stand-alone tag blocks publication and requires review. A manual dry run can rebuild an already published version.
- In a fresh setup, leave both repository variables unset. Scheduled runs then only discover updates. A manual dispatch on hm-control with **dry_run=true** builds and verifies the build artifacts without publishing. Review the build logs, SHA256SUMS.txt, provenance and source archive.
- Before first publication, Henry must review the installer and source, test installation, parallel launch, manual update and uninstall alongside the official app, confirm its protocol and file associations survive, and test Microsoft login, optional Modrinth login, friends and downloads. Confirm permission for the OAuth flows. No live account is used by CI. The Modrinth login uses loopback only. The updater is independent of the official Modrinth updater, and the installer without Authenticode may trigger SmartScreen.
- For the first release, set only **HM_PUBLISH_ENABLED=true** and dispatch manually with **dry_run=false** and both **reviewed_sha** and **reviewed_control** set to the exact upstream and hm-control commits from the reviewed run summary. The workflow rebuilds and checks both commits before creating a draft and before publication. The original first release was v0.25.1-hm.1; the updater-enabled bootstrap release is v0.25.1-hm.2. If a newer upstream version appeared before review, review it and update the baseline and patches first. A dispatch fetches the latest stable version again and refuses to publish a different commit.
- After confirming the first release, set **HM_AUTO_PUBLISH=true** as well. A scheduled publication also requires the first published, non-draft HM release for the reviewed baseline. Remove either variable to stop automatic publication. Removing HM_PUBLISH_ENABLED also disables manual publication.
- Discovery and build have read-only contents permissions. The Windows job has no signing credentials, persisted Git credentials or publishing token. The separate Linux publish job checks out only control scripts, validates artifact names, checksums, signatures and provenance, and rechecks the release and Git refs. It creates a private draft, uploads the release files to the exact draft ID through GitHub's official release assets API and verifies GitHub's SHA-256 digests before making it public. Never execute downloaded binaries in the write job. On failure check Actions notifications and the summary. A partial draft stays private and blocks duplicate releases until Henry reviews it. No third-party publishing service or automatic patch conflict resolution is used. On public repositories GitHub can suspend scheduled runs after 60 days without repository activity. Check the Actions tab if runs stop. Users install the first updater-enabled release manually. Later versions are offered in the app.

## Reproduce locally

Use Python 3.11+, Git, Windows x64, MSVC and the Windows SDK, Temurin JDK 17, the Node version from .nvmrc and Corepack. Rust and pnpm use the exact upstream pins. The build reads only public endpoint URLs from packages/app-lib/.env.prod. Dependency installs use the upstream lockfiles. The Tauri command runs the upstream frontend type check and Vite build, then Cargo and NSIS. The build also runs the appearance tests and Rust CurseForge fixtures. The local release profile uses Thin LTO and 16 codegen units. The app version is the upstream version. The GitHub release tag adds -hm.1. Upstream Rust crate versions retain their checked-in values, including 1.0.0-local for this baseline.

Run the following from the control directory. Use a fresh path for the upstream checkout and close HM Launch first. No installer is launched.

```powershell
python -B scripts/test_pipeline.py
python -B scripts/release.py plan
$tag = 'v0.25.1'
$sha = '40db6f53103793ff08b8b725e09094a7091bba91'
python -B scripts/prepare.py upstream $tag $sha --fetch
python -B scripts/verify.py upstream $tag $sha
./scripts/build.ps1 -Source upstream -Tag $tag -Sha $sha
```

For a local review of the already built Phase-1 EXE, use the original checkout path instead of upstream and run verify.py with --output. The smoke test runs on a disposable GitHub-hosted Windows runner. It uses temporary app and WebView2 profiles, checks both window icons, a fresh database and single-instance behavior, and verifies WebView2 request hostnames. The opt-in observer only records hostnames in the isolated test profile. The optional test_run_id input repeats compatibility checks on a previous candidate without enabling publication. It does not cover all native requests, login, installation or uninstall. An unavailable desktop or inconclusive trace blocks publication. The icon checks compare all RGBA pixels with the source, then verify all icon resources in the app and installer. The Windows installer script is checked for current-user registry and shortcut names, isolated deletion targets, absence of protocol and file associations, and the x64 app payload. The NSIS bootstrap itself is a 32-bit PE.

The source ZIP contains the patched Git index under source/ and the control files under control/. The source tree includes upstream files for reproducibility, including its original workflows as archive contents only. Do not copy those workflows into the control branch. Review licenses and notices, dependencies and build instructions before distribution. The release includes the installer without Authenticode, full corresponding source ZIP, SHA256SUMS.txt, provenance.json, the updater signature and latest.json. For v0.25.1-hm.1 the filenames are hm-launch-0.25.1-hm.1-windows-x64-setup.exe and hm-launch-0.25.1-hm.1-source.zip. The NSIS output retains its original local filename. To preview the build artifacts from a patched checkout with verified build outputs, run python -B scripts/package.py upstream $tag $sha local-preview from a directory without an existing artifacts folder. Local previews cannot be published.

## HMLabs appearance and CurseForge review

The originals are distributed as apps/app-frontend/public/hm-launch.png (1024 pixels) and hm-launch-background.png (512 pixels). The Windows ICO uses nearest-neighbor sampling of the transparent 1024-pixel original. All ten sizes retain the original alpha channel. The 256px first entry is the small Tauri window icon. Windows loads the large icon from resource 32512 at the system icon size. The smoke test checks both handles and their pixels. To inspect an open HM Launch window from the local project root, run python -B target/hm-control/scripts/diagnose_taskbar.py. The EXE, shortcuts, installer and uninstaller use this same ICO. The background variant remains the web favicon. The splash no longer loads the upstream cube. The welcome page and settings use the supplied symbol.

The news feed and sidebar section have been removed. The Behavior setting Show Modrinth Hosting tab defaults to on and controls the left navigation entry. Appearance offers a color picker with hex input and reset. The app persists both settings locally. The color adjusts to maintain contrast on light and dark surfaces. CurseForge uses its own orange while its search and details are open, restoring the global choice on exit.

CurseForge is optional. The desktop launcher uses the official REST API from native Rust. The key stays outside the webview and is sent only to api.curseforge.com in the x-api-key header. The app never derives a CDN URL. There is no key in the build, workflow, archive or configuration defaults. Without an authorized private key file, the provider displays an unavailable state and does not search. Only for approved local testing, set HM_LAUNCH_CURSEFORGE_KEY_FILE to the absolute path of a private, access-controlled file outside the repository and instance directories. The file must contain only the authorized credential. Do not copy it into a game, build, distribution or CI secret. The official third-party terms prohibit sharing the key. Obtain explicit permission from Overwolf for a public desktop distribution model before enabling it for users. Do not assume a proxy or a shared key is permitted.

After written approval for your own local use, create a private plain-text file containing only the approved key. Restrict its permissions to your account. From a new PowerShell session, with HM Launch closed, run the following using your private file path. The path is scoped to the session. A normal launch without the variable leaves CurseForge disabled.

```powershell
$env:HM_LAUNCH_CURSEFORGE_KEY_FILE = Join-Path $env:LOCALAPPDATA 'HMLabs-private/curseforge.key'
& "$env:LOCALAPPDATA/HM Launch/HM Launch.exe"
Remove-Item Env:HM_LAUNCH_CURSEFORGE_KEY_FILE
```

The provider searches modpacks, mods, resource packs and shaders. Modpacks create a new local unmanaged instance. For compatible content select an unlocked, installed, unmanaged local instance. Required dependencies are resolved by project ID, exact pack pins take precedence, and optional files are skipped. The native client validates distribution flags, file identity, HTTPS CDN host, sizes and SHA-1 before applying files. ZIP overrides are bounded, checked for unsafe paths and extracted into a temporary directory. The app does not import provider IDs into Modrinth links. It does not yet support automatic CurseForge updates, managed instances, or a full live compatibility matrix. Test with an authorized key before relying on live installs.

Official references

- https://docs.curseforge.com/rest-api/
- https://support.curseforge.com/support/solutions/articles/9000207405-curseforge-3rd-party-api-terms-and-conditions

## Maintaining the patch series

The baseline manifest pins patch digests, the exact base SHA and all 113 changed paths, including deletions, plus both lockfiles. The first three patches preserve the original fork. Patch 04 replaces the placeholder with the supplied HMLabs artwork and a ten-size, nearest-neighbor ICO. Patch 05 adds local display preferences. Patches 06 and 07 add the native CurseForge client and desktop integration. Patch 08 sets the large Windows window icon explicitly. Patch 09 keeps the animated provider tabs mounted across Discover routes. Patch 10 removes the news feed and adds a local Hosting tab preference. Patch 11 removes the Modrinth+ menu promotion and hides the membership badge in desktop profiles. Patch 12 uses Discord application 1586921643098243286 and the hm_launch art asset. Upload apps/app-frontend/public/hm-launch.png as hm_launch in that application's Rich Presence settings. Patch 13 adds an opt-in WebView2 network test for the disposable CI runner. Patch 14 enables signed HM Launch updates. Keep .gitattributes so Git does not rewrite patch line endings. On the baseline, every changed path must match the validated bytes. For a newer release, every patch must pass git apply --check and git apply --index, the expected path set must match and only the Tauri version is adapted. All packaged checks remain mandatory. Review conflicting upstream changes in a fresh checkout and regenerate the affected patch and manifest deliberately. Never substitute a nightly, relax the guards or auto-merge conflicts.


## Signed updates

The multi-platform bootstrap tag is v0.25.1-hm.3. Patch 16 adds panel hosting. The manually reviewed v0.25.1-hm.4 uses Windows version 0.25.2-hm.4 so 0.25.1 clients see the update and stable 0.25.2 supersedes it. The scheduler skips the pinned base and handles new upstream releases. Subsequent upstream versions use vX.Y.Z-hm.1. The Windows app checks the GitHub latest.json endpoint on startup and hourly. The user chooses when to install. The signing job uses the locked Tauri CLI and the repository secret HM_TAURI_SIGNING_KEY. The publishing job independently verifies the signature, version, URL and public key. Keep updater.pub and signer/ with the control files. Only the public key belongs in the source archive. A new signing key requires a planned migration for existing clients.

## Platform builds

The release requires all three additional matrix jobs. Linux builds run on native x86_64 and aarch64 Ubuntu runners. Each produces an AppImage, DEB and RPM, validates the formats and runs the extracted DEB in an isolated graphical session. Windows ARM64 is cross-compiled on an x64 Windows runner with MSVC. Only Windows publishes signed in-app updates. The signing job receives only the verified packages and generates the two Windows feed entries. SHA256SUMS.txt covers all eight binaries and the source archive.

The parallel Flatpak preview jobs fetch the exact patched source and populate the Cargo vendor tree, pnpm store, registry metadata and both Gradle dependency caches. Flatpak Builder builds offline with GNOME 51 and installs the bundle on a disposable runner. The test expects a new database and a visible HM Launch window. The two bundles and screenshots are retained as Actions artifacts for seven days, outside the signed release. The first successful run was [52422445998](https://github.com/HMLabs-Gaming/hm-launch/actions/runs/52422445998).

For a Flathub submission, replace the local input directory with pinned public sources for the app and each build dependency. Validate the public-source manifest in a clean environment before submitting it for review. The upstream metadata and screenshot are in flatpak/. Update the AppStream release entry for each submission. Flathub decides whether the fork offers enough distinctive functionality.
