"""Windows startup test using a new app database and WebView2 profile."""
import ctypes
import os
import re
import socket
import winreg
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from prepare import require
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
    data = log.read_text(encoding="utf-8")
    hosts = {urlsplit(url).hostname for url in re.findall(r'"url"\s*:\s*"(https?://[^"]+)"', data)}
    require("tauri.localhost" in hosts and "ipc.localhost" in hosts, "Incomplete WebView2 trace")
    for marker in ("sentry.io", "tally.so", "ads.modrinth", "analytics.modrinth", "google-analytics.com",
                   "googletagmanager.com", "doubleclick.net", "updates.json", "ads-window", "api.curseforge.com"):
        require(marker not in data.lower(), f"Unexpected WebView2 traffic: {marker}")
    print("Observed WebView2 hosts:", sorted(h for h in hosts if h))


def run(source, installed=None, icon=None):
    require(sys.platform == "win32", "Windows required")
    require(not ctypes.windll.user32.FindWindowW("eu.hmlabs.hmlaunch-sic", "eu.hmlabs.hmlaunch-siw"),
            "HM Launch already running, refusing to reuse its profile")
    exe = (installed or source / TARGET / "HM Launch.exe").resolve(strict=True)
    root = Path(tempfile.mkdtemp(prefix="hm-launch-smoke-"))
    data = root / "data"
    webview = root / "webview"
    data.mkdir()
    webview.mkdir()
    env = os.environ.copy()
    for key in ("THESEUS_CONFIG_DIR", "WEBVIEW2_BROWSER_EXECUTABLE_FOLDER", "GH_TOKEN", "GITHUB_TOKEN",
                "HM_LAUNCH_CURSEFORGE_KEY_FILE"):
        env.pop(key, None)
    runner = os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
    env.update(HM_LAUNCH_CONFIG_DIR=str(data), WEBVIEW2_USER_DATA_FOLDER=str(webview),
               WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--log-net-log",
               RUST_LOG="theseus=info,theseus_gui=info")
    if runner:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={port}"
    if runner:
        key_path = r"Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            require(winreg.QueryInfoKey(key)[1] == 0, "Existing WebView2 policy, refusing to override")
            winreg.SetValueEx(key, exe.name, 0, winreg.REG_SZ, env.pop("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"))
        try:
            process = subprocess.Popen([str(exe)], cwd=root, env=env)
            for _ in range(30):
                if (webview / "EBWebView/Default/Preferences").is_file() or process.poll() is not None:
                    break
                time.sleep(1)
        finally:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, exe.name)
    else:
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
        ico = icon or (source / "apps/app/icons/hm-launch.ico").read_bytes()
        window_icon(window, ico, 0)
        window_icon(window, ico, 1)
        if runner:
            trace = root / "requests.json"
            command = (
                "$p = Get-CimInstance Win32_Process -Filter \"Name = 'msedgewebview2.exe'\"; "
                "Write-Output ('WebView2 process count: ' + $p.Count); "
                "Write-Output ('Browser arguments visible: ' + [bool]($p.CommandLine -match 'user-data-dir')); "
                "Write-Output ('Browser belongs to HM Launch: ' + [bool]($p.CommandLine -match 'HM Launch.exe')); "
                f"Write-Output ('Requested debugging flag present: ' + [bool]($p.CommandLine -match 'remote-debugging-port={port}')); "
                f"Write-Output ('Loopback listener: ' + [bool](Get-NetTCPConnection -LocalPort {port} -ErrorAction SilentlyContinue))"
            )
            subprocess.run(["pwsh", "-NoProfile", "-Command", command], check=True, timeout=20)
            subprocess.run(["node", str(Path(__file__).with_name("observe-webview.mjs")), str(port), str(trace)],
                           check=True, timeout=40)
            verify_network(trace)
        else:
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
    if runner:
        print("Isolated startup, single instance, clean shutdown and privacy checks passed")
        return
    for _ in range(30):
        traces = list(webview.rglob("netlog.json"))
        if len(traces) == 1 and traces[0].stat().st_size:
            break
        time.sleep(1)
    else:
        raise RuntimeError("Missing or ambiguous WebView2 netlog in the isolated user data directory")
    verify_network(traces[0])
    print("Isolated startup, single instance, clean shutdown and privacy checks passed")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve())
