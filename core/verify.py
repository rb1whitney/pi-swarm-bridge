#!/usr/bin/env python3
"""Keep the copies of this folder identical in claude-swarm-bridge, agy-swarm-bridge and pi-swarm-bridge.

  verify.py               check this copy against manifest.json (CI does this)
  verify.py --from DIR    take over the core of another checkout, then check it
  verify.py --same-as DIR check that other checkouts carry this same core (repeat for more)
  verify.py --write       after changing the core here: record it as the new version
"""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = "manifest.json"


def listing(folder):
    files = (p for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.parts)
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in files if p.name != MANIFEST}


def check(folder):
    want, have = json.loads((folder / MANIFEST).read_text(encoding="utf-8")), listing(folder)
    return sorted(f for f in want.keys() | have.keys() if want.get(f) != have.get(f))


def take(source):
    if not (source / MANIFEST).is_file():
        sys.exit(f"{source} is not a core folder")
    if check(source):
        sys.exit(f"{source} does not match its own manifest; run its verify.py --write first")
    wanted = listing(source)
    for name in listing(HERE).keys() - wanted.keys():
        (HERE / name).unlink()
    for name in [*wanted, MANIFEST]:
        (HERE / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, HERE / name)


def main():
    """Check this folder against its manifest, or write the manifest, copy from another folder or compare with one."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", type=Path)
    ap.add_argument("--same-as", action="append", default=[], type=Path)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    if args.source:
        source = args.source.resolve()
        take(source if source.name == "core" else source / "core")
    if args.write:
        (HERE / MANIFEST).write_text(json.dumps(listing(HERE), indent=1) + "\n", encoding="utf-8")
    different = check(HERE)
    print("core: " + (f"differs from its manifest: {', '.join(different)}" if different else "matches its manifest"))
    others = [d for d in args.same_as if listing(d / "core") != listing(HERE)]
    for folder in others:
        print(f"core: {folder} carries another version")
    return 1 if different or others else 0


if __name__ == "__main__":
    sys.exit(main())
