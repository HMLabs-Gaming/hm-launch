"""Start the extracted DEB in an isolated profile on a disposable Linux runner."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from prepare import require


def smoke(source):
    deb, = (source / "target/release/bundle/deb").glob("*.deb")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        subprocess.run(["dpkg-deb", "-x", deb, root], check=True)
        env = dict(os.environ, HOME=temp, HM_LAUNCH_CONFIG_DIR=str(root / "config"))
        for key in ("DATA", "CONFIG", "CACHE", "STATE"):
            env[f"XDG_{key}_HOME"] = str(root / key.lower())
        app = subprocess.Popen([root / "usr/bin/hm-launch"], cwd=root, env=env, start_new_session=True)
        try:
            for _ in range(60):
                require(app.poll() is None, f"Linux startup failed ({app.returncode})")
                if list(root.rglob("app.db")):
                    time.sleep(5)
                    require(app.poll() is None, "Linux launcher terminated after startup")
                    print("Linux launcher started with a fresh profile")
                    return
                time.sleep(1)
            raise ValueError("No isolated launcher database")
        finally:
            app.terminate()
            app.wait(timeout=15)


if __name__ == "__main__":
    smoke(Path(sys.argv[1]))
