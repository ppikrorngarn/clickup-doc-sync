# ClickUp Markdown quirks

Everything here was hit on real pushes. "render.py handles it" means the rewrite is automatic;
"lint.py flags it" means the linter reports it; the rest you write around.

## Rejected outright

- **Table rows with a different column count than the header:** HTTP 400 "Table rows have
  mismatched column counts". A `|` inside a code span in a table cell counts as a column. lint.py
  flags both; write `/` instead of `|` inside table code spans. (A plain `grep` for a pipe between
  backticks also matches two code spans in neighbouring cells; lint.py checks spans properly.)

## Silently changed or dropped

- **Links whose label is code, inside a table cell,** look stripped in the `text/md` export (they
  still work in the UI). render.py uses plain labels in tables.
- **Bare `NAME.md` file names and domains** get auto-linked as broken `http://...` links. render.py
  links a master's file name to its page and wraps other names and domains in backticks.
- **In-page `#anchors`** do not work. render.py turns an in-page anchor link into its plain label;
  link to the page (and name the section) instead. lint.py warns.
- **Links in plain paragraphs between fenced code blocks** can be dropped: code labels, plain labels,
  a separate "(open)" link, spaced "( [open](url) )", and a link moved outside the parentheses were
  all dropped. Fix that worked: put the linked item in a bullet list instead of a paragraph. If a
  read-back reports a link missing that is present in the chunk, restructure that sentence as a
  list item.
- **A link whose text is a code span, in a paragraph right next to a fenced code block,** can lose
  its URL on import even when sent verbatim. The read-back diff shows it; the text stays correct.
- **A pair of `*` in a link label** (`[reports/*weekly*.csv](...)`) renders the text between them
  as italics and drops the `*`; the URL is intact. render.py escapes `*` and `_` in code-label links
  inside tables; elsewhere escape `\*` by hand. lint.py warns.
- **A code fence with no language** gets a guessed one (English prose coloured as SQL or Perl).
  Label prose and prompt blocks ```` ```plain ````: the name ClickUp's highlight.js registers
  (`text` is only an alias). lint.py warns.
- **Lines starting `18.`, `19.` ... after a blank line** become an ordered list; the numbers are lost
  in the read-back and may restart at 1 in the UI. Write `Entry 18:`. lint.py warns.
- **Bold inside tables** is dropped from the export; the UI still shows it. The UI is the source of
  truth for how a page looks.
- **Strikethrough** inside tables is dropped from the export but shown in the UI. Nested
  strikethrough (`~~` around inline code, several `~~` runs in one phrase) does not survive a round
  trip: writing ClickUp's own export back shows literal tildes. Pages use a Change history instead;
  lint.py flags any `~~`. In task descriptions, keep one plain `~~text~~` run per struck passage.
- **render.py resolves a bare folder name** (`after/`) to the only folder of that name, and
  to nothing when several share it, so it can pick the wrong one. Always write full file paths.

## Expected read-back differences (not errors)

- A long table split by `chunk_oversized.py` repeats its header rows at the start of each
  continuation part; ClickUp shows the repeated header and rbcmp reports it.
- An escaped quote (`\"`) inside an old Change history entry can show as one diff hunk.
- Bold and strikethrough inside tables are missing from the export (see above).

## Mentions and tasks (outside Docs)

- An `[@Name](#user_mention#<id>)` written through the API or connector does not notify, and in a
  comment it moves to the end of the text in the read-back. Tag people in the UI.
- Large task attachments: upload through the REST API (`POST /api/v2/task/<id>/attachment`,
  multipart field `attachment`) rather than the connector's upload ticket, which expires after
  about 5 minutes.
