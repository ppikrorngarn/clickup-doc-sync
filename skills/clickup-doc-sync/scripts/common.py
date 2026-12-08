"""Shared config loading for the clickup-doc-sync scripts.

Every script runs from the project folder (the folder that holds the Markdown masters) and reads
`clickup-sync.json` there, or the file named by --config. See references/config.md for the fields.
"""
import json
import os
import re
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
