"""The local web app: upload a manuscript, run the check, view an
explainable side-by-side report. Runs entirely on localhost; nothing here
calls out to the network unless the per-document privacy toggles below are
turned on for that specific check.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from nermai.config import APP_NAME, APP_TAGLINE, INDEX_DIR, MAX_UPLOAD_SIZE_MB, ensure_workspace
from nermai.fingerprint.index import InvertedIndex
from nermai.models import MatchType, new_id, to_json
from nermai.pipeline import CheckOptions, run_check
from nermai.report.export import build_checklist, render_html, write_pdf
from nermai.web import storage

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title=APP_NAME)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


def _index_path() -> str:
    return str(INDEX_DIR / "main.sqlite")


def _report_to_dict(report) -> dict:
    return json.loads(to_json(report))


@app.on_event("startup")
def _startup() -> None:
    ensure_workspace()


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    index_stats = {}
    if Path(_index_path()).exists():
        idx = InvertedIndex(_index_path())
        index_stats = idx.stats()
        idx.close()
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "app_name": APP_NAME, "tagline": APP_TAGLINE,
            "index_stats": index_stats, "reports": storage.list_reports()[:10],
        },
    )


@app.post("/upload")
async def upload(
    request: Request,
    file: UploadFile,
    enable_semantic: bool = Form(False),
    enable_grammar: bool = Form(False),
    enable_hidden_content: bool = Form(True),
    enable_ieee_structure: bool = Form(True),
    allow_reference_verification: bool = Form(False),
    custom_vocabulary: str = Form(""),
    password: str = Form(""),
):
    if not Path(_index_path()).exists():
        raise HTTPException(400, "No index built yet - run `nermai index build-demo` first.")

    report_id = new_id("report")
    suffix = Path(file.filename or "upload").suffix
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await file.read()
        if len(content) > MAX_UPLOAD_SIZE_MB * 1024 * 1024:
            raise HTTPException(413, f"File exceeds the {MAX_UPLOAD_SIZE_MB}MB safety limit.")
        tmp.write(content)
        tmp_path = Path(tmp.name)

    manuscript_path = storage.save_manuscript(report_id, tmp_path, file.filename or f"{report_id}{suffix}")
    tmp_path.unlink(missing_ok=True)

    options = CheckOptions(
        password=password or None,
        enable_semantic=enable_semantic,
        enable_grammar=enable_grammar,
        enable_hidden_content=enable_hidden_content,
        enable_ieee_structure=enable_ieee_structure,
        custom_vocabulary=set(w.strip() for w in custom_vocabulary.split(",") if w.strip()),
    )
    options.privacy_policy.allow_reference_verification = allow_reference_verification

    index = InvertedIndex(_index_path())
    try:
        result = run_check(str(manuscript_path), index, options)
    except Exception as exc:
        raise HTTPException(400, f"Could not process this file: {exc}")
    finally:
        index.close()

    report_dict = _report_to_dict(result.report)
    storage.save_report(report_id, report_dict, manuscript_path=manuscript_path)
    return RedirectResponse(f"/report/{report_id}", status_code=303)


@app.get("/report/{report_id}", response_class=HTMLResponse)
def view_report(request: Request, report_id: str):
    report = storage.load_report(report_id)
    if report is None:
        raise HTTPException(404, "Report not found.")
    safe_json = json.dumps(report).replace("</", "<\\/")
    checklist_json = json.dumps(_checklist_from_dict(report)).replace("</", "<\\/")
    return templates.TemplateResponse(
        request,
        "report.html",
        {"app_name": APP_NAME, "report_id": report_id, "report_json": safe_json,
         "checklist_json": checklist_json},
    )


def _checklist_from_dict(report: dict) -> list[str]:
    needs_attention = {
        MatchType.UNCITED_VERBATIM.value, MatchType.UNCITED_PARAPHRASE.value,
        MatchType.CITED_PARAPHRASE.value, MatchType.UNCLEAR.value,
    }
    items = []
    for m in report.get("matches", []):
        eff = m.get("user_override") or m.get("match_type")
        if eff in needs_attention:
            items.append(f"[{eff}] \"{m['draft_text'][:70]}\" - {m['rationale']}")
    for ref in report.get("references", []):
        if ref.get("verification") in ("not_found", "retracted", "partial"):
            items.append(f"[reference] {(ref.get('title') or ref.get('raw_text'))[:70]} is {ref.get('verification')}")
    for f in report.get("hidden_findings", []):
        items.append(f"[hidden content] {f['kind']}: {f['description']}")
    for s in report.get("style_issues", []):
        items.append(f"[style] {s['message']}")
    return items or ["No outstanding issues were found by this check. Review the full report anyway."]


@app.post("/report/{report_id}/match/{match_id}/override")
async def override_match(report_id: str, match_id: str, request: Request):
    body = await request.json()
    new_type = body.get("match_type")
    note = body.get("note", "")
    report = storage.load_report(report_id)
    if report is None:
        raise HTTPException(404, "Report not found.")
    found = False
    for m in report["matches"]:
        if m["match_id"] == match_id:
            m["user_override"] = new_type
            m["user_note"] = note
            found = True
            break
    if not found:
        raise HTTPException(404, "Match not found.")
    storage.save_report(report_id, report)
    return JSONResponse({"ok": True})


@app.get("/report/{report_id}/export/{fmt}")
def export_report(report_id: str, fmt: str):
    report = storage.load_report(report_id)
    if report is None:
        raise HTTPException(404, "Report not found.")

    if fmt == "json":
        return JSONResponse(report)
    if fmt == "html":
        return HTMLResponse(_render_html_from_dict(report))
    if fmt == "checklist":
        return JSONResponse({"checklist": _checklist_from_dict(report)})
    if fmt == "pdf":
        from nermai.web.dictreport import dict_to_report

        tmp_path = Path(tempfile.gettempdir()) / f"{report_id}.pdf"
        write_pdf(dict_to_report(report), tmp_path)
        return FileResponse(str(tmp_path), filename=f"{report_id}.pdf", media_type="application/pdf")
    raise HTTPException(400, "Unknown export format.")


def _render_html_from_dict(report: dict) -> str:
    from nermai.web.dictreport import dict_to_report

    return render_html(dict_to_report(report))


@app.delete("/report/{report_id}")
def delete_report(report_id: str):
    existed = storage.delete_report(report_id)
    if not existed:
        raise HTTPException(404, "Report not found.")
    return JSONResponse({"deleted": True})


@app.get("/reports")
def list_reports():
    return JSONResponse(storage.list_reports())


@app.get("/i18n/{lang}")
def i18n(lang: str):
    path = BASE_DIR / "i18n" / f"{lang}.json"
    if not path.exists():
        path = BASE_DIR / "i18n" / "en.json"
    return JSONResponse(json.loads(path.read_text(encoding="utf-8")))
