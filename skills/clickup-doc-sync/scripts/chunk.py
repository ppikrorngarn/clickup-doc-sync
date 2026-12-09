# Split a rendered ClickUp draft into parts under a byte limit, cutting only at blank lines outside code fences
# (so tables stay whole). Usage: python3 chunk.py <draft.md> <out_dir> [limit_bytes=24000]
# Parts left in <out_dir> by an earlier run are removed first, so only this draft's parts can be sent.
import os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
src, out = sys.argv[1], sys.argv[2]
limit = int(sys.argv[3]) if len(sys.argv) > 3 else 24000
blocks, cur, fence = [], [], False
for line in open(src, encoding="utf-8").read().split("\n"):
    if line.lstrip().startswith("```"): fence = not fence
    cur.append(line)
    if line.strip() == "" and not fence:
        blocks.append("\n".join(cur) + "\n"); cur = []
if cur: blocks.append("\n".join(cur))
parts, buf = [], ""
for b in blocks:
    if buf and len((buf + b).encode()) > limit: parts.append(buf); buf = ""
    buf += b
if buf.strip(): parts.append(buf)
os.makedirs(out, exist_ok=True)
for f in common.part_files(out):
    os.remove(os.path.join(out, f))
shutil.rmtree(os.path.join(out, "unsplit"), ignore_errors=True)
w = max(2, len(str(len(parts))))
for i, p in enumerate(parts, 1):
    name = f"part{i:0{w}d}.md"
    open(os.path.join(out, name), "w", encoding="utf-8").write(p)
    print(name, len(p.encode()), "bytes", "(OVER LIMIT: one block)" if len(p.encode()) > limit else "")
