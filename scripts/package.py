"""Package the exact patched index, not a directory containing generated files."""
import argparse
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

from prepare import BASE, ROOT, SHA, git, require, validate
from release import APP, asset_names, sha256, verify_assets
from verify import TARGET, verify_output, verify_source

NOTICES = ("COPYING.md", "apps/app/LICENSE", "apps/app/COPYING.md", "apps/app-frontend/LICENSE",
           "apps/app-frontend/COPYING.md", "packages/assets/LICENSE", "packages/assets/COPYING.md",
           "packages/app-lib/COPYING.md")


def archive(source, destination):
    require(not git(source, "diff", "--name-only"), "Build changed tracked files")
    tree = git(source, "write-tree")
    subprocess.run(["git", "archive", "--format=zip", "--prefix=source/",
                    f"--output={destination.resolve()}", tree], cwd=source, check=True)
    with zipfile.ZipFile(destination, "a", compression=zipfile.ZIP_DEFLATED) as bundle:
        for directory in ("scripts", "patches", ".github/workflows", "docs", "flatpak"):
            for path in sorted((ROOT / directory).glob("*")):
                if path.is_file() and path.suffix in (".py", ".ps1", ".patch", ".yml", ".mjs", ".md", ".xml", ".desktop", ".yaml"):
                    bundle.write(path, "control/" + path.relative_to(ROOT).as_posix())
        bundle.write(ROOT / "flatpak/screenshots/home.png", "control/flatpak/screenshots/home.png")
        bundle.write(ROOT / "flatpak/eu.hmlabs.hmlaunch.png", "control/flatpak/eu.hmlabs.hmlaunch.png")
        for name in ("README.md", "baseline.json", ".gitattributes", "updater.pub", "signer/package.json", "signer/package-lock.json"):
            bundle.write(ROOT / name, "control/" + name)
    with zipfile.ZipFile(destination) as bundle:
        names = set(bundle.namelist())
        tracked = git(source, "ls-files", "-z").split("\0")
        require(all("source/" + name in names for name in tracked), "Missing tracked source")
        for name in (*NOTICES, "Cargo.lock", "pnpm-lock.yaml", "rust-toolchain.toml",
                     "apps/app/icons/hm-launch.ico", "apps/app-frontend/public/hm-launch.png",
                     "apps/app-frontend/public/hm-launch-background.png"):
            require(bundle.read("source/" + name) == (source / name).read_bytes(), f"Mismatch: {name}")
        require(not any("/node_modules/" in name or "/target/" in name or "/.git/" in name
                        for name in names), "Unexpected generated files")
        require(bundle.testzip() is None, "Corrupt source archive")


def package(source, directory, tag, sha, control):
    validate(tag, sha)
    require(git(source, "rev-parse", "HEAD") == sha, "Unexpected source revision")
    if control == "local-preview":
        require(not os.getenv("GITHUB_ACTIONS"), "Local previews cannot be built in Actions")
    else:
        require(SHA.fullmatch(control) and git(ROOT, "rev-parse", "HEAD") == control, "Unexpected control revision")
    verify_source(source, tag, sha)
    installer = verify_output(source, tag)
    directory.mkdir(exist_ok=False)
    names = asset_names(tag)
    shutil.copyfile(installer, directory / names[0])
    archive(source, directory / names[1])
    (directory / names[2]).write_text(
        "".join(f"{sha256(directory / name)}  {name}\n" for name in names[:2]), encoding="utf-8", newline="\n")
    provenance = {"upstream": APP, "tag": tag, "sha": sha, "control": control, "patches": BASE["patches"]}
    (directory / names[3]).write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8", newline="\n")
    verify_assets(directory, tag, sha, control, preview=control == "local-preview")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("tag")
    parser.add_argument("sha")
    parser.add_argument("control")
    args = parser.parse_args()
    package(args.source.resolve(), Path("artifacts").resolve(), args.tag, args.sha, args.control)
