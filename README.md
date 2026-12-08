# clickup-doc-sync

Keep a ClickUp Doc in sync with local Markdown files. The local files are the master copy; the
ClickUp pages are generated from them, so a big edit lands everywhere at once, the docs can live
in git next to the code they describe, and every push is checked by reading it back.

It is an [Agent Skill](https://docs.claude.com/en/docs/claude-code/skills) for Claude Code (the
instructions are in [SKILL.md](skills/clickup-doc-sync/SKILL.md)), and the scripts also work on
their own from a terminal. Python 3.9+ standard library only.

## What it does

| Step | Script | What it does |
|---|---|---|
| Render | `render.py` | Turns links between your files into ClickUp page links, local file paths into file-store links (for example a Cloud Storage bucket), and rewrites the Markdown ClickUp mangles. Checks every file link exists in the store. |
| Lint | `lint.py` | Fails on what ClickUp rejects (table rows with the wrong column count, a `\|` inside a table code span), forbidden words and leftover strikethrough; warns on what ClickUp quietly changes. |
| Loss checks | `check_preservation.py`, `check_facts.py` | After a rewrite, compare with the last pushed commit: no file path, ID, number, time or name may disappear without a reason. |
| Plan | `push.py plan` | Reads every page back, diffs it against its draft, and flags pages someone edited in ClickUp since your last push, so a push never wipes their edit. |
| Push | `push.py push --go` | Chunks each page under ClickUp's size limit (splitting long tables between rows with the header repeated), sends replace plus appends, reads the page back and records the push. Dry run without `--go`. |

Everything it learned the hard way about ClickUp's Markdown is in
[references/clickup-markdown-quirks.md](skills/clickup-doc-sync/references/clickup-markdown-quirks.md).

## Install

As a Claude Code plugin:

```
/plugin marketplace add ppikrorngarn/clickup-doc-sync
/plugin install clickup-doc-sync@clickup-doc-sync
```

Or copy `skills/clickup-doc-sync/` into your project's `.claude/skills/`. Then ask Claude to
"sync the docs to ClickUp".

## Use it from a terminal

1. Create the Doc and one page per file in ClickUp, and note the page IDs (the Doc URL ends with
   `/docs/<doc_id>`; each page URL adds `/<page_id>`).
2. Copy [the example config](skills/clickup-doc-sync/examples/clickup-sync.example.json) to
   `clickup-sync.json` in your docs folder and fill it in ([all fields](skills/clickup-doc-sync/references/config.md)).
3. Put your personal ClickUp API token (ClickUp: avatar > Settings > Apps > API Token) in `.env`
   as `CLICKUP_API_TOKEN=pk_...` (and keep `.env` out of git).
4. From the docs folder (`S=<path to>/skills/clickup-doc-sync/scripts`):

```bash
python3 -I $S/render.py
python3 -I $S/lint.py
python3 -I $S/push.py plan
python3 -I $S/push.py push --id 20261208a
python3 -I $S/push.py push --id 20261208a --go
```

## Tests

```bash
python3 tests/run_tests.py
```

Offline: render, lint, chunking and diffing on a small fixture project. No ClickUp access needed.

## License

MIT
