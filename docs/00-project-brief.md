# Project Brief

## Summary

Create a private Telegram nutrition chat that uses the nutritionist's PDF,
confirmed personal profile, and a compact remembered context as its source of
truth for practical diet questions, alternatives, examples, and logistics.

## Problem

Generic chats lose the plan, personal preferences, and prior decisions. The bot
must make practical suggestions without contradicting the nutritionist.

## Target Users

One adult user following an existing professional meal plan.

## Goals

- Import and review the nutritionist's PDF.
- Calculate transparent macro-equivalent substitutions.
- Generate grocery lists from the confirmed plan.
- Answer skipped-meal questions without modifying treatment.
- Answer natural diet questions from retrieved PDF evidence and show sources.
- Keep an editable private profile and compact preference memory.
- Research current branded or restaurant information only when necessary.
- Run privately on a home server at low recurring cost.

## Non-Goals

- Medical diagnosis or treatment creation.
- Multi-user onboarding, payments, or commercialization.
- Medical diagnosis, treatment, or changes that override the written plan.
- Automatic supplementation or calorie redistribution.

## Constraints

- Telegram text and PDF inputs only.
- One authorized Telegram user.
- DeepSeek V4 Pro for language tasks and a self-hosted SearXNG instance for
  necessary cited web research.
- Local deterministic nutrition calculations.
- Home-server Docker deployment using long polling.

## Success Criteria

- A PDF becomes an inspectable draft and cannot affect answers before confirmation.
- Equivalent meals satisfy the configured per-macro tolerance and show exact differences.
- Grocery lists aggregate confirmed portions for a requested number of days.
- Answers cite PDF pages and online sources when used.

## Assumptions

- Only relevant profile fields may be sent to DeepSeek. SearXNG receives only
  a generic research query, never personal data, memory, or PDF text.
- The source PDF normally contains per-meal macros and instructions.
- The user will correct OCR or extraction ambiguities before activation.

## Open Questions

None for the personal MVP.
