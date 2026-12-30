"""Reproduce the reviewed patch series on a clean, pinned upstream checkout."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "baseline.json").read_text(encoding="utf-8"))
TAG = re.compile(r"v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
SHA = re.compile(r"[0-9a-f]{40}")
UPSTREAM = "https://github.com/modrinth/code.git"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def release_tag(tag):
    return tag + ("-hm.5" if tag == BASE["tag"] else "-hm.1")


def windows_version(tag):
    return "0.25.2-hm.5" if tag == BASE["tag"] else tag[1:]


def validate(tag, sha):
    require(TAG.fullmatch(tag) and SHA.fullmatch(sha), "Invalid upstream ref")
    require(tuple(map(int, tag[1:].split("."))) >= tuple(map(int, BASE["tag"][1:].split("."))),
            "Upstream downgrade")
    if tag == BASE["tag"]:
        require(sha == BASE["sha"], "Reviewed upstream tag changed")


def git(source, *args):
    return subprocess.check_output(["git", *args], cwd=source).decode("utf-8").strip()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checkout(source, tag, sha):
    validate(tag, sha)
    source.mkdir(parents=True, exist_ok=False)
    git(source, "init", "--quiet")
    git(source, "config", "core.autocrlf", "false")
    git(source, "fetch", "--no-tags", "--depth=1", UPSTREAM, "refs/tags/" + tag)
    require(git(source, "rev-parse", "FETCH_HEAD^{commit}") == sha, "Upstream tag moved")
    git(source, "checkout", "--detach", "--quiet", sha)


def apply(source, tag, sha):
    validate(tag, sha)
    require(git(source, "rev-parse", "HEAD") == sha, "Wrong checkout")
    require(not git(source, "status", "--porcelain", "--untracked-files=all"), "Dirty checkout")
    patches = sorted((ROOT / "patches").glob("*.patch"))
    require([p.name for p in patches] == list(BASE["patches"]), "Unexpected patch series")
    for patch in patches:
        require(digest(patch) == BASE["patches"][patch.name], f"Patch digest mismatch: {patch.name}")
        git(source, "apply", "--index", "--check", "--whitespace=error-all", str(patch))
        git(source, "apply", "--index", "--whitespace=error-all", str(patch))
    git(source, "diff", "--cached", "--check")
    changed = set(git(source, "diff", "--cached", "--name-only", "--no-renames").splitlines())
    require(changed == set(BASE["files"]), "Unexpected changed files")
    require(not git(source, "diff", "--name-only"), "Unstaged changes after patching")
    if tag == BASE["tag"]:
        for name, expected in (BASE["files"] | BASE["locks"]).items():
            path = source / name
            require((digest(path) if path.is_file() else None) == expected, f"Baseline mismatch: {name}")
    else:
        config = source / "apps/app/tauri.conf.json"
        text = config.read_text(encoding="utf-8")
        old = f'"version": "{BASE["tag"][1:]}"'
        require(text.count(old) == 1, "Ambiguous Tauri version")
        config.write_text(text.replace(old, f'"version": "{tag[1:]}"'), encoding="utf-8", newline="\n")
        git(source, "add", "--", "apps/app/tauri.conf.json")
    settings = source / "apps/app-frontend/src/features/settings/app-settings-modal/index.vue"
    settings.write_text(with_release_label(settings.read_text(encoding="utf-8"), tag),
                        encoding="utf-8", newline="\n")
    git(source, "add", "--", str(settings.relative_to(source)))
    print(f"Applied {len(patches)} patches to {tag} ({sha}), {len(changed)} files")


def with_release_label(text, tag):
    placeholder = "import.meta.env.VITE_HM_RELEASE_VERSION"
    require(text.count(placeholder) == 1, "Ambiguous release label")
    return text.replace(placeholder, json.dumps(release_tag(tag)[1:]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("tag")
    parser.add_argument("sha")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    source = args.source.resolve()
    if args.fetch:
        checkout(source, args.tag, args.sha)
    apply(source, args.tag, args.sha)
