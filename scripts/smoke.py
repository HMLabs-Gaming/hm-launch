"""Windows startup test using a new app database and WebView2 profile."""
import ctypes
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from prepare import require, windows_version
from verify import TARGET


def main_window(pid, expected_title="HM Launch"):
    user32 = ctypes.windll.user32
    windows = []
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

    @callback
    def inspect(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, title, len(title))
            if title.value == expected_title:
                windows.append(hwnd)
        return 1

    user32.EnumWindows(inspect, 0)
    return windows[0] if windows else None


def verify_network(log):
    hosts = set(log.read_text(encoding="utf-8").lower().splitlines())
    require("tauri.localhost" in hosts and "ipc.localhost" in hosts, "Incomplete WebView2 trace")
    for marker in ("sentry.io", "tally.so", "ads.modrinth", "analytics.modrinth", "google-analytics.com",
                   "googletagmanager.com", "doubleclick.net", "api.curseforge.com", "intercom.io",
                   "intercomcdn.com", "intercom.com"):
        require(not any(marker in host for host in hosts), f"Unexpected WebView2 traffic: {marker}")
    print("Observed WebView2 hosts:", sorted(hosts))


def run(source):
    require(sys.platform == "win32", "Windows required")
    require(not ctypes.windll.user32.FindWindowW("eu.hmlabs.hmlaunch-sic", "eu.hmlabs.hmlaunch-siw"),
            "HM Launch already running, refusing to reuse its profile")
    exe = (source / TARGET / "HM Launch.exe").resolve(strict=True)
    root = Path(tempfile.mkdtemp(prefix="hm-launch-smoke-"))
    data = root / "data"
    webview = root / "webview"
    data.mkdir()
    webview.mkdir()
    env = os.environ.copy()
    for key in ("THESEUS_CONFIG_DIR", "WEBVIEW2_BROWSER_EXECUTABLE_FOLDER", "GH_TOKEN", "GITHUB_TOKEN",
                "HM_LAUNCH_CURSEFORGE_KEY_FILE"):
        env.pop(key, None)
    require(os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted",
            "The native network test requires an isolated GitHub-hosted runner")
    env.update(HM_LAUNCH_CONFIG_DIR=str(data), WEBVIEW2_USER_DATA_FOLDER=str(webview),
               HM_LAUNCH_CI_SMOKE="1", RUST_LOG="theseus=info,theseus_gui=info")
    process = subprocess.Popen([str(exe)], cwd=root, env=env)
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            require(process.poll() is None, "App exited before startup")
            window = main_window(process.pid)
            if window and (data / "app.db").is_file() and (webview / "EBWebView/Default/Preferences").is_file():
                break
            time.sleep(1)
        else:
            raise TimeoutError("App window, database or isolated WebView2 unavailable")
        from windows_icons import window_icon
        ico = (source / "apps/app/icons/hm-launch.ico").read_bytes()
        window_icon(window, ico, 0)
        window_icon(window, ico, 1)
        time.sleep(8)
        second = subprocess.Popen([str(exe)], cwd=root, env=env)
        try:
            require(second.wait(timeout=15) == 0 and process.poll() is None, "Single-instance check failed")
        finally:
            if second.poll() is None:
                second.kill()
                second.wait()
        with sqlite3.connect((data / "app.db").as_uri() + "?mode=ro", uri=True) as db:
            require(db.execute("SELECT count(*) FROM _sqlx_migrations").fetchone()[0] > 0, "Empty database")
            require(db.execute("SELECT count(*) FROM app_analytics").fetchone()[0] == 0, "Analytics ID created")
        require((data / "launcher_logs").is_dir() and (data / "profiles").is_dir(), "Missing local directories")
        require(ctypes.windll.user32.PostMessageW(window, 0x10, 0, 0), "Could not close app window")
        require(process.wait(timeout=20) == 0, "App did not exit cleanly")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    version = (data / "app-version.txt").read_text(encoding="utf-8")
    require(version == windows_version(os.environ["HM_TAG"]), f"Unexpected Tauri version: {version}")
    print(f"Verified Tauri updater version {version}")
    verify_network(data / "webview-hosts.log")
    print("Isolated startup, single instance, clean shutdown and privacy checks passed")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
