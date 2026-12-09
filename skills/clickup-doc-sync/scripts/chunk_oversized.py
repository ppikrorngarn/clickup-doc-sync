#!/usr/bin/env python3
"""Split the parts that chunk.py reports as "OVER LIMIT: one block" (a table or a long bullet list
with no blank line inside) so every part stays under the push limit.

usage: python3 chunk_oversized.py <chunks_dir> [limit_bytes=22000] [trigger_bytes=24000]

- A part bigger than trigger_bytes is replaced by partNN_1.md, partNN_2.md, ...; the original moves to
  <chunks_dir>/unsplit/ so it is never sent twice.
- Tables are cut between rows and every continuation part repeats the header and separator rows
  (ClickUp shows the repeated header; the read-back diff reports it as expected).
- Lists are cut before a top-level "- " bullet; one bullet with its indented children stays whole,
  and only a single bullet bigger than the limit is cut at its nested "  - " children.
- Finally it rebuilds each draft from the parts (repeated table headers removed) when you pass
  --verify <draft.md>.
Send order is the numeric order of the file names (common.part_files): part01, part02_1, part02_2, ...,
part02_10, part03. --verify exits 1 when the parts do not rebuild the draft.
"""
import os, re, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402


def blen(s):
    return len(s.encode("utf-8"))


def split_table(lines, limit):
    head = lines[:2]
    sep = head[1].replace("|", "").replace("-", "").replace(":", "").strip()
    assert sep == "", "second line is not a table separator: " + head[1][:60]
    hl = blen("\n".join(head) + "\n")
    pieces, cur, curlen = [], list(head), hl
    for ln in lines[2:]:
        if ln == "":
            cur.append(ln)
            continue
        l = blen(ln + "\n")
        if curlen + l > limit and len(cur) > 2:
            pieces.append(cur)
            cur, curlen = list(head), hl
        cur.append(ln)
        curlen += l
    pieces.append(cur)
    return pieces


def split_list(lines, limit):
    units, cur = [], []
    for ln in lines:
        if ln.startswith("- ") and cur:
            units.append(cur)
            cur = []
        cur.append(ln)
    units.append(cur)
    flat = []
    for u in units:
        if blen("\n".join(u) + "\n") <= limit:
            flat.append(u)
            continue
        sub, c = [], []
        for ln in u:
            if re.match(r"^ {2}- ", ln) and c:
                sub.append(c)
                c = []
            c.append(ln)
        sub.append(c)
        flat.extend(sub)
    pieces, cur, curlen = [], [], 0
    for u in flat:
        l = blen("\n".join(u) + "\n")
        if cur and curlen + l > limit:
            pieces.append(cur)
            cur, curlen = [], 0
        cur.extend(u)
        curlen += l
    pieces.append(cur)
    return pieces


def verify(chunks_dir, draft):
    files = common.part_files(chunks_dir)
    out = []
    for f in files:
        text = open(os.path.join(chunks_dir, f), encoding="utf-8").read()
        m = re.match(r"(part\d+)_(\d+)\.md$", f)
        if m and int(m.group(2)) > 1:
            first = open(os.path.join(chunks_dir, f"{m.group(1)}_1.md"), encoding="utf-8").read().split("\n")
            L = text.split("\n")
            if L[0].startswith("|") and L[0] == first[0] and L[1] == first[1]:
                text = "\n".join(L[2:])
        out.append(text)
    a = [l for l in open(draft, encoding="utf-8").read().split("\n") if l.strip()]
    b = [l for l in "".join(out).split("\n") if l.strip()]
    print("verify:", "OK, parts rebuild the draft" if a == b else "MISMATCH")
    return a == b


def main():
    argv = sys.argv[1:]
    draft = None
    if "--verify" in argv:
        i = argv.index("--verify")
        draft = argv[i + 1]
        del argv[i:i + 2]
    args = [a for a in argv if not a.startswith("--")]
    d = args[0]
    limit = int(args[1]) if len(args) > 1 else 22000
    trigger = int(args[2]) if len(args) > 2 else 24000
    for f in common.part_files(d):
        p = os.path.join(d, f)
        if not re.fullmatch(r"part\d+\.md", f):
            continue
        text = open(p, encoding="utf-8").read()
        if blen(text) <= trigger:
            continue
        lines = text.split("\n")
        pieces = split_table(lines, limit) if lines[0].startswith("|") else split_list(lines, limit)
        os.makedirs(os.path.join(d, "unsplit"), exist_ok=True)
        shutil.move(p, os.path.join(d, "unsplit", f))
        base = f[:-3]
        sizes = []
        for i, pc in enumerate(pieces, 1):
            s = "\n".join(pc)
            if not s.endswith("\n"):
                s += "\n"
            open(os.path.join(d, f"{base}_{i}.md"), "w", encoding="utf-8").write(s)
            sizes.append(blen(s))
        print(f, "->", len(pieces), "parts", sizes, "table" if lines[0].startswith("|") else "list")
    if draft and not verify(d, draft):
        sys.exit(1)


if __name__ == "__main__":
    main()
