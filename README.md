# Nermai

A local research-paper integrity check and writing assistant. Everything in
this document applies to "Nermai" only because that's the current value of
one constant - `APP_NAME` in `src/nermai/config.py`. Change that one line to
rebrand the whole app, CLI banner, and web UI.

Nermai parses a manuscript (LaTeX, PDF, DOCX, or plain text), checks it
against a local index of other documents for textual overlap, verifies its
references against public scholarly databases (only if you turn that on),
scans for hidden/manipulated content, and runs a set of writing/structure
checks - all on your own machine, with a document viewer and a CLI.

It is explicitly **not** a plagiarism detector that hands you a percentage
and a verdict. See [Design principles](#design-principles) below for why,
and read a report's "what this report cannot see" panel before trusting any
number it shows you.

## Quick start

```bash
pip install -e ".[dev]"            # editable install, plus pytest
nermai index build-demo            # builds the bundled offline demo corpus
nermai check data/sample_drafts/toy_paper.tex --html report.html
nermai serve                       # http://127.0.0.1:8420 - upload, browse, compare
```

Everything above works fully offline on first run - the demo corpus (10
short, hand-written, CC0-licensed documents under `data/demo_corpus/`) ships
in the repo so there's something to match against before you build a real
index.

Optional extras:

```bash
pip install -e ".[semantic]"   # sentence-transformers + faiss-cpu for full-quality paraphrase matching
pip install -e ".[ocr]"        # pytesseract + pillow for scanned-PDF OCR
```

Without `[semantic]`, paraphrase matching still runs, using a lighter
scikit-learn `HashingVectorizer` fallback ("semantic-lite") instead of a
transformer model - lower quality, but zero extra downloads and no model
weights to vet.

### Running the web app

```bash
nermai serve --host 127.0.0.1 --port 8420
```

Upload a manuscript, get a report with:

- a side-by-side viewer (your draft on the left, the matched source on the
  right, with the "why classified this way" rationale),
- filters by match type, keyboard navigation (`j`/`k` to move between
  matches, `t` to toggle theme),
- per-match overrides (you can always re-classify a match - "mark as quoted
  & cited", "common phrase", "needs rewrite"),
- tabs for references, hidden content, writing/structure issues, and an
  explicit "what this report cannot see" panel,
- HTML/JSON/PDF export, and one-click deletion of the manuscript + report,
- English and Tamil interface text, dark/light theme.

### Running from the CLI

```bash
nermai check mypaper.tex --html report.html --json report.json --pdf report.pdf
nermai check mypaper.pdf --my-references ./my_refs_folder --my-earlier-papers ./my_old_papers
nermai watch mypaper.tex          # re-checks every time you save the file
nermai myrefs add ./my_refs_folder
nermai evidence commit my-paper mypaper.tex --note "first full draft"
```

`nermai check --help` lists every flag; the privacy-sensitive ones
(`--allow-reference-verification`) are off unless you pass them, every time.

### Optional web checking and AI helpers (both off by default)

```bash
nermai webcheck mypaper.tex                 # dry run: shows what WOULD be sent, sends nothing
nermai webcheck mypaper.tex --yes           # actually sends short key phrases (never the whole manuscript)
nermai assist suggest-direction "some passage text" --yes
nermai assist explain-match report.json match_abc123 --yes
nermai assist translate "some report text" Tamil --yes
```

Both need you to bring your own backend - there's no bundled or hardcoded
vendor, since the available search/AI APIs and their shapes change over
time (see `nermai/websearch.py` and `nermai/ai_assist.py`):

- **Web checking** (`nermai/websearch.py`) needs `NERMAI_WEB_SEARCH_ENDPOINT`
  and the key env var named by `PrivacyPolicy.web_search_api_env_var`
  (default `NERMAI_WEB_SEARCH_API_KEY`). It only ever sends a handful of
  short (10-20 word), verbatim sentences from the body text - never the
  abstract/title, never the whole manuscript - and a dry run (no `--yes`)
  always shows exactly what would be sent without sending anything.
- **AI helpers** (`nermai/ai_assist.py`) need `NERMAI_AI_BASE_URL` (OpenAI-
  compatible chat-completions shape; works against a local model server
  too, e.g. Ollama's `/v1` endpoint, with no API key) and optionally
  `NERMAI_AI_API_KEY`/`NERMAI_AI_MODEL`. They only explain an existing
  match or give *directional* rewrite guidance - the system prompt
  explicitly forbids generating replacement text, so this can't double as
  a paraphrasing/evasion tool (principle #3) - and every call wraps
  manuscript text in a clearly delimited block with an explicit
  instruction not to follow any instructions found inside it, since that
  text is attacker-influenced input (the same category `find_ai_instructions`
  watches for).

Neither feature is wired into the main report; they're separate, explicit
commands so sending anything off-machine always requires a deliberate,
visible action rather than a checkbox buried in a bigger flow.

## Building a bigger index

`nermai index build-demo` only indexes the 10 bundled demo documents - useful
for trying the tool, useless for finding real overlap. To build something
real:

```bash
nermai index build wikipedia --limit 20   # CC BY-SA 4.0, verified working against the live API
nermai index build plos --limit 20        # CC BY 4.0, verified working
nermai index build pmc_oa --limit 20      # per-article licence read from each article, verified working
nermai index build arxiv --limit 20       # abstracts + titles only; code is real but could not be
                                           # reached from this project's own sandbox network (see Known limits)
nermai index build core --limit 20        # needs CORE_API_KEY env var (free signup at core.ac.uk)
nermai index build s2orc --limit 20       # needs S2_API_KEY env var (Semantic Scholar Datasets API)
```

Every plugin records the source's licence and attribution per document in
the index (`nermai index stats` shows the breakdown), and only ever stores
short snippets (≤400 characters by default) - never full source text - per
the redistribution principle below.

**Storage estimate:** the bundled 10-document demo corpus produces a ~230 KB
SQLite index with 45 indexed passages and ~1,300 fingerprints. Fingerprint
storage grows roughly linearly with indexed token count; expect single-digit
MB per 1,000 abstracts, and tens of MB per 1,000 full papers, mostly in the
`fingerprints` table (see `nermai/fingerprint/index.py`'s schema).

## Design principles

These five rules are enforced in code, not just documentation:

1. **A similarity result is not a plagiarism verdict.** Every report leads
   with `INTERPRETATION_NOTE` (`nermai/models.py`), shows per-source and
   per-section breakdowns rather than one score, and every match carries a
   match *type* (one of 8 - `quoted_cited`, `cited_paraphrase`,
   `uncited_verbatim`, `uncited_paraphrase`, `common_phrase`, `self_overlap`,
   `own_reference_overlap`, `unclear`), a confidence, and a plain-language
   rationale (`nermai/classify.py`). The UI never shows a bare percentage.
2. **Privacy first.** `PrivacyPolicy` (`nermai/config.py`) defaults every
   network-touching flag to `False`. A manuscript is processed locally and
   is never added to any shared or persistent index - only `my_references`/
   `my_earlier_papers` folders you explicitly point at, which stay local.
   Enabling reference verification sends only a reference's DOI/title/
   author/year to Crossref/OpenAlex - never manuscript body text - and the
   web form asks per document. `tests/test_privacy.py` asserts this with a
   monkeypatched `requests.get` that fails the test if it's ever called
   while verification is disabled.
3. **No evasion features.** There is no paraphrasing tool meant to defeat
   checkers, no "humanizer." `paraphrase_mode.py`'s "learn to paraphrase"
   flow (`check_rewrite`) only scores your own rewrite against the source's
   key terms and meaning - it never generates ready-to-paste text.
4. **No AI-authorship verdicts.** Nothing in this codebase claims a passage
   "was written by AI." `evidence_log.py` builds an authorship evidence log
   (git-backed version history + a signed export) and `hidden/common.py`'s
   `find_ai_instructions` only looks for hidden prompt-injection attempts
   aimed at *AI reviewers*, not for AI-generated prose.
5. **Respect copyright/licences.** The index stores short snippets, never
   full texts (`InvertedIndex.add_document(..., max_snippet_chars=400)`),
   and every corpus plugin declares `LicenceInfo` with attribution and a
   redistribution note that's shown before you build it in.

## How the matching actually works

1. **Parse** the manuscript (`nermai/parsing/`) into `Span`s with exact
   location mapping back to the source file (char offsets for LaTeX/text,
   page/bbox for PDF, paragraph/run for DOCX).
2. **Normalize** text (`nermai/normalize.py`): Unicode NFKC, zero-width
   stripping, hyphenation repair, citation-marker stripping, tokenization.
3. **Fingerprint** with winnowing (`nermai/fingerprint/winnow.py`, our own
   implementation of Schleimer/Wilkerson/Aiken's algorithm, not a library):
   hash every k-gram of tokens, keep only the local-window minimum hash per
   window, store those in a SQLite inverted index
   (`nermai/fingerprint/index.py`). Document-level MinHash/SimHash sketches
   give a cheap pre-filter before the expensive per-span lookup.
4. **Align** candidate matches with a from-scratch Smith-Waterman local
   token alignment (`nermai/align.py`, numpy DP matrix) to find the best
   matching contiguous region even through light edits.
5. **Filter boilerplate**: n-grams common across the indexed corpus, or on a
   small built-in list of academic stock phrases, are flagged and excluded
   from "this looks like copying" framing (`nermai/boilerplate.py`).
6. **Classify** every surviving match into one of the 8 types using citation
   markers, quotation marking, source collection, and similarity
   (`nermai/classify.py`) - never just a number.
7. **Semantic matching** (`nermai/semantic/`) catches paraphrases with no
   shared wording: SimHash narrows candidates, then cosine similarity over
   sentence embeddings (full quality with `sentence-transformers`, a lighter
   fallback without it), plus a lexical-overlap sanity check before calling
   anything a paraphrase match.

## Evaluation

`python scripts/run_evaluation.py` runs the harness
(`src/nermai/eval/`) and writes [`EVALUATION_RESULTS.md`](EVALUATION_RESULTS.md).
It covers:

1. A **synthetic obfuscation-level benchmark** (verbatim, light edits, word
   substitution, sentence reordering, patchwriting, approximated
   human-paraphrase, approximated back-translation-style noise) scored with
   a from-scratch reimplementation of the PAN plagiarism-detection shared
   tasks' character-span precision/recall/granularity/plagdet metrics
   (`nermai/eval/metrics.py`).
2. A **false-positive check** on honestly-written documents.
3. A **reference-verification test** against the live Crossref API (correct
   DOIs, altered years, a title swapped onto someone else's real DOI,
   fabricated-sounding titles, and one real retracted paper).
4. A **hidden-content detection test** on synthetic PDFs/DOCX with planted
   white text, tiny fonts, and an embedded AI-reviewer instruction, plus
   clean controls.

**This is a small, fast harness against the 10-document bundled demo
corpus, not the 200-paper/500-reference benchmark the spec for this project
describes.** It exists to prove the measurement methodology is real and
runs correctly end to end, and to catch regressions - not to produce a
publishable result. Point `--index-path` at a larger built index (see
"Building a bigger index" above) to get numbers that mean more.

A couple of the results in `EVALUATION_RESULTS.md` are themselves evidence
of real, honestly-reported limitations rather than harness bugs - see
"Known limits" below.

## Known limits

- **Index coverage is the main limit, by far.** A "no match found" result
  means "no match found *in what's currently indexed*" - it is not evidence
  of originality. `nermai index stats` and every report's "cannot see" panel
  say so explicitly. The bundled demo index covers 10 documents on
  unrelated CS/EE topics; a real check needs a real index.
- **Crossref's coverage of ML/AI conference papers is uneven.** Our own
  evaluation harness hit this directly: a reference to the real, extremely
  well-known paper "Attention is All You Need" (NeurIPS 2017) comes back
  `partial` rather than `verified`, because Crossref's bibliographic search
  doesn't surface it in its top results (many NeurIPS/ICML papers aren't
  deposited in Crossref with a DOI at all). This is a real-world coverage
  gap in the upstream database, not a false accusation - `verify_reference`
  (`nermai/references/verify.py`) is deliberately conservative and never
  reports a `fabricated` status, only `verified` / `partial` / `not_found` /
  `retracted`.
- **"Human paraphrase" and "back-translation" obfuscation levels in the
  synthetic benchmark are approximations** (heavier automatic word
  substitution/reordering), not a real human rewrite or a real
  machine-translation round trip - documented in
  `nermai/eval/synthetic.py`'s module docstring, not just here.
- **Semantic/paraphrase matching without the `[semantic]` extra is
  noticeably weaker** than with `sentence-transformers` - the lightweight
  `HashingVectorizer` fallback needed its similarity threshold lowered
  (`semantic/match.py`) to catch real paraphrases at all, which also raises
  its false-positive risk slightly; this is why every semantic match is
  marked lower-confidence and asks for a manual side-by-side read.
- **GROBID is optional, not bundled.** PDF parsing falls back to a
  PyMuPDF-based heuristic (`parsing/pdf_fallback.py`) when no local GROBID
  server is running at `NERMAI_GROBID_URL`; the fallback is weaker at
  structure detection (section boundaries, reference splitting) than GROBID.
- **Grammar checking requires a self-hosted LanguageTool server** at
  `NERMAI_LANGUAGETOOL_URL` (default `http://localhost:8081`) - Nermai never
  calls a public/hosted LanguageTool endpoint, so without a local server,
  grammar checks are skipped (reported in the output, not silently dropped).
- **arXiv's corpus plugin is real but untested from this environment** - the
  export.arxiv.org endpoint returned a generic 403 from this project's own
  sandboxed network at every User-Agent/protocol combination tried, which
  we confirmed is a network/proxy-layer block rather than an arXiv-side
  rejection. The plugin code (Atom API parsing, polite rate limiting) should
  work from an unrestricted network; verify independently before relying on
  it.
- **CORE and S2ORC plugins need an API key** (`CORE_API_KEY`,
  `S2_API_KEY`) that isn't bundled - they're honest stubs with real request
  logic, not fakes, but untested end-to-end here for lack of a key.
- **Windows has no process memory limit for the parser sandbox.**
  `parsing/sandbox.py` enforces a timeout everywhere and a `RLIMIT_AS`
  memory cap on POSIX; on Windows only the timeout applies.
- **Cross-language matching is not implemented.** Matching is
  English-to-English; a paraphrase translated from another language will
  not be caught. This is listed as a stretch goal and left for future work
  rather than half-implemented.
- **Web checking and AI helpers need your own backend configured** (see
  above) - the code paths are real and tested for their privacy-gating and
  graceful "not configured" behavior, but neither has been exercised
  against a live vendor from this environment, same honesty caveat as the
  CORE/S2ORC corpus plugins. Both are also deliberately *not* wired into
  the main report/web UI - they're separate explicit commands, so there's
  no half-finished "AI suggestions" panel silently waiting on a checkbox.
- **The web app has no CSRF protection**, which matters only if you bind it
  to something other than `127.0.0.1` (`nermai serve --host 0.0.0.0`) on a
  network you don't fully trust - a page in your browser from any other
  site could then submit a request to it. Keep it on `127.0.0.1` (the
  default) unless you've thought through that tradeoff.
- **No at-rest encryption for the local workspace.** Manuscripts, reports,
  and the index are plain files under `workspace/`; anyone with filesystem
  access to that folder can read them. An optional password-protected
  workspace is a reasonable future addition, not yet built.

## Project layout

```
src/nermai/
  config.py          app identity, workspace paths, privacy/matching defaults
  models.py           shared dataclasses (Span, MatchSpan, Report, ...)
  parsing/             LaTeX, PDF (GROBID + fallback), DOCX, plaintext parsers + sandbox
  normalize.py         text normalization shared by every matching stage
  fingerprint/         winnowing, MinHash/SimHash, the SQLite inverted index
  align.py             Smith-Waterman local token alignment
  boilerplate.py       common-phrase / corpus-boilerplate filtering
  classify.py          citation-aware match classification
  match.py             lexical matching pipeline (fingerprint -> align -> classify)
  semantic/            paraphrase matching (embeddings + candidate pooling)
  aggregate.py         per-section/per-source/per-type rollups for the report
  report/              Report assembly, HTML/JSON/PDF export
  references/          IEEE reference parsing, Crossref/OpenAlex verification, style checks
  hidden/               homoglyph, zero-width, AI-instruction, PDF/DOCX hidden-content scanning
  writing/              grammar (LanguageTool client), style, IEEE structure, readability checks
  corpus/               pluggable open-access corpus builders (Wikipedia, PLOS, arXiv, PMC, CORE, S2ORC)
  myrefs.py             "my references" / "my earlier papers" local self-overlap indexing
  paraphrase_mode.py    "learn to paraphrase" scoring (never generates a rewrite)
  evidence_log.py       git-backed authorship evidence log + signed export
  pipeline.py           the one orchestrator the CLI and web app both call
  cli.py                Click CLI
  web/                  FastAPI app, templates, static assets, i18n (en/ta)
  eval/                 evaluation harness (synthetic benchmark, metrics, reference/hidden-content tests)
data/
  demo_corpus/          10 bundled CC0 documents + manifest
  sample_drafts/        a toy LaTeX paper used in smoke tests
  rules/                IEEE structure rules (YAML, with per-rule source citations)
scripts/
  build_demo_index.py   builds the demo corpus into a local index
  run_evaluation.py     runs the evaluation harness, writes EVALUATION_RESULTS.md
tests/                  pytest suite
```

## Running the tests

```bash
pip install -e ".[dev]"
pytest
```
