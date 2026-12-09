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


# ---- fixes from review (2026-12-09): chunk order, stale parts, lint, refs, facts, render, push ----
import json, re, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def py(script, *args, cwd, env=None):
    e = dict(os.environ, **(env or {}))
    r = subprocess.run([sys.executable, "-I", os.path.join(S, script), *args], cwd=cwd, capture_output=True, text=True, env=e)
    return r.returncode, r.stdout + r.stderr


def fp(t):
    return re.sub(r"[^a-z0-9]+", "", t.lower())


with tempfile.TemporaryDirectory() as tmp:
    # 1, 8: a table split into 10+ pieces is sent and verified in numeric order
    big = os.path.join(tmp, "huge.md")
    rows = [f"| R{i:05d} | {'y' * 400} |" for i in range(700)]
    open(big, "w").write("# Huge\n\n| ID | Text |\n|---|---|\n" + "\n".join(rows) + "\n\nEnd.\n")
    cdir = os.path.join(tmp, "c1")
    py("chunk.py", big, cdir, cwd=tmp)
    code, out = py("chunk_oversized.py", cdir, "--verify", big, cwd=tmp)
    sys.path.insert(0, S)
    import common
    parts = common.part_files(cdir)
    check("10+ sub-parts exist", sum(1 for f in parts if re.search(r"_\d\d\.md$", f)) >= 1, str(parts))
    check("sub-parts verify OK in numeric order", code == 0 and "OK, parts rebuild" in out, out)
    ids = [r for f in parts for r in re.findall(r"R\d{5}", open(os.path.join(cdir, f)).read())]
    check("send order keeps the rows in order", ids == sorted(ids) and len(ids) == 700, str(parts[:12]))
    a, b = os.path.join(cdir, parts[1]), os.path.join(cdir, parts[2])
    ta, tb = open(a).read(), open(b).read()
    open(a, "w").write(tb); open(b, "w").write(ta)
    code, out = py("chunk_oversized.py", cdir, "--verify", big, cwd=tmp)
    check("verify mismatch exits 1", code == 1 and "MISMATCH" in out, out)

    # 2: chunk.py clears parts left by an earlier run
    cdir2 = os.path.join(tmp, "c2")
    os.makedirs(os.path.join(cdir2, "unsplit"))
    for f in ("part01.md", "part07.md", "part03_2.md", "unsplit/part03.md"):
        open(os.path.join(cdir2, f), "w").write("stale\n")
    small = os.path.join(tmp, "small.md")
    open(small, "w").write("# Small\n\nOne part.\n")
    py("chunk.py", small, cdir2, cwd=tmp)
    check("stale parts removed", common.part_files(cdir2) == ["part01.md"] and not os.path.exists(os.path.join(cdir2, "unsplit"))
          and "One part." in open(os.path.join(cdir2, "part01.md")).read(), str(os.listdir(cdir2)))

    # 3, 4: lint checks forbidden words in code blocks and refuses a missing --config
    proj = os.path.join(tmp, "project")
    shutil.copytree(os.path.join(FIX, "project"), proj, ignore=shutil.ignore_patterns("out"))
    py("render.py", cwd=proj)
    fence = os.path.join(tmp, "fence.md")
    open(fence, "w").write("# T\n\n```plain\nthe codename is here\n```\n")
    code, out = py("lint.py", "--config", os.path.join(proj, "clickup-sync.json"), fence, cwd=proj)
    check("forbidden word inside a code block fails lint", code == 1 and "forbidden word 'codename'" in out, out)
    code, out = py("lint.py", "--config", os.path.join(tmp, "missing.json"), fence, cwd=proj)
    check("missing --config file is an error", code != 0 and "not found" in out, out)
    code, out = py("lint.py", fence, cwd=tmp)
    check("config-free lint says forbidden words are not checked", code == 0 and "not checked" in out, out)

    # 10, facts: a bad --ref exits; lost tokens are found even when a longer token contains them
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "init", "-q"], cwd=proj)
    sh = os.path.join(proj, "START-HERE.md")
    open(sh, "a").write("\nTotal 42 items on 2026-12-09.\n")
    subprocess.run(g + ["add", "-A"], cwd=proj); subprocess.run(g + ["commit", "-qm", "base"], cwd=proj)
    open(sh, "w").write(open(sh).read().replace("Total 42 items", "Total 1420 items"))
    code, out = py("check_preservation.py", "--ref", "typod-ref", cwd=proj)
    check("check_preservation refuses an unknown ref", code != 0 and "not a commit" in out, out)
    code, out = py("check_facts.py", "--ref", "typod-ref", cwd=proj)
    check("check_facts refuses an unknown ref", code != 0 and "not a commit" in out, out)
    code, out = py("check_facts.py", "--ref", "HEAD", cwd=proj)
    check("lost '42' reported although '1420' remains", "] 42" in out, out)
    code, out = py("check_preservation.py", "--ref", "HEAD", cwd=proj)
    check("check_preservation still works on a good ref", "PASS" in out or "FAIL" in out, out)
    cfgp0 = os.path.join(proj, "clickup-sync.json")
    c0 = json.load(open(cfgp0)); c0["pages"][0]["truncate_at"] = "## Kept local"
    open(cfgp0, "w").write(json.dumps(c0))
    code, out = py("check_preservation.py", "--ref", "HEAD", cwd=proj)
    check("missing truncate_at marker fails check_preservation", code == 1 and "marker '## Kept local' is missing" in out, out)
    open(sh, "a").write("\n## Kept local\nprivate tail\n")
    code, out = py("check_preservation.py", "--ref", "HEAD", cwd=proj)
    check("marker added since the ref is noted, not compared", "not in the HEAD version" in out
          and "Kept local" not in out.split("NOTE")[0], out)
    c0["pages"][0].pop("truncate_at"); open(cfgp0, "w").write(json.dumps(c0))

    # render: unresolved links are reported; a missing truncate marker stops the render
    open(sh, "a").write("\nSee [the old notes](files/build-9/GONE.md).\n")
    code, out = py("render.py", cwd=proj)
    check("unresolved link is reported", code == 0 and "WARN 1 links" in out and "files/build-9/GONE.md" in out, out)
    cfgp = os.path.join(proj, "clickup-sync.json")
    c = json.load(open(cfgp)); c["pages"][0]["truncate_at"] = "## Not in this file"
    open(cfgp, "w").write(json.dumps(c))
    code, out = py("render.py", cwd=proj)
    check("missing truncate_at marker refuses to render", code != 0 and "not found" in out, out)


# ---- third review round: git subfolder, cross-page corpus, separator, fenced links ----
with tempfile.TemporaryDirectory() as tmp:
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
    repo = os.path.join(tmp, "repo")
    proj = os.path.join(repo, "docs", "project")
    shutil.copytree(os.path.join(FIX, "project"), proj, ignore=shutil.ignore_patterns("out"))
    sh, store = os.path.join(proj, "START-HERE.md"), os.path.join(proj, "pages", "store.md")
    open(sh, "a").write("\nTotal 12 items.\n")
    open(store, "a").write("\nShipped on 2026-12-02.\nKept in `files/build-1/store-only.txt`.\n")
    subprocess.run(["git", "init", "-q"], cwd=repo)
    subprocess.run(g + ["add", "-A"], cwd=repo); subprocess.run(g + ["commit", "-qm", "base"], cwd=repo)
    original = open(sh).read()
    open(sh, "w").write("# Start here\n\nAlmost everything was deleted.\n")
    code, out = py("check_preservation.py", "--ref", "HEAD", cwd=proj)
    check("loss check works when the project is a subfolder of the repo", code == 1 and "no longer cited" in out, out)
    code, out = py("check_facts.py", "--ref", "HEAD", cwd=proj)
    check("check_facts reads the baseline from a subfolder", "] 12" in out, out)

    open(sh, "w").write(original.replace("files/build-1/NOTES.md", "the notes"))
    open(store, "a").write("\nMoved here: `files/build-1/NOTES.md`\n")
    code, out = py("check_preservation.py", "--ref", "HEAD", cwd=proj)
    check("a path moved to a static page is not lost", "no longer cited" not in out, out)
    code, out = py("check_preservation.py", "--ref", "HEAD", "--doc", "START-HERE.md", cwd=proj)
    check("--doc still searches every current page", "no longer cited" not in out, out)
    keep_store = open(store).read()
    open(sh, "w").write(original)
    open(store, "w").write("Store page.\n")
    code, out = py("check_preservation.py", "--ref", "HEAD", cwd=proj)
    check("a path deleted from a static page fails check_preservation",
          code == 1 and "no longer cited" in out, out)
    open(store, "w").write(keep_store)

    open(sh, "w").write(original.replace("Total 12 items.\n", "Total items 1"))
    open(store, "w").write("2 more lines.\n")
    open(store, "w").write("Store page.\n")
    open(sh, "w").write(original)
    code, out = py("check_facts.py", "--ref", "HEAD", cwd=proj)
    check("a fact deleted from a static page is caught", "pages/store.md:5 [date] 2026-12-02" in out, out)
    open(sh, "w").write(original.replace("Total 12 items.\n", "Total items 1"))
    open(store, "w").write("2 more lines.\n")
    code, out = py("check_facts.py", "--ref", "HEAD", cwd=proj)
    check("no token is made across the master and static page boundary", "] 12" in out, out)

    open(sh, "w").write(original + "\n```markdown\nExample: [Methods](METHODS.md) and `files/build-1/NOTES.md`\n"
                        '<a id="anchor-example"></a>\nRow (how: [x](METHODS.md#a))\n```\n')
    open(store, "w").write("Store.\n")
    py("render.py", cwd=proj)
    d = open(os.path.join(proj, "out/drafts/01-1-start-here.md")).read()
    check("links inside a fenced example stay as written",
          "Example: [Methods](METHODS.md) and `files/build-1/NOTES.md`" in d, d[-400:])
    check("anchors and collapsible links inside a fence stay as written",
          '<a id="anchor-example"></a>' in d and "Row (how: [x](METHODS.md#a))" in d, d[-400:])
    check("links outside fences are still rewritten", "](https://storage.example.com/" in d, d[:600])

    # a page listed at the ref but unreadable (damaged repo) must stop the check, not pass it
    oid = subprocess.run(["git", "rev-parse", "HEAD:./START-HERE.md"], cwd=proj, capture_output=True, text=True).stdout.strip()
    blob = os.path.join(repo, ".git", "objects", oid[:2], oid[2:])
    saved = open(blob, "rb").read(); os.chmod(blob, 0o644); os.remove(blob)
    code, out = py("check_preservation.py", "--ref", "HEAD", cwd=proj)
    check("a damaged baseline stops check_preservation", code != 0 and "failed" in out, out)
    code, out = py("check_facts.py", "--ref", "HEAD", cwd=proj)
    check("a damaged baseline stops check_facts", code != 0 and "failed" in out, out)
    open(blob, "wb").write(saved)

    thai = os.path.join(tmp, "thai.md")
    open(thai, "w", encoding="utf-8").write("# ไทย\n\n" + "".join(f"ย่อหน้า {i} " + "สวัสดีครับ " * 300 + "\n\n" for i in range(12)))
    cdir = os.path.join(tmp, "tc")
    rc = subprocess.run([sys.executable, "-I", os.path.join(S, "chunk.py"), thai, cdir], capture_output=True, text=True,
                        env=dict(os.environ, PYTHONIOENCODING="ascii", LC_ALL="C", LANG="C", PYTHONUTF8="0"))
    joined = "".join(open(os.path.join(cdir, f), encoding="utf-8").read() for f in common.part_files(cdir))
    check("chunk.py keeps Thai text under a non-UTF-8 locale", rc.returncode == 0
          and joined.rstrip("\n") == open(thai, encoding="utf-8").read().rstrip("\n"), rc.stderr[-400:])


with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(os.path.join(FIX, "project"), os.path.join(tmp, "p"), ignore=shutil.ignore_patterns("out"))
    code, out = py("lint.py", cwd=os.path.join(tmp, "p"))
    check("lint without rendered drafts says so cleanly", code != 0 and "Drafts missing" in out
          and "Traceback" not in out, out)


# ---- push against a fake ClickUp server ----
class Fake:
    def __init__(self):
        self.pages, self.faults, self.on_write, self.log = {}, [], None, []

    def now(self):
        return int(time.time() * 1000)


F = Fake()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj=None, headers=None):
        raw = json.dumps(obj or {}).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def page_id(self):
        return self.path.split("?")[0].rstrip("/").split("/")[-1]

    def fault(self, method, mode):
        for f in F.faults:
            if f["method"] == method and f.get("mode") in (None, mode):
                F.faults.remove(f)
                return f
        return None

    def do_GET(self):
        pid = self.page_id()
        f = self.fault("GET", None)
        if f:
            return self.send(f["code"], {"err": "fault"}, f.get("headers"))
        p = F.pages[pid]
        self.send(200, {"id": pid, "name": p["name"], "content": p["content"], "date_updated": p["date_updated"]})

    def do_PUT(self):
        pid = self.page_id()
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        mode = body["content_edit_mode"]
        f = self.fault("PUT", mode)
        if f and not f.get("commit"):
            if f.get("drop"):
                self.close_connection = True
                return  # no answer at all: the client sees the connection close
            return self.send(f["code"], {"err": "fault"}, f.get("headers"))
        p = F.pages[pid]
        if f and f.get("commit") == "half":
            body["content"] = body["content"][: len(body["content"]) // 2]
        if f and f.get("teammate"):
            p["content"] += "\nA teammate appended this."
            p["date_updated"] = F.now()
            return self.send(f["code"], {"err": "fault"})
        p["content"] = body["content"] if mode == "replace" else p["content"] + body["content"]
        p["date_updated"] = F.now()
        F.log.append((pid, mode))
        if F.on_write:
            F.on_write(pid, mode)
        if f and f.get("drop"):
            self.close_connection = True
            return
        if f:
            return self.send(f["code"], {"err": "fault after commit"})
        self.send(200, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ENV = {"CLICKUP_API_BASE": f"http://127.0.0.1:{srv.server_port}", "CLICKUP_API_TOKEN": "test-token"}

with tempfile.TemporaryDirectory() as tmp:
    small = "# Page A\n\nShort page.\n"
    big = "# Page B\n\n" + "".join(f"Paragraph {i}: " + " ".join(f"w{i}x{j}" for j in range(110)) + " end end end\n\n" for i in range(60))
    open(os.path.join(tmp, "a.md"), "w").write(small)
    open(os.path.join(tmp, "b.md"), "w").write(big)
    json.dump({"target": {"workspace_id": "1", "doc_id": "d1", "doc_url": "<doc url>"}, "render": False,
               "drafts_dir": "out", "state_file": "out/push-state.json", "chunks_dir": "out/chunks",
               "pages": [{"order": 1, "title": "A", "source": "a.md", "page_id": "pa"},
                         {"order": 2, "title": "B", "source": "b.md", "page_id": "pb"}]},
              open(os.path.join(tmp, "clickup-sync.json"), "w"))
    for pid, name in (("pa", "A"), ("pb", "B")):
        F.pages[pid] = {"name": name, "content": "Content is being written.", "date_updated": F.now()}
    state_p = os.path.join(tmp, "out", "push-state.json")

    def push(i, *extra):
        return py("push.py", "push", "--id", i, "--go", *extra, cwd=tmp, env=ENV)

    code, out = push("t1")
    check("push refuses pages with no push recorded", code != 0 and "no push (or no content digest) recorded" in out, out)
    code, out = push("t2", "--allow-edited")
    st = json.load(open(state_p))
    check("first push with --allow-edited sends both pages", code == 0 and fp(F.pages["pb"]["content"]) == fp(big), out)
    check("state keeps a content digest", all(v.get("digest") for v in st.values()), json.dumps(st))
    check("big page used appends", ("pb", "append") in F.log, str(F.log))

    F.pages["pa"]["date_updated"] += 5000  # ClickUp's late stamp, same content
    code, out = py("push.py", "plan", "--pages", "1", cwd=tmp, env=ENV)
    check("late date_updated with same content is not an edit", "no ClickUp edits" in out, out)
    code, out = push("t3", "--pages", "1")
    check("push allowed after a late stamp", code == 0, out)

    st = json.load(open(state_p))
    F.pages["pa"]["content"] += "\nA teammate's line."
    F.pages["pa"]["date_updated"] = st["pa"]["date_updated"] + 3000  # inside the old 10 s slack
    code, out = push("t4")
    check("edit within 10 s of the push is caught", code != 0 and "were edited" in out and "teammate" in F.pages["pa"]["content"], out)
    push("t5", "--allow-edited")

    # a state entry from before digests (timestamp only) is unknown, even inside the old 10 s slack
    st = json.load(open(state_p)); legacy = dict(st)
    legacy["pa"] = {k: v for k, v in st["pa"].items() if k != "digest"}
    json.dump(legacy, open(state_p, "w"))
    F.pages["pa"]["content"] += "\nAn edit 5 s after the push."
    F.pages["pa"]["date_updated"] = st["pa"]["date_updated"] + 5000
    code, out = push("t5b", "--pages", "1")
    check("state without a digest is refused, edit kept", code != 0 and "no content digest" in out
          and "5 s after" in F.pages["pa"]["content"], out)
    push("t5c", "--pages", "1", "--allow-edited")
    check("the next push records a digest", bool(json.load(open(state_p))["pa"].get("digest")))

    F.log.clear()
    F.faults = [{"method": "PUT", "mode": "append", "code": 504, "commit": True}]
    code, out = push("t6", "--pages", "2")
    check("append that landed before a 504 is not sent twice", code == 0 and fp(F.pages["pb"]["content"]) == fp(big)
          and "not resending" in out, out)
    F.faults = [{"method": "PUT", "mode": "append", "code": 0, "commit": True, "drop": True}]
    code, out = push("td1", "--pages", "2")
    check("append that landed before a dropped connection is not sent twice", code == 0
          and fp(F.pages["pb"]["content"]) == fp(big) and "not resending" in out, out)
    F.faults = [{"method": "PUT", "mode": "append", "code": 0, "drop": True}]
    code, out = push("td2", "--pages", "2")
    check("append lost to a dropped connection is sent again", code == 0
          and fp(F.pages["pb"]["content"]) == fp(big), out)
    F.faults = [{"method": "PUT", "mode": "replace", "code": 0, "drop": True}]
    code, out = push("td3", "--pages", "2")
    check("a dropped connection on replace stops with a PARTIAL note, no traceback", code == 1
          and "PARTIAL" in out and "Traceback" not in out, out)
    push("td4", "--pages", "2")
    F.faults = [{"method": "PUT", "mode": "append", "code": 502, "commit": True}]
    real_on_write = F.on_write

    def teammate(pid, mode):
        if mode == "append":
            F.pages["pb"]["content"] = "Rewritten by a teammate."
    F.on_write = teammate
    code, out = push("t6b", "--pages", "2")
    F.on_write = real_on_write
    check("append when the page changed another way stops the run", code == 1 and "does not end with exactly this chunk" in out, out)
    push("t6c", "--pages", "2", "--allow-edited")
    F.faults = [{"method": "PUT", "mode": "append", "code": 502, "commit": "half"}]
    code, out = push("t6d", "--pages", "2")
    check("half-landed append stops the run", code == 1 and "does not end with exactly this chunk" in out, out)
    push("t6e", "--pages", "2", "--allow-edited")
    F.faults = [{"method": "PUT", "mode": "append", "code": 503, "commit": True, "teammate": True}]
    code, out = push("t6f", "--pages", "2")
    check("append not landed while a teammate appended stops the run", code == 1
          and "does not end with exactly this chunk" in out, out)
    F.pages["pb"]["content"] = "Content is being written."
    push("t6g", "--pages", "2", "--allow-edited")
    F.faults = [{"method": "PUT", "mode": "append", "code": 503}]
    code, out = push("t7", "--pages", "2")
    check("append refused with 503 is sent again", code == 0 and fp(F.pages["pb"]["content"]) == fp(big)
          and "sending the chunk again" in out, out)

    F.faults = [{"method": "GET", "code": 429, "headers": {"X-RateLimit-Reset": str(int(time.time()) + 5)}}]
    t0 = time.time()
    code, out = push("t8", "--pages", "1")
    check("429 waits for X-RateLimit-Reset", code == 0 and time.time() - t0 >= 4, f"{time.time() - t0:.1f}s\n{out}")

    def edit_b(pid, mode):
        if pid == "pa":
            F.pages["pb"]["content"] += "\nEdited during the push."
            F.pages["pb"]["date_updated"] = F.now() + 1000
            F.on_write = None
    F.on_write = edit_b
    code, out = push("t9")
    check("page edited during the push is not overwritten", code == 1 and "STOPPED" in out
          and "Edited during the push." in F.pages["pb"]["content"], out)
    push("t10", "--allow-edited")
    F.on_write = edit_b
    code, out = push("t10b", "--allow-edited")
    check("edit during a push stops it even with --allow-edited", code == 1 and "STOPPED" in out
          and "Edited during the push." in F.pages["pb"]["content"], out)
    F.pages["pb"]["content"] = "Content is being written."
    push("t10c", "--allow-edited")

    def drop_draft(pid, mode):
        if pid == "pa":
            os.rename(os.path.join(tmp, "a.md"), os.path.join(tmp, "a.md.bak"))
            F.on_write = None
    F.on_write = drop_draft
    code, out = push("t11", "--pages", "1")
    os.rename(os.path.join(tmp, "a.md.bak"), os.path.join(tmp, "a.md"))
    check("failed read-back comparison ends with exit 1", code == 1 and "READ-BACK COMPARISON FAILED" in out, out)

    # Thai chunks: an append that landed before a 504 is recognised, not sent twice
    thai_big = "# หน้า B\n\n" + "".join(f"ย่อหน้าที่ {i}: " + " ".join(f"คำ{j}" for j in range(120)) + "\n\n" for i in range(50))
    open(os.path.join(tmp, "b.md"), "w", encoding="utf-8").write(thai_big)
    push("t20", "--pages", "2", "--allow-edited")
    F.faults = [{"method": "PUT", "mode": "append", "code": 504, "commit": True}]
    code, out = push("t21", "--pages", "2")
    check("Thai chunk that landed before a 504 is not sent twice", code == 0 and "not resending" in out
          and F.pages["pb"]["content"].count("ย่อหน้าที่ 49:") == 1, out)
    sym = "# B\n\n" + "".join(f"Paragraph {i} " + "text " * 200 + "\n\n" for i in range(20)) + "".join("🎉 — ✓\n\n" for _ in range(2500))
    open(os.path.join(tmp, "b.md"), "w", encoding="utf-8").write(sym)
    push("t22", "--pages", "2", "--allow-edited")
    F.faults = [{"method": "PUT", "mode": "append", "code": 503}]
    code, out = push("t23", "--pages", "2")
    check("chunk of only symbols stops after a 503 instead of guessing", code == 1 and "no letters or digits" in out, out)
    open(os.path.join(tmp, "b.md"), "w").write(big)
    push("t24", "--pages", "2", "--allow-edited")

    def mangle(pid, mode):
        if pid == "pa":
            F.pages["pa"]["content"] += "\nClickUp added this."
            F.on_write = None
    F.on_write = mangle
    code, out = push("t25", "--pages", "1")
    check("read-back differences are listed at the end, run still exits 0", code == 0
          and "read-back differences (page: hunks) to check by hand: {1:" in out, out)

    st = json.load(open(state_p))
    F.pages["pa"]["content"] += "\nEdited, and ClickUp sent no date."
    F.pages["pa"]["date_updated"] = 0
    code, out = push("t11b", "--pages", "1")
    check("edit is caught even when date_updated is missing", code != 0 and "were edited" in out, out)
    F.pages["pa"]["date_updated"] = F.now()
    push("t11c", "--pages", "1", "--allow-edited")
    open(os.path.join(tmp, "a.md"), "w").write("")
    code, out = push("t11d", "--pages", "1")
    check("empty draft is refused", code == 1 and "is empty" in out, out)
    open(os.path.join(tmp, "a.md"), "w").write(small)
    open(state_p, "w").write('{"pa": {"date_upd')
    code, out = push("t12")
    check("corrupt state file stops the push", code != 0 and "not valid JSON" in out, out)
    srv.shutdown()

print(f"\n{len(fails)} failed" if fails else "\nall tests passed")
sys.exit(1 if fails else 0)
