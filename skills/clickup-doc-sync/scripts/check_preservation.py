#!/usr/bin/env python3
"""Check that a rewrite of the masters lost nothing. Compares the sources at a git ref (default HEAD,
use the commit of your last push) with the working tree:

  1. File paths: every path matching "check.path_pattern" cited before is still cited in some doc.
  2. Anchors ("check.anchor_pattern") and IDs ("check.id_pattern") cited before are still cited.
  3. Struck text: every ~~old~~ span from before appears word for word (markdown ignored) somewhere
     after, e.g. in a Change history section; no ~~ left in the parts that go on ClickUp.
  4. A page's tail after "truncate_at" (kept off ClickUp) is unchanged.
  5. Readability stats per doc: size, longest table cell, long lines, strikethrough count.
Failures in 1 to 4 exit 1. Moving text between docs is fine.

usage (from the project folder, a git repo):
  python3 -I <skill>/scripts/check_preservation.py [--config FILE] [--ref HEAD] [--doc X.md] [--json out.json]
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402

STRIKE = re.compile(r"~~(.+?)~~", re.S)


def at_ref(ref, f):
    return common.at_ref(ref, f)  # "" for a doc added since ref; the ref itself is checked in main


def norm(s):
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"[`*]|~~", "", s).replace("\\", "")
    return re.sub(r"\s+", " ", s).strip().lower()


def cell_len(c):
    return len(re.sub(r"\]\([^)]*\)", "]", c).strip())


def stats(t):
    cs = [cell_len(c) for l in t.splitlines() if l.lstrip().startswith("|") for c in l.split("|")]
    ws = [len(re.sub(r"\]\([^)]*\)", "]", l).split()) for l in t.splitlines()
          if l.strip() and not l.lstrip().startswith(("|", "#", "```"))]
    return {"bytes": len(t.encode()), "max_cell": max(cs or [0]), "cells_over_300": sum(c > 300 for c in cs),
            "lines_over_80_words": sum(w > 80 for w in ws), "strikes": len(STRIKE.findall(t))}


def main():
    cfg = common.load()
    chk = cfg.get("check", {})
    pages = {p["source"]: p for p in common.source_pages(cfg)}
    ref = sys.argv[sys.argv.index("--ref") + 1] if "--ref" in sys.argv else "HEAD"
    common.resolve_ref(ref)
    statics = [p["static"] for p in cfg["pages"] if p.get("static")]
    # static pages are pushed verbatim, so text lost from one is checked like a master's
    docs = [sys.argv[sys.argv.index("--doc") + 1]] if "--doc" in sys.argv else list(pages) + statics

    def part(f, t):
        cut = pages.get(f, {}).get("truncate_at")
        i = t.find(cut) if cut else -1
        return t[:i] if i > 0 else t

    before = {f: at_ref(ref, f) for f in docs}
    after = {f: open(f, encoding="utf-8").read() for f in docs}
    # where a path or struck text may have moved to: every current page, static pages included,
    # also when --doc limits which docs are checked
    corpus = "\n".join([open(f, encoding="utf-8").read() for f in pages]
                       + [open(f, encoding="utf-8").read() for f in statics])
    fails, report = [], {"ref": ref, "docs": {}}

    ev = re.compile(chk.get("path_pattern", r"files/[A-Za-z0-9_.*{}<>,/+=@%-]*[A-Za-z0-9_*}/>-]"))
    ev_b = {f: set(ev.findall(t)) for f, t in before.items()}
    lost = sorted(set().union(set(), *ev_b.values()) - set(ev.findall(corpus)))
    if lost:
        fails.append(f"{len(lost)} file paths no longer cited anywhere")
    report["lost_paths"] = lost

    for key, label in (("anchor_pattern", "anchors"), ("id_pattern", "IDs")):
        if chk.get(key):
            pat = re.compile(chk[key])
            gone = sorted(set(pat.findall("\n".join(before.values()))) - set(pat.findall(corpus)))
            if gone:
                fails.append(f"{label} lost: {', '.join(gone[:20])}")
            report[f"lost_{label.lower()}"] = gone

    ncorpus = norm(corpus)
    miss = [{"doc": f, "text": s[:300]} for f, t in before.items() for s in STRIKE.findall(t)
            if norm(s) and norm(s) not in ncorpus]
    if miss:
        fails.append(f"{len(miss)} struck spans not found word for word after")
    report["missing_struck_text"] = miss

    left = {f: len(STRIKE.findall(part(f, t))) for f, t in after.items() if STRIKE.findall(part(f, t))}
    if left:
        fails.append(f"strikethrough left in: {left}")

    for f in docs:
        cut = pages.get(f, {}).get("truncate_at")
        if not cut:
            continue
        b, a = before[f], after[f]
        if a.find(cut) < 0:
            fails.append(f"{f}: truncate_at marker '{cut}' is missing, so the whole doc would go on ClickUp")
        elif b and b.find(cut) < 0:
            print(f"NOTE {f}: '{cut}' is not in the {ref} version, so its tail was not compared")
        elif b and b[b.find(cut):] != a[a.find(cut):]:
            fails.append(f"{f}: the part from '{cut}' on (kept off ClickUp) changed")

    for f in docs:
        report["docs"][f] = {"before": stats(part(f, before[f])), "after": stats(part(f, after[f])),
                             "paths_moved_out": sorted(ev_b[f] - set(ev.findall(after[f])))}
    report["fails"] = fails
    if "--json" in sys.argv:
        json.dump(report, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)

    print(f"{'doc':32} {'bytes':>15} {'max cell':>11} {'cells>300':>10} {'lines>80w':>10} {'strikes':>9}")
    for f, d in report["docs"].items():
        b, a = d["before"], d["after"]
        print(f"{f[-32:]:32} {b['bytes']:>7}->{a['bytes']:<7} {b['max_cell']:>5}->{a['max_cell']:<5} "
              f"{b['cells_over_300']:>4}->{a['cells_over_300']:<4} {b['lines_over_80_words']:>4}->{a['lines_over_80_words']:<4} "
              f"{b['strikes']:>3}->{a['strikes']:<3}")
    print("FAIL: " + "; ".join(fails) if fails else "PASS: nothing lost")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
