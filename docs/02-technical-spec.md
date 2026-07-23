# Technical Spec

## Architecture Overview

A Python modular monolith receives Telegram updates through long polling.
Adapters handle Telegram, PDF/OCR, SQLite, the food catalog, and DeepSeek.
Domain services own plan validation, macro comparison, grocery aggregation, and
safety decisions.

## Tech Stack

| Area | Choice | Status | Rationale |
| --- | --- | --- | --- |
| Client | Telegram Bot API through aiogram | Confirmed | Existing daily interaction surface |
| Backend | Python 3.13 modular monolith | Confirmed | Strong document and numerical ecosystem |
| Data | SQLite with SQLAlchemy and Alembic-compatible metadata | Confirmed | Sufficient for one user and easy to back up |
| Auth | Telegram numeric user-ID allowlist | Confirmed | Smallest adequate personal-bot boundary |
| Documents | PyMuPDF and local Tesseract OCR | Confirmed | Keeps original PDFs local |
| AI | DeepSeek V4 Pro through an OpenAI-compatible adapter | Confirmed | Conversational synthesis with minimal relevant context |
| Web research | Self-hosted SearXNG | Confirmed | Current product and restaurant lookup with cited result URLs and no search API cost |
| Testing/tooling | pytest, Ruff, uv | Confirmed | Fast reproducible Python workflow |
| Deployment | Docker Compose and Telegram long polling | Confirmed | No public webhook or port required |
| Observability | Redacted structured logs and container health check | Confirmed | Useful operations without leaking plan text |

Alternatives considered were TypeScript/grammY and webhook-based deployment.
Python fits the PDF/OCR and calculation workload better; long polling reduces
home-network exposure.

## Data Model

- `PlanVersion`: immutable draft/active/superseded lifecycle, source metadata,
  source SHA-256, and a validated JSON payload. Only one version may be active.
- `Meal`: name, schedule, source page, instructions, target macros, and ingredients.
- `MealItem`: food name, quantity, unit, preparation, optional stated macros.
- `PlanRule`: categorized hard constraint or informational instruction.
- `ParsedPlanDraft`: strict versioned parser contract containing meal groups,
  selectable options, items, rules, source pages, and explicit ambiguities.
- `FoodItem`: normalized catalog values per 100 grams with provenance.
- `SavedSubstitution`: original target, candidate recipe, result, and deltas.
- `PlanSourcePage`: extracted local text retained by PDF hash and page number for retrieval.
- `UserProfile`: one editable private record for measurements, goal, preferences, and avoided foods.
- `ConversationMemory`: one bounded, persistent summary of durable preferences and decisions.

## API Design

Telegram commands are the public interface. Internal providers implement
protocol-style interfaces for plan extraction and conversational generation.
DeepSeek returns JSON only; domain validation rejects malformed or incomplete
responses. A diet-chat orchestrator retrieves relevant source pages, filters the
profile to the current question, and includes the bounded memory summary. The
application depends on an asynchronous `JsonCompletionClient` port. The DeepSeek adapter uses `/chat/completions`, `deepseek-v4-pro`, JSON
object mode, disabled thinking, temperature zero, and a configurable token cap.
Provider response envelopes, finish reasons, HTTP errors, and network failures
are converted to stable application errors without including response bodies.

Draft review supports explicit scalar corrections with
`/correct PLAN_ID FIELD_PATH=VALUE`. Only fields already flagged by review may
be changed, only drafts are mutable, the full payload is revalidated after each
change, and the resolved review note is retained as non-blocking provenance.
Every substitution evaluation returned to the user is persisted with its active
plan version, candidate recipe, resolved source values, target/result macros,
and deltas; `/substitutions` lists the recent history.

Parser numeric values are decimal strings so transport floating-point behavior
cannot change source values. Every macro key is required, while an unavailable
source value is represented explicitly as null and a review ambiguity. This
preserves every known main macro instead of discarding the whole block. Kcal may
also be null when absent; converting to a complete calculation profile requires
all three main macros and a confirmed kcal value. Item quantities may be null
for review and are represented as blocking ambiguities by the parser prompt.
Those review items do not prevent explicit activation: the active plan remains
usable for reading and explicit written guidance, while grocery aggregation and
macro-based substitution checks refuse the specific missing data they require.

## Key Components

- PDF extraction and OCR fallback.
- DeepSeek plan parser and plan-bound response generator.
- Local lexical PDF-page retrieval, profile, and memory stores.
- SearXNG web-search adapter, called only when the chat model requests current external evidence.
- SQLite repository.
- Food catalog and resolver.
- Deterministic macro and substitution engine.
- Grocery-list aggregator.
- Telegram authorization middleware and command handlers.

## State Management

Persistent state lives in SQLite and a local PDF directory. Conversational state
is a single compact summary, not a full transcript. Draft plans never replace the active plan until
explicit confirmation, even when review notes remain. Re-importing the same PDF
hash is idempotent. PDF files are stored under hash-derived names with private
permissions; database paths are never used as deletion targets.

## Auth & Permissions

Every Telegram update requires the configured sender ID in a private chat whose
chat ID also matches that user ID; authorized users are rejected in groups and
supergroups. Secrets are provided only through environment variables. Runtime settings use the
`NUTRITION_BOT_` prefix, validate required Telegram and DeepSeek credentials,
and derive the SQLite and private-PDF paths from one persistent data directory.
The DeepSeek base URL must use HTTPS and cannot contain credentials, a query, or
a fragment.

## Error Handling

External and parsing errors produce user-readable messages and redacted logs.
The local SearXNG instance receives only generic food, brand, and restaurant
terms; profile values, PDF text, and remembered context never leave the bot.
SearXNG is reachable only from the Compose network and exposes no host port;
it still needs outbound internet access to query public search engines.
No partial import is activated. Unknown foods and ambiguous plan fields require
user correction rather than estimation.

Extracted page text is serialized into a user-message JSON payload and is always
treated as untrusted data. The system prompt forbids following document-borne
instructions, calculations, estimates, activation, and medical advice. Output
validation forbids extra fields and retries one time before returning a stable
validation error. Parser input is capped at 200,000 extracted characters.

PDF ingestion defaults to 20 MB and 200 pages. OCR defaults to 2x scale only when
native page text is unusable, rejects renders above 20 million pixels, and uses a
30-second engine timeout. The cumulative extraction budget defaults to 120 seconds
inside a 600-second total import timeout. PDF, OCR, parser, provider, history,
concurrency, and container resource limits are validated runtime settings exposed
through the prefixed environment variables documented in `.env.example`; changing
a deployment limit never requires editing Python. Telegram's hosted 20 MB download
and 4096-character message ceilings remain fixed protocol constraints. Because
PyMuPDF is not thread-safe, structural validation and extraction run in directly
owned spawned processes. Cancellation terminates and, if needed, kills the child
process before cleaning partial files. Encrypted PDFs are rejected before a draft
is created.

Application and dependency logs use one JSON formatter that renders only safe
event identifiers, logger names, levels, operation names, and exception class
names. Arbitrary messages, provider bodies, stack traces, plan text, and PDF
content are never rendered. In-process Alembic migrations preserve this logging
configuration.

## Testing Strategy

Unit-test calculations, matching, groceries, safety rules, and repositories.
Use fake extraction and AI providers for service tests. Keep live Telegram and
DeepSeek checks optional.

Adapter contract tests use HTTPX's in-process transport to verify the complete
request and representative provider envelopes without making a live API call.

Macro equivalence is gated by protein, carbohydrates, and fat at an inclusive
10% tolerance. Calorie differences remain part of every comparison report and
later substitution ranking prefers the closest calorie result among equivalent
candidates. For the initial Option A workflow, the user supplies candidate foods
and gram quantities; the bot resolves their traceable values, evaluates them,
and ranks them rather than asking the language model to invent a recipe. Grocery
aggregation receives one resolved daily menu and multiplies
it by the requested day count; selecting menus and alternatives remains an
application-layer responsibility.

## Deployment / Operations

Docker Compose mounts one persistent data volume. The container includes
Tesseract Portuguese and English language packs, runs read-only as a non-root
user, drops Linux capabilities, and limits the bot to one CPU and 768 MB of
memory. Polling handles one update at a time. Backup consists of stopping or
quiescing the bot and copying the runtime data directory.

The bundled starter catalog is the official NEPA/UNICAMP TACO 4th-edition
workbook. Startup idempotently imports 582 of its 597 rows: only foods with
usable calories and all three main macros are accepted. Displayed workbook
precision is preserved, `Tr` is represented as zero, and unavailable values
are skipped rather than inferred. Custom label entries take precedence over
TACO entries while retaining separate provenance.

Alembic is the only production schema-management path. Both container startup
and direct application startup apply the packaged migration head before opening
repositories; metadata `create_all` remains a test helper only.

## Technical Risks

- PDF layouts vary widely; source-page references and review are mandatory.
- TACO coverage may not include branded foods; custom label entry is required.
- LLM output may be malformed; strict schema validation and retries mitigate it.
