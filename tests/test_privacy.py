import pytest

from nermai.config import PrivacyPolicy
from nermai.fingerprint.index import InvertedIndex
from nermai.pipeline import CheckOptions, run_check


def test_privacy_policy_defaults_are_all_off():
    policy = PrivacyPolicy()
    assert policy.allow_reference_verification is False
    assert policy.allow_web_similarity_check is False
    assert policy.allow_ai_assist is False
    assert policy.network_calls_allowed() is False


def test_privacy_policy_any_flag_enables_network_calls_allowed():
    assert PrivacyPolicy(allow_reference_verification=True).network_calls_allowed() is True
    assert PrivacyPolicy(allow_web_similarity_check=True).network_calls_allowed() is True
    assert PrivacyPolicy(allow_ai_assist=True).network_calls_allowed() is True


def test_run_check_makes_no_network_calls_by_default(tmp_path, monkeypatch):
    """Principle #2: local by default. A full check with the default privacy policy
    must never touch the network for reference verification."""
    draft = tmp_path / "draft.txt"
    draft.write_text(
        "Introduction\n\nThis is an ordinary paragraph with no citations at all.\n\n"
        "References\n\n[1] A. Author, \"Some paper,\" 2020.\n",
        encoding="utf-8",
    )

    def fail(*args, **kwargs):
        raise AssertionError("reference verification must not call the network when disabled")

    monkeypatch.setattr("nermai.references.verify.requests.get", fail)

    index = InvertedIndex(tmp_path / "idx.sqlite")
    try:
        options = CheckOptions(enable_semantic=False, enable_grammar=False, privacy_policy=PrivacyPolicy())
        result = run_check(str(draft), index, options)
        assert result.report.references
        assert result.report.references[0].verification.value == "skipped_offline"
    finally:
        index.close()


def test_deleting_a_report_removes_its_files(tmp_path, monkeypatch):
    import nermai.web.storage as storage
    from nermai.models import new_id

    report_id = new_id("report")  # must match storage's expected "report_<12 hex>" shape

    manuscripts_dir = tmp_path / "manuscripts"
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir(parents=True)
    monkeypatch.setattr(storage, "MANUSCRIPTS_DIR", manuscripts_dir)
    monkeypatch.setattr(storage, "REPORTS_DIR", reports_dir)

    manuscript_src = tmp_path / "upload.txt"
    manuscript_src.write_text("hello", encoding="utf-8")

    manuscript_path = storage.save_manuscript(report_id, manuscript_src, "upload.txt")
    storage.save_report(report_id, {"doc_title": "Test", "source_path": "upload.txt", "generated_at": "now"}, manuscript_path)

    assert storage.load_report(report_id) is not None
    assert manuscript_path.exists()

    deleted = storage.delete_report(report_id)
    assert deleted is True
    assert storage.load_report(report_id) is None
    assert not manuscript_path.exists()
    assert not (manuscripts_dir / report_id).exists()
    assert all(r["report_id"] != report_id for r in storage.list_reports())


def test_storage_rejects_malformed_report_id_as_path_traversal_guard(tmp_path, monkeypatch):
    """A report_id reaches these functions straight from a URL path segment in the web app -
    it must never be trusted to build a filesystem path (e.g. "..\\..\\evil" on Windows)."""
    import nermai.web.storage as storage

    monkeypatch.setattr(storage, "MANUSCRIPTS_DIR", tmp_path / "manuscripts")
    monkeypatch.setattr(storage, "REPORTS_DIR", tmp_path / "reports")

    assert storage.load_report("..\\..\\..\\Windows\\win.ini") is None
    assert storage.delete_report("../../../etc/passwd") is False
    with pytest.raises(ValueError):
        storage.save_report("..\\..\\evil", {"doc_title": "x"})
