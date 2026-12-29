"""Prepare a local, architecture-specific source tree for an offline Flatpak preview."""
import json
import os
import shutil
import subprocess
from pathlib import Path

from prepare import require


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def stage():
    root = Path("flatpak/input").resolve()
    source = root / "source"
    source.mkdir(parents=True)
    os.chdir("upstream")
    run("git", "checkout-index", "--all", f"--prefix={source}/")
    os.chdir(source)
    version = json.loads(Path("package.json").read_text())["packageManager"]
    require(version == "pnpm@12.11.2", "Unexpected pnpm pin")
    run("npm", "install", "--prefix", root / "tools", "--ignore-scripts", "--no-audit", version)
    run(root / "tools/node_modules/.bin/pnpm", "install", "--frozen-lockfile",
        "--ignore-scripts", "--store-dir", root / "store")
    for folder in Path(".").rglob("node_modules"):
        if folder.is_dir() and not folder.is_symlink():
            shutil.rmtree(folder)
    config = Path(".cargo/config.toml")
    with config.open("a") as out:
        out.write("\n")
        run("cargo", "vendor", "--locked", "--versioned-dirs", "vendor", stdout=out)
    gradle = root / "gradle"
    os.environ["GRADLE_USER_HOME"] = str(gradle)
    java = Path("packages/app-lib/java")
    run("./gradlew", "build", "--no-daemon", cwd=java)
    shutil.rmtree(java / "build")
    shutil.rmtree(java / ".gradle")
    (gradle / "init.gradle").write_text("gradle.startParameter.offline = true\n")
    for path in gradle.rglob("*.lock"):
        path.unlink()
    print("Dependency staging complete")


if __name__ == "__main__":
    stage()
