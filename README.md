# Nutrition Plan Bot

A single-user Telegram assistant for importing a nutrition professional's plan,
reviewing its structured representation, and managing plan-related questions and logistics.

The engineering focus is document ingestion, explicit review states, bounded AI
integration, and separation of domain logic from external services. This is a
personal-use application, not a validated clinical decision system.

## Implemented workflow

- Accept a PDF in an authorized private Telegram chat; enforce file/page limits.
- Extract selectable text or use bounded Tesseract OCR in a separate process.
- Ask DeepSeek for structured plan data and persist a versioned draft in SQLite.
- Inspect/correct draft fields, review unresolved items, and explicitly activate a plan.
- Read plans by meal, build grocery lists, inspect evaluated substitutions, and ask plan questions.
- Store conversation/profile context, support web research through SearXNG, and delete local personal data.

The domain includes food/macronutrient calculations and plan version/status rules.
AI is actually used for parsing, natural-language routing, plan questions, and diet chat;
it is not the source of truth for deterministic nutrient arithmetic.

## Architecture

```mermaid
flowchart LR
    T[Authorized Telegram private chat] --> P[Presentation controller]
    P --> A[Application services and ports]
    A --> D[Domain rules]
    A --> S[SQLite and document storage]
    A --> X[PDF extraction and OCR subprocess]
    A --> L[DeepSeek JSON adapter]
    A --> W[SearXNG adapter]
```

Code lives under `src/nutrition_plan_bot/{domain,application,adapters,presentation}`.
SQLAlchemy persistence evolves through Alembic migrations. Runtime composition is
in `runtime.py`; settings are validated by Pydantic. See
[architecture](docs/02-technical-spec.md), [operations](docs/05-operations.md),
and [the validation matrix](docs/06-validation-matrix.md).

## Requirements and setup

Docker Engine with Compose is the documented deployment path. It requires outbound
Telegram/DeepSeek access and API credentials with available provider credit.
For source development: Python 3.13+, `uv`, and Tesseract with Portuguese/English
language data for actual OCR. The Dockerfile installs the OCR dependencies.

```bash
git clone https://github.com/brunocaxias/nutrition-plan-bot.git
cd nutrition-plan-bot
cp .env.example .env
chmod 600 .env
```

Edit `.env` to set `NUTRITION_BOT_TELEGRAM_BOT_TOKEN`,
`NUTRITION_BOT_AUTHORIZED_USER_ID`, `NUTRITION_BOT_DEEPSEEK_API_KEY`, and a
locally generated `NUTRITION_BOT_SEARXNG_SECRET`. Review the remaining limits and
provider/model settings; verify model availability for your own account.

Starting the stack contacts external services and may incur provider costs:

```bash
docker compose up --build -d
docker compose logs --tail=50 bot
docker compose down
```

`down` without `--volumes` retains persisted state. See
[the setup guide](docs/07-running-the-app.md) for configuration and recovery.

## Example interaction

Send a synthetic nutrition-plan PDF as a Telegram document. The bot stores a draft.
Use `/plans`, `/review ID`, and `/plan ID` to inspect it. Correct unresolved items
before `/activate ID`. With an active plan, `/groceries DAYS Meal=Option;...`
creates a shopping list and a question such as “list my breakfast options” uses the
plan question flow. `/delete_all CONFIRM` removes local personal data handled by
the purge service; it cannot retract messages or data held by external providers.

## Privacy, safety, and demonstration boundaries

Only the configured Telegram user in a direct chat is accepted. This is not a
multi-tenant authorization design. PDFs and derived records are private runtime
state; never commit `.env`, database files, plan PDFs, chat logs, or screenshots
containing personal data. Use synthetic documents for public demonstrations.

Telegram transports documents/messages. Extracted plan text, questions, and relevant
context may be sent to DeepSeek; SearXNG/search engines can receive research queries.
Local persistence does not make the complete application offline or confidential
from those services. OCR/model output needs human review. Do not treat generated
advice as clinical validation or a replacement for the original professional's plan.

Container hardening includes a read-only root filesystem, dropped capabilities,
resource limits, and a private data volume. This is not a security certification.
The SearXNG image currently uses `latest`; pinning and compatibility testing remain work.

The bundled TACO workbook has a preserved [source record](src/nutrition_plan_bot/resources/TACO-SOURCE.md).
Dataset redistribution terms and dependency licenses need review before a formal
release; no blanket license has been added.

## Development and tests

```bash
uv sync --group dev
uv run pytest
uv run ruff check .
```

The suite covers domain calculations, use cases, migrations, PDF/OCR boundaries,
Telegram authorization, mocked HTTP adapters, deployment assets, and acceptance journeys.
Passing tests do not verify live Telegram/DeepSeek availability or nutritional correctness.
No CI workflow is currently checked in.

## Roadmap and future evaluation

Prioritize CI, pinned deployment dependencies, a synthetic end-to-end demonstration,
and a reproducible plan-extraction evaluation with human-reviewed expected outputs.
Measure field accuracy, unresolved-item detection, plan-bound answer faithfulness,
latency, and cost. No such benchmark results are claimed here.
