# Decision Log

## 2026-07-16 - Initial Project Direction

### Decision

Build a clean personal-only Telegram bot using a Python modular monolith,
SQLite, local PDF/OCR processing, deterministic macro calculations, DeepSeek V4
Pro, and Docker Compose on a home server.

### Context

The bot must make repeated nutrition-plan logistics easier without replacing
the nutritionist or trusting LLM-generated nutrition numbers.

### Alternatives Considered

- TypeScript with grammY.
- Telegram webhooks.
- Automatic PDF activation.
- LLM-estimated macros.
- Multi-user product architecture.

### Consequences

The system remains inexpensive, private, and auditable. It requires explicit
plan review and local food data, and it intentionally defers public-product
features.

## 2026-07-16 - Nutrition Data Precedence

### Decision

Use confirmed PDF values first, confirmed custom labels second, and a
TACO-derived local catalog third.

### Context

Food tables and product labels can disagree, and raw/cooked preparation states
change values.

### Alternatives Considered

LLM estimation and online food-database queries.

### Consequences

Results are reproducible and sourceable, while missing or ambiguous foods
require explicit user input.

## 2026-07-16 - Substitution Equivalence and Calorie Closeness

### Decision

Gate substitution equivalence on protein, carbohydrates, and fat independently
within an inclusive 10% tolerance. Always report calories and prefer the closest
calorie result when ranking otherwise equivalent candidates, but do not use
calories as a fourth rejection gate.

### Context

The three main macros can be tracked precisely and control equivalence. Calories
remain nutritionally important, but enforcing them independently would duplicate
information derived largely from those macros and could reject useful matches.

### Consequences

Comparison reports retain exact calorie differences for transparency and future
ranking. A candidate cannot pass when any main macro exceeds tolerance, even if
its calories are close.

## 2026-07-16 - Grocery List Menu Selection

### Decision

For the initial MVP, aggregate one explicitly selected daily menu repeated for
the requested number of days. Do not include unselected meal alternatives.

### Context

The plan documents do not yet define weekday rotations or automatic selection
among mutually exclusive alternatives.

### Consequences

Grocery totals are predictable and cannot silently over-count alternatives. The
selection policy remains outside the pure aggregator so weekday rotations can be
introduced later without replacing its arithmetic.

## 2026-07-16 - User-Supplied Substitution Candidates (Option A)

### Decision

For the initial implementation, require the user to name each replacement
candidate, ingredient, and gram quantity. Resolve nutrition values locally,
compare every candidate with the active meal, and rank the results. Do not have
the language model invent replacement recipes or quantities.

### Context

The user selected Option A for now and asked that the approach remain replaceable
if it proves inconvenient. Candidate generation would add model judgment and a
larger food-selection policy that has not been approved.

### Consequences

Comparisons remain deterministic and traceable, while an incomplete request such
as "replace lunch" asks for candidate details. A future generator can be added
before the existing evaluation service without changing macro equivalence or
food-source resolution.

## 2026-07-16 - Plan Version Persistence and PDF Boundaries

### Decision

Persist each imported plan first as an immutable draft with source metadata,
SHA-256 identity, and a validated JSON payload. Activation atomically
supersedes the prior active version. Keep the payload generic until the strict
DeepSeek parser contract defines stable normalized meal and rule schemas.

Store accepted PDFs locally under hash-derived filenames with private
permissions. Validate structure and encryption before final persistence, and
bound file size, page count, OCR pixel count, and OCR execution time.

### Context

The review-and-confirm workflow requires historical versions and prevents an
unreviewed import from changing live answers. The parser schema is not yet
implemented, so premature relational meal tables would encode assumptions that
may need immediate migration.

### Consequences

Duplicate imports are idempotent, exactly one plan can be active, and future
normalized tables can be introduced behind the repository port. Resource limits
reject unusually large documents and remain configurable for real-plan testing.

## 2026-07-16 - Strict Plan Parser Contract

### Decision

Place a provider-neutral asynchronous JSON-completion port between application
parsing and DeepSeek. Validate model output against a frozen, extra-forbidden,
versioned schema before it can become a draft payload. Represent numeric source
values as decimal strings and preserve page references on meals, options, items,
rules, and ambiguities.

Every macro key remains mandatory inside a macro block, but an unavailable value
is explicit null plus an ambiguity. This preserves the other exact values rather
than discarding the block. A complete `MacroProfile` still requires all three
main macros and confirmed kcal.

### Context

DeepSeek JSON mode guarantees a JSON object, not semantic compliance with the
application schema. Nutrition PDFs are also untrusted external input and can
contain text that resembles instructions to the model.

### Consequences

Malformed, truncated, filtered, or incomplete responses cannot cross the parser
boundary. The complete prompt treats PDF text as data, forbids estimation and
medical advice, and records uncertainty explicitly. The current DeepSeek adapter
can be replaced without changing parser or nutrition-domain code.

## 2026-07-16 - Reviewed Draft Corrections and Substitution History

### Decision

Allow only fields flagged during draft review to be corrected through a scalar
`FIELD_PATH=VALUE` command. Revalidate the complete payload, retain a resolved
non-blocking review note, and never permit changes after activation. Persist each
substitution evaluation with the active plan, candidate recipe, resolved food
sources, macro result, and deltas.

Use Alembic as the only production schema-management path. Package migrations
with the application and apply them before repositories are constructed.

### Context

Architecture review found that blocked drafts had no recovery path, evaluated
substitutions disappeared after restart, and direct startup could bypass
migration versioning.

### Consequences

Users can resolve reviewed uncertainty without silently replacing source data,
substitution outputs remain auditable and deletable with their plan, and every
supported startup path has a versioned database.

## 2026-07-16 - Isolated PDF Processing and Redacted Operations

### Decision

Run PyMuPDF validation and extraction in directly owned spawned processes, wrap
the complete save/extract/parse import in a hard timeout, and forcibly terminate
stuck workers. Restrict Telegram use to the authorized user's private chat,
require an HTTPS-only credential-free DeepSeek base URL, and emit redacted JSON
events instead of arbitrary log messages.

### Context

Security and final code reviews identified unsupported PyMuPDF threading, soft
timeouts that could leave a worker running, group-chat exposure, endpoint
exfiltration risk, and logging configuration that Alembic could replace.

### Consequences

One upload may pay process-startup overhead, which is acceptable for a
single-user bot. A malformed or stuck PDF cannot freeze the polling loop beyond
the bounded cleanup window, and operational logs remain useful without carrying
nutrition-plan content.

## 2026-07-17 - Centralized Runtime Limits

### Decision

Expose every operator-tunable processing and deployment limit through validated
`NUTRITION_BOT_*` environment settings. Inject those values into Telegram, PDF
storage, OCR extraction, parser retries, DeepSeek HTTP calls, plan import,
substitution history, polling concurrency, and Docker Compose resources.

Keep external protocol ceilings and internal correctness invariants fixed. In
particular, the hosted Telegram PDF and message-size ceilings cannot be raised by
application configuration.

### Consequences

Normal tuning now requires only an `.env` change and container recreation. Invalid
zero, negative, blank, or above-platform values fail during startup instead of
producing inconsistent limits across adapters.

## 2026-07-20 - Conversational Diet Context

### Decision

Evolve the bot into a natural diet chat. Retrieve locally stored PDF pages,
relevant confirmed profile fields, and a compact conversation summary for each
answer. The nutritionist PDF always wins over every other source.

Use a private SearXNG service only for current external food, product, and
restaurant facts; show the returned URLs and never send personal measurements,
memory, or PDF text to the search service.

### Context

The earlier command-first design could not answer normal questions, explain the
plan flexibly, or account for personal preferences such as lower acidity and
fewer ultra-processed foods.

### Consequences

The bot remains a private, modular SQLite application without a vector database
or full chat transcript. It can provide practical examples while preserving
professional-plan authority and safety boundaries.

## 2026-07-20 - Self-hosted Web Research

### Decision

Replace the paid Tavily web-search API with SearXNG running as a second private
Docker Compose service. The bot calls it through the internal service URL and
SearXNG has no host port.

### Context

The application is for one user and should minimize recurring third-party
service costs. Local document extraction, SQLite storage, and now web-search
aggregation can run on the same home server.

### Consequences

No search-provider API key or paid search account is required. The operator must
set one local cryptographic SearXNG secret and budget CPU/RAM for the extra
container. SearXNG still contacts public search engines, so an answer can depend
on their availability and source quality. DeepSeek remains the separate language
model provider.
