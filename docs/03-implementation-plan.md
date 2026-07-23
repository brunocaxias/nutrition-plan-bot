# Implementation Plan

## Conversational nutrition context

- [x] Persist extracted PDF pages, profile data, and a bounded conversation summary locally.
- [x] Add a source-grounded diet chat that uses plan, retrieved pages, relevant profile, and memory.
- [x] Add `/profile` to view and update personal nutrition context.
- [x] Add self-hosted SearXNG research only for current external facts and append source URLs.
- [x] Preserve PDF priority and deterministic grocery/substitution operations.

## Milestones

1. Foundation and documentation.
2. Plan ingestion and persistence.
3. Deterministic nutrition services.
4. Telegram interaction layer.
5. Deployment and validation.

## Task Breakdown

- [x] Create the implementation repository structure.
- [x] Define runtime settings.
- [x] Define initial domain schemas and SQLite plan-version persistence.
- [x] Implement bounded PDF extraction, OCR fallback, and local document storage.
- [x] Implement DeepSeek adapter and strict structured parsing.
- [x] Implement macro comparison and grocery aggregation.
- [x] Implement Telegram commands and authorization.
- [x] Add Docker deployment and starter food catalog.
- [x] Add unit and service tests for the implemented slices.
- [x] Pass architecture, deployment, QA, security, comprehensive code, and
  Ponytail reviews; resolve every actionable finding.
- [x] Map every FR and NFR to automated or explicit manual evidence in
  `06-validation-matrix.md`.
- [x] Import the official complete TACO 4th-edition workbook, accepting every
  row with calories and all three main macros.
- [ ] Validate extraction against the user's real nutritionist PDF.
- [ ] Deploy on the target home server and perform a live Telegram smoke test.

## Dependencies

Telegram bot token, Telegram user ID, DeepSeek API key, Docker, and Tesseract.

## Risks

Real PDF layouts and food naming cannot be fully validated without representative
user data. The review workflow and custom-food path are required mitigations.

## Validation Plan

Run Ruff and pytest, then perform an opt-in live smoke test with a redacted PDF
before using the bot for real plan decisions.

The reproducible commands, requirement evidence, and two remaining manual gates
are maintained in `06-validation-matrix.md`.
