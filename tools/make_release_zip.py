"""Builds the SHOBS-FLUX release zip (copied from SHOBS-P 2.2.19).

    python3 tools/make_release_zip.py [OUT.zip] [--src REPO] [--top shobs_flux]

Zips the app files of the repository into one top folder (shobs_flux/) and stores
Unix permissions with each file, so the Linux and Mac launchers (*.sh, *.command) stay executable when the zip is
unpacked with Archive Utility on a Mac or unzip on Linux (0755 for those, 0644 for the rest). Windows ignores them.

What goes in: the files git tracks (git is required), minus what is for developers only:
docs/, tools/, .github/, .gitignore, .gitattributes,
CITATION.cff, and run-time leftovers (__pycache__, *.pyc, selftest_log.txt, selftest_reports/, settings, logs).
The list of files is printed, so check it against the previous release before attaching the zip. It refuses to build
when an app file (*.py, *.sh, *.command, *.ps1, *.bat, requirements.txt) in the top folder is not tracked by git: a new
module left out of the zip would stop the shipped app with ModuleNotFoundError. Commit (or delete) it first.
Kit 1.0.4: shared_manifest.json is an app file too, a file the manifest lists that is untracked or has uncommitted
changes is refused (the zip would not carry the bytes the commit says), and after writing, the zip's own copies of
the shared files are checked against the zip's manifest with shared_check (the self-test does the same on the user's
PC). A failed gate deletes the zip. Fix a shared file by running the kit's sync_shared.py, never by editing it here.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys
import time
import zipfile

TOP_DIRS_OUT = {"docs", "tools", ".github", ".git", "selftest_reports", "__pycache__"}
FILES_OUT = {".gitignore", ".gitattributes", "CITATION.cff", "selftest_log.txt"}
PATTERNS_OUT = ("*.pyc", "*.log", "*.zip", "*~", ".DS_Store")
EXECUTABLE = ("*.sh", "*.command")


APP_PATTERNS = ("*.py", "*.sh", "*.command", "*.ps1", "*.bat", "requirements.txt", "shared_manifest.json")
MANIFEST = "shared_manifest.json"


def manifest_names(src: str) -> list[str]:
    """The files shared_manifest.json lists (plus the manifest itself); [] when there is none or it can't be read."""
    import json
    try:
        with open(os.path.join(src, MANIFEST), encoding="utf-8") as fh:
            rows = json.load(fh).get("files") or []
        return [MANIFEST] + [str(r["file"]) for r in rows if isinstance(r, dict) and r.get("file")]
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return []


def uncommitted_shared(src: str) -> list[str]:
    """Carried (kit) files and the manifest that are missing from git or differ from the commit."""
    names = manifest_names(src)
    if not names:
        return [MANIFEST + " is missing or unreadable"]
    tracked = set(git_files(src) or [])
    try:
        out = subprocess.run(["git", "-C", src, "status", "--porcelain", "-z", "--"] + names,
                             capture_output=True, check=True).stdout.decode("utf-8")
    except (OSError, subprocess.CalledProcessError):
        out = ""
    changed = {e[3:] for e in out.split("\0") if len(e) > 3}
    return sorted(n + (" is not tracked by git" if n not in tracked else " has uncommitted changes")
                  for n in names if n not in tracked or n in changed)


def zip_shared_problems(zip_path: str, top: str) -> list[str]:
    """Unpack the zip to a temporary folder and run its own shared_check against its own manifest."""
    import importlib.util
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="flux_zip_gate_")
    try:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tmp)
        app = os.path.join(tmp, top)
        spec = importlib.util.spec_from_file_location("_zip_shared_check", os.path.join(app, "shared_check.py"))
        if spec is None or spec.loader is None:
            return ["shared_check.py is not in the zip"]
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return list(mod.check(app))
    except Exception as exc:   # noqa: BLE001 - any failure here means the zip can't be trusted
        return [f"the shared-file check could not run on the zip ({exc})"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def git_files(src: str, *extra: str) -> list[str] | None:
    """git ls-files in src (paths with forward slashes), or None when src is not a git checkout / git is missing."""
    try:
        out = subprocess.run(["git", "-C", src, "ls-files", "-z"] + list(extra), capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [n for n in out.decode("utf-8").split("\0") if n]


def untracked_app_files(src: str) -> list[str]:
    """Top-level files that look like part of the app but that git does not track (so would be left out)."""
    others = git_files(src, "--others", "--exclude-standard") or []
    return sorted(n for n in others if "/" not in n and any(fnmatch.fnmatch(n, p) for p in APP_PATTERNS))


def wanted(rel: str) -> bool:
    parts = rel.split("/")
    if parts[0] in TOP_DIRS_OUT or "__pycache__" in parts:
        return False
    name = parts[-1]
    if len(parts) == 1 and name in FILES_OUT:
        return False
    return not any(fnmatch.fnmatch(name, p) for p in PATTERNS_OUT)


def main() -> int:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", nargs="?", default="SHOBS-FLUX_release.zip", help="zip to write (default SHOBS-FLUX_release.zip)")
    ap.add_argument("--src", default=here, help="the repository folder (default: the one this tool is in)")
    ap.add_argument("--top", default="shobs_flux", help="top folder inside the zip")
    args = ap.parse_args()

    src = os.path.abspath(args.src)
    tracked = git_files(src)
    if not tracked:
        print("%s is not a git checkout (or git is missing): the zip is built from git's list of files only." % src)
        return 2
    missing = untracked_app_files(src)
    if missing:
        for n in missing:
            print("PROBLEM: %s is not tracked by git, so it would be left out of the zip. Commit it (or delete it)." % n)
        return 1
    stale = uncommitted_shared(src)
    if stale:
        for n in stale:
            print("PROBLEM: %s: commit it first (the zip is built from the files on disk, checked against the "
                  "commit). A shared file that differs from the kit: run the kit's sync_shared.py." % n)
        return 1
    names = sorted(n for n in tracked if wanted(n) and os.path.isfile(os.path.join(src, n)))
    if "flux_app.py" not in names:
        print("flux_app.py is not in %s: is --src the SHOBS-FLUX folder?" % src)
        return 2
    problems = []
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        top = zipfile.ZipInfo(args.top + "/", date_time=time.localtime()[:6])
        top.create_system = 3
        top.external_attr = (0o40755 << 16) | 0x10  # a folder, rwxr-xr-x (+ the MS-DOS folder flag)
        zf.writestr(top, b"")
        for rel in names:
            path = os.path.join(src, rel)
            with open(path, "rb") as fh:
                data = fh.read()
            executable = any(fnmatch.fnmatch(rel.split("/")[-1], p) for p in EXECUTABLE)
            if executable and b"\r\n" in data:
                problems.append(rel + " has Windows (CRLF) line endings: bash cannot run it")
            info = zipfile.ZipInfo(args.top + "/" + rel, date_time=time.localtime(os.path.getmtime(path))[:6])
            info.create_system = 3  # Unix, so unzip and Archive Utility apply the permissions below
            info.external_attr = (0o100000 | (0o755 if executable else 0o644)) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
            print("  %s %s" % ("0755" if executable else "0644", rel))
    print("%d files -> %s (top folder %s/)" % (len(names), os.path.abspath(args.out), args.top))
    for p in zip_shared_problems(args.out, args.top):
        problems.append("shared files in the zip: " + p + " (run the kit's sync_shared.py and commit)")
    for p in problems:
        print("PROBLEM: " + p)
    if problems:
        try:
            os.remove(args.out)
            print("The zip was deleted: do not release it.")
        except OSError:
            print("DO NOT RELEASE %s: delete it." % os.path.abspath(args.out))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
