"""Build and validate native Linux packages on disposable runners."""
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from prepare import require


def build(source, arch):
    require(arch in ("x86_64", "aarch64") and platform.machine() == arch, "Wrong Linux architecture")
    os.chdir(source)
    for line in Path("packages/app-lib/.env.prod").read_text().splitlines():
        match = re.fullmatch(r"([A-Z0-9_]+)=((?:https|wss)://[a-z0-9.-]+\.modrinth\.com/(?:v[23]/)?|https://modrinth\.com/)", line)
        if match:
            os.environ[match[1]] = match[2]
    subprocess.run(["corepack", "enable"], check=True)
    subprocess.run(["corepack", "pnpm", "install", "--frozen-lockfile", "--ignore-scripts"], check=True)
    subprocess.run(["corepack", "pnpm", "--filter=@modrinth/app", "run", "tauri", "build",
                    "--bundles", "deb,rpm,appimage", "--", "--locked"], check=True)
    subprocess.run(["cargo", "test", "--release", "--locked", "-p", "theseus_gui", "panels::tests"], check=True)
    subprocess.run(["git", "diff", "--exit-code"], check=True)
    bundle = Path("target/release/bundle")
    deb, = bundle.glob("deb/*.deb")
    rpm, = bundle.glob("rpm/*.rpm")
    image, = bundle.glob("appimage/*.AppImage")
    require(subprocess.check_output(["dpkg-deb", "-f", deb, "Architecture"]).decode().strip()
            == {"x86_64": "amd64", "aarch64": "arm64"}[arch], "Wrong DEB architecture")
    require(subprocess.check_output(["rpm", "-qp", "--qf", "%{ARCH}", rpm]).decode() == arch,
            "Wrong RPM architecture")
    expected = {"x86_64": 62, "aarch64": 183}[arch]
    for path in (image, Path("target/release/hm-launch")):
        with path.open("rb") as stream:
            header = stream.read(20)
        require(header[:4] == b"\x7fELF" and int.from_bytes(header[18:20], "little") == expected,
                f"Wrong ELF architecture in {path}")
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run(["dpkg-deb", "-x", deb, temp], check=True)
        desktop, = Path(temp).glob("usr/share/applications/*.desktop")
        entry = desktop.read_text()
        require("hm-launch" in entry and "ModrinthApp" not in entry and "x-scheme-handler/modrinth" not in entry,
                "Unexpected desktop identity")
        require((Path(temp) / "usr/bin/hm-launch").is_file(), "Missing Linux executable")
    print("Validated native Linux package identities and architectures")


if __name__ == "__main__":
    build(Path(sys.argv[1]), sys.argv[2])
