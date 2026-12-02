"""Central configuration for the app. Change APP_NAME here to rebrand the whole app."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# App identity - the single place that names this product.
# ---------------------------------------------------------------------------
APP_NAME = "Nermai"
APP_TAGLINE = "A pre-submission integrity check and writing assistant you can run on your own machine."
VERSION = "0.1.0"

# ---------------------------------------------------------------------------
# Storage layout. Everything lives under WORKSPACE_DIR, entirely local.
# ---------------------------------------------------------------------------
WORKSPACE_DIR = Path(os.environ.get("NERMAI_HOME", Path.cwd() / "workspace")).resolve()
MANUSCRIPTS_DIR = WORKSPACE_DIR / "manuscripts"
REPORTS_DIR = WORKSPACE_DIR / "reports"
INDEX_DIR = WORKSPACE_DIR / "index"
MY_REFERENCES_DIR = WORKSPACE_DIR / "my_references"
MY_EARLIER_PAPERS_DIR = WORKSPACE_DIR / "my_earlier_papers"
CACHE_DIR = WORKSPACE_DIR / "cache"
EVIDENCE_LOG_DIR = WORKSPACE_DIR / "evidence_log"

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
DEMO_CORPUS_DIR = DATA_DIR / "demo_corpus"
SAMPLE_DRAFTS_DIR = DATA_DIR / "sample_drafts"
RULES_DIR = DATA_DIR / "rules"


def ensure_workspace() -> None:
    for d in (
        WORKSPACE_DIR,
        MANUSCRIPTS_DIR,
        REPORTS_DIR,
        INDEX_DIR,
        MY_REFERENCES_DIR,
        MY_EARLIER_PAPERS_DIR,
        CACHE_DIR,
        EVIDENCE_LOG_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Privacy and network policy. Principle #2: local by default, explicit opt-in
# for anything that leaves the machine, per document, every time.
# ---------------------------------------------------------------------------
@dataclass
class PrivacyPolicy:
    allow_reference_verification: bool = False  # sends only DOI/title/author/year to Crossref/OpenAlex/S2
    allow_web_similarity_check: bool = False  # sends short key phrases to a configured search API
    allow_ai_assist: bool = False  # sends flagged passages to a configured AI provider
    ai_provider_env_var: str = "NERMAI_AI_PROVIDER"
    web_search_api_env_var: str = "NERMAI_WEB_SEARCH_API_KEY"
    max_web_fragments_per_document: int = 20
    excluded_sections_from_web_check: tuple[str, ...] = ("abstract", "title")

    def network_calls_allowed(self) -> bool:
        return (
            self.allow_reference_verification
            or self.allow_web_similarity_check
            or self.allow_ai_assist
        )


DEFAULT_PRIVACY_POLICY = PrivacyPolicy()

# ---------------------------------------------------------------------------
# Matching engine defaults
# ---------------------------------------------------------------------------
@dataclass
class MatchingConfig:
    kgram_size: int = 5  # k-grams of tokens for winnowing
    winnow_window: int = 4  # window size for the winnowing minimum selection
    min_match_tokens: int = 10  # below this, a match is "common phrase" territory
    small_match_exclusion_tokens: int = 6  # matches shorter than this are excluded by default
    local_alignment_match_score: int = 2
    local_alignment_mismatch_penalty: int = -1
    local_alignment_gap_penalty: int = -2
    local_alignment_min_score: int = 8
    semantic_similarity_threshold: float = 0.62
    boilerplate_doc_frequency_ratio: float = 0.08  # n-grams seen in >8% of indexed docs are boilerplate
    boilerplate_ngram_size: int = 5
    boilerplate_coverage_for_common_phrase: float = 0.6  # fraction of a match's n-grams that must be boilerplate
    verbatim_similarity_threshold: float = 0.85  # token-identity ratio at/above this => "verbatim or near-verbatim"


DEFAULT_MATCHING_CONFIG = MatchingConfig()

GROBID_URL = os.environ.get("NERMAI_GROBID_URL", "http://localhost:8070")
LANGUAGETOOL_URL = os.environ.get("NERMAI_LANGUAGETOOL_URL", "http://localhost:8081")

PARSER_SANDBOX_TIMEOUT_SECONDS = int(os.environ.get("NERMAI_PARSE_TIMEOUT", "30"))
PARSER_SANDBOX_MAX_MEMORY_MB = int(os.environ.get("NERMAI_PARSE_MAX_MEM_MB", "1024"))
MAX_UPLOAD_SIZE_MB = int(os.environ.get("NERMAI_MAX_UPLOAD_MB", "60"))
MAX_PAGES = int(os.environ.get("NERMAI_MAX_PAGES", "100"))
