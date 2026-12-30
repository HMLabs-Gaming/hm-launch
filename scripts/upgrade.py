"""Use the published hm.4 launcher and the live update dialog on a disposable runner."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.request
import winreg
from pathlib import Path

from compatibility import UNINSTALL, install, start, value
from prepare import BASE, require, windows_version
from release import FORK, sha256

PREVIOUS = "https://github.com/HMLabs-Gaming/hm-launch/releases/download/v0.25.1-hm.4/hm-launch-0.25.1-hm.4-windows-x64-setup.exe"
PREVIOUS_SHA = "237bfed32d891d66695ecd690af871095e23687c354c19825e10f9b516a193cc"


def version():
    return value(winreg.HKEY_CURRENT_USER, UNINSTALL + r"\HM Launch", "DisplayVersion")


def click_install(window):
    command = """
    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
    $handle = [IntPtr]::new([long]$env:HM_WINDOW)
    $root = [Windows.Automation.AutomationElement]::FromHandle($handle)
    $condition = [Windows.Automation.PropertyCondition]::new(
        [Windows.Automation.AutomationElement]::NameProperty, 'Install and restart')
    for ($i = 0; $i -lt 60; $i++) {
        $button = $root.FindFirst([Windows.Automation.TreeScope]::Descendants, $condition)
        if ($button) {
            Write-Output 'hm.4 offered an update via the live feed'
            $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            exit 0
        }
        Start-Sleep 2
    }
    throw 'Install and restart action not found'
    """
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command], check=True, timeout=150,
                   env=dict(os.environ, HM_WINDOW=str(window)))


def run():
    require(os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.getenv("GITHUB_REPOSITORY") == FORK and os.getenv("GITHUB_REF") == "refs/heads/hm-control"
            and os.getenv("HM_TAG") == BASE["tag"], "Requires a fresh hosted runner")
    require(not any(os.getenv(key) for key in ("HM_LAUNCH_CONFIG_DIR", "THESEUS_CONFIG_DIR",
                "WEBVIEW2_USER_DATA_FOLDER", "HM_LAUNCH_CURSEFORGE_KEY_FILE", "GH_TOKEN", "GITHUB_TOKEN")),
            "Unexpected environment override")
    app = Path(os.environ["LOCALAPPDATA"]) / "HM Launch"
    data = Path(os.environ["APPDATA"]) / "eu.hmlabs.hmlaunch"
    require(not app.exists() and not data.exists() and not version(), "Runner is not clean")
    print("Checking the public update feed")
    with urllib.request.urlopen("https://github.com/HMLabs-Gaming/hm-launch/releases/latest/download/latest.json",
                                timeout=45) as response:
        feed = json.load(response)
    require(feed["version"] == windows_version(BASE["tag"]), "Unexpected live update version")
    print("Downloading the pinned hm.4 installer")
    with tempfile.TemporaryDirectory() as temp:
        setup = Path(temp) / "hm4.exe"
        with urllib.request.urlopen(PREVIOUS, timeout=60) as response, setup.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        require(sha256(setup) == PREVIOUS_SHA, "Unexpected hm.4 installer")
        print("Installing hm.4")
        install(setup)
    require(version() == "0.25.2-hm.4", "Unexpected original version")
    exe = app / "HM Launch.exe"
    original = sha256(exe)
    print("Starting the installed launcher")
    proc, window = start(exe, "HM Launch")
    try:
        print("Waiting for the update dialog")
        click_install(window)
        proc.wait(timeout=180)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=15)
    print("Checking the installed version and profile")
    for _ in range(120):
        if version() == windows_version(BASE["tag"]) and exe.exists() and sha256(exe) != original:
            require((data / "app.db").is_file(), "Missing profile after upgrade")
            print(f"Verified the in-app upgrade from hm.4 to {version()}")
            return
        time.sleep(1)
    raise TimeoutError("The updater did not install the new version")


if __name__ == "__main__":
    run()
