# clickup-sync.json

One file per synced Doc, in the project folder. Paths are relative to the folder you run the
scripts from (absolute paths also work). Only `target` and `pages` are required.

| Field | Default | Meaning |
|---|---|---|
| `target.workspace_id` | required | The number after `app.clickup.com/` in any ClickUp URL. |
| `target.doc_id` | required | The Doc ID, e.g. `abc123-4567` from a Doc URL ending in `/docs/abc123-4567` or `/v/dc/abc123-4567`. |
| `target.doc_url` | required | Base for page links: the Doc's URL as the browser shows it, `<workspace>/docs/<doc_id>` on the ClickUp app host. Page URL = this + `/` + page ID. |
| `target.page_url_base` | `doc_url` + `/` | Override when your page links use another form. |
| `pages[]` | required | One entry per page, see below. |
| `drafts_dir` | `clickup-drafts` | Where render.py writes drafts. |
| `chunks_dir` | `<drafts_dir>/chunks` | Chunks, read-backs and progress logs. |
| `state_file` | `<drafts_dir>/push-state.json` | push.py's record of its last push per page (for the edit check). Commit it. |
| `env_file` | `.env` | File with a `CLICKUP_API_TOKEN=` line, used when the variable is not exported. |
| `render` | `true` | `false`: no drafts; push each page's `source` (or `static`) file as it is. |
| `rewrite_links` | `true` | `false`: render.py only copies the masters (and strips front matter). |
| `strip_front_matter` | `false` | Drop a leading YAML `---` block from each master. |
| `files` | none | Link local file paths into a file store, see below. Leave out if you have none. |
| `collapse_links` | none | Replace per-row links into one page with one pointer line, see below. |
| `short_label_generic` | `NOTES.md`, `README.md`, `after`, `before`, ... | File or folder names too generic to be a label alone; the parent folder is added. |
| `path_extensions` | `.json .csv .tsv .txt .log .md` | A code span with one of these (or a `/`) is treated as a path. |
| `autolink_tlds` | `com io is de net org md json tsv csv txt` | Bare names ending in these get backticks so ClickUp does not auto-link them. |
| `lint.forbidden_words` | none | Words that must not appear in any draft (case-insensitive, whole word, code blocks included). |
| `lint.max_cell` | `300` | Warn on table cells longer than this many visible characters. |
| `check.path_pattern` | `files/...` | Regex for file paths that must stay cited. |
| `check.anchor_pattern` | none | Regex for anchors that must stay cited, e.g. `METHODS\.md#[A-Za-z0-9_-]+`. |
| `check.id_pattern` | none | Regex for IDs that must stay cited, e.g. `(?<![\w-])(?:R\d{1,2}\|A\d{1,2})(?![\w-])` (written `\|` here only because this is a table). |
| `check.people` | none | Names check_facts.py tracks as tokens. |
| `manifest` | none | Settings for refresh_manifest.py (see its header). |

## pages[]

| Field | Meaning |
|---|---|
| `order` | Page number used by `--pages` and in draft file names. Page 0 is fine for a parent page. |
| `title` | The page title in ClickUp ("1. Start here"). |
| `page_id` | The ClickUp page ID. |
| `source` | The master file. |
| `static` | Instead of `source`: a file pushed as it is (no rewriting), e.g. a hand-written page. |
| `draft` | Override the draft path (default `<drafts_dir>/<order>-<title slug>.md`). |
| `short_labels` | `false` keeps full file paths as labels on this page. |
| `lint_allow` | Words from `lint.forbidden_words` allowed on this page only. |
| `truncate_at` | Push only the part before this line (e.g. `## File index`); the rest stays local. check_preservation.py checks the tail did not change. render.py refuses to render when the line is missing. |
| `truncate_note` | Text that replaces the cut part. `{source_file_url}` becomes the store link to the full master. |

## files

| Field | Meaning |
|---|---|
| `root` | Local folder of linked files (default `files`). |
| `file_url` | URL template for a file; `{path}` is the URL-quoted project-relative path. Bucket example: `https://storage.cloud.google.com/<bucket>/<prefix>/{path}`. |
| `dir_url` | Same for a folder, e.g. `https://console.cloud.google.com/storage/browser/<bucket>/<prefix>/{path}?project=<project>`. |
| `direct_prefixes` | Paths starting with these are tried as written (default `[<root>/]`). |
| `search_dirs` | Folders a short path is looked up in, in order (default `[<root>]`). |
| `root_files` | Project-root files that are linked too (e.g. a manifest CSV). |
| `aliases` | Short prefixes used in the masters, e.g. `{"QA/": "qa-reports/"}`. |
| `local_prefix_to` | Absolute local paths in the text are replaced with this (e.g. `gs://<bucket>/<prefix>/`). |

## collapse_links

For masters where many rows end with "how: [method](METHODS.md#anchor)": on ClickUp those links
are noise, so render.py drops them and adds one line near the top.

| Field | Meaning |
|---|---|
| `source` | The page the links point into (`METHODS.md`). |
| `prefix` | The word in front of the links (`how:`). |
| `note` | The pointer line; `{title}` and `{url}` are the target page's title and URL. |
| `skip_if_contains` | Skip the pointer line when the page already contains this text. |
| `after_line_regex` | Put the pointer line after the first line matching this (default: after the title). |
