import pytest

from nermai.config import CACHE_DIR, PrivacyPolicy
from nermai.models import RefVerificationStatus
from nermai.references.parse import parse_reference_list, parse_single_reference
from nermai.references.verify import verify_reference


def test_parse_single_reference_ieee_style():
    raw = '[1] J. Doe and A. Smith, "A method for testing things," IEEE Trans. Testing, vol. 12, no. 3, pp. 100-110, 2019.'
    ref = parse_single_reference(raw, order=1)
    assert ref.order_in_list == 1
    assert ref.title == "A method for testing things"
    assert ref.year == "2019"
    assert ref.pages == "100-110"
    assert ref.volume == "12(3)"
    assert ref.authors == ["J. Doe", "A. Smith"]


def test_parse_reference_list_order():
    raws = [
        '[1] A. One, "First paper," 2001.',
        '[2] B. Two, "Second paper," 2002.',
    ]
    refs = parse_reference_list(raws)
    assert [r.order_in_list for r in refs] == [1, 2]
    assert refs[0].title == "First paper"
    assert refs[1].title == "Second paper"


def test_parse_reference_extracts_doi_and_url():
    raw = '[1] A. Author, "A title," 2020. doi: 10.1109/5.771073'
    ref = parse_single_reference(raw, order=1)
    assert ref.doi == "10.1109/5.771073"


def test_verify_reference_skipped_offline_by_default_and_no_network_call(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("verify_reference must not touch the network when the privacy policy disallows it")

    monkeypatch.setattr("nermai.references.verify.requests.get", fail)

    ref = parse_single_reference('[1] A. Author, "Some title," 2020.', order=1)
    policy = PrivacyPolicy(allow_reference_verification=False)
    result = verify_reference(ref, policy)
    assert result.verification == RefVerificationStatus.SKIPPED_OFFLINE


class _FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_verify_reference_verified_via_doi(monkeypatch, tmp_path):
    monkeypatch.setattr("nermai.references.verify.CACHE_DIR", tmp_path)

    def fake_get(url, params=None, headers=None, timeout=15.0):
        assert "crossref.org/works/10.1234/example" in url
        return _FakeResponse(200, {
            "message": {
                "title": ["A Method For Testing Things"],
                "DOI": "10.1234/example",
                "author": [{"given": "Jane", "family": "Doe"}],
                "issued": {"date-parts": [[2019]]},
            }
        })

    monkeypatch.setattr("nermai.references.verify.requests.get", fake_get)

    ref = parse_single_reference('[1] J. Doe, "A Method For Testing Things," 2019. doi: 10.1234/example', order=1)
    policy = PrivacyPolicy(allow_reference_verification=True)
    result = verify_reference(ref, policy, polite_delay_s=0)
    assert result.verification == RefVerificationStatus.VERIFIED


def test_verify_reference_retracted(monkeypatch, tmp_path):
    monkeypatch.setattr("nermai.references.verify.CACHE_DIR", tmp_path)

    def fake_get(url, params=None, headers=None, timeout=15.0):
        return _FakeResponse(200, {
            "message": {
                "title": ["RETRACTED: A withdrawn study"],
                "DOI": "10.1234/retracted",
            }
        })

    monkeypatch.setattr("nermai.references.verify.requests.get", fake_get)

    ref = parse_single_reference('[1] J. Doe, "A withdrawn study," 2015. doi: 10.1234/retracted', order=1)
    policy = PrivacyPolicy(allow_reference_verification=True)
    result = verify_reference(ref, policy, polite_delay_s=0)
    assert result.verification == RefVerificationStatus.RETRACTED


def test_verify_reference_never_reports_fabricated_label(monkeypatch, tmp_path):
    """Never claim fabrication - only 'could not be verified' (principle #5/#1 honesty requirement)."""
    monkeypatch.setattr("nermai.references.verify.CACHE_DIR", tmp_path)

    def fake_get(url, params=None, headers=None, timeout=15.0):
        return _FakeResponse(404, {})

    monkeypatch.setattr("nermai.references.verify.requests.get", fake_get)

    ref = parse_single_reference('[1] Nobody, "A completely made up paper title," 2024.', order=1)
    policy = PrivacyPolicy(allow_reference_verification=True)
    result = verify_reference(ref, policy, polite_delay_s=0)
    assert result.verification == RefVerificationStatus.NOT_FOUND
    for status in RefVerificationStatus:
        assert "fabricat" not in status.value
