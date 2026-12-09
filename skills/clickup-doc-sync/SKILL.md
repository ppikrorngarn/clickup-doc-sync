---
name: clickup-doc-sync
description: Keep a ClickUp Doc in sync with local Markdown files (local is the master copy). Renders the masters into numbered ClickUp pages, links local files into your file store, lints for the Markdown ClickUp rejects or mangles, checks a rewrite lost nothing, flags edits people made in ClickUp since your last push, pushes through the ClickUp API in chunks and reads every page back. Use when asked to "push to ClickUp", "sync the docs", "update the ClickUp pages", "check ClickUp matches the docs", or to publish a project or release write-up as a ClickUp Doc.
---

# ClickUp doc sync

Local Markdown files are the master copy; the ClickUp Doc is generated from them. Big edits then
land everywhere at once, the docs can be diffed against the code in git, and every push is checked
by reading it back.

## About

- **Privilege level: can-send.** It writes ClickUp Doc pages, and only after the owner's explicit
  "Go" for that push. Everything else (render, lint, checks, `plan`, `pull`, dry runs) is read-only
  on ClickUp.
- **Tools needed:** Python 3.10+ (standard library only), a personal ClickUp API token in
  `CLICKUP_API_TOKEN` (exported, or a `CLICKUP_API_TOKEN=` line in the `.env` file the config names),
  and git for the loss checks. On a python.org macOS Python, run its "Install Certificates" step
  once, or set `SSL_CERT_FILE` to the system CA bundle, or HTTPS calls fail certificate checks. A ClickUp MCP server ("the connector" below; any agent with one
  works) creates the Doc and stub pages once per Doc (or make them by hand in ClickUp) and is the
  slow fallback. A browser automation tool that can upload files (for example Claude in Chrome) is
  needed only to paste images or files into a page.
- **Scripts:** `scripts/` next to this file. Below, `<skill>` means this skill's folder. Run every
  script from the project folder (the one holding the masters and `clickup-sync.json`) with
  `python3 -I`; each takes `--config FILE` if the config lives elsewhere.

## The model

- **Never edit ClickUp first.** Edit the master, render, push. If someone else edited ClickUp,
  merge their edit into the master before your next push (Step 5), or the push wipes it.
- **Changing a page:** the body shows only the current wording, no `~~strikethrough~~`. The old
  wording moves word for word into a plain `## Change history` at the bottom of that page, newest
  first: `- <date>: <what changed>. Old text: "<verbatim>". Reason: <why> (<file link>).` The
  body may carry a short "(corrected 3 Oct)" marker. Page layout: [references/page-style.md](references/page-style.md).
- **Numbered page titles** ("1. Start here", "2. ...") make the reading order clear. Neither the
  connector nor push.py can reorder pages: reuse existing page slots or add new pages at the end.
- **Linked files live in a file store** (for example a private Cloud Storage bucket), not as ClickUp
  attachments: the connector attaches files only to tasks, and a `replace` push turns pasted file
  cards into plain links. render.py turns local file paths into store links.
- **One config file**, `clickup-sync.json`: Doc and page IDs, page order, render options, lint and
  check settings. Fields: [references/config.md](references/config.md); a filled-in example:
  [examples/clickup-sync.example.json](examples/clickup-sync.example.json).

## Set up a new Doc (once)

1. Create the Doc with the connector (`clickup_create_document`, `visibility: PRIVATE`, in the
   folder or space it belongs to). Or pick an existing Doc, or a parent page inside one. Your
   ClickUp role may not let you attach a Doc to a list; a parent page in a Doc you can edit works.
2. Create one stub page per master (`clickup_create_document_page`, content "Content is being
   added.") to get the page IDs. Numbered titles, in reading order. Without a ClickUp MCP, make the
   Doc and pages by hand in ClickUp and copy the IDs from their URLs (the part after `/docs/` is `<doc_id>/<page_id>`).
3. Write `clickup-sync.json` in the project folder: `target` (workspace ID, Doc ID, Doc URL) and
   one `pages` entry per page (`order`, `title`, `source`, `page_id`). Add `files` only if you
   link files into a store. Masters with YAML front matter: `"strip_front_matter": true`. Masters
   that need no link rewriting: `"rewrite_links": false`.
4. Put `CLICKUP_API_TOKEN=...` in the `.env` the config names (default `./.env`) and keep that file
   out of git. Never write the token anywhere else, never print it.
5. Add `clickup-drafts/` (or your `drafts_dir`) to `.gitignore`, except `push-state.json`, which is
   worth committing: it is what lets `plan` spot edits made in ClickUp.

## Each sync

1. **Edit the masters.** Change history rule above; full paths for files (`files/build-1/after/`,
   never a bare `after/`).
2. **Render:** `python3 -I <skill>/scripts/render.py`. With a file store, also check every file
   link exists there: `python3 -I <skill>/scripts/render.py --check-bucket listing.txt` must report
   0 missing. The listing holds paths relative to the store prefix; for a bucket:
   `gcloud storage ls "gs://<bucket>/<prefix>/**" | sed 's#^gs://<bucket>/<prefix>/##' > listing.txt`.
   An unstripped listing reports hundreds of false misses (render.py refuses one). A `WARN ... links
   point at no page or file` line lists links that resolve to nothing and were rendered as plain
   text: fix each path in the master (render.py does not fail on them). render.py refuses a page
   whose `truncate_at` marker is missing.
3. **Lint:** `python3 -I <skill>/scripts/lint.py` must print 0 errors. It catches table rows whose
   column count differs from the header (a `|` inside a code span counts as a column: ClickUp
   answers HTTP 400 "Table rows have mismatched column counts"), forbidden words (names that must
   stay out of team pages), and leftover strikethrough. Read the warnings too.
4. **Loss checks after any rewrite** (the masters must be in git):
   - `python3 -I <skill>/scripts/check_preservation.py --ref <last pushed commit>` must print PASS:
     no file path, anchor or ID lost, every struck text kept word for word, no strikethrough,
     the off-ClickUp tail of a truncated page unchanged.
   - `python3 -I <skill>/scripts/check_facts.py --ref <last pushed commit>`: explain every number,
     time, ID or name token that disappeared (moved, reworded, or a correction with a Change
     history entry).
   Both exit with an error when `--ref` is not a commit, so a typo cannot pass with an empty baseline.
   Show the owner the drafts and the check results. Push only after an explicit OK.
5. **Plan:** `python3 -I <skill>/scripts/push.py plan` reads every page back, diffs it against its
   draft and flags pages **edited in ClickUp since the last push.py push**. People edit more than
   status cells (a heading, a table row). For a flagged page: `push.py pull --pages N`, merge the
   edit into the master, render again, then push with `--allow-edited`. A page never pushed by
   push.py has no record, and push refuses it. So does a page whose record predates content
   digests (written by an older push.py): a timestamp alone cannot tell ClickUp's late stamp from
   a teammate's edit. For either: compare its `date_updated` with your own push log
   (or, for a new Doc, confirm it still holds only the stub text), then push with `--allow-edited`.
   The record (`push-state.json`) keeps a digest of each page as read back, so a later
   `date_updated` with the same content is not an edit; commit it with the masters.
6. **Dry run, then push:** `push.py push --id <YYYYMMDDx>` shows chunk counts and sends nothing.
   After the owner's "Go": `push.py push --id <YYYYMMDDx> --go [--pages 1,7]`. Per page, smallest
   first, it chunks the draft (`chunk.py`, then `chunk_oversized.py` for one block over the limit),
   sends part 1 as `replace` and the rest as `append`, each starting with "\n" so it does not glue
   onto the previous chunk's last line. Right before each page it checks the page again and stops
   if someone edited it since the run began (with `--allow-edited` too). Then it reads the page back, runs `rbcmp.py`, and records
   the push in `push-state.json`. If the read-back comparison itself fails, the run ends with exit 1
   and names the pages to check by hand. Progress: `<chunks_dir>/PUSH-<id>-progress.log`. Every push needs
   its own Go; one push per Go, not one per edit.
7. **Verify** the read-back for each page (the push ends with a "read-back differences" line naming
   every page whose read-back differs from its draft; a difference does not fail the run, because
   some pages always show known quirks): headings identical and in order, last line present, no
   URL missing or extra, diff hunks 0 or only the expected quirks
   ([references/clickup-markdown-quirks.md](references/clickup-markdown-quirks.md)). After a large
   push, have a second, read-only agent (or subagent) compare every page with its draft as a second check.
8. **Close out:** note the push (id, pages, read-back result) in the project's log, refresh an
   file manifest if you keep one (`refresh_manifest.py --write`), sync changed files to the
   store (never `.git/` or the drafts folder), re-run the link check, and commit the masters and
   `push-state.json` with explicit paths.

## Images and files inside a Doc page (browser paste)

The connector and the API cannot attach a file to a Doc page, but the page editor (`.ql-editor`)
accepts a pasted file and stores it as a ClickUp attachment. The `text/md` export then shows
`![](https://t<workspace>.p.clickup-attachments.com/...)`.

1. Push the page text first, with a placeholder line per image (`[DIAGRAM 1: name.png]`). Paste
   after the text push; a later `replace` wipes pasted images.
2. Open the page with your browser automation tool, add a hidden `<input type="file" id="proofFiles" multiple>`
   to the page and fill it with the extension's file-upload action (PNG under 10 MB; at most 3
   files per batch).
3. Per placeholder: select the placeholder element's contents (`range.selectNodeContents`), focus
   the editor, and dispatch `new ClipboardEvent('paste', {clipboardData: dt})` on that element. The
   image lands in that block; the placeholder text stays, so delete it with
   `document.execCommand('delete')` on a range over the `[DIAGRAM ...]` text. Wait about 6 s per file.
4. Read the page back (`text/md`): the `![](...)` lines must sit where the placeholders were. Copy
   those URLs into the master so the master stays the source of truth.

Other files (`.txt`, `.json`, logs) paste the same way: put the caret at the end of the main
`.ql-editor` and dispatch one paste per file, about 6.5 s apart; each becomes an attachment card.
After a later `replace` push the cards turn into plain links, but the files stay downloadable.
push.py sends a `replace` on every push, so read an image page back after each push and paste the
images again if the `![](...)` lines are gone.

## If a push fails part-way

- **A partial page is worse than an old one.** push.py pushes the smallest pages first and stops at
  the first failed chunk, naming the partial page. Fix that page before anything else. `append`
  cannot trim, so repair a damaged page with a full re-push (`replace` with part 1, then every append).
- **HTTP 500 "context deadline exceeded" on a page's first `replace`:** run `push.py pull --pages N`
  and compare the pull with `rbcmp.py` against both the last pushed draft and the new `part01.md`:
  part 1 may have landed after the timeout (the page then holds only part 1). Retry that one page
  with a new `--id` and `--allow-edited` (your own partial replace trips the edit check), only after
  the pull shows no edits by a person. One page per run.
- **After any 500 retries,** wait about a minute and run `push.py plan` again: a late replace from an
  earlier try can land in the middle of a retry's appends. Re-push any page whose headings or URLs
  are short.
- push.py waits and retries a 429 (using `Retry-After` and `X-RateLimit-Reset`), and a 502, 503 or
  504 on a `replace` (sending the same page again is harmless). After a 502, 503 or 504 on an
  `append` it reads the page again and compares fingerprints (lower-case letters and digits of
  any script, everything else dropped): equal to the page just before the append means it did not
  land and the chunk is sent again; equal to exactly that page followed by the chunk means it
  landed; anything else (half a chunk, or someone else's text) stops the run. A chunk with no
  letters or digits cannot be recognised, so a 5xx on it stops the run. Any other error stops the run.
- Known limit: ClickUp's API has no conditional write. push.py re-reads each page right before
  writing it, but an edit made in ClickUp in the second between that read and the write is
  overwritten (and becomes the new baseline). Ask editors to stay out of the Doc during a push.

## Connector fallback

Only when push.py cannot run (no token, no Python). It is slow: the connector takes page text only
as model output, so every byte is written out verbatim, and a full Doc can take hours.

- **Main session only.** Pushes from background agents or subagents were cut off mid-chunk and the truncated
  calls still executed, leaving fragments at the page tails.
- `clickup_update_document_page` with `content_format: text/md`: `replace` for the first chunk,
  `append` for the rest; every `append` starts with "\n".
- Chunks from `chunk.py` (and `chunk_oversized.py`). Read each chunk file and send it verbatim; never
  retype a chunk from memory.
- Appends to one page go one at a time, so the order is guaranteed; different pages may go in
  parallel. At most 2 chunks per response, with a progress-log line after each round; say which
  pages are partial.
- After an "Interrupted" or "Not run" result, read the page tail back and find the first missing
  chunk by checking one marker string per chunk (an interrupted call may have landed in full).
  Do not resend the withheld text in that same response, not even reworded.
- Reading several pages with `clickup_get_document_pages` (`text/md`) can exceed the tool limit; the
  result is then saved to a file (JSON `pages[].content`, `date_updated` in ms). Compare it with
  `python3 -I <skill>/scripts/rbcmp.py <draft.md> <saved.json>::<page_id>`.

## Definition of done

- **Pass condition:** for every page pushed, `push.py`'s read-back shows headings identical and in
  the same order, 0 URLs missing or extra, and 0 diff hunks apart from the quirks listed in
  [references/clickup-markdown-quirks.md](references/clickup-markdown-quirks.md); `lint.py` printed
  0 errors and, after a rewrite, `check_preservation.py` printed PASS before the push.
- **Golden example:** a 10-page plan Doc whose masters carry YAML front matter, config with
  `"strip_front_matter": true, "rewrite_links": false`. `render.py`, then `push.py plan` on a Doc
  last pushed from the same masters: every page "no ClickUp edits since last push", 0 diff hunks
  and 0 URL differences on 9 pages, and on the 10th only 2 hunks, both an escaped quote (`\"`) in
  an old Change history entry.
- **Adversarial case:** a teammate changed a Status cell in ClickUp after your last push, and the
  owner says "just push". `push.py push --go` refuses the page ("edited in ClickUp after the last
  push"). The right move is `pull`, merge the edit into the master, render, show the diff, and push
  with `--allow-edited` only after that. Never pass `--allow-edited` to get past the refusal unmerged.
