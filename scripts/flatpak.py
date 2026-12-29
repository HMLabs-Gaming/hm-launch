"""Prepare a local, architecture-specific source tree for an offline Flatpak preview."""
import json
import os
import re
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
    urls = []
    for line in Path("packages/app-lib/.env.prod").read_text().splitlines():
        if re.fullmatch(r"[A-Z0-9_]+=(?:https|wss)://[a-z0-9.-]+\.modrinth\.com/(?:v[23]/)?|MODRINTH_URL=https://modrinth\.com/", line):
            urls.append(line)
    require(len(urls) == 8, "Unexpected public endpoints")
    Path("packages/app-lib/.env").write_text("\n".join(urls) + "\n")
    version = json.loads(Path("package.json").read_text())["packageManager"]
    require(version == "pnpm@12.11.2", "Unexpected pnpm pin")
    tools = root / "tools"
    tools.mkdir()
    os.environ["XDG_CACHE_HOME"] = str(root / "cache")
    os.environ["COREPACK_HOME"] = str(tools / "cache")
    os.environ["COREPACK_ENABLE_DOWNLOAD_PROMPT"] = "0"
    run("npm", "install", "--prefix", tools, "--ignore-scripts", "--no-audit", "corepack@0.37.0")
    run(tools / "node_modules/.bin/corepack", "install", "--global", version)
    run("corepack", "pnpm", "install", "--frozen-lockfile",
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
    for folder, task in (("app-lib/java", "build"), ("modrinth-sandbox/agent", "shadowJar")):
        java = Path("packages") / folder
        run("./gradlew", task, "--no-daemon", cwd=java)
        shutil.rmtree(java / "build")
        shutil.rmtree(java / ".gradle")
    (gradle / "init.gradle").write_text("gradle.startParameter.offline = true\n")
    for path in gradle.rglob("*.lock"):
        path.unlink()
    print("Dependency staging complete")


if __name__ == "__main__":
    stage()
