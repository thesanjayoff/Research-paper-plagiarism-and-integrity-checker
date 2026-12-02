# Nermai evaluation results

Index used: `D:\Research paper plagiarism and integrity checker\workspace\index\main.sqlite` - 10 source document(s), 45 indexed passages, by collection: {'demo_corpus': 10}.

**Scale note:** this is a small, fast harness run against the bundled demo corpus, not the 200-paper / 500-reference benchmarks described in the README's full evaluation design. Numbers here demonstrate the harness works and give a rough signal, not a publishable result.

## 1. Synthetic obfuscation-level benchmark (lexical + semantic matching)

| Obfuscation level | Precision | Recall | F1 | Granularity | Plagdet | Ground truth | Detected cases |
|---|---|---|---|---|---|---|---|
| verbatim | 1.00 | 0.92 | 0.96 | 2.00 | 0.61 | 2 | 2 |
| light_edits | 1.00 | 0.80 | 0.88 | 2.00 | 0.56 | 2 | 2 |
| word_substitution | 1.00 | 0.87 | 0.93 | 2.00 | 0.59 | 2 | 2 |
| sentence_reordering | 1.00 | 0.75 | 0.85 | 2.00 | 0.54 | 2 | 2 |
| patchwriting | 1.00 | 0.73 | 0.82 | 3.00 | 0.45 | 2 | 2 |
| human_paraphrase | 1.00 | 0.59 | 0.73 | 2.00 | 0.46 | 2 | 2 |
| back_translation | 1.00 | 0.99 | 0.99 | 2.00 | 0.63 | 2 | 2 |

Precision/recall/granularity/plagdet follow the PAN plagiarism-detection shared tasks' character-span definitions (reimplemented in `nermai/eval/metrics.py`).

## 2. False-positive check on honestly-written documents

| Document | Words | Flagged words | Flagged ratio | Non-common-phrase matches |
|---|---|---|---|---|
| honest_1 | 24 | 0 | 0.0% | 0 |
| honest_2 | 27 | 0 | 0.0% | 0 |
| honest_3 | 27 | 0 | 0.0% | 0 |

## 3. Reference verification (live Crossref/OpenAlex lookups)

| Category | Correct | Total | Accuracy |
|---|---|---|---|
| correct | 2 | 3 | 67% |
| altered_year | 1 | 1 | 100% |
| mismatched_doi | 1 | 1 | 100% |
| fabricated | 2 | 2 | 100% |
| retracted | 1 | 1 | 100% |

<details><summary>Per-reference detail</summary>

- [OK] (correct) "Toward unique identifiers" - expected `verified`, got `verified`
- [OK] (correct) "Deep residual learning for image recognition" - expected `verified`, got `verified`
- [MISS] (correct) "Attention is all you need" - expected `verified`, got `partial`
- [OK] (altered_year) "Toward unique identifiers" - expected `partial`, got `partial`
- [OK] (mismatched_doi) "A completely different title entirely" - expected `not_found`, got `not_found`
- [OK] (fabricated) "Quantum Blockchain Synergy for Neural IoT Optimization Frame" - expected `not_found`, got `not_found`
- [OK] (fabricated) "A Study of Nonexistent Cross-Layer Protocols for Imaginary N" - expected `not_found`, got `not_found`
- [OK] (retracted) "Ileal-lymphoid-nodular hyperplasia, non-specific colitis, an" - expected `retracted`, got `retracted`

</details>

## 4. Hidden-content detection

| Document | Expected | Found | All expected detected? | False alarms |
|---|---|---|---|---|
| dirty_pdf | embedded_ai_instruction, tiny_font, white_or_near_background_text | embedded_ai_instruction, suspicious_metadata, tiny_font, white_or_near_background_text | yes | 0 |
| clean_pdf | (none) | suspicious_metadata | yes | 1 |
| dirty_docx | embedded_ai_instruction, white_or_near_background_text | embedded_ai_instruction, suspicious_metadata, white_or_near_background_text | yes | 0 |
| clean_docx | (none) | suspicious_metadata | yes | 1 |
