#!/usr/bin/env python3
"""Render the local Markdown masters into ClickUp page drafts.

- Links between the masters become ClickUp page URLs; in-page #anchor links become their plain label.
- With a "files" block in the config, local file paths (in backticks or links) become links
  into your file store (for example a private Cloud Storage bucket), with short labels.
- Rewrites the Markdown ClickUp mangles: code-label links inside tables, bare NAME.md file names and
  bare domains (ClickUp auto-links those into broken http:// links).
- Writes one draft per page into drafts_dir (pages with "static" are copied as they are).
- "strip_front_matter": true drops a leading YAML block; "rewrite_links": false skips every rewrite
  above and only copies (and strips) the masters.
- --check-bucket <listing.txt>: report every file link whose file or folder is not in the store.
  The listing holds one path per line, relative to the store prefix.

usage (from the project folder):
  python3 -I <skill>/scripts/render.py [--config clickup-sync.json] [--check-bucket listing.txt]
"""
import os
import re
import sys
import urllib.parse as up

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

cfg = common.load()
EV = cfg.get("files") or {}
PAGES = cfg["pages"]
SRC2URL = {p["source"]: common.page_url(cfg, p["page_id"]) for p in PAGES if p.get("source")}
NAME2URL = {os.path.basename(s): u for s, u in SRC2URL.items()}
LOCAL = os.path.abspath(".") + "/"
used = []  # (kind, path) file targets, for the bucket check
unresolved = []  # link targets that matched no page or file (rendered as plain labels)

EV_ROOT = EV.get("root", "files").rstrip("/")
DIRECT = tuple(EV.get("direct_prefixes", [EV_ROOT + "/"]))
SEARCH = EV.get("search_dirs", [EV_ROOT])
ROOT_FILES = set(EV.get("root_files", []))
ALIASES = EV.get("aliases", {})
EXTS = tuple(cfg.get("path_extensions", [".json", ".csv", ".tsv", ".txt", ".log", ".md"]))
GENERIC = set(cfg.get("short_label_generic", ["NOTES.md", "commands.log", "status.csv", "README.md",
                                               "summary.json", "listing.txt", "after", "before", "raw"]))
TLDS = "|".join(cfg.get("autolink_tlds", ["com", "io", "is", "de", "net", "org", "md", "json", "tsv", "csv", "txt"]))

dirs_by_name = {}
if EV and os.path.isdir(EV_ROOT):
    for r, ds, _ in os.walk(EV_ROOT):
        for d in ds:
            dirs_by_name.setdefault(d, []).append(os.path.join(r, d))


def FILE(p):
    return EV["file_url"].format(path=up.quote(p))


def DIR(p):
    return EV["dir_url"].format(path=up.quote(p.rstrip("/")))


def resolve(t):
    """Map a path written in a master to ("file"|"dir", project-relative path), or None."""
    if not EV:
        return None
    t = t.strip()
    if t.startswith(LOCAL):
        t = t[len(LOCAL):]
    base = t[len(EV_ROOT) + 1:] if t.startswith(EV_ROOT + "/") else t
    for a, b in ALIASES.items():
        if base.startswith(a):
            base = b + base[len(a):]
    cands = [t] if t.startswith(DIRECT) else []
    cands += [d.rstrip("/") + "/" + base for d in SEARCH]
    if t in ROOT_FILES:
        cands.insert(0, t)
    for c in cands:
        c = c.rstrip("/")
        if os.path.isfile(c):
            return ("file", c)
        if os.path.isdir(c):
            return ("dir", c)
    if re.search(r"[*{<|]", t) and "/" in t:  # a glob or placeholder: link the folder before it
        pre = re.split(r"[*{<|]", t)[0]
        pre = pre[: pre.rfind("/") + 1]
        if pre:
            r = resolve(pre)
            if r and r[0] == "dir":
                return r
    # a bare folder name ("after/") links only when exactly one folder has that name.
    # It can still pick the wrong one: write full paths in the masters.
    name = t.rstrip("/")
    if t.endswith("/") and "/" not in name and len(dirs_by_name.get(name, [])) == 1:
        return ("dir", dirs_by_name[name][0])
    return None


def url(r):
    used.append(r)
    return FILE(r[1]) if r[0] == "file" else DIR(r[1])


def short(t):
    """Short link label for a file path: the file or folder name (with its parent folder when
    the name alone is generic); the full path stays in the URL."""
    d = t.endswith("/")
    parts = [p for p in t.rstrip("/").split("/") if p]
    lab = parts[-1] if parts else t
    if (lab in GENERIC or len(lab) < 8) and len(parts) > 1:
        lab = parts[-2] + "/" + lab
    if len(lab) > 44:
        lab = lab[:26] + "…" + lab[-14:]
    return lab + ("/" if d else "")


def collapse_links(text):
    """Drop per-row links into one page (e.g. "how: [x](METHODS.md#a)") and add one pointer
    line near the top instead. Configured by "collapse_links"; off when absent."""
    c = cfg.get("collapse_links")
    if not c:
        return text
    one = rf"\[[^\]]+\]\({re.escape(c['source'])}#[^)]+\)"
    lst = rf"{re.escape(c['prefix'])}\s*{one}(?:(?:,\s*(?:and\s+)?|-){one})*"
    n = 0

    def drop(t):  # outside fenced blocks only: a code example keeps its links
        nonlocal n
        n += len(re.findall(lst, t))
        t = re.sub(rf"\s*\({lst}\)", "", t)
        t = re.sub(rf"\s*[·,;]\s*{lst}", "", t)
        t = re.sub(lst, "", t)
        return re.sub(r"[ \t]*Sources:[ \t]*[.;]?(?=[ \t]*$)", "", t, flags=re.M)  # a label left empty
    text = outside_fences(text, drop)
    skip = c.get("skip_if_contains")
    if n and not (skip and skip in text):
        target = next(p for p in PAGES if p.get("source") == c["source"])
        note = "\n" + c["note"].format(title=target["title"], url=SRC2URL[c["source"]]) + "\n"
        after = c.get("after_line_regex")
        if after and re.search(after, text, flags=re.M):
            text = re.sub(f"({after})", lambda m: m.group(1) + note, text, count=1, flags=re.M)
        else:
            text = re.sub(r"^(# [^\n]*\n)", lambda m: m.group(1) + note, text, count=1, flags=re.M)
    return text


def outside_fences(text, fn):
    """Apply fn to the text outside ``` fenced blocks only; code examples stay as written."""
    out, buf, fenced = [], [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            out.append(buf if fenced else fn("\n".join(buf)).split("\n"))
            buf, fenced = [], not fenced
            out.append([line])
            continue
        buf.append(line)
    out.append(buf if fenced else fn("\n".join(buf)).split("\n"))
    return "\n".join(l for seg in out for l in seg)


def conv(text, short_labels=True):
    def link(m):
        label, target = m.group(1), m.group(2)
        if target.startswith(("http://", "https://", "mailto:")):
            return m.group(0)
        f, _, _ = target.partition("#")
        if f in SRC2URL:
            return f"[{label}]({SRC2URL[f]})"
        if os.path.basename(f) in NAME2URL and not os.path.exists(f):
            return f"[{label}]({NAME2URL[os.path.basename(f)]})"
        if f == "":
            return label  # in-page anchors do not work in ClickUp
        r = resolve(f)
        if not r:
            unresolved.append(target)
        return f"[{label}]({url(r)})" if r else label

    def rewrite(t):  # every rewrite runs outside fenced blocks only
        t = re.sub(r'<a id="[^"]*"></a>', "", t)
        t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)
        if EV:
            t = re.sub(r"(?<!\[)`([^`\n]+)`(?![\]\(])", code, t)
            if EV.get("local_prefix_to"):
                t = t.replace(LOCAL, EV["local_prefix_to"])
        return t

    def code(m):
        t = m.group(1)
        if "/" not in t and not t.endswith(EXTS):
            return m.group(0)
        if t in SRC2URL:
            return f"[`{t}`]({SRC2URL[t]})"
        r = resolve(t)
        lab = short(t) if short_labels else t
        return f"[`{lab}`]({url(r)})" if r else m.group(0)
    if short_labels:
        text = collapse_links(text)  # skips fenced blocks itself; adds its pointer line once
    return clickup_safe(outside_fences(text, rewrite))


def clickup_safe(text):
    """ClickUp drops links whose label is code inside table cells, renders *x* in a link label as
    italics, and auto-links bare file and domain names into broken http:// links. Rewrite those."""
    names = "|".join(re.escape(n[:-3]) for n in NAME2URL if n.endswith(".md"))
    out, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            out.append(line)
            continue
        if fenced:
            out.append(line)
            continue
        protected = []

        def keep(m):
            protected.append(m.group(0))
            return f"\x00{len(protected) - 1}\x00"
        if line.lstrip().startswith("|"):
            # code label -> plain label in tables; escape * and _ so ClickUp keeps globs and __ literal
            line = re.sub(r"\[`([^`\]]+)`\]\(", lambda m: "[" + re.sub(r"([*_])", r"\\\1", m.group(1)) + "](", line)
        line = re.sub(r"\[[^\]]*\]\([^)]*\)|`[^`]*`", keep, line)  # protect links and code spans
        if names:
            line = re.sub(rf"(?<![\w/.@-])({names})\.md\b", lambda m: f"[{m.group(0)}]({NAME2URL[m.group(0)]})", line)
        line = re.sub(rf"(?<![\w/`\[.@-])([\w-]+(?:\.[\w-]+)*@)?[\w-]+(?:\.[\w-]+)*\.(?:{TLDS})\b(?![\w/`])",
                      lambda m: f"`{m.group(0)}`", line)
        line = re.sub(r"\x00(\d+)\x00", lambda m: protected[int(m.group(1))], line)
        out.append(line)
    return "\n".join(out)


def strip_front_matter(t):
    """Drop a leading YAML block (--- ... ---) and the blank lines after it."""
    m = re.match(r"---\n.*?\n---\n+", t, flags=re.S)
    return t[m.end():] if m else t


def main():
    if not cfg["render"]:
        sys.exit('"render": false in the config: the masters are pushed as they are, nothing to render')
    d = cfg["drafts_dir"]
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):  # drop drafts of renamed pages
        if re.match(r"\d\d-.*\.md$", f):
            os.remove(os.path.join(d, f))
    for p in PAGES:
        if p.get("static"):
            body = open(p["static"], encoding="utf-8").read()
        else:
            t = open(p["source"], encoding="utf-8").read()
            cut = p.get("truncate_at")
            if cut and t.find(cut) <= 0:
                sys.exit(f"{p['source']}: truncate_at marker {cut!r} not found. Refusing to render: the part "
                         "meant to stay off ClickUp would be pushed. Restore the marker or update the config.")
            if cut:
                note = p.get("truncate_note", "")
                if "{source_file_url}" in note:
                    note = note.format(source_file_url=FILE(p["source"]))
                t = t[: t.find(cut)] + note
            if cfg.get("strip_front_matter"):
                t = strip_front_matter(t)
            body = conv(t, short_labels=p.get("short_labels", True)) if cfg.get("rewrite_links", True) else t
        open(p["draft"], "w", encoding="utf-8").write(body)
    print("rendered", len(PAGES), "pages;", len(used), "file links")
    if unresolved:
        print(f"WARN {len(unresolved)} links point at no page or file and were rendered as plain text:")
        for t in sorted(set(unresolved))[:30]:
            print("  ", t)
    if "--check-bucket" in sys.argv:
        listing = set(l.strip() for l in open(sys.argv[sys.argv.index("--check-bucket") + 1]))
        if listing and all(l.startswith("gs://") for l in list(listing)[:20]):
            sys.exit("The listing still has gs://<bucket>/<prefix>/ in front: strip it, or every link shows as missing")
        missing = sorted({q for k, q in used if (k == "file" and q not in listing)
                          or (k == "dir" and not any(x.startswith(q.rstrip("/") + "/") for x in listing))})
        print("file links missing in store:", len(missing))
        for m in missing[:30]:
            print("  ", m)
        if missing:
            sys.exit(1)


main()
