#!/usr/bin/env python3
"""Lint the ClickUp drafts for the Markdown that ClickUp rejects or mangles. Run before every push.

ERROR (exit 1), ClickUp refuses the page or the content is wrong:
  - a table row with a different column count than its header (HTTP 400 "Table rows have mismatched
    column counts"); a `|` inside a code span in a table cell counts as a column, so it is reported too
  - a forbidden word from the config ("lint": {"forbidden_words": [...]}), e.g. names that must stay
    out of team pages, checked on every line, code blocks included; a page's "lint_allow": [...]
    exempts that page from the listed words
  - ~~strikethrough~~ (pages carry a Change history instead; see references/page-style.md)
WARN, looks wrong on ClickUp but is accepted:
  - a code fence with no language (ClickUp guesses one and colours prose as SQL); use ```plain
  - a link label with a pair of * (rendered as italics, the * dropped)
  - in-page #anchor links (they do not work in ClickUp; render.py turns them into plain labels)
  - lines that start with "18." etc. after a blank line (parsed as an ordered list, numbers lost)
  - table cells over "lint.max_cell" visible characters (default 300; the page style aims for about 200)

usage (from the project folder): python3 -I <skill>/scripts/lint.py [--config FILE] [draft.md ...]
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

CODE = re.compile(r"`[^`]*`")
LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]*)\)")


def cells(row):
    """Count columns the way ClickUp does: every unescaped | counts, even inside a code span."""
    r = row.strip()
    r = r.replace("\\|", "")
    n = r.count("|")
    if r.startswith("|"):
        n -= 1
    if r.endswith("|"):
        n -= 1
    return n + 1


def lint(path, forbidden, max_cell=300):
    errs, warns = [], []
    lines = open(path, encoding="utf-8").read().split("\n")
    fenced, header_cols, prev_blank = False, None, True
    fw = re.compile(r"\b(" + "|".join(re.escape(w) for w in forbidden) + r")\b", re.I) if forbidden else None
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if fw and fw.search(line):
            errs.append((i, f"forbidden word '{fw.search(line).group(0)}'"))
        if s.startswith("```"):
            if not fenced and s == "```":
                warns.append((i, "code fence with no language: use ```plain for prose"))
            fenced = not fenced
            prev_blank = False
            continue
        if fenced:
            continue
        if "~~" in CODE.sub("", line):
            errs.append((i, "strikethrough: move the old wording to ## Change history"))
        if s.startswith("|"):
            if header_cols is None:
                header_cols = cells(s)
            else:
                n = cells(s)
                if n != header_cols:
                    errs.append((i, f"table row has {n} columns, header has {header_cols}"))
                if any("|" in c for c in CODE.findall(s)):
                    errs.append((i, "| inside a code span in a table cell: use / instead"))
            for c in re.split(r"(?<!\\)\|", s)[1:-1]:
                vis = LINK.sub(lambda m: m.group(1), c).strip()
                if len(vis) > max_cell and not re.fullmatch(r"[\s:-]+", vis):
                    warns.append((i, f"table cell of {len(vis)} characters: move detail to Notes under the table"))
                    break
        else:
            header_cols = None
        for m in LINK.finditer(line):
            if re.search(r"\*[^*\s][^*]*\*", m.group(1)) and "\\*" not in m.group(1):
                warns.append((i, f"link label with *...* renders as italics: {m.group(1)[:50]}"))
            if m.group(2).startswith("#"):
                warns.append((i, f"in-page anchor link does not work in ClickUp: {m.group(0)[:60]}"))
        if prev_blank and re.match(r"^(1\d|[2-9]\d)\. ", s):
            warns.append((i, "line starts with a number and a dot: ClickUp makes it a list and drops the number; write 'Entry 18:'"))
        prev_blank = s == ""
    return errs, warns


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--config" in sys.argv:
        args.remove(sys.argv[sys.argv.index("--config") + 1])
    forbidden, max_cell = [], 300
    # a named --config must exist (common.load exits otherwise); only a run with explicit drafts and
    # no config at all lints without forbidden words, and says so
    if not args or "--config" in sys.argv or os.path.exists(common.config_path()):
        cfg = common.load()
        forbidden = cfg.get("lint", {}).get("forbidden_words", [])
        max_cell = cfg.get("lint", {}).get("max_cell", 300)
        allow = {os.path.normpath(p["draft"]): {w.lower() for w in p.get("lint_allow", [])} for p in cfg["pages"]}
        args = args or [p["draft"] for p in cfg["pages"]]
    else:
        allow = {}
        print(f"NOTE no {common.config_path()} here: forbidden words are not checked")
    missing = [p for p in args if not os.path.exists(p)]
    if missing:
        sys.exit(f"Drafts missing (run render.py first): {', '.join(missing)}")
    bad = 0
    for path in args:
        ok = allow.get(os.path.normpath(path), set())
        errs, warns = lint(path, [w for w in forbidden if w.lower() not in ok], max_cell)
        for n, msg in errs:
            print(f"ERROR {path}:{n}: {msg}")
        for n, msg in warns:
            print(f"WARN  {path}:{n}: {msg}")
        bad += len(errs)
    print(f"{len(args)} drafts, {bad} errors")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
