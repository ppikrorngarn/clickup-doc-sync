#!/usr/bin/env python3
"""Push rendered ClickUp drafts through the ClickUp API v3 instead of the connector (minutes, not hours).

Run from the project folder (where clickup-sync.json lives, or pass --config FILE). The token comes from
$CLICKUP_API_TOKEN or the CLICKUP_API_TOKEN line in the config's env_file (default ./.env); it is never
printed or written anywhere.

usage:
  python3 -I <skill>/scripts/push.py plan [--pages 1,2,7]
      Read every page back, compare it with its draft (rbcmp.py) and flag pages edited in ClickUp
      since push.py last pushed them. Writes nothing to ClickUp. Show this to the owner before a push.
  python3 -I <skill>/scripts/push.py push --id 20261014a [--pages 1,7] [--go] [--allow-edited]
      Without --go: dry run (chunk sizes only). With --go: per page, smallest first, chunk the draft
      (chunk.py, then chunk_oversized.py if needed) into <chunks_dir>/<draft>-push-<id>/,
      send part 1 as replace and the rest as append (each starting with "\\n"), read the page back,
      run rbcmp.py and record the push in <state_file>. Stops at the first failed
      chunk and names the partial page. Progress: <chunks_dir>/PUSH-<id>-progress.log.
  python3 -I <skill>/scripts/push.py pull [--pages 1,2] [--out FILE.json]
      Save the current ClickUp pages ({"pages": [...]}, text/md) for merging people's edits.

Pages refuse to push when ClickUp shows edits after our last push (--allow-edited overrides, after
the edits are merged into the local master). Approval gate: no --go without the owner's explicit "Go".
"""
import argparse, json, os, re, ssl, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

STATE = CHUNKS = ENV_FILE = None  # set from the config in main()
API = 'https://api.clickup.com/api/v3'
EDIT_SLACK_MS = 10_000  # ClickUp stamps date_updated a few seconds after our last append


def token():
    t = os.environ.get('CLICKUP_API_TOKEN')
    if not t:
        env = os.path.expanduser(ENV_FILE)
        if os.path.exists(env):
            for line in open(env, encoding='utf-8'):
                if line.startswith('CLICKUP_API_TOKEN='):
                    t = line.split('=', 1)[1].strip().strip('"\'')
    if not t:
        sys.exit(f'No CLICKUP_API_TOKEN in the environment or {ENV_FILE}')
    return t


def ssl_ctx():
    # python.org builds ship without a CA bundle; fall back to the macOS one
    if os.path.exists('/etc/ssl/cert.pem'):
        return ssl.create_default_context(cafile='/etc/ssl/cert.pem')
    return ssl.create_default_context()


class Api:
    def __init__(self, cfg):
        t = cfg['target']
        self.base = f"{API}/workspaces/{t['workspace_id']}/docs/{t['doc_id']}/pages"
        self.tok = token()
        self.ctx = ssl_ctx()

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(5):
            req = urllib.request.Request(self.base + path, data=data, method=method, headers={
                'Authorization': self.tok, 'Accept': 'application/json', 'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=120, context=self.ctx) as r:
                    raw = r.read()
                    return json.loads(raw) if raw.strip() else {}
            except urllib.error.HTTPError as e:
                msg = e.read()[:500].decode('utf-8', 'replace')
                # retry only when nothing was written: rate limit or a server error before processing
                if e.code in (429, 502, 503, 504) and attempt < 4:
                    wait = int(e.headers.get('Retry-After') or 0) or 2 ** (attempt + 1)
                    print(f'   HTTP {e.code}, retrying in {wait}s')
                    time.sleep(wait)
                    continue
                raise RuntimeError(f'{method} {path}: HTTP {e.code} {msg}')
            except urllib.error.URLError as e:
                raise RuntimeError(f'{method} {path}: {e.reason}')

    def get(self, page_id):
        return self.call('GET', f'/{page_id}?content_format=text/md')

    def write(self, page_id, content, mode):
        return self.call('PUT', f'/{page_id}', {
            'content': content, 'content_edit_mode': mode, 'content_format': 'text/md'})


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def ms_utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if ms else '-'


def load_json(path, default):
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else default


def pick(cfg, pages_arg):
    pages = cfg['pages']
    if pages_arg:
        want = {int(x) for x in pages_arg.split(',')}
        pages = [p for p in pages if p['order'] in want]
        missing = want - {p['order'] for p in pages}
        if missing:
            sys.exit(f'Unknown page numbers: {sorted(missing)}')
    return pages


def save_readback(page, d, tag):
    os.makedirs(os.path.join(CHUNKS, 'readback'), exist_ok=True)
    stem = os.path.splitext(os.path.basename(page['draft']))[0]
    path = os.path.join(CHUNKS, 'readback', f'{stem}-{tag}.json')
    json.dump({'pages': [d]}, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return path


def rbcmp(draft, export_path, page_id, max_hunks):
    if not os.path.exists(draft):
        return f'draft bytes ? DRAFT MISSING: {draft} (run render.py first)'
    out = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'rbcmp.py'), draft,
                          f'{export_path}::{page_id}', '--max-hunks', str(max_hunks)],
                         capture_output=True, text=True)
    return out.stdout + out.stderr


def summary(rb):
    keep = ('draft bytes', 'headings draft', 'diff hunks', 'urls draft', 'URLs only')
    lines = [l for l in rb.splitlines() if l.startswith(keep)]
    return lines or rb.splitlines()[-5:]  # rbcmp failed: show its error


def edited_since_push(page, d, state):
    st = state.get(page['page_id'])
    if not st:
        return None  # never pushed by push.py: compare date_updated with your push log by hand
    return d.get('date_updated', 0) > st['date_updated'] + EDIT_SLACK_MS


def cmd_plan(cfg, args):
    api, state = Api(cfg), load_json(STATE, {})
    tag = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    for p in pick(cfg, args.pages):
        d = api.get(p['page_id'])
        path = save_readback(p, d, f'plan-{tag}')
        ed = edited_since_push(p, d, state)
        flag = {True: 'EDITED IN CLICKUP since last push.py push: merge first',
                False: 'no ClickUp edits since last push',
                None: 'no push.py push recorded: check date_updated against your push log'}[ed]
        print(f"\n== page {p['order']} {p['title']}  updated {ms_utc(d.get('date_updated'))}  [{flag}]")
        print(f'   read-back: {path}')
        rb = rbcmp(p['draft'], path, p['page_id'], args.max_hunks)
        print('\n'.join('   ' + l for l in (rb.splitlines() if args.verbose else summary(rb))))


def cmd_pull(cfg, args):
    api = Api(cfg)
    pages = [api.get(p['page_id']) for p in pick(cfg, args.pages)]
    out = args.out or os.path.join(CHUNKS, 'readback', f"pull-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump({'pages': pages}, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for d in pages:
        print(f"{d['name']}: {len(d.get('content', '').encode())} bytes, updated {ms_utc(d.get('date_updated'))}")
    print('saved', out)


def make_chunks(draft, out_dir):
    os.makedirs(out_dir)
    r = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'chunk.py'), draft, out_dir],
                       capture_output=True, text=True, check=True)
    if 'OVER LIMIT' in r.stdout:
        v = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'chunk_oversized.py'), out_dir,
                            '--verify', draft], capture_output=True, text=True)
        if v.returncode != 0:
            raise RuntimeError(f'chunk_oversized.py failed for {draft}:\n{v.stdout}{v.stderr}')
    parts = sorted(f for f in os.listdir(out_dir) if re.fullmatch(r'part[\d_]+\.md', f))
    for f in parts:
        if len(open(os.path.join(out_dir, f), 'rb').read()) > 24000:
            raise RuntimeError(f'{out_dir}/{f} is still over 24000 bytes')
    return [os.path.join(out_dir, f) for f in parts]


def cmd_push(cfg, args):
    pages = sorted(pick(cfg, args.pages), key=lambda p: os.path.getsize(p['draft']))  # smallest first
    if not args.go:
        with tempfile.TemporaryDirectory() as tmp:
            for p in pages:
                parts = make_chunks(p['draft'], os.path.join(tmp, str(p['order'])))
                sizes = [os.path.getsize(f) for f in parts]
                print(f"page {p['order']} {p['title']}: {os.path.getsize(p['draft'])} bytes, "
                      f"{len(parts)} chunks (max {max(sizes)})")
        print('\nDry run: nothing sent. Add --go after the owner says Go.')
        return
    api, state = Api(cfg), load_json(STATE, {})
    log_path = os.path.join(CHUNKS, f'PUSH-{args.id}-progress.log')
    log = open(log_path, 'a', encoding='utf-8')

    def note(msg):
        line = f'[{now()}] {msg}'
        print(line)
        log.write(line + '\n')
        log.flush()

    # refuse up front if any page was edited in ClickUp, so we never stop half way for that reason
    blocked = []
    for p in pages:
        if edited_since_push(p, api.get(p['page_id']), state) and not args.allow_edited:
            blocked.append(p['order'])
    if blocked:
        sys.exit(f'Pages {blocked} were edited in ClickUp after the last push. Run `plan`, merge the '
                 'edits into the local masters, then push again with --allow-edited.')
    for p in pages:
        stem = os.path.splitext(os.path.basename(p['draft']))[0]
        out_dir = os.path.join(CHUNKS, f'{stem}-push-{args.id}')
        if os.path.exists(out_dir):
            sys.exit(f'{out_dir} already exists: use a new --id')
        parts = make_chunks(p['draft'], out_dir)
        note(f"page {p['order']} start: {len(parts)} chunks from {out_dir}")
        for i, f in enumerate(parts):
            body = open(f, encoding='utf-8').read()
            mode = 'replace' if i == 0 else 'append'
            if mode == 'append' and not body.startswith('\n'):
                body = '\n' + body
            try:
                api.write(p['page_id'], body, mode)
            except RuntimeError as e:
                note(f"page {p['order']} PARTIAL: {os.path.basename(f)} ({mode}) failed: {e}")
                note(f"Pages not started: {[q['order'] for q in pages[pages.index(p) + 1:]]}")
                sys.exit(1)
            note(f"page {p['order']} {os.path.basename(f)} {mode} ok ({len(body.encode())} bytes)")
        d = api.get(p['page_id'])
        rb_path = save_readback(p, d, f'push-{args.id}')
        rb = rbcmp(p['draft'], rb_path, p['page_id'], args.max_hunks)
        open(os.path.join(out_dir, 'readback-rbcmp.txt'), 'w', encoding='utf-8').write(rb)
        state[p['page_id']] = {'order': p['order'], 'push_id': args.id, 'pushed_at': now(),
                               'date_updated': d.get('date_updated', 0)}
        json.dump(state, open(STATE, 'w', encoding='utf-8'), indent=1)
        note(f"page {p['order']} done; read-back: " + ' | '.join(summary(rb)))
    note('all pages done')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['plan', 'push', 'pull'])
    ap.add_argument('--pages', help='comma-separated page numbers (default: all)')
    ap.add_argument('--id', help='push id, e.g. 20261014a (push only)')
    ap.add_argument('--go', action='store_true', help='actually send (push only)')
    ap.add_argument('--allow-edited', action='store_true', help='push even if ClickUp has newer edits')
    ap.add_argument('--out', help='output file (pull only)')
    ap.add_argument('--max-hunks', type=int, default=5)
    ap.add_argument('-v', '--verbose', action='store_true', help='full rbcmp output in plan')
    ap.add_argument('--config', help='config file (default: clickup-sync.json)')
    args = ap.parse_args()
    global STATE, CHUNKS, ENV_FILE
    cfg = common.load(args.config)
    STATE, CHUNKS, ENV_FILE = cfg['state_file'], cfg['chunks_dir'], cfg['env_file']
    if args.cmd == 'push' and not args.id:
        sys.exit('push needs --id')
    try:
        {'plan': cmd_plan, 'push': cmd_push, 'pull': cmd_pull}[args.cmd](cfg, args)
    except RuntimeError as e:
        sys.exit(str(e))


main()
