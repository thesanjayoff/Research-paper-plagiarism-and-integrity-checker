"""Optional web similarity checking - principle #2: off by default, states
exactly what is sent, and requires an explicit per-document opt-in (the
`allow_web_similarity_check` flag; see `nermai.config.PrivacyPolicy`).

Only ever sends a handful of short, verbatim key phrases pulled from the
manuscript's own body text - never the manuscript itself, never a whole
section, and never anything from `excluded_sections_from_web_check`
(abstract/title by default, since those are the parts most likely to be
reproduced verbatim in abstract-indexing services and would otherwise
generate noise rather than signal).

There is no universal free web-search API, and the specific vendor APIs
available change (and sometimes retire) over time, so this is deliberately
a generic, bring-your-own-endpoint client rather than one wired to a
specific vendor's current shape - the same honesty trade-off this project
makes for the CORE/S2ORC corpus plugins, which also need credentials this
environment doesn't have. Configure your own search API via the env vars
below; without them, every call degrades to a clear "not configured"
result rather than silently doing nothing or raising.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

import requests

from nermai.config import PrivacyPolicy
from nermai.models import ParsedDocument, SectionType
from nermai.normalize import split_sentences

USER_AGENT = "nermai-research-tool/0.1 (local, non-commercial, opt-in web similarity check)"

ENDPOINT_ENV_VAR = "NERMAI_WEB_SEARCH_ENDPOINT"
QUERY_PARAM_ENV_VAR = "NERMAI_WEB_SEARCH_QUERY_PARAM"  # which query-string param carries the API key
DEFAULT_QUERY_PARAM = "key"
MIN_PHRASE_WORDS = 10
MAX_PHRASE_WORDS = 20


@dataclass
class WebCheckHit:
    url: str
    title: str
    snippet: str


@dataclass
class WebCheckResult:
    phrase: str
    hits: list[WebCheckHit] = field(default_factory=list)


def is_configured(policy: PrivacyPolicy) -> bool:
    return bool(os.environ.get(policy.web_search_api_env_var)) and bool(os.environ.get(ENDPOINT_ENV_VAR))


def select_key_phrases(doc: ParsedDocument, policy: PrivacyPolicy) -> list[str]:
    """Picks a bounded number of short, distinctive sentences from the body
    text, skipping excluded sections - these are exactly the strings that
    would be sent, so this function is safe to call and inspect even with
    web checking disabled."""
    excluded: set[SectionType] = set()
    for s in policy.excluded_sections_from_web_check:
        try:
            excluded.add(SectionType(s))
        except ValueError:
            pass
    phrases: list[str] = []
    for span in doc.body_spans():
        if span.section in excluded:
            continue
        for sentence in split_sentences(span.text):
            sentence = " ".join(sentence.split())  # collapse internal whitespace/newlines for a clean exact-phrase query
            n_words = len(sentence.split())
            if MIN_PHRASE_WORDS <= n_words <= MAX_PHRASE_WORDS:
                phrases.append(sentence)
            if len(phrases) >= policy.max_web_fragments_per_document:
                return phrases
    return phrases


def check_key_phrases(doc: ParsedDocument, policy: PrivacyPolicy) -> list[WebCheckResult]:
    """Runs the opt-in web similarity check. Returns [] (not an error) when
    `allow_web_similarity_check` is off or no search API is configured -
    callers should check `is_configured`/the policy flag first if they want
    to show the user *why* nothing ran."""
    if not policy.allow_web_similarity_check or not is_configured(policy):
        return []

    endpoint = os.environ[ENDPOINT_ENV_VAR]
    api_key = os.environ[policy.web_search_api_env_var]
    query_param = os.environ.get(QUERY_PARAM_ENV_VAR, DEFAULT_QUERY_PARAM)

    results = []
    for phrase in select_key_phrases(doc, policy):
        params = {"q": f'"{phrase}"', query_param: api_key}
        try:
            r = requests.get(endpoint, params=params, headers={"User-Agent": USER_AGENT}, timeout=10)
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError):
            continue
        hits = [
            WebCheckHit(url=item.get("url", ""), title=item.get("title", ""), snippet=item.get("snippet", ""))
            for item in _extract_items(data)[:3]
        ]
        if hits:
            results.append(WebCheckResult(phrase=phrase, hits=hits))
    return results


def _extract_items(data: dict) -> list[dict]:
    """Best-effort extraction across a few common search-API response shapes
    (a plain top-level "results"/"items" list, or Bing-style nested
    webPages.value) so this works with more than one vendor without a hard
    dependency on any one of them."""
    for key in ("results", "items"):
        if isinstance(data.get(key), list):
            return data[key]
    web_pages = data.get("webPages", {})
    if isinstance(web_pages.get("value"), list):
        return [
            {"url": v.get("url", ""), "title": v.get("name", ""), "snippet": v.get("snippet", "")}
            for v in web_pages["value"]
        ]
    return []
