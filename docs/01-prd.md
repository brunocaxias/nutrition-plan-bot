# PRD

## Overview

The product is a private conversational nutrition assistant delivered through
Telegram. A confirmed plan remains above the language model, profile, memory,
and web sources.

## User Personas

- Plan follower: wants quick, reliable substitutions and shopping preparation.

## Core User Journeys

1. Upload PDF, inspect extracted meals and rules, then activate the plan.
2. Describe one or more replacement candidates with quantities and receive
   locally calculated, ranked comparisons with macro deltas.
3. Request groceries for a number of days.
4. Ask what to do after missing a meal and receive only plan-supported guidance.
5. Upload a newer plan without destroying the currently active version.
6. Ask ordinary questions, request examples, or ask for a practical alternative
   while the bot retrieves the relevant plan evidence and personal context.

## Functional Requirements

- FR-001: The user can upload a PDF of at most 20 MB.
- FR-002: The system extracts text and uses OCR when a page lacks usable text.
- FR-003: The system creates an inactive draft containing source-page references.
- FR-004: The user must explicitly activate a reviewed plan.
- FR-005: The system preserves prior plan versions.
- FR-006: The system calculates all macros locally from traceable values.
- FR-007: A substitution is equivalent only when protein, carbohydrates, and
  fat are each within 10%. Calories are reported and used as a secondary
  closeness criterion, but do not independently reject an otherwise equivalent
  substitution.
- FR-008: Every user-supplied substitution candidate displays target, result,
  delta, quantities, target-plan pages, and food-data sources. The bot evaluates
  and ranks candidates but does not invent foods or quantities.
- FR-009: Unknown foods require disambiguation or confirmed label values.
- FR-010: Grocery lists repeat one explicitly selected daily menu for the
  requested day count. Unselected meal alternatives are excluded.
- FR-011: Skipped-meal advice follows explicit plan rules or escalates.
- FR-012: Only the configured Telegram account can use the bot.
- FR-013: The user can delete all locally stored personal data.
- FR-014: Natural-language messages route to plan-bound operations.
- FR-015: The user can ask normal diet questions and receives a source-grounded answer.
- FR-016: The user can view and update a private profile containing measurements,
  goal, preferences, and foods to avoid.
- FR-017: The application retains extracted PDF pages and retrieves relevant pages
  for a question without resending the whole document.
- FR-018: The application may research current restaurant or branded-food facts
  only when needed, prioritizing official sources and showing links.
- FR-019: The PDF overrides profile, memory, general knowledge, and web results.

## Non-Functional Requirements

- NFR-001: Plan text and PDF content must not appear in application logs.
- NFR-002: The application must restart safely without losing confirmed data.
- NFR-003: DeepSeek failures must not corrupt or activate a plan.
- NFR-004: Nutrition calculations must be reproducible without an LLM.
- NFR-005: The bot must not require a public inbound network port.
- NFR-006: The self-hosted SearXNG instance must receive only generic web queries;
  it must never receive profile measurements, memory, or PDF text.

## Edge Cases

- Scanned, mixed, corrupt, password-protected, or oversized PDFs.
- Missing macros, conflicting instructions, or OCR uncertainty.
- Foods with different raw/cooked preparation states.
- A candidate that matches calories but fails protein, carbs, or fat.
- DeepSeek returning malformed JSON or becoming unavailable.
- A plan that contains prompt-injection-like text.

## Acceptance Criteria

- All FR and NFR items have automated or documented manual validation.
- Macro boundary tests pass exactly below, at, and above 10%.
- No plan can become active without a user confirmation command.

## Out of Scope

Multi-user support, billing, dashboards, photos, voice, wearable integrations,
and autonomous dietary coaching.
