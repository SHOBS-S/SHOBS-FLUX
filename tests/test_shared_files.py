"""SHOBS-FLUX 1.3.0, kit 1.0.4 first sync: the files carried from the SHOBS build kit, the self-test's result line and
exit codes the kit's launchers read, and the release zip's gate on the shared files."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import tokenize
import unittest
import zipfile

from tests.base import APP

import shared_check


class TestSharedFiles(unittest.TestCase):
    def test_shared_files_match_the_manifest(self):
        self.assertEqual(shared_check.check(), [])

    def test_a_changed_copy_is_named(self):
        tmp = tempfile.mkdtemp(prefix="flux_shared_")
        try:
            import json
            with open(os.path.join(APP, "shared_manifest.json"), encoding="utf-8") as fh:
                rows = json.load(fh)["files"]
            names = [r["file"] for r in rows]
            for n in names + ["shared_manifest.json"]:
                shutil.copy2(os.path.join(APP, n), os.path.join(tmp, n))
            self.assertEqual(shared_check.check(tmp), [])
            with open(os.path.join(tmp, "shobs_update.py"), "a", encoding="utf-8") as fh:
                fh.write("# edited in the app\n")
            problems = shared_check.check(tmp)
            self.assertTrue(any("shobs_update.py" in p for p in problems), problems)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_old_flux_sync_tool_is_gone(self):
        self.assertFalse(os.path.exists(os.path.join(APP, "tools", "sync_shared.py")))

    def test_window_class_matches_the_linux_menu_entry(self):
        # kit 1.0.3+: StartupWMClass=Shobs-flux, which Tk makes of className="SHOBS-FLUX"
        with open(os.path.join(APP, "flux_app.py"), encoding="utf-8") as fh:
            self.assertIn('super().__init__(className="SHOBS-FLUX")', fh.read())


class TestSelftestContract(unittest.TestCase):
    """What the kit's launchers read from selftest.py: a 'RESULT: ' line, CRASHED, and exit 0 / 10 / 11."""

    def _source(self):
        with open(os.path.join(APP, "selftest.py"), encoding="utf-8") as fh:
            return fh.read()

    def test_result_line_and_codes(self):
        src = self._source()
        self.assertIn('say("RESULT: " + ("ALL PASSED" if not FAILS else f"{len(FAILS)} FAILED: "', src)
        self.assertIn("return 0 if not FAILS else 10", src)
        self.assertIn("return 11", src)
        self.assertIn('"\\nCRASHED:\\n"', src)
        self.assertIn("sys.exit(run())", src)
        self.assertIn("shared_check.check()", src)

    def test_no_old_wording_or_exit_1(self):
        with open(os.path.join(APP, "selftest.py"), "rb") as fh:
            toks = list(tokenize.tokenize(fh.readline))
        strings = " ".join(t.string for t in toks if t.type == tokenize.STRING)
        self.assertNotIn('"ALL PASSED" if not FAILS else f"FAILED:', strings)
        self.assertNotIn("else 1\n", self._source())

    def test_crash_gives_11_and_the_log(self):
        import selftest
        tmp = tempfile.mkdtemp(prefix="flux_crash_")
        try:
            from unittest import mock
            with mock.patch.object(selftest, "main", side_effect=RuntimeError("boom")), \
                    mock.patch.object(selftest, "HERE", tmp), \
                    mock.patch.object(selftest, "_downloads", return_value=tmp), \
                    mock.patch("builtins.print"):
                self.assertEqual(selftest.run(), 11)
            with open(os.path.join(tmp, "selftest_log.txt"), encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("CRASHED:", text)
            self.assertIn("boom", text)
            self.assertTrue(os.path.exists(os.path.join(tmp, "SHOBS-FLUX_selftest_log.txt")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_downloads_folder(self):
        import tool_export
        d = tool_export.downloads_dir()
        self.assertTrue(os.path.isdir(d))
        if os.name != "nt":
            self.assertIsNone(tool_export._windows_downloads())   # no Windows API here: falls back, never raises


@unittest.skipIf(shutil.which("git") is None, "needs git")
class TestReleaseZipGate(unittest.TestCase):
    """tools/make_release_zip.py refuses an uncommitted carried file and checks the zip's own shared files."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="flux_zipgate_")
        self.repo = os.path.join(self.tmp, "repo")
        files = subprocess.run(["git", "-C", APP, "ls-files"], capture_output=True, text=True, check=True).stdout
        for rel in files.splitlines():
            src = os.path.join(APP, rel)
            if not os.path.isfile(src):
                continue
            dst = os.path.join(self.repo, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
        for rel in ("tests/test_shared_files.py", "shared_manifest.json"):   # may be new in the working tree
            if os.path.exists(os.path.join(APP, rel)):
                shutil.copy2(os.path.join(APP, rel), os.path.join(self.repo, rel))
        g = ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false"]
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-q", "-m", "t"], check=True)
        self.out = os.path.join(self.tmp, "out.zip")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self):
        return subprocess.run([sys.executable, os.path.join(APP, "tools", "make_release_zip.py"), self.out,
                               "--src", self.repo], capture_output=True, text=True)

    def test_clean_commit_builds_and_the_zip_passes(self):
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with zipfile.ZipFile(self.out) as zf:
            names = zf.namelist()
        for n in ("shared_manifest.json", "shared_check.py", "shobs_data_link.py", "Create shortcut.command"):
            self.assertIn("shobs_flux/" + n, names)
        self.assertNotIn("shobs_flux/tools/sync_shared.py", names)

    def test_modified_shared_file_is_refused(self):
        with open(os.path.join(self.repo, "shobs_profile.py"), "a", encoding="utf-8") as fh:
            fh.write("# edited\n")
        r = self._run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("shobs_profile.py has uncommitted changes", r.stdout)
        self.assertFalse(os.path.exists(self.out))

    def test_untracked_manifest_is_refused(self):
        subprocess.run(["git", "-C", self.repo, "rm", "-q", "--cached", "shared_manifest.json"], check=True)
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m",
                        "drop"], check=True)
        r = self._run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("shared_manifest.json", r.stdout)

    def test_committed_but_wrong_bytes_fail_the_zip_gate(self):
        with open(os.path.join(self.repo, "shobs_update.py"), "a", encoding="utf-8") as fh:
            fh.write("# edited and committed\n")
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-am",
                        "bad"], check=True)
        r = self._run()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("shared files in the zip", r.stdout)
        self.assertFalse(os.path.exists(self.out))


if __name__ == "__main__":
    unittest.main()
