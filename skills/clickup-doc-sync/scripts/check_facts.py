#!/usr/bin/env python3
"""Token-level loss check for a rewrite of the masters. Read-only.

Lists every fact-like token (times, dates, hex IDs, IPs, emails, amounts and sizes, numbers of 2+
digits, code spans, and the names in "check.people") that is in the masters at <ref> but nowhere in
the current masters or static pages. A token counts as present only when the same pattern finds it
in the current docs (so a lost "R1" is reported even while "R12" is there, and a lost "12" even while
a date holds "-12-"). Moving text between pages is fine; only tokens gone from every doc are
reported, with the line they came from. Explain each one before you push: moved, reworded,
or a real correction with a Change history entry.

usage (from the project folder, a git repo):
  python3 -I <skill>/scripts/check_facts.py [--config FILE] --ref <last pushed commit> [--json out.json]
"""
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

PAT = {
    "time": r"(?<![\d:])\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?Z?(?![\d])",
    "date": r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b",
    "hex_id": r"\b[0-9a-f]{8,9}\b",
    "ip": r"\b\d{1,3}(?:\.\d{1,3}){3}\b",
    "email": r"\b[\w.-]+@[\w.-]*",
    "amount": r"[$€]\s?[\d.,]+k?|EUR [\d.,]+|\b[\d.,]+ ?(?:TB|GB|GiB|MB|KB|%)",
    "number": r"(?<![\w.:-])\d[\d,]*\d(?![\w:])",
    "code": r"`[^`\n]+`",
}


def norm(tok):
    return tok.strip("`").replace("\\", "").rstrip("Z").lower()


def main():
    cfg = common.load()
    if "--ref" not in sys.argv:
        sys.exit("--ref <commit of the last push> is required")
    ref = sys.argv[sys.argv.index("--ref") + 1]
    common.resolve_ref(ref)
    people = cfg.get("check", {}).get("people", [])
    pat = dict(PAT)
    if people:
        pat["name"] = r"\b(?:" + "|".join(re.escape(p) for p in people) + r")\b"
    pages = common.source_pages(cfg)
    before = {}
    for p in pages:
        t = common.at_ref(ref, p["source"])  # "" for a page added since ref
        cut = p.get("truncate_at")
        before[p["source"]] = t[: t.find(cut)] if cut and t.find(cut) > 0 else t
    for p in cfg["pages"]:  # static pages: a fact deleted there counts too
        if p.get("static"):
            before[p["static"]] = common.at_ref(ref, p["static"])
    after = "\n".join(common.source_text(cfg, p) for p in pages)
    after += "\n" + "\n".join(open(p["static"], encoding="utf-8").read() for p in cfg["pages"] if p.get("static"))
    after_clean = after.replace("\\", "")
    present = {kind: {norm(m.group(0)) for m in re.finditer(rx, after_clean)} for kind, rx in pat.items()}
    missing = []
    for f, t in before.items():
        seen = set()
        for n, line in enumerate(t.split("\n"), 1):
            for kind, rx in pat.items():
                for m in re.finditer(rx, line):
                    tok = m.group(0)
                    k = (kind, norm(tok))
                    if k in seen or len(norm(tok)) < 2:
                        continue
                    seen.add(k)
                    if norm(tok) not in present[kind]:
                        missing.append({"doc": f, "line": n, "kind": kind, "token": tok,
                                        "context": line[max(0, m.start() - 120): m.end() + 120]})
    print(f"{len(missing)} tokens from {ref} not found anywhere in the current docs")
    print(Counter((m["doc"], m["kind"]) for m in missing).most_common())
    for m in missing[:40]:
        print(f"  {m['doc']}:{m['line']} [{m['kind']}] {m['token']}")
    if "--json" in sys.argv:
        json.dump(missing, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)


if __name__ == "__main__":
    main()
