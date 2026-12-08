# Split a rendered ClickUp draft into parts under a byte limit, cutting only at blank lines outside code fences
# (so tables stay whole). Usage: python3 chunk.py <draft.md> <out_dir> [limit_bytes=24000]
import sys, os
src, out = sys.argv[1], sys.argv[2]
limit = int(sys.argv[3]) if len(sys.argv) > 3 else 24000
blocks, cur, fence = [], [], False
for line in open(src).read().split("\n"):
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
for i, p in enumerate(parts, 1):
    open(os.path.join(out, f"part{i:02d}.md"), "w").write(p)
    print(f"part{i:02d}.md", len(p.encode()), "bytes", "(OVER LIMIT: one block)" if len(p.encode()) > limit else "")
