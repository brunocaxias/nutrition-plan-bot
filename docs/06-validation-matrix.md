# Validation Matrix

This file is the release evidence index for the requirements in `01-prd.md`.
Automated entries passed together on 2026-07-16 with `222 passed`; the image also
built successfully and passed an in-container migration and health-check smoke
test. Manual entries require the user's real PDF, credentials, or home server.
The locked runtime dependency set was also audited on 2026-07-16 with
`pip-audit`; no known vulnerabilities were found.

## Functional requirements

| Requirement | Validation evidence | Status |
| --- | --- | --- |
| FR-001 — PDF upload up to 20 MB | `test_document_store_accepts_exact_size_limit_and_rejects_next_byte`; `test_document_handler_accepts_exact_20_mb_and_rejects_next_byte`; under-reported body test | Automated pass |
| FR-002 — native text plus OCR fallback | `test_pdf_extractor_preserves_native_text_and_page_number`; `test_pdf_extractor_uses_ocr_when_native_text_is_not_usable`; mixed-page test | Automated pass; real-layout check pending |
| FR-003 — inactive sourced draft | `test_plan_import_creates_an_inactive_draft_and_is_idempotent`; parser source-grounding tests | Automated pass |
| FR-004 — explicit activation only | `test_plan_review_inspects_and_activates_a_reviewed_draft`; full upload/review/correct/activate acceptance journey | Automated pass |
| FR-005 — preserve plan versions | atomic supersession repository test; migrated-runtime restart test; failed-replacement preservation tests | Automated pass |
| FR-006 — local traceable macro calculation | food calculation test; substitution service tests; TACO and custom-label provenance tests | Automated pass |
| FR-007 — main three within inclusive 10%; kcal secondary | exact boundary matrix in `test_each_gated_macro_obeys_the_symmetric_ten_percent_boundary`; kcal ranking test | Automated pass |
| FR-008 — complete substitution comparison and sources | `test_substitution_output_includes_target_and_food_sources`; substitution persistence/source-page tests | Automated pass |
| FR-009 — unknown-food clarification or label values | ambiguous preparation test; custom-label command and precedence tests | Automated pass |
| FR-010 — one selected daily menu repeated by days | plan-grocery selection tests; public grocery acceptance journey | Automated pass |
| FR-011 — plan-bound skipped-meal advice | explicit-rule and escalation tests in `test_plan_advice.py` | Automated pass |
| FR-012 — configured Telegram account only | filter, private-chat, supergroup rejection, and router-level authorization tests | Automated pass; live account check pending |
| FR-013 — delete local personal data | production-wired deletion acceptance journey; repository/document/custom-food purge tests | Automated pass |
| FR-014 — natural-language plan operations | strict substitution, grocery, skipped-meal, ambiguity, and unrelated-field routing tests | Automated pass; live provider check pending |

## Non-functional requirements

| Requirement | Validation evidence | Status |
| --- | --- | --- |
| NFR-001 — no PDF or plan text in logs | redacted JSON formatter tests, including arbitrary application and aiogram messages; migration formatter-survival test | Automated pass |
| NFR-002 — restart without confirmed-data loss | SQLite engine restart, migrated runtime restart, substitution-history restart, migration and health-check tests | Automated pass |
| NFR-003 — DeepSeek failure cannot corrupt or activate | failed-parser cleanup, failed replacement preservation, provider envelope/error tests, inactive-draft acceptance journey | Automated pass |
| NFR-004 — reproducible without an LLM | Decimal domain tests, food arithmetic, grocery aggregation, and substitution comparison tests | Automated pass |
| NFR-005 — no public inbound port | Compose asset test, no `ports` mapping, Telegram long polling runtime test | Automated pass |

## Release gates

Run locally from the project root:

```bash
.venv/bin/ruff format --check src tests
.venv/bin/ruff check src tests
.venv/bin/pytest -q
uv export --frozen --no-dev --no-emit-project --format requirements-txt \
  --output-file /tmp/nutrition-plan-bot-requirements.txt
uvx pip-audit --requirement /tmp/nutrition-plan-bot-requirements.txt
podman build --tag nutrition-plan-bot:verification .
env -u LD_LIBRARY_PATH podman run --rm --entrypoint sh \
  nutrition-plan-bot:verification \
  -c 'alembic upgrade head && python -m nutrition_plan_bot.healthcheck'
```

Docker may replace Podman on the target server.

## Manual acceptance still required

1. Upload the user's real nutritionist PDF. Confirm every extracted meal,
   quantity, main macro, kcal value, rule, ambiguity, and cited page before
   activation. Exercise OCR if the document contains scanned pages.
2. On the target home server, configure real Telegram and DeepSeek credentials,
   start Compose, verify health, send `/help`, upload the reviewed PDF, exercise
   one Option A substitution and one grocery request, restart the container, and
   confirm the active plan remains available.

Do not treat either manual gate as passed until its result and date are recorded
in this file.
