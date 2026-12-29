"""Check the real Flatpak window and profile on a disposable runner."""
import subprocess
import time
from pathlib import Path

from prepare import require

APP = "eu.hmlabs.hmlaunch"


def smoke():
    data = Path.home() / ".var/app" / APP
    require(not data.exists(), "Expected an unused application profile")
    app = subprocess.Popen(["flatpak", "run", "--user", APP])
    try:
        for _ in range(60):
            require(app.poll() is None, "Flatpak launcher exited")
            if list(data.rglob("app.db")):
                time.sleep(8)
                window = subprocess.check_output(
                    ["xdotool", "search", "--onlyvisible", "--name", "HM Launch"], text=True).splitlines()
                require(len(window) == 1, "Expected a single application window")
                subprocess.run(["import", "-window", window[0], "screenshot.png"], check=True)
                print("Verified Flatpak launcher window and new database")
                return
            time.sleep(1)
        raise ValueError("No Flatpak launcher database")
    finally:
        if app.poll() is None:
            subprocess.run(["flatpak", "kill", APP], check=True)
            app.wait(timeout=15)


if __name__ == "__main__":
    smoke()
