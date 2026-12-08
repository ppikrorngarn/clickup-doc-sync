#!/usr/bin/env python3
"""Compare a local ClickUp draft (markdown) with a ClickUp export of the page.

usage: python3 -I rbcmp.py DRAFT.md EXPORT [--max-hunks N]
EXPORT may be the raw markdown text, or the JSON saved from clickup_get_document_pages
({"pages":[{"content": "..."}]} or a list of such objects).
Prints: sizes, heading order check, word-level diff hunks (noise-normalised),
URL multiset differences, and the last normalised lines of both.
"""
import re, sys, json, difflib
from collections import Counter

LINK = re.compile(r'\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)')


def load_export(path):
    pageid = None
    if '::' in path:
        path, pageid = path.split('::', 1)
    raw = open(path, encoding='utf-8').read()
    s = raw.lstrip()
    if s.startswith('{') or s.startswith('['):
        try:
            d = json.loads(raw)
        except Exception:
            return raw
        def find(o):
            if isinstance(o, dict):
                if isinstance(o.get('content'), str) and (pageid is None or o.get('id') == pageid):
                    return o['content']
                for v in o.values():
                    r = find(v)
                    if r is not None:
                        return r
            elif isinstance(o, list):
                for v in o:
                    r = find(v)
                    if r is not None:
                        return r
            return None
        c = find(d)
        if c is not None:
            return c
    return raw


def norm_lines(txt):
    out = []
    heading = ''
    for raw in txt.replace('\u00a0', ' ').split('\n'):
        s = raw.rstrip()
        if not s.strip():
            continue
        if re.fullmatch(r'\s*\|?[\s:\-|]+\|?\s*', s) and '-' in s:
            continue
        m = re.match(r'^\s*(#{1,6})\s+(.*)$', s)
        s = re.sub(r'\\([\[\]_*|#~`.!<>()-])', r'\1', s)
        urls = []

        def lk(mm):
            urls.append(mm.group(2))
            return mm.group(1)
        s = LINK.sub(lk, s)
        s = re.sub(r'<(https?://[^>]+)>', lambda mm: (urls.append(mm.group(1)) or mm.group(1)), s)
        s = re.sub(r'^\s*([*+-]|\d+\.)\s+', '', s)
        s = re.sub(r'^\s*#{1,6}\s+', '', s)
        s = s.replace('**', '').replace('~~', '')
        s = re.sub(r'(?<![\w`])\*(?=\S)|(?<=\S)\*(?![\w`])', '', s)
        s = re.sub(r'(?<!\w)_(?=\S)|(?<=\S)_(?!\w)', '', s)
        s = s.replace('`', '')
        s = s.replace('|', ' | ')
        s = re.sub(r'\s+', ' ', s).strip()
        if m:
            heading = re.sub(r'\s+', ' ', m.group(2)).strip('*#` ')
        out.append((heading, s, urls))
    return out


def headings(txt):
    hs = []
    infence = False
    for raw in txt.split('\n'):
        if raw.strip().startswith('```'):
            infence = not infence
        if infence:
            continue
        m = re.match(r'^\s*(#{1,6})\s+(.*)$', raw)
        if m:
            h = re.sub(r'\\([\[\]_*|#~`.!<>()-])', r'\1', m.group(2))
            h = LINK.sub(lambda mm: mm.group(1), h)
            h = h.replace('**', '').replace('`', '')
            hs.append(re.sub(r'\s+', ' ', h).strip('*# '))
    return hs


def words(lines):
    w = []
    h = []
    for head, s, _ in lines:
        for t in s.split(' '):
            if t == '':
                continue
            w.append(t)
            h.append(head)
    return w, h


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    maxh = 60
    if '--max-hunks' in sys.argv:
        maxh = int(sys.argv[sys.argv.index('--max-hunks') + 1])
        args = [a for a in args if a != str(maxh)]
    draft = open(args[0], encoding='utf-8').read()
    export = load_export(args[1])
    print('draft bytes', len(draft.encode()), 'export bytes', len(export.encode()))
    ha = headings(draft)
    hb = headings(export)
    print('headings draft', len(ha), 'export', len(hb), 'identical order:', ha == hb)
    if ha != hb:
        sm = difflib.SequenceMatcher(None, ha, hb, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag != 'equal':
                print('  heading', tag, ha[i1:i2], '->', hb[j1:j2])
    a = norm_lines(draft)
    b = norm_lines(export)
    wa, wha = words(a)
    wb, whb = words(b)
    print('normalised lines', len(a), len(b), 'words', len(wa), len(wb))
    sm = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
    n = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        n += 1
        if n <= maxh:
            ctx = ' '.join(wa[max(0, i1 - 8):i1])
            print(f'[{tag}] heading="{wha[i1] if i1 < len(wha) else ""}"')
            print('   ctx  :', ctx)
            print('   DRAFT:', ' '.join(wa[i1:i2])[:400])
            print('   EXPORT:', ' '.join(wb[j1:j2])[:400])
    print('diff hunks', n, '(shown up to', maxh, ')')
    ua = Counter(u for _, _, us in a for u in us)
    ub = Counter(u for _, _, us in b for u in us)
    print('urls draft', sum(ua.values()), 'export', sum(ub.values()),
          'distinct', len(ua), len(ub))
    od = ua - ub
    oe = ub - ua
    print('URLs only in draft (missing in export):', len(od), sum(od.values()))
    for u, c in list(od.items())[:40]:
        print('   -', c, u)
    print('URLs only in export (extra):', len(oe), sum(oe.values()))
    for u, c in list(oe.items())[:40]:
        print('   +', c, u)
    print('last draft lines:')
    for _, s, _ in a[-3:]:
        print('   D>', s[:200])
    print('last export lines:')
    for _, s, _ in b[-3:]:
        print('   E>', s[:200])


main()
