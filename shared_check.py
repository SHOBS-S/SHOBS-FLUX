"""Shared-file check (first written for SHOBS-P, Fable review D4 / X-1). The files this app shares with the other
SHOBS apps (the shared .py files, the installers and launchers) are listed with their SHA-256 in
shared_manifest.json. check() re-hashes them: a hand edit here, or a copy that came in without a new manifest line, is
named. Needs no sibling checkout, so it never skips. Maintained centrally for all SHOBS apps (do not edit here)."""
import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = "shared_manifest.json"


def check(folder: str = HERE) -> list:
    """Problems as plain sentences; [] when every listed file matches its line."""
    path = os.path.join(folder, MANIFEST)
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        return [f"{MANIFEST} could not be read ({exc.__class__.__name__})"]
    if doc.get("format") != "shobs-shared-manifest" or doc.get("format_version") != 1:
        return [f"{MANIFEST} is not a format-1 shared manifest"]
    out = []
    for row in doc.get("files") or []:
        name = str(row.get("file") or "")
        try:
            with open(os.path.join(folder, name), "rb") as fh:
                # independent review R3-4: line endings folded, so a Windows checkout (CRLF) is not "different"
                digest = hashlib.sha256(fh.read().replace(b"\r\n", b"\n")).hexdigest()
        except OSError:
            out.append(f"{name} is missing")
            continue
        if digest != row.get("sha256"):
            ver = row.get("version")
            out.append(f"{name} differs from the copy from {row.get('master')} "
                       + (f"(version {ver})" if ver else "(no version)"))
    return out
