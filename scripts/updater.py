import base64
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

from prepare import ROOT, require


def verify_signature(installer, signature, version):
    key = base64.b64decode((ROOT / "updater.pub").read_text().strip(), validate=True).splitlines()
    public = base64.b64decode(key[1], validate=True)
    lines = base64.b64decode(signature, validate=True).splitlines()
    require(len(lines) == 4 and lines[2].endswith(
        f"\tfile:{installer.name}\tversion:{version}".encode()), "Unexpected signed version or filename")
    signed = base64.b64decode(lines[1], validate=True)
    require(len(public) == 42 and len(signed) == 74 and signed[:2] == b"ED"
            and public[2:10] == signed[2:10], "Wrong Tauri signing key")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        (path / "key").write_bytes(bytes.fromhex("302a300506032b6570032100") + public[10:])
        with installer.open("rb") as stream:
            digest = hashlib.file_digest(stream, "blake2b").digest()
        for data, sig in ((digest, signed[10:]), (signed[10:] + lines[2].removeprefix(b"trusted comment: "),
                                              base64.b64decode(lines[3], validate=True))):
            (path / "data").write_bytes(data)
            (path / "signature").write_bytes(sig)
            subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-keyform", "DER", "-inkey", "key",
                            "-rawin", "-in", "data", "-sigfile", "signature"], cwd=path, check=True)


def manifest(version, target, installers):
    return {"version": version, "releaseVersion": target[1:], "platforms": {
        platform: {
            "url": f"https://github.com/HMLabs-Gaming/hm-launch/releases/download/{target}/{name}",
            "signature": signature,
        }
        for platform, (name, signature) in installers.items()
    }}
