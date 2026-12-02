"""Command-line interface. Mirrors the web app's pipeline so `nermai check`
works in a local writing workflow (e.g. a pre-commit/check-on-save hook)
without ever starting a server.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import click

from nermai.config import APP_NAME, INDEX_DIR, MY_EARLIER_PAPERS_DIR, MY_REFERENCES_DIR, ensure_workspace
from nermai.fingerprint.index import InvertedIndex
from nermai.pipeline import CheckOptions, run_check
from nermai.report.export import build_checklist, write_html, write_json, write_pdf

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _default_index_path() -> str:
    return str(INDEX_DIR / "main.sqlite")


@click.group()
@click.version_option(package_name="nermai", prog_name=APP_NAME)
def main() -> None:
    f"""{APP_NAME}: a local, explainable pre-submission integrity check and writing assistant."""
    ensure_workspace()


@main.command()
@click.argument("file_path", type=click.Path(exists=True))
@click.option("--index-path", default=None, help="Path to the local index (default: workspace/index/main.sqlite)")
@click.option("--password", default=None, help="Password for an encrypted PDF.")
@click.option("--ocr", is_flag=True, help="Enable OCR for scanned PDF pages (requires the [ocr] extra).")
@click.option("--no-semantic", is_flag=True, help="Skip semantic (paraphrase) matching.")
@click.option("--no-grammar", is_flag=True, help="Skip LanguageTool grammar checking.")
@click.option("--no-hidden", is_flag=True, help="Skip hidden-content scanning.")
@click.option("--allow-reference-verification", is_flag=True,
              help="Send reference DOIs/titles (never manuscript text) to Crossref/OpenAlex for verification.")
@click.option("--my-references", "my_references_dir", default=None, help="Also check against this folder (own references).")
@click.option("--my-earlier-papers", "my_earlier_papers_dir", default=None, help="Also check against this folder (self-overlap).")
@click.option("--html", "html_out", default=None, help="Write an HTML report to this path.")
@click.option("--json", "json_out", default=None, help="Write a JSON report to this path.")
@click.option("--pdf", "pdf_out", default=None, help="Write a PDF report to this path.")
@click.option("--vocab", "vocab_words", default=None, help="Comma-separated custom technical vocabulary to never flag.")
def check(file_path, index_path, password, ocr, no_semantic, no_grammar, no_hidden,
          allow_reference_verification, my_references_dir, my_earlier_papers_dir,
          html_out, json_out, pdf_out, vocab_words) -> None:
    """Run a full check on FILE_PATH and print a plain-text summary."""
    ensure_workspace()
    index_path = index_path or _default_index_path()
    if not Path(index_path).exists():
        click.echo(f"No index found at {index_path}. Run `nermai index build-demo` first.", err=True)
        raise SystemExit(1)

    index = InvertedIndex(index_path)
    exclude_ids = set()
    if my_references_dir:
        from nermai.myrefs import MY_REFERENCES_COLLECTION, index_local_folder

        index_local_folder(Path(my_references_dir), index, MY_REFERENCES_COLLECTION, progress=click.echo)
    if my_earlier_papers_dir:
        from nermai.myrefs import MY_EARLIER_PAPERS_COLLECTION, index_local_folder

        index_local_folder(Path(my_earlier_papers_dir), index, MY_EARLIER_PAPERS_COLLECTION, progress=click.echo)

    options = CheckOptions(
        password=password, ocr=ocr,
        enable_semantic=not no_semantic, enable_grammar=not no_grammar, enable_hidden_content=not no_hidden,
        custom_vocabulary=set(w.strip() for w in vocab_words.split(",")) if vocab_words else set(),
    )
    options.privacy_policy.allow_reference_verification = allow_reference_verification

    result = run_check(file_path, index, options)
    report = result.report

    click.echo(f"\n{APP_NAME} report for {report.doc_title or file_path}")
    click.echo(report.interpretation_note)
    click.echo(
        f"\nOverall matched ratio: {report.overview.overall_ratio:.1%} of {report.overview.total_tokens} words "
        f"across {report.overview.match_count} matches "
        f"(excluding common phrases: {report.overview.overall_ratio_excluding_common_phrase:.1%})"
    )
    click.echo("\nTop sources:")
    for s in report.overview.by_source[:5]:
        click.echo(f"  - {s['title']} [{s['collection']}]: {s['matched_tokens']} words, {s['match_count']} matches")

    click.echo("\nAction checklist:")
    for item in build_checklist(report):
        click.echo(f"  - {item}")

    if html_out:
        write_html(report, html_out)
        click.echo(f"\nWrote HTML report: {html_out}")
    if json_out:
        write_json(report, json_out)
        click.echo(f"Wrote JSON report: {json_out}")
    if pdf_out:
        write_pdf(report, pdf_out)
        click.echo(f"Wrote PDF report: {pdf_out}")

    index.close()


@main.group()
def index() -> None:
    """Build and inspect the local reference index."""


@index.command("build-demo")
@click.option("--index-path", default=None)
def index_build_demo(index_path) -> None:
    """Build the bundled offline demo corpus into the local index."""
    from nermai.corpus import build_index_from_plugin, get_plugin
    from nermai.corpus.base import ResumeState

    ensure_workspace()
    index_path = index_path or _default_index_path()
    idx = InvertedIndex(index_path)
    plugin = get_plugin("demo_corpus")
    resume = ResumeState(Path(index_path).with_suffix(".demo_corpus.resume.json"))
    stats = build_index_from_plugin(plugin, idx, resume, limit=1000, progress=click.echo)
    click.echo(f"Added {stats['added']}, skipped {stats['skipped']}.")
    click.echo(idx.stats())
    idx.close()


@index.command("build")
@click.argument("source", type=click.Choice(["wikipedia", "plos", "arxiv", "pmc_oa", "core", "s2orc"]))
@click.option("--index-path", default=None)
@click.option("--limit", default=50, help="Maximum number of documents to fetch this run.")
@click.option("--field", "field_filter", default=None)
@click.option("--year", "year_filter", default=None)
def index_build(source, index_path, limit, field_filter, year_filter) -> None:
    """Build/extend the index from an open-access source plugin (see README for licence notes)."""
    from nermai.corpus import build_index_from_plugin, get_plugin
    from nermai.corpus.base import ResumeState

    ensure_workspace()
    index_path = index_path or _default_index_path()
    idx = InvertedIndex(index_path)
    plugin = get_plugin(source)
    licence = plugin.licence_info()
    click.echo(f"Licence: {licence.name}\n{licence.redistribution_note}\n")
    resume = ResumeState(Path(index_path).with_suffix(f".{source}.resume.json"))
    stats = build_index_from_plugin(plugin, idx, resume, limit=limit, field_filter=field_filter, year_filter=year_filter, progress=click.echo)
    click.echo(stats)
    idx.close()


@index.command("stats")
@click.option("--index-path", default=None)
def index_stats(index_path) -> None:
    """Show index size, document counts, and what it can't cover."""
    index_path = index_path or _default_index_path()
    if not Path(index_path).exists():
        click.echo("No index built yet.")
        return
    idx = InvertedIndex(index_path)
    stats = idx.stats()
    click.echo(stats)
    click.echo(
        "\nThis index cannot see: paywalled publishers, most books/theses, anything outside "
        "the sources you have built in, and anything behind a login."
    )
    idx.close()


@main.group()
def myrefs() -> None:
    """Manage My References / My Earlier Papers local folders."""


@myrefs.command("add")
@click.argument("folder", type=click.Path(exists=True, file_okay=False))
@click.option("--earlier-papers", is_flag=True, help="Index as 'my earlier papers' (self-overlap) instead of 'my references'.")
@click.option("--index-path", default=None)
def myrefs_add(folder, earlier_papers, index_path) -> None:
    """Index a local folder of PDFs/DOCX/LaTeX/text you already have access to. Never leaves this machine."""
    from nermai.myrefs import MY_EARLIER_PAPERS_COLLECTION, MY_REFERENCES_COLLECTION, index_local_folder

    ensure_workspace()
    index_path = index_path or _default_index_path()
    idx = InvertedIndex(index_path)
    collection = MY_EARLIER_PAPERS_COLLECTION if earlier_papers else MY_REFERENCES_COLLECTION
    stats = index_local_folder(Path(folder), idx, collection, progress=click.echo)
    click.echo(stats)
    idx.close()


@main.group()
def evidence() -> None:
    """Authorship evidence log: local, git-backed version history."""


@evidence.command("commit")
@click.argument("manuscript_id")
@click.argument("file_path", type=click.Path(exists=True))
@click.option("--note", default="")
def evidence_commit(manuscript_id, file_path, note) -> None:
    from nermai.evidence_log import EvidenceLog

    log = EvidenceLog(manuscript_id)
    commit_hash = log.commit_version(file_path, note=note)
    click.echo(f"Committed version {commit_hash[:10]} for {manuscript_id}")


@evidence.command("log")
@click.argument("manuscript_id")
def evidence_log_cmd(manuscript_id) -> None:
    from nermai.evidence_log import EvidenceLog

    log = EvidenceLog(manuscript_id)
    for entry in log.log():
        click.echo(f"{entry['commit'][:10]}  {entry['timestamp']}  {entry['message']}")


@evidence.command("export")
@click.argument("manuscript_id")
@click.argument("output_path", type=click.Path())
def evidence_export(manuscript_id, output_path) -> None:
    from nermai.evidence_log import EvidenceLog

    log = EvidenceLog(manuscript_id)
    path = log.export_signed_bundle(output_path)
    click.echo(f"Wrote signed evidence bundle: {path}")


@main.command()
@click.argument("file_path", type=click.Path(exists=True))
@click.option("--index-path", default=None)
@click.option("--interval", default=2.0, help="Seconds between checks for file changes.")
def watch(file_path, index_path, interval) -> None:
    """Check-on-save: re-run the check every time FILE_PATH changes on disk."""
    ensure_workspace()
    index_path = index_path or _default_index_path()
    path = Path(file_path)
    last_mtime = None
    click.echo(f"Watching {path} - save the file to re-check. Ctrl-C to stop.")
    try:
        while True:
            mtime = path.stat().st_mtime
            if mtime != last_mtime:
                last_mtime = mtime
                idx = InvertedIndex(index_path)
                try:
                    result = run_check(str(path), idx, CheckOptions())
                    report = result.report
                    click.echo(
                        f"\n[{time.strftime('%H:%M:%S')}] matched ratio "
                        f"{report.overview.overall_ratio:.1%}, {len(result.style_issues)} style issues, "
                        f"{len(result.hidden_findings)} hidden-content findings."
                    )
                except Exception as exc:
                    click.echo(f"Check failed: {exc}", err=True)
                finally:
                    idx.close()
            time.sleep(interval)
    except KeyboardInterrupt:
        click.echo("\nStopped watching.")


@main.command()
@click.argument("file_path", type=click.Path(exists=True))
@click.option("--yes", is_flag=True, help="Confirm you want to send key phrases from this manuscript to the configured web search API.")
def webcheck(file_path, yes) -> None:
    """Optional web similarity check (off by default - see README privacy section).

    Sends only a handful of short, verbatim sentences (never the whole manuscript) to a search
    API you configure yourself via NERMAI_WEB_SEARCH_ENDPOINT and the key env var named by
    PrivacyPolicy.web_search_api_env_var (default NERMAI_WEB_SEARCH_API_KEY). Nothing is sent
    without --yes.
    """
    from nermai.config import PrivacyPolicy
    from nermai.parsing.sandbox import parse_file_sandboxed
    from nermai.websearch import check_key_phrases, is_configured, select_key_phrases

    policy = PrivacyPolicy(allow_web_similarity_check=yes)
    doc = parse_file_sandboxed(file_path)
    phrases = select_key_phrases(doc, policy)

    if not yes:
        click.echo(f"This would send {len(phrases)} short phrases from this manuscript to a web search API:")
        for p in phrases[:5]:
            click.echo(f"  - \"{p}\"")
        click.echo("\nRe-run with --yes to actually send them. Nothing has been sent.")
        return

    if not is_configured(policy):
        click.echo("No web search API is configured. Set NERMAI_WEB_SEARCH_ENDPOINT and "
                    f"{policy.web_search_api_env_var}. Nothing was sent.", err=True)
        return

    click.echo(f"Sending {len(phrases)} phrases to the configured web search API...")
    for result in check_key_phrases(doc, policy):
        click.echo(f"\n\"{result.phrase}\"")
        for hit in result.hits:
            click.echo(f"  - {hit.title} <{hit.url}>")


@main.group()
def assist() -> None:
    """Optional AI helpers: explain a match, suggest a rewrite direction, translate text.

    Off by default - requires NERMAI_AI_BASE_URL (and NERMAI_AI_API_KEY unless using a local
    model server) plus --yes on every call. Never generates a ready-to-paste rewrite.
    """


@assist.command("explain-match")
@click.argument("report_json_path", type=click.Path(exists=True))
@click.argument("match_id")
@click.option("--yes", is_flag=True, help="Confirm sending this match's two short passages to the configured AI provider.")
def assist_explain_match(report_json_path, match_id, yes) -> None:
    import json

    from nermai.ai_assist import explain_match
    from nermai.config import PrivacyPolicy

    report = json.loads(Path(report_json_path).read_text(encoding="utf-8"))
    match = next((m for m in report.get("matches", []) if m["match_id"] == match_id), None)
    if not match:
        click.echo(f"No match with id {match_id} in this report.", err=True)
        raise SystemExit(1)
    if not yes:
        click.echo("Re-run with --yes to send this match's draft/source passages to the configured AI provider.")
        return
    policy = PrivacyPolicy(allow_ai_assist=True)
    click.echo(explain_match(match["draft_text"], match["source_text"], match["match_type"], match["rationale"], policy))


@assist.command("suggest-direction")
@click.argument("text")
@click.option("--yes", is_flag=True, help="Confirm sending this text to the configured AI provider.")
def assist_suggest_direction(text, yes) -> None:
    from nermai.ai_assist import suggest_rewrite_direction
    from nermai.config import PrivacyPolicy

    if not yes:
        click.echo("Re-run with --yes to send this text to the configured AI provider.")
        return
    click.echo(suggest_rewrite_direction(text, PrivacyPolicy(allow_ai_assist=True)))


@assist.command("translate")
@click.argument("text")
@click.argument("target_language")
@click.option("--yes", is_flag=True, help="Confirm sending this text to the configured AI provider.")
def assist_translate(text, target_language, yes) -> None:
    from nermai.ai_assist import translate_text
    from nermai.config import PrivacyPolicy

    if not yes:
        click.echo("Re-run with --yes to send this text to the configured AI provider.")
        return
    click.echo(translate_text(text, target_language, PrivacyPolicy(allow_ai_assist=True)))


@main.command()
@click.option("--host", default="127.0.0.1")
@click.option("--port", default=8420)
def serve(host, port) -> None:
    """Start the local web app (document viewer, side-by-side report)."""
    import uvicorn

    ensure_workspace()
    uvicorn.run("nermai.web.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
