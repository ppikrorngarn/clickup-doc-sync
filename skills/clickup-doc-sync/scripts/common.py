"""Shared config loading for the clickup-doc-sync scripts.

Every script runs from the project folder (the folder that holds the Markdown masters) and reads
`clickup-sync.json` there, or the file named by --config. See references/config.md for the fields.
"""
import json
import os
import re
import subprocess
import sys

DEFAULT_CONFIG = "clickup-sync.json"


def config_path(argv=None):
    argv = sys.argv if argv is None else argv
    if "--config" in argv:
        return argv[argv.index("--config") + 1]
    return DEFAULT_CONFIG


def slug(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def load(path=None):
    path = path or config_path()
    if not os.path.exists(path):
        sys.exit(f"{path} not found: run from the project folder or pass --config <file>")
    cfg = json.load(open(path, encoding="utf-8"))
    cfg.setdefault("drafts_dir", "clickup-drafts")
    cfg.setdefault("chunks_dir", os.path.join(cfg["drafts_dir"], "chunks"))
    cfg.setdefault("state_file", os.path.join(cfg["drafts_dir"], "push-state.json"))
    cfg.setdefault("env_file", ".env")
    cfg.setdefault("render", True)
    for p in cfg.get("pages", []):
        if "draft" not in p:
            if cfg["render"]:
                p["draft"] = os.path.join(cfg["drafts_dir"], f"{p['order']:02d}-{slug(p['title'])}.md")
            else:
                p["draft"] = p.get("source") or p.get("static")
    cfg["_path"] = path
    return cfg


def page_url(cfg, page_id):
    base = cfg["target"].get("page_url_base") or cfg["target"]["doc_url"].rstrip("/") + "/"
    return base + page_id


def source_text(cfg, page):
    """The part of a page's source that goes on ClickUp (everything before truncate_at)."""
    t = open(page["source"], encoding="utf-8").read()
    cut = page.get("truncate_at")
    if cut:
        i = t.find(cut)
        if i > 0:
            return t[:i]
    return t


def source_pages(cfg):
    return [p for p in cfg["pages"] if p.get("source")]


def part_key(name):
    """Sort chunk files by their numbers, not as text: part02_2 before part02_10, part99 before part100."""
    return [int(n) for n in re.findall(r"\d+", name)]


def part_files(d):
    """The chunk files in a folder, in send order."""
    return sorted((f for f in os.listdir(d) if re.fullmatch(r"part[\d_]+\.md", f)), key=part_key)


def resolve_ref(ref):
    """Exit unless git resolves ref to a commit: a typo must not turn a loss check into an empty baseline."""
    r = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"--ref {ref} is not a commit in this repo: fix the ref (an empty baseline would pass every check)")
    return r.stdout.strip()


def at_ref(ref, path):
    """A file's text at a git ref, the path taken relative to the current folder (so a project in
    a subfolder of the repo works). "" when the file did not exist at that ref; any other git
    error stops the run, because an empty baseline would pass every loss check."""
    spec = f"{ref}:./{path}"
    # is the path in that commit's tree? (relative to the current folder; no message parsing)
    ls = subprocess.run(["git", "ls-tree", ref, "--", path], capture_output=True)
    if ls.returncode != 0:
        sys.exit(f"git ls-tree {ref} {path} failed: {ls.stderr.decode('utf-8', 'replace').strip()}")
    if not ls.stdout.strip():
        return ""  # not in that commit: a doc added since ref (the ref itself is checked first)
    r = subprocess.run(["git", "show", spec], capture_output=True)  # listed but unreadable = corrupt: stop
    if r.returncode != 0:
        sys.exit(f"git show {spec} failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout.decode("utf-8")


def write_json_atomic(path, obj):
    """Write JSON through a temp file and a rename, so a crash never leaves a half-written file."""
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, f".{os.path.basename(path)}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
