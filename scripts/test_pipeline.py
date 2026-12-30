"""Offline release and failure-path tests. No network or publishing."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release
from prepare import BASE, validate, with_release_label
from verify import markers


def entry(tag, **fields):
    return {"tag_name": tag, "name": "Modrinth App " + tag[1:],
            "draft": False, "prerelease": False, "published_at": "2026-12-21T00:00:00Z"} | fields


class Pipeline(unittest.TestCase):
    def test_select_latest_stable_app_only(self):
        releases = [entry("v0.9.9"), entry("v0.10.0"), entry("v0.99.0", draft=True),
                    entry("v2.0.0", prerelease=True), entry("v3.0.0-rc.1"),
                    entry("v4.0.0", name="Other project"), entry("v5.0.0", published_at=None)]
        self.assertEqual(release.newest(releases), "v0.10.0")
        with self.assertRaises(ValueError):
            release.newest(releases[2:])

    def test_windows_revision(self):
        tag = BASE["tag"]
        self.assertEqual(release.release_tag(tag), "v0.25.1-hm.5")
        self.assertEqual(release.windows_version(tag), "0.25.2-hm.5")
        self.assertEqual(release.windows_version("v0.25.2"), "0.25.2")
        self.assertEqual(release.decision(tag, [entry("v0.25.1-hm.4")], None, True), "skip")

    def test_release_label_matches_github(self):
        source = "const releaseVersion = import.meta.env.VITE_HM_RELEASE_VERSION"
        for tag in (BASE["tag"], "v0.25.2"):
            self.assertEqual(with_release_label(source, tag),
                             f'const releaseVersion = "{release.release_tag(tag)[1:]}"')
        with self.assertRaises(ValueError):
            with_release_label(source + source, BASE["tag"])

    def test_duplicate_and_first_approval(self):
        tag = BASE["tag"]
        self.assertEqual(release.decision(tag, [], None, False), "build")
        self.assertEqual(release.decision(tag, [entry(release.release_tag(tag))], None, False), "skip")
        with self.assertRaisesRegex(ValueError, "reserved"):
            release.decision(tag, [entry(release.release_tag(tag), draft=True)], None, False)
        with self.assertRaisesRegex(ValueError, "reserved"):
            release.decision(tag, [], {"ref": "existing"}, False)
        with self.assertRaises(ValueError):
            release.decision("v0.25.2", [], None, True)
        self.assertEqual(release.decision("v0.25.2", [entry(release.FIRST)], None, True), "build")

    def test_reject_unsafe_refs(self):
        for tag in ("v1.0.0\n", "v1.0.0;echo bad", "v1.0.0$(bad)", "refs/tags/v1.0.0",
                    "v01.0.0", "v0.1.0", "v0.25.1-rc.1"):
            with self.assertRaises(ValueError):
                validate(tag, BASE["sha"])
        for sha in ("a" * 40, "a" * 39, "abc\n", "-" * 40):
            with self.assertRaises(ValueError):
                validate(BASE["tag"], sha)

    def test_annotated_and_lightweight_tag(self):
        tag = BASE["tag"]
        commit = {"type": "commit", "sha": BASE["sha"]}
        ref = {"ref": "refs/tags/" + tag, "object": commit}
        with patch.object(release, "request", return_value=ref):
            self.assertEqual(release.resolve(tag), BASE["sha"])
        ref["object"] = {"type": "tag", "sha": "a" * 40}
        with patch.object(release, "request", side_effect=[ref, {"tag": tag, "object": commit}]):
            self.assertEqual(release.resolve(tag), BASE["sha"])
        with patch.object(release, "request", side_effect=[ref, {"tag": tag, "object": ref["object"]}]):
            with self.assertRaises(ValueError):
                release.resolve(tag)

    def test_dry_run_never_calls_api(self):
        env = {"GITHUB_REPOSITORY": release.FORK, "GITHUB_REF": "refs/heads/hm-control",
               "GITHUB_SHA": "a" * 40, "HM_PUBLISH_ENABLED": "true",
               "GITHUB_EVENT_NAME": "workflow_dispatch", "HM_DRY_RUN": "true"}
        with patch.dict(os.environ, env, clear=True), patch.object(release, "request") as api:
            with self.assertRaises(ValueError):
                release.publish(Path("."), BASE["tag"], BASE["sha"], "a" * 40)
            api.assert_not_called()
            os.environ["HM_DRY_RUN"] = "false"
            os.environ["HM_REVIEWED_SHA"] = "b" * 40
            with self.assertRaisesRegex(ValueError, "reviewed upstream SHA"):
                release.publish(Path("."), BASE["tag"], BASE["sha"], "a" * 40)
            os.environ["HM_REVIEWED_SHA"] = BASE["sha"]
            with self.assertRaisesRegex(ValueError, "reviewed control SHA"):
                release.publish(Path("."), BASE["tag"], BASE["sha"], "a" * 40)
            os.environ["GITHUB_EVENT_NAME"] = "schedule"
            with self.assertRaisesRegex(ValueError, "Automatic publication disabled"):
                release.publish(Path("."), BASE["tag"], BASE["sha"], "a" * 40)
            api.assert_not_called()

    def test_dry_run_after_release(self):
        with patch.object(release, "releases", return_value=[entry(BASE["tag"])]), \
                patch.object(release, "resolve", return_value=BASE["sha"]), patch.object(release, "request") as api:
            self.assertEqual(release.plan(dry_run=True), (BASE["tag"], BASE["sha"], "build"))
            api.assert_not_called()

    def test_publish_only_verified_draft(self):
        tag, sha, control = BASE["tag"], BASE["sha"], "a" * 40
        env = {"GITHUB_REPOSITORY": release.FORK, "GITHUB_REF": "refs/heads/hm-control",
               "GITHUB_SHA": control, "HM_PUBLISH_ENABLED": "true", "HM_AUTO_PUBLISH": "true",
               "GITHUB_EVENT_NAME": "schedule"}
        names = release.asset_names(tag)
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, env, clear=True), \
                patch.object(release, "plan", return_value=(tag, sha, "build")), \
                patch.object(release, "verify_assets", return_value=names), \
                patch.object(release, "check_control"), patch.object(release, "upload") as upload, \
                patch.object(release, "releases", return_value=[entry(tag)]), \
                patch.object(release, "resolve", return_value=sha), patch.object(release, "request") as api:
            path = Path(temp)
            for name in names:
                self.assertRegex(name, r"^[a-zA-Z0-9._-]+$")
                (path / name).write_bytes(b"fixture")
            draft = {"id": 13, "draft": True, "tag_name": release.release_tag(tag), "target_commitish": control}
            assets = [{"name": name, "state": "uploaded", "digest": "sha256:" + release.sha256(path / name)}
                      for name in names]
            verified = draft | {"assets": assets}
            api.side_effect = [draft, verified | {"assets": assets[:-1]}]
            with self.assertRaisesRegex(ValueError, "Uploaded assets mismatch"):
                release.publish(path, tag, sha, control)
            self.assertEqual(api.call_count, 2)
            api.reset_mock()
            upload.reset_mock()
            api.side_effect = [draft, verified, None, draft | {"draft": False}]
            with patch("builtins.print"):
                release.publish(path, tag, sha, control)
            self.assertEqual([call.args for call in upload.call_args_list], [(13, path / name) for name in names])
            self.assertEqual(api.call_args.args[1:], ("PATCH", {"draft": False, "make_latest": "true"}))

    def test_platform_update_feed(self):
        tag = BASE["tag"]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            files = release.platform_files(tag)
            self.assertEqual(len(files), 7)
            for platform, name in release.installers(tag).items():
                (path / (name + ".sig")).write_text(platform)
            feed = release.update_feed(path, tag)
            self.assertEqual(set(feed["platforms"]), {"windows-x86_64", "windows-aarch64"})
            for arch, suffix in (("x86_64", "x64"), ("aarch64", "arm64")):
                entry = feed["platforms"]["windows-" + arch]
                self.assertTrue(entry["url"].endswith("-windows-" + suffix + "-setup.exe"))
                self.assertEqual(entry["signature"], "windows-" + arch)

    def test_tampering_blocks_publish(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            tag, sha, control = BASE["tag"], BASE["sha"], "a" * 40
            names = release.asset_names(tag)
            for name in names[:2]:
                (path / name).write_bytes(b"fixture")
            (path / names[2]).write_text("".join(
                f"{release.sha256(path / name)}  {name}\n" for name in names[:2]), encoding="utf-8")
            (path / names[3]).write_text(json.dumps({"upstream": release.APP, "tag": tag, "sha": sha,
                                                     "control": control, "patches": BASE["patches"]}))
            release.verify_assets(path, tag, sha, control)
            with self.assertRaisesRegex(ValueError, "Invalid control SHA"):
                release.verify_assets(path, tag, sha, "local-preview")
            (path / names[0]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                release.verify_assets(path, tag, sha, control)
            (path / names[0]).write_text("Register modrinth://")
            with self.assertRaises(ValueError):
                markers(path / names[0], forbidden=("modrinth://",))


if __name__ == "__main__":
    unittest.main()
