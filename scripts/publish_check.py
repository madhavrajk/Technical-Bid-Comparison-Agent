#!/usr/bin/env python3
"""Lists the files a fresh git repository made from this folder would contain, and scans them for secrets and for
names that must not be published. Nothing is committed and the existing .git folder is not used or changed.

Run:  python scripts/publish_check.py [--names FILE]
      FILE holds one regular expression per line (case-insensitive): names that must not appear in a published file.
Exit code 0 means nothing was found.
"""
import argparse
import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
SECRETS = {
    "API key": r"sk-ant-[A-Za-z0-9_-]{8,}",
    "private key block": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "service-account field": r"\"private_key(_id)?\"\s*:",
    "cloud access key": r"\bAKIA[0-9A-Z]{16}\b",
    "Azure endpoint": r"https://[a-z0-9-]+\.(cognitiveservices|openai)\.azure\.com",
    "key file in a home folder": r"~/\.[a-z0-9_-]*key\b(?<!\.anthropic-key)",
    "environment file": r"^\.env(\..*)?$",
}


def publishable() -> list[str]:
    """What `git add -A` would stage in a brand-new repository here: every file that .gitignore does not exclude."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_DIR": str(Path(tmp) / "git"), "GIT_WORK_TREE": str(ROOT)}
        subprocess.run(["git", "init", "-q"], env=env, check=True, cwd=ROOT)
        out = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "-z"], env=env, check=True, cwd=ROOT, capture_output=True).stdout
    return sorted(p for p in out.decode().split("\0") if p)


def texts(path: Path):
    """The file's text, and for an xlsx (a zip) the text of each part inside it."""
    raw = path.read_bytes()
    yield "", raw.decode("latin-1")
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for name in z.namelist():
                yield f" [{name}]", z.read(name).decode("latin-1")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--names", help="file with one pattern per line that must not appear in a published file")
    args = ap.parse_args()
    names = [x.strip() for x in Path(args.names).read_text().splitlines() if x.strip() and not x.startswith("#")] if args.names else []
    files, found = publishable(), []
    images = [f for f in files if Path(f).suffix.lower() in IMAGES]
    for rel in files:
        if re.search(SECRETS["environment file"], Path(rel).name):
            found.append((rel, "environment file", rel))
        if rel in images:                                     # compressed pixels: a text scan would only match noise
            continue
        for part, text in texts(ROOT / rel):
            for what, pat in SECRETS.items():
                if what != "environment file":
                    for m in re.finditer(pat, text):
                        found.append((rel + part, what, "[value not shown]"))
            for pat in names:
                for m in re.finditer(pat, text, re.I):
                    found.append((rel + part, "private name", text[max(m.start() - 30, 0): m.end() + 30].replace("\n", " ")))
    size = sum((ROOT / f).stat().st_size for f in files)
    print(f"{len(files)} files would be published ({size / 1e6:.1f} MB):")
    for folder in sorted({f.split("/")[0] for f in files}):
        inside = [f for f in files if f.split("/")[0] == folder]
        print(f"  {folder}" + (f"/  ({len(inside)} files)" if len(inside) > 1 or "/" in inside[0] else ""))
    ignored = [p for p in ("private", "out", ".spend.json") if (ROOT / p).exists()]
    leaked = [f for f in files if f.split("/")[0] in ("private", "out") or f == ".spend.json"]
    print(f"Private paths present on disk and excluded: {', '.join(ignored) or 'none'}")
    for f in leaked:
        found.append((f, "private path", "this path must be ignored"))
    for rel, what, shown in found[:60]:
        print(f"  FOUND {what}: {rel}: {shown}")
    if images:
        print(f"{len(images)} image files were not scanned (a text scan cannot read pixels). Look at them yourself: " + ", ".join(sorted({str(Path(f).parent) for f in images})))
    print(f"Scanned for {len(SECRETS)} kinds of secret and {len(names)} private-name patterns: {'NOTHING FOUND' if not found else str(len(found)) + ' FINDINGS'}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
