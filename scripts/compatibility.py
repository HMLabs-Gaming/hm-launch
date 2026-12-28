"""Run only on a fresh GitHub-hosted Windows runner. No account data or credentials."""
import ctypes
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
import winreg
import zipfile
from pathlib import Path

from prepare import require
from release import FORK, sha256, verify_assets
from smoke import main_window, run as smoke

OFFICIAL = "https://github.com/modrinth/code/releases/download/v0.25.1/Modrinth.App_0.25.1_x64-setup.exe"
OFFICIAL_HASH = "40314cfb14dc39217ced85c0bb8b4fc0f96503365907c4a21b4cf84e203482c5"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def value(hive, key, name=""):
    try:
        with winreg.OpenKey(hive, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except FileNotFoundError:
        return None


def associations():
    return tuple(value(winreg.HKEY_CLASSES_ROOT, key) for key in
                 ("modrinth", r"modrinth\shell\open\command", ".mrpack", r"mrpack\shell\open\command"))


def install(path):
    subprocess.run([str(path), "/S"], check=True, timeout=180)


def start(exe, title):
    proc = subprocess.Popen([str(exe)], cwd=exe.parent)
    for _ in range(90):
        require(proc.poll() is None, f"{title} exited during startup")
        window = main_window(proc.pid, title)
        if window:
            return proc, window
        time.sleep(1)
    raise TimeoutError(f"{title} window unavailable")


def close(proc, window):
    require(ctypes.windll.user32.PostMessageW(window, 0x10, 0, 0), "Cannot close test window")
    require(proc.wait(timeout=30) == 0, "Application exited abnormally")


def run():
    require(os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_REPOSITORY") == FORK and os.getenv("GITHUB_REF") == "refs/heads/hm-control",
            "A fresh GitHub-hosted runner is required")
    require(not any(os.getenv(key) for key in ("HM_LAUNCH_CONFIG_DIR", "THESEUS_CONFIG_DIR",
                "WEBVIEW2_USER_DATA_FOLDER", "HM_LAUNCH_CURSEFORGE_KEY_FILE", "GH_TOKEN", "GITHUB_TOKEN")),
            "Unexpected environment override")
    control = os.getenv("HM_CANDIDATE_SHA") or os.environ["GITHUB_SHA"]
    names = verify_assets(Path("artifacts"), os.environ["HM_TAG"], os.environ["HM_SHA"], control)
    local, roaming = Path(os.environ["LOCALAPPDATA"]), Path(os.environ["APPDATA"])
    official, hm = local / "Modrinth App", local / "HM Launch"
    original_data, hm_data = roaming / "ModrinthApp", roaming / "eu.hmlabs.hmlaunch"
    require(not any(path.exists() for path in (official, hm, original_data, hm_data)), "Runner is not clean")
    require(not any(associations()), "Existing file or protocol associations")
    with tempfile.TemporaryDirectory() as temp:
        setup = Path(temp) / "official.exe"
        with urllib.request.urlopen(OFFICIAL, timeout=90) as response, setup.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        require(sha256(setup) == OFFICIAL_HASH, "Official installer digest mismatch")
        install(setup)
    original_exe = official / "Modrinth App.exe"
    initial = associations()
    require(all(initial) and all("Modrinth App.exe" in item for item in (initial[1], initial[3])),
            "Official protocol or file association missing")
    original_hash = sha256(original_exe)
    original_key = value(winreg.HKEY_CURRENT_USER, UNINSTALL + r"\Modrinth App", "UninstallString")
    require(original_key, "Missing official uninstall entry")
    setup = Path("artifacts", names[0]).resolve()
    install(setup)
    require(associations() == initial, "HM installation changed Modrinth associations")
    hm_key = value(winreg.HKEY_CURRENT_USER, UNINSTALL + r"\HM Launch", "UninstallString")
    require(hm_key and hm_key != original_key, "Missing independent uninstall entry")
    print("Both installers and separate uninstall entries verified", flush=True)
    first = start(original_exe, "Modrinth App")
    second = start(hm / "HM Launch.exe", "HM Launch")
    for _ in range(45):
        require(first[0].poll() is None and second[0].poll() is None, "Concurrent launch failed")
        if all((path / "app.db").is_file() and (path / "profiles").is_dir() for path in (original_data, hm_data)):
            break
        time.sleep(1)
    else:
        raise TimeoutError("Distinct databases or profile paths missing")
    print("Concurrent windows, databases and profile locations verified", flush=True)
    close(*second)
    close(*first)
    if os.getenv("HM_CANDIDATE_SHA"):
        with zipfile.ZipFile(Path("artifacts", names[1])) as source:
            icon = source.read("source/apps/app/icons/hm-launch.ico")
        try:
            smoke(None, installed=hm / "HM Launch.exe", icon=icon)
        finally:
            check_removal(setup, hm, hm_data, original_exe, original_hash, original_key, original_data, initial)
    else:
        check_removal(setup, hm, hm_data, original_exe, original_hash, original_key, original_data, initial)


def check_removal(setup, hm, hm_data, original_exe, original_hash, original_key, original_data, initial):
    install(setup)
    require(associations() == initial and (hm_data / "app.db").is_file(), "Repair changed data or associations")
    install(hm / "uninstall.exe")
    for _ in range(60):
        executable = (hm / "HM Launch.exe").exists()
        registration = value(winreg.HKEY_CURRENT_USER, UNINSTALL + r"\HM Launch", "UninstallString")
        if not executable and not registration:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError(f"HM uninstall incomplete: executable={executable}, registration={bool(registration)}")
    require(associations() == initial and sha256(original_exe) == original_hash
            and (original_data / "app.db").is_file()
            and value(winreg.HKEY_CURRENT_USER, UNINSTALL + r"\Modrinth App", "UninstallString") == original_key,
            "Official app or associations changed during HM repair or uninstall")
    print("HM reinstall and uninstall preserved official app, database, protocol and .mrpack associations")


if __name__ == "__main__":
    run()
