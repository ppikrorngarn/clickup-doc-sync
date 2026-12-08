# Page layout for synced ClickUp Docs

Why these rules exist: a readability review of a long project Doc scored most pages 2 or 3 out of
10 ("wall of text"). The causes were inline strikethrough history, long file paths as link labels,
paragraphs inside table cells, no "where we are now" summary, and the same facts repeated on many
pages. Adapt the details to your Doc; keep the principles.

## 1. Top of each page, in this order

1. Title (`#`).
2. One line: what this page is for and who it is for.
3. A time zone line when the page has times ("Times on this page are UTC (Z)").
4. **Status now (as of `<date time>`)**: 5 to 7 bullets, each a short bold headline of one line
   ("**Release:** ..."), with detail and file links in 1 to 3 sub-bullets under it. One page holds
   the reference box; other pages reuse the same facts and numbers, trimmed to their reader.
   Reference pages (methods, how-tos) get **What's on this page** (3 bullets) instead.
5. **Legend**, if the page uses codes (run IDs, action IDs, short build IDs, status tags).

## 2. Body

- Paragraphs: 3 sentences at most. Bullets: about 40 words at most. Split anything longer.
- Table cells: about 200 visible characters at most. Longer detail goes in a **Notes** list right
  under the table, keyed by row ID ("A3: ..."). `lint.py` warns above `lint.max_cell`.
- File links go at the end of the sentence or bullet with a short label: `([source](files/...))`,
  or `([source](...), [2](...))` for several. Never drop a link. render.py shortens code-path labels
  to the file or folder name (with its parent when the name is generic) on pages with
  `short_labels` on; turn it off on a page reviewers read for full paths.
- Don't repeat a fact another page owns; link to that page.
- Keep the main timeline and the log of your own work steps apart: the work steps live in full on
  one page; other pages keep only the key milestones, one row each, linking there.

## 3. Changes: Change history, no strikethrough

- The body shows only the current wording.
- Old wording moves word for word to `## Change history` at the bottom of the page, newest first:
  `- <date>: <what changed>. Old text: "<old wording, verbatim>". Reason: <why> (<file link>).`
- When a number or conclusion changed, the body may carry a short marker: "(corrected 3 Oct)".
- Pages where people edit cells in ClickUp (an action plan's Status column): read the page back
  before every push and merge their edits into the master first (`push.py plan`).

## 4. Keep

- All IDs, all file paths and any per-row method links in the masters. With `collapse_links`,
  render.py drops the per-row method links on ClickUp and adds one pointer line instead.
- Section numbers other pages link to.
- People by name. Keep names or tools that must not appear on team pages out with
  `lint.forbidden_words`.
