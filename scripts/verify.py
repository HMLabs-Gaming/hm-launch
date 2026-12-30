"""Fail closed on identity, integration or packaging drift."""
import argparse
import json
import re
import struct
from pathlib import Path

from prepare import BASE, digest, release_tag, require, validate, windows_version
from icons import verify as verify_icons

TARGET = Path("target/x86_64-pc-windows-msvc/release")


def text(path):
    return path.read_text(encoding="utf-8")


def markers(path, required=(), forbidden=()):
    data = text(path)
    for marker in required:
        require(marker in data, f"Missing {marker} in {path}")
    for marker in forbidden:
        require(marker.lower() not in data.lower(), f"Forbidden {marker} in {path}")


def verify_source(source, tag, sha):
    validate(tag, sha)
    app = source / "apps/app"
    linux = json.loads(text(app / "tauri.linux.conf.json"))
    require(linux["mainBinaryName"] == "hm-launch" and linux["build"]["features"] == []
            and linux["plugins"] == {"updater": None}
            and linux["bundle"]["targets"] == ["appimage", "deb", "rpm"], "Unexpected Linux configuration")
    ui = source / "apps/app-frontend/src"
    lib = source / "packages/app-lib/src"
    markers(lib / "state/discord.rs",
            ('DISCORD_APPLICATION_ID: &str = "1586921643098243286"', "DiscordIpcClient::new(DISCORD_APPLICATION_ID)",
             '.name("HM Launch")', '.large_image("hm_launch")', '.large_text("HM Launch")', "if !settings.discord_rpc"),
            ("1123683254248148992", "modrinth_simple", "Modrinth Logo"))
    config = json.loads(text(app / "tauri.conf.json"))
    require(config["identifier"] == "eu.hmlabs.hmlaunch" and config["version"] == tag[1:],
            "Unexpected app identifier or version")
    require(config["productName"] == config["mainBinaryName"] == "HM Launch", "Unexpected binary name")
    bundle = config["bundle"]
    require(bundle["publisher"] == "HMLabs" and bundle["targets"] == ["nsis"] and
            bundle["icon"] == ["icons/hm-launch.ico"] and
            bundle["windows"] == {"nsis": {"installMode": "currentUser",
                "installerIcon": "icons/hm-launch.ico", "uninstallerIcon": "icons/hm-launch.ico"}}, "Unexpected installer configuration")
    require(config.get("plugins") == {"updater": {
        "pubkey": text(Path(__file__).resolve().parents[1] / "updater.pub").strip(),
        "endpoints": ["https://github.com/HMLabs-Gaming/hm-launch/releases/latest/download/latest.json"],
        "windows": {"installMode": "passive"}}}, "Unexpected updater key or feed")
    require(not bundle.get("fileAssociations") and
            not bundle.get("createUpdaterArtifacts") and config["build"].get("features") == ["updater"],
            "Unexpected plugin, association, feature or updater")
    require(not (app / "tauri.windows.conf.json").exists(), "Unexpected Windows override")
    security = config["app"]["security"]
    require(security["capabilities"] == ["core", "plugins"], "Unexpected capabilities")
    markers(app / "tauri.conf.json", forbidden=("ModrinthApp", "modrinth://", "updates.json", "sentry.io", "tally.so"))
    markers(app / "capabilities/plugins.json", ('"updater:allow-check"',), ("ads:", "deep-link:"))
    require([p for p in json.loads(text(app / "capabilities/plugins.json"))["permissions"]
             if isinstance(p, str) and p.startswith("updater:")] == ["updater:allow-check"], "Unexpected updater grants")
    markers(app / "src/main.rs", ("State::init(app.config().identifier.clone())",
            "on_webview_ready(observe_smoke_requests)", "HM_LAUNCH_CI_SMOKE", "webview-hosts.log",
            "app-version.txt", "webview.app_handle().package_info().version",
            "set_large_window_icon(hwnd)", "SendMessageW(hwnd, WM_SETICON, kind", "ICON_BIG",
            "tauri_plugin_single_instance::init", "tauri_plugin_http::init", "api::friends::init()"),
            ("api::ads::init", "tauri_plugin_deep_link::init", "analytics::drain_events"))
    markers(app / "src/panels.rs", ("keyring::Entry::new", "redirect(reqwest::redirect::Policy::none())",
            ".https_only(true)", "Kind::Pelican", "Kind::Pterodactyl", "panel_console", "panel_disconnect"))
    markers(ui / "platform/adapters/hosting/servers-page.vue", ("<PanelList", "<PanelCards", "ServersManagePageIndex"))
    markers(ui / "features/panels/PanelPlay.vue", ("HostingPlayCard", "startJoinServer", "savePanelPack", "install_create_instance"))
    markers(ui / "features/panels/hosting-links.ts", ("https://modrinth.com/hosting#plan", "https://hmlabs.eu/launch/docs/servers/"))
    markers(ui / "features/panels/PanelList.vue", ("openHostingPlan", "ToolbarTabs", "messages.newServer"))
    markers(ui / "platform/adapters/hosting/servers-page.vue", ("ServersPreview", "on-new-server", "external-plan"), ("billing_internal", "stripePublishableKey"))
    markers(ui / "features/hosting/prefetch.ts", ("serverListQueryOptions",), ("billing_internal",))
    markers(ui / "config.ts", forbidden=("stripePublishableKey",))
    markers(source / "packages/ui/src/layouts/wrapped/hosting/manage/index.vue", ("checkoutEnabled", "props.onNewServer", "startNewServer"))
    markers(ui / "App.vue", ('to="/hosting/manage"',), ('to="/panels"',))
    markers(ui / "features/panels/PanelContent.vue", ("getProjectVersions", "get_search_results_v3", "action: 'install'",
            "ContentPageLayout", "BrowsePageLayout", "prevent-unlock", "sidebar-teleport-target", "identify(", "installVersion: replaceVersion"))
    markers(ui / "features/panels/ServerView.vue", ("HostingOverviewContent", "HostingBackupHistory",
            "AccessTable", "PanelFiles", "consoleStream", "lock_backup", "delete_backup", "set_startup", "event.type === 'stats'"))
    markers(ui / "features/panels/PanelFiles.vue", ("FilePageLayout", "provideFileManager", "confirmDiscardChanges"))
    markers(ui / "platform/app-lib/panels/commands.ts", ("panel_connect", "panel_action", "panel_console", "panel_save_pack"))
    markers(app / "build.rs", forbidden=('"ads"', "reset_analytics_installation_id"))
    markers(lib / "state/mod.rs", ("settings.telemetry = false;",), ("migrate_legacy_data", "app_analytics::init"))
    markers(lib / "state/dirs.rs", ("HM_LAUNCH_CONFIG_DIR", "join(app_identifier)"), ("THESEUS_CONFIG_DIR",))
    markers(lib / "launcher/sandbox.rs", ("SANDBOX_API_PORT: u16 = 28882",))
    markers(lib / "api/analytics.rs", ("pub fn add_event(_source: &'static str, _event: AppEventType) {}",),
            ("create_event(", "drain_events", "opt_in("))
    markers(app / "src/api/oauth_utils/auth_code_reply.rs", ("tcp_listen_any_loopback()", "nonce == expected_nonce"),
            ("submit_deeplink", "modrinth://"))
    markers(app / "src/api/shortcuts/mod.rs", ("hm-launch://launch/instance",), ("modrinth://",))
    markers(lib / "api/handler.rs", ('strip_prefix("hm-launch://")',), ("modrinth://",))
    markers(ui / "App.vue", ("showAds: ref(false)", "adConsentAvailable: ref(false)",
            'v-if="showHostingTab"\n\t\t\t\tv-tooltip.right="formatMessage(messages.modrinthHosting)"',
            "plugin:updater|check", "await enqueueUpdateForInstallation(update.rid)", "modrinthAccountMenuOptions", "id: 'add-friend'"),
            ("init_ads_window", "SurveyPopup", "modrinth.plus", "upgradeToModrinthPlus", "hasPlus",
             "useHostingIntercom", "intercomBubble", "fetchIntercomToken", "messenger-jwt"))
    markers(ui / "pages/User.vue", ('variant="app"',))
    markers(source / "packages/ui/src/layouts/shared/user-profile/layout.vue",
            (':badges="profileBadges"', "badges & ~UserBadge.MIDAS", "props.variant === 'web' &&"))
    markers(ui / "platform/adapters/hosting/manage/layout.vue", (':enable-surveys="false"',))
    markers(source / "packages/ui/src/layouts/wrapped/hosting/manage/root.vue",
            ("if (props.enableSurveys) {\n\t\tloadTallyScript()", "intercomBubble?.show",
             'v-if="showIntercom"'), ("@intercom/messenger-js-sdk",))
    markers(ui / "app/shell/sidebar/index.vue", ("FriendsList", "AccountsCard"), ("NewsSidebar", "showNews"))
    require(not any((ui / "features/news").glob("*")), "Unexpected news feature")
    markers(ui / "features/settings/display/behavior-settings.vue", ('v-model="showHostingTab"',), ("showNews",))
    markers(ui / "components/ui/SplashScreen.vue", ("/hm-launch.png",), ("cube-bg", "cube.png", "cube-light"))
    markers(ui / "features/library/pages/library-page/components/WelcomeScreen.vue",
            ("Welcome to HM Launch", "/hm-launch.png"), ("modrinthSocialIcon",))
    markers(ui / "features/settings/app-settings-modal/index.vue", ("/hm-launch.png",), ("ModrinthIcon",))
    markers(ui / "composables/use-launch-appearance.ts", ("hm-launch.show-hosting-tab", "hm-launch.accent", "#f16436"))
    markers(ui / "features/curseforge/CurseForgePage.vue", ("access.data.value === true", "CurseForge"))
    markers(ui / "features/browse/pages/DiscoverPage.vue", ("<ToolbarTabs", "<RouterView", "CurseForge", "Modrinth"))
    markers(lib / "api/curseforge.rs", ("HM_LAUNCH_CURSEFORGE_KEY_FILE", "https://api.curseforge.com/v1",
            "x-api-key", "allow_mod_distribution != Some(false)", "verify_hash", "enclosed_name()"))
    for file in ("apps/app/icons/hm-launch.ico", "apps/app-frontend/public/hm-launch.png",
                 "apps/app-frontend/public/hm-launch-background.png"):
        require(digest(source / file) == BASE["files"][file], "Unexpected HM icon")
    verify_icons((source / "apps/app-frontend/public/hm-launch.png").read_bytes(),
                 (app / "icons/hm-launch.ico").read_bytes())
    for path in ("apps/app/src/api/ads.rs", "apps/app/tauri-release.conf.json", "apps/app/nsis/hooks.nsi",
                 "apps/app-frontend/src/helpers/ads.js", "apps/app-frontend/src/helpers/error-reporting.ts",
                 "packages/app-lib/src/state/app_analytics.rs"):
        require(not (source / path).exists(), f"Unexpected {path}")


def verify_output(source, tag, target=TARGET):
    output = source / target
    arm = "aarch64" in str(target)
    arch = "arm64" if arm else "x64"
    nsi = output / f"nsis/{arch}/installer.nsi"
    markers(nsi, ('!define PRODUCTNAME "HM Launch"', '!define MAINBINARYNAME "HM Launch"',
                  '!define MANUFACTURER "HMLabs"', '!define INSTALLMODE "currentUser"',
                  '!define BUNDLEID "eu.hmlabs.hmlaunch"', f'!define VERSION "{windows_version(tag)}"',
                  r'Software\Microsoft\Windows\CurrentVersion\Uninstall\${PRODUCTNAME}',
                  r'Software\${MANUFACTURER}', r'RmDir /r "$APPDATA\${BUNDLEID}"',
                  r'RmDir /r "$LOCALAPPDATA\${BUNDLEID}"', r'CreateShortcut "$DESKTOP\${PRODUCTNAME}.lnk"'),
            ("modrinth://", "ModrinthApp", "Modrinth App", ".mrpack", "APP_ASSOCIATE",
             "APP_UNASSOCIATE", "URL Protocol", r"Software\Classes", "hooks.nsi", "updates.json"))
    require(not re.search(r"(?im)^\s*!(?:macro|define)\s+NSIS_HOOK_", text(nsi)), "Custom installer hook")
    installer = output / "bundle/nsis" / f"HM Launch_{windows_version(tag)}_{arch}-setup.exe"
    require(list(installer.parent.glob("*.exe")) == [installer], "Unexpected installer count")
    for file, machine in ((output / "HM Launch.exe", 0xaa64 if arm else 0x8664), (installer, 0x14c)):
        with file.open("rb") as stream:
            require(stream.read(2) == b"MZ", "Missing PE header")
            stream.seek(60)
            stream.seek(struct.unpack("<I", stream.read(4))[0])
            require(stream.read(6) == b"PE\0\0" + struct.pack("<H", machine), f"Wrong architecture: {file}")
    app_bytes = (output / "HM Launch.exe").read_bytes()
    if arm:
        require(windows_version(tag).encode() in app_bytes, "Missing Windows ARM64 update version")
    require(b"1586921643098243286" in app_bytes and b"1123683254248148992" not in app_bytes,
            "Unexpected Discord application ID")
    from windows_icons import verify_resources
    expected_icons = verify_icons((source / "apps/app-frontend/public/hm-launch.png").read_bytes(),
                                  (source / "apps/app/icons/hm-launch.ico").read_bytes())
    for exe in (output / "HM Launch.exe", installer):
        verify_resources(exe, expected_icons)
    for name in ("INSTALLERICON", "UNINSTALLERICON"):
        require(re.search(rf'!define {name} "[^"]*[/\\]hm-launch\.ico"', text(nsi)), f"Wrong {name}")
    dist = source / "apps/app-frontend/dist"
    markers(dist / "index.html", ("<title>HM Launch</title>", "/hm-launch-background.png"), ("tally.so",))
    require(digest(dist / "hm-launch.png") == BASE["files"]["apps/app-frontend/public/hm-launch.png"],
            "Wrong bundled icon")
    require(digest(dist / "hm-launch-background.png") == BASE["files"]["apps/app-frontend/public/hm-launch-background.png"],
            "Wrong bundled background icon")
    required = {release_tag(tag)[1:], "panel_connect", "panel_action", "panel_console", "panel_save_pack", "plugin:updater|check", "plugin:install|curseforge_search", "plugin:install|curseforge_install",
                "hm-launch.show-hosting-tab", "hm-launch.accent", "plugin:auth|login", "plugin:mr-auth|modrinth_login", "plugin:friends|",
                '"enable-surveys":!1', "enableSurveys&&"}
    for path in dist.rglob("*.js"):
        data = text(path)
        required = {item for item in required if item not in data}
        for item in ("plugin:ads|", "ads-window", "sentry.io",
                     "hm-launch.show-news", "news/feed/articles.json", "modrinth.plus", "app.nav.upgrade-to-modrinth-plus",
                     "launcher-files.modrinth.com/updates.json", "modrinth://auth", "analytics.modrinth.com",
                     "cube-light.webp", "modrinth-social-icon", "x-api-key", "messenger-jwt", "widget.intercom.io",
                     "ykeritl9", "modrinth-hosting-intercom-style"):
            require(item not in data, f"Unexpected {item} in {path}")
    require(not required, f"Missing bundled integrations or survey guard: {required}")
    print(f"Verified NSIS install/uninstall, {arch} payload, UI identity, integrations and privacy")
    return installer


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("tag")
    parser.add_argument("sha")
    parser.add_argument("--output", action="store_true")
    parser.add_argument("--target", choices=["x86_64-pc-windows-msvc", "aarch64-pc-windows-msvc"], default="x86_64-pc-windows-msvc")
    args = parser.parse_args()
    verify_source(args.source, args.tag, args.sha)
    if args.output:
        verify_output(args.source, args.tag, Path("target") / args.target / "release")
