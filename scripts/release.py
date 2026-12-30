"""Discover stable app releases and publish verified assets from a draft."""
import argparse
import hashlib
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from updater import manifest, verify_signature
from prepare import BASE, SHA, TAG, release_tag, require, validate, windows_version

APP = "modrinth/code"
FORK = "HMLabs-Gaming/hm-launch"
FIRST = BASE["tag"] + "-hm.1"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(path, method="GET", payload=None, missing_ok=False):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token := os.getenv("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + token
    data = None if payload is None else json.dumps(payload).encode()
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request("https://api.github.com" + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=45) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if missing_ok and error.code == 404:
            return None
        raise


def releases(repo):
    for page in range(1, 101):
        batch = request(f"/repos/{repo}/releases?per_page=100&page={page}")
        require(isinstance(batch, list), "Invalid release listing")
        yield from batch
        if len(batch) < 100:
            return
    raise ValueError("Incomplete release listing")


def newest(entries):
    candidates = []
    for entry in entries:
        tag = entry["tag_name"]
        if not TAG.fullmatch(tag) or entry["draft"] is not False or entry["prerelease"] is not False:
            continue
        if entry["name"] == "Modrinth App " + tag[1:] and entry["published_at"]:
            candidates.append(tag)
    require(candidates, "No published stable Modrinth App release")
    return max(candidates, key=lambda tag: tuple(map(int, tag[1:].split("."))))


def resolve(tag):
    require(TAG.fullmatch(tag), "Invalid upstream tag")
    ref = request(f"/repos/{APP}/git/ref/tags/{tag}")
    require(ref["ref"] == "refs/tags/" + tag, "Unexpected upstream tag ref")
    obj = ref["object"]
    require(SHA.fullmatch(obj["sha"]), "Malformed Git object")
    if obj["type"] == "tag":
        annotated = request(f"/repos/{APP}/git/tags/{obj['sha']}")
        require(annotated["tag"] == tag, "Unexpected annotated tag")
        obj = annotated["object"]
    require(obj["type"] == "commit", "Tag does not reference a commit")
    validate(tag, obj["sha"])
    return obj["sha"]


def decision(tag, entries, existing_ref, automatic):
    target = release_tag(tag)
    if any(entry["tag_name"] == target and entry["draft"] is False
           and entry["prerelease"] is False and entry["published_at"] for entry in entries):
        return "skip"
    require(not any(entry["tag_name"] == target for entry in entries) and not existing_ref,
            f"{target} is reserved by a draft, prerelease or standalone tag. Review it before retrying.")
    if automatic and tag == BASE["tag"]:
        return "skip"
    if automatic:
        require(any(entry["tag_name"] == FIRST and entry["draft"] is False
                    and entry["prerelease"] is False and entry["published_at"] for entry in entries),
                "First release requires manual approval")
    return "build"


def plan(automatic=False, dry_run=False):
    tag = newest(releases(APP))
    sha = resolve(tag)
    if dry_run:
        return tag, sha, "build"
    existing = list(releases(FORK))
    ref = request(f"/repos/{FORK}/git/ref/tags/{release_tag(tag)}", missing_ok=True)
    return tag, sha, decision(tag, existing, ref, automatic)


def asset_names(tag):
    version = release_tag(tag)[1:]
    return [f"hm-launch-{version}-windows-x64-setup.exe", f"hm-launch-{version}-source.zip",
            "SHA256SUMS.txt", "provenance.json"]


def platform_files(tag):
    version = tag[1:]
    prefix = f"hm-launch-{release_tag(tag)[1:]}-"
    files = {prefix + "windows-arm64-setup.exe": f"HM Launch_{windows_version(tag)}_arm64-setup.exe"}
    for label, cpu, deb in (("x64", "x86_64", "amd64"), ("arm64", "aarch64", "arm64")):
        name = prefix + "linux-" + label
        files[name + ".AppImage"] = f"HM Launch_{version}_{'amd64' if label == 'x64' else cpu}.AppImage"
        files[name + ".deb"] = f"HM Launch_{version}_{deb}.deb"
        files[name + ".rpm"] = f"HM Launch-{version}-1.{cpu}.rpm"
    return files


def assemble(directory, tag, sha, control):
    import shutil
    names = verify_assets(directory, tag, sha, control)
    files = platform_files(tag)
    candidates = [p for p in Path("platforms").rglob("*") if p.is_file()]
    require(len(candidates) == len(files) and {p.name for p in candidates} == set(files.values()),
            "Missing or unexpected platform packages")
    for name, original in files.items():
        path = next(p for p in candidates if p.name == original)
        require(not path.is_symlink() and path.stat().st_size > 0, "Invalid package")
        shutil.copyfile(path, directory / name)
    (directory / names[2]).write_text(
        "".join(f"{sha256(directory / name)}  {name}\n" for name in [*names[:2], *files]))


def installers(tag):
    return {"windows-x86_64": asset_names(tag)[0], "windows-aarch64": next(iter(platform_files(tag)))}


def update_feed(directory, tag):
    return manifest(windows_version(tag), release_tag(tag), {
        platform: (name, (directory / (name + ".sig")).read_text().strip())
        for platform, name in installers(tag).items()
    })


def upload(draft_id, path):
    url = f"https://uploads.github.com/repos/{FORK}/releases/{draft_id}/assets?name={path.name}"
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Content-Type": "application/octet-stream",
               "Content-Length": str(path.stat().st_size), "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    with path.open("rb") as stream:
        req = urllib.request.Request(url, data=stream, headers=headers, method="POST")
        with urllib.request.build_opener(NoRedirect).open(req, timeout=300) as response:
            require(json.load(response)["name"] == path.name, f"Unexpected upload name for {path.name}")


def check_control(control):
    require(request(f"/repos/{FORK}")["default_branch"] == "hm-control", "Wrong default branch")
    ref = request(f"/repos/{FORK}/git/ref/heads/hm-control")
    require(ref["ref"] == "refs/heads/hm-control" and ref["object"]["sha"] == control,
            "Control branch changed during build")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_assets(directory, tag, sha, control, *, preview=False, signed=False):
    validate(tag, sha)
    require(SHA.fullmatch(control) or (preview and control == "local-preview"), "Invalid control SHA")
    names = asset_names(tag)
    payload = names[:2]
    if signed:
        payload.extend(platform_files(tag))
        names.extend(platform_files(tag))
        names.extend(name + ".sig" for name in installers(tag).values())
        names.append("latest.json")
    require({p.name for p in directory.iterdir()} == set(names), "Unexpected artifact contents")
    require(all((directory / name).is_file() and not (directory / name).is_symlink()
                for name in names), "Unexpected artifact type")
    checksums = "".join(f"{sha256(directory / name)}  {name}\n" for name in payload)
    require((directory / names[2]).read_text(encoding="utf-8") == checksums, "Checksum mismatch")
    provenance = json.loads((directory / names[3]).read_text(encoding="utf-8"))
    require(provenance == {"upstream": APP, "tag": tag, "sha": sha, "control": control,
                           "patches": BASE["patches"]}, "Build provenance mismatch")
    if signed:
        feed = update_feed(directory, tag)
        require(json.loads((directory / "latest.json").read_text()) == feed, "Unexpected update manifest")
        for platform, name in installers(tag).items():
            verify_signature(directory / name, feed["platforms"][platform]["signature"], windows_version(tag))
    return names


def sign(directory, tag, sha, control):
    import subprocess
    for name in installers(tag).values():
        subprocess.run(["signer/node_modules/.bin/tauri", "signer", "sign", "--app-version", windows_version(tag),
                        str(directory / name)], check=True, stdout=subprocess.DEVNULL)
    (directory / "latest.json").write_text(json.dumps(update_feed(directory, tag)) + "\n")
    verify_assets(directory, tag, sha, control, signed=True)


def check_approval(sha, control):
    require(os.getenv("GITHUB_REPOSITORY") == FORK and os.getenv("GITHUB_REF") == "refs/heads/hm-control"
            and os.getenv("GITHUB_SHA") == control and os.getenv("HM_PUBLISH_ENABLED") == "true",
            "Publication disabled")
    event = os.getenv("GITHUB_EVENT_NAME")
    require(event == "schedule" or (event == "workflow_dispatch" and os.getenv("HM_DRY_RUN") == "false"),
            "Dry run or unsupported event")
    if event == "schedule":
        require(os.getenv("HM_AUTO_PUBLISH") == "true", "Automatic publication disabled")
    else:
        require(os.getenv("HM_REVIEWED_SHA") == sha, "Manual release must match the reviewed upstream SHA")
        require(os.getenv("HM_REVIEWED_CONTROL") == control, "Manual release must match the reviewed control SHA")
    return event == "schedule"


def publish(directory, tag, sha, control):
    automatic = check_approval(sha, control)
    names = verify_assets(directory, tag, sha, control, signed=True)
    check_control(control)
    current = plan(automatic=automatic)
    if current == (tag, sha, "skip"):
        print("Already published or reserved")
        return
    require(current == (tag, sha, "build"), "Upstream release changed during build")
    target = release_tag(tag)
    notes = (f"Independent HMLabs fork of [Modrinth App {tag}](https://github.com/{APP}/releases/tag/{tag})\n\n"
             f"Upstream commit {sha} Â· Build scripts {control}\n\n"
             "Separate Windows app identity, data and shortcuts. No Modrinth protocol or file associations. "
             "Advertising, optional app analytics, Sentry, surveys disabled. Signed HM Launch updates are available from GitHub. "
             "Modrinth account login uses loopback only. Optional CurseForge support requires an approved key. "
             "The news feed and Modrinth+ promotions have been removed. The Hosting tab and accent color are configurable. "
             "HMLabs supplied the icons. Discover has animated provider tabs. Discord Rich Presence uses HM Launch.\n\n"
             "Linux x64 and ARM64 packages in AppImage, DEB and RPM formats. Windows x64 and ARM64 installers signed for the Tauri updater. No Authenticode certificate. SmartScreen may warn. "
             "The source archive includes the patched tree, build scripts, licenses and notices. "
             "Verify the packages against SHA256SUMS.txt.")
    if tag == BASE["tag"]:
        notes += ("\n\n## Server management\n\n"
                  "Connect multiple Pelican and Pterodactyl panels alongside Modrinth Hosting. "
                  "Manage live stats, console logs, files, backups and compatible mods or plugins. "
                  "Join from Play and use the new responsive Servers view. "
                  "Modrinth Hosting plans open on the web. "
                  "The desktop Servers view no longer opens Modrinth Support chat. "
                  "Settings show the GitHub release version. "
                  f"Windows uses internal update version {windows_version(tag)}, based on Modrinth App {tag[1:]}.")
    endpoint = f"/repos/{FORK}/releases"
    draft = request(endpoint, "POST", {"tag_name": target, "target_commitish": control, "name": f"HM Launch {target}",
                                       "body": notes, "draft": True, "prerelease": False})
    require(draft["draft"] and draft["tag_name"] == target and type(draft["id"]) is int
            and draft["target_commitish"] == control, "Unexpected draft")
    for name in names:
        upload(draft["id"], directory / name)
    release_path = f"{endpoint}/{draft['id']}"
    verified = request(release_path)
    require(verified["draft"] and verified["tag_name"] == target and verified["target_commitish"] == control,
            "Draft changed")
    uploaded = {item["name"]: item["digest"] for item in verified["assets"] if item["state"] == "uploaded"}
    require(len(verified["assets"]) == len(names) and uploaded == {
        name: "sha256:" + sha256(directory / name) for name in names}, "Uploaded assets mismatch")
    require(newest(releases(APP)) == tag and resolve(tag) == sha, "Upstream changed before publication")
    check_control(control)
    require(not request(f"/repos/{FORK}/git/ref/tags/{target}", missing_ok=True),
            "Release tag appeared during upload")
    result = request(release_path, "PATCH", {"draft": False, "make_latest": "true"})
    require(result["draft"] is False and result["tag_name"] == target, "Publication not confirmed")
    print(f"Published {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["plan", "publish", "verify", "sign", "assemble"])
    parser.add_argument("--automatic", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.action == "plan":
        event = os.getenv("GITHUB_EVENT_NAME")
        dry_run = args.dry_run or (event == "workflow_dispatch" and os.getenv("HM_DRY_RUN") == "true")
        automatic = args.automatic or (event == "schedule" and os.getenv("HM_AUTO_PUBLISH") == "true"
                                        and os.getenv("HM_PUBLISH_ENABLED") == "true")
        tag, sha, status = plan(automatic, dry_run)
        if not dry_run and (automatic or event == "workflow_dispatch"):
            check_approval(sha, os.environ["GITHUB_SHA"])
            check_control(os.environ["GITHUB_SHA"])
        print(f"{tag} {sha} {status}")
        if summary := os.getenv("GITHUB_STEP_SUMMARY"):
            with open(summary, "a", encoding="utf-8") as file:
                file.write(f"HM Launch {release_tag(tag)} | {status}\n\nUpstream `{sha}`\n\nControl `{os.environ['GITHUB_SHA']}`\n")
        if output := os.getenv("GITHUB_OUTPUT"):
            with open(output, "a", encoding="utf-8") as file:
                file.write(f"tag={tag}\nsha={sha}\nstatus={status}\n")
    else:
        action = {"publish": publish, "verify": verify_assets, "sign": sign, "assemble": assemble}[args.action]
        action(Path("artifacts").resolve(), os.environ["HM_TAG"], os.environ["HM_SHA"], os.environ["GITHUB_SHA"])
