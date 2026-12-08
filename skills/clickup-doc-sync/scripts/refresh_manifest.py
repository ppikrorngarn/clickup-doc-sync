#!/usr/bin/env python3
"""Refresh a file manifest (CSV: path, bytes, sha256, run, folder): re-hash changed files and,
with --write, add new ones. Prints MISSING for rows whose file is gone; drop those by hand after
checking why. Optional; configure under "manifest":

  "manifest": {"path": "FILE-MANIFEST.csv", "exclude_dirs": [".git", "clickup-drafts"],
               "exclude_prefixes": ["LOCAL_ONLY-"], "files_root": "files",
               "run_by_folder": {"some-folder": "B10"}, "other_run": "scripts"}
  run column: run_by_folder[<files subfolder>], else "docs" for root files, else other_run
  (default: the top folder name). folder column: the files subfolder, the top folder, or (root).

usage (from the project folder): python3 -I <skill>/scripts/refresh_manifest.py [--config FILE] [--write]
"""
import csv
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    m = common.load().get("manifest") or {}
    path = m.get("path", "FILE-MANIFEST.csv")
    ex_dirs = set(m.get("exclude_dirs", [".git", "clickup-drafts"]))
    ex_pre = tuple(m.get("exclude_prefixes", ["LOCAL_ONLY-"]))
    root = m.get("files_root", "files")
    runs = m.get("run_by_folder", {})
    rows = list(csv.DictReader(open(path))) if os.path.exists(path) else []
    known = {r["path"] for r in rows}
    changed = []
    for r in rows:
        p = r["path"]
        if not os.path.exists(p):
            print("MISSING", p)
            continue
        b, h = os.path.getsize(p), sha(p)
        if b != int(r["bytes"]) or h != r["sha256"]:
            changed.append(p)
            r["bytes"], r["sha256"] = str(b), h
    new = []
    for dirpath, dirs, files in os.walk("."):
        dirs[:] = [d for d in dirs if d not in ex_dirs]
        for f in files:
            p = os.path.relpath(os.path.join(dirpath, f))
            if p in known or p in (path, ".gitignore") or f == ".DS_Store" or p.startswith(ex_pre):
                continue
            new.append(p)
    print("changed:", changed)
    print("new (not in manifest):", len(new))
    for n in new[:40]:
        print("  ", n)
    if "--write" in sys.argv:
        for p in new:
            top = p.split("/")
            in_ev = top[0] == root
            if len(top) == 1 or (in_ev and len(top) == 2):
                folder = "(root)"
            else:
                folder = top[1] if in_ev else top[0]
            run = runs.get(top[1] if in_ev else "", "docs" if len(top) == 1 else m.get("other_run", top[0]))
            rows.append({"path": p, "bytes": str(os.path.getsize(p)), "sha256": sha(p), "run": run, "folder": folder})
        w = csv.DictWriter(open(path, "w", newline=""), fieldnames=["path", "bytes", "sha256", "run", "folder"])
        w.writeheader()
        w.writerows(rows)
        print("written", len(rows))


if __name__ == "__main__":
    main()
