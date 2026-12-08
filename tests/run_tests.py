#!/usr/bin/env python3
"""Offline tests: render, lint and chunking on the fixture project. No ClickUp access needed.
usage: python3 tests/run_tests.py"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = os.path.join(ROOT, "skills", "clickup-doc-sync", "scripts")
FIX = os.path.join(ROOT, "tests", "fixtures")
fails = []


def run(script, *args, cwd):
    r = subprocess.run([sys.executable, "-I", os.path.join(S, script), *args], cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)
        print("     " + detail.replace("\n", "\n     ")[:1500])


with tempfile.TemporaryDirectory() as tmp:
    proj = os.path.join(tmp, "project")
    shutil.copytree(os.path.join(FIX, "project"), proj, ignore=shutil.ignore_patterns("out"))

    code, out = run("render.py", cwd=proj)
    check("render runs", code == 0, out)
    d = open(os.path.join(proj, "out/drafts/01-1-start-here.md")).read()
    page2 = "https://app.clickup.com/1234567/docs/abc123-4567/abc123-1002"
    check("front matter stripped", not d.startswith("---"), d[:200])
    check("bare master name linked to its page", f"[METHODS.md]({page2})" in d, d)
    check("in-page anchor becomes plain label", "and below." in d and "](#" not in d, d)
    check("how: links collapsed into one pointer line", "how:" not in d and f"How each check was run: [2. Methods]({page2})." in d, d)
    check("pointer line sits under the time zone line", "UTC (Z).\n\nHow each check" in d, d)
    check("file path gets a short label and store link",
          "[build-1/NOTES.md](https://storage.example.com/bucket/prefix/files/build-1/NOTES.md)" in d, d)
    check("code-label link inside a table becomes a plain label", "[files/build-1/](" in d and "[`" not in d, d)
    check("bare domains wrapped in backticks", "`example.com`" in d and "`status.example.org`" in d, d)
    m = open(os.path.join(proj, "out/drafts/02-2-methods.md")).read()
    check("short_labels false keeps the full path", "[`files/build-1/NOTES.md`](" in m and "<a id" not in m, m)
    st = open(os.path.join(proj, "out/drafts/03-3-store.md")).read()
    check("static page copied as is", st == open(os.path.join(proj, "pages/store.md")).read(), st)

    open(os.path.join(tmp, "listing.txt"), "w").write("files/build-1/NOTES.md\n")
    code, out = run("render.py", "--check-bucket", os.path.join(tmp, "listing.txt"), cwd=proj)
    check("bucket check passes when everything is listed", code == 0 and "missing in store: 0" in out, out)
    open(os.path.join(tmp, "listing.txt"), "w").write("other/file.txt\n")
    code, out = run("render.py", "--check-bucket", os.path.join(tmp, "listing.txt"), cwd=proj)
    check("bucket check fails on a missing file", code == 1 and "missing in store: 2" in out, out)
    open(os.path.join(tmp, "listing.txt"), "w").write("gs://bucket/prefix/files/build-1/NOTES.md\n")
    code, out = run("render.py", "--check-bucket", os.path.join(tmp, "listing.txt"), cwd=proj)
    check("bucket check refuses an unstripped listing", code != 0 and "strip it" in out, out)

    code, out = run("lint.py", cwd=proj)
    check("lint passes the clean fixture", code == 0, out)
    code, out = run("lint.py", "--config", os.path.join(proj, "clickup-sync.json"), os.path.join(FIX, "bad.md"), cwd=proj)
    for want in ("table row has 4 columns, header has 3", "| inside a code span", "table row has 2 columns",
                 "strikethrough", "forbidden word 'codename'", "code fence with no language",
                 "renders as italics", "in-page anchor", "write 'Entry 18:'"):
        check(f"lint flags: {want}", want in out, out)
    check("lint exits 1 on errors", code == 1, out)

    import json
    cfgp = os.path.join(proj, "clickup-sync.json")
    c = json.load(open(cfgp))
    open(os.path.join(proj, "out/drafts/03-3-store.md"), "a").write("\nThe codename is fine here.\n")
    open(cfgp, "w").write(json.dumps(c))
    code, out = run("lint.py", cwd=proj)
    check("forbidden word on a page fails lint", code == 1 and "03-3-store.md" in out, out)
    c["pages"][2]["lint_allow"] = ["CODENAME"]
    open(cfgp, "w").write(json.dumps(c))
    code, out = run("lint.py", cwd=proj)
    check("lint_allow exempts that page", code == 0, out)

    # chunking: a table bigger than the limit is cut between rows, header repeated, and rebuilds exactly
    big = os.path.join(tmp, "big.md")
    rows = "\n".join(f"| R{i} | {'x' * 300} |" for i in range(200))
    open(big, "w").write("# Big\n\nIntro.\n\n| ID | Text |\n|---|---|\n" + rows + "\n\nEnd.\n")
    cdir = os.path.join(tmp, "chunks")
    code, out = subprocess.run([sys.executable, "-I", os.path.join(S, "chunk.py"), big, cdir], capture_output=True, text=True).returncode, ""
    r = subprocess.run([sys.executable, "-I", os.path.join(S, "chunk_oversized.py"), cdir, "--verify", big], capture_output=True, text=True)
    check("oversized table split and rebuilt", "OK, parts rebuild the draft" in r.stdout, r.stdout + r.stderr)
    parts = sorted(f for f in os.listdir(cdir) if f.endswith(".md"))
    sizes = [os.path.getsize(os.path.join(cdir, f)) for f in parts]
    check("every part under 24000 bytes", max(sizes) <= 24000, str(dict(zip(parts, sizes))))
    cont = [f for f in parts if f.endswith("_2.md")]
    check("continuation part repeats the table header",
          bool(cont) and open(os.path.join(cdir, cont[0])).read().startswith("| ID | Text |\n|---|---|"), str(parts))

    # rbcmp: a draft compared with itself has no differences
    r = subprocess.run([sys.executable, "-I", os.path.join(S, "rbcmp.py"), big, big], capture_output=True, text=True)
    check("rbcmp finds no hunks against itself", "diff hunks 0" in r.stdout and "identical order: True" in r.stdout, r.stdout)

print(f"\n{len(fails)} failed" if fails else "\nall tests passed")
sys.exit(1 if fails else 0)
