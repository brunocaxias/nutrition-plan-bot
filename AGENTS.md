# Repository guidance

- Python source is under `src/nutrition_plan_bot`. `domain` owns calculations and
  plan invariants; `application` owns use cases and ports; `adapters` owns external
  I/O; `presentation` formats interaction; `runtime.py` composes dependencies.
- Setup: `uv sync --group dev`. Checks: `uv run pytest`, `uv run ruff check .`.
- Preserve Decimal-based nutrient calculations, draft/review/activation boundaries,
  authorized-user/private-chat checks, and bounded document processing.
- Evolve persistence with Alembic migrations; test repository behavior and migration
  upgrades rather than silently changing stored formats.
- Mock DeepSeek, Telegram, and search requests in tests. Do not start the production
  bot, contact paid providers, or process real nutrition documents during routine checks.
- Never commit `.env`, Telegram IDs/tokens, private plans, databases, chat/profile data,
  or personal screenshots. Use synthetic fixtures and temporary data directories.
- Preserve the TACO source record and audit redistribution terms before changing
  bundled data. Avoid presenting generated advice as clinically validated.
- Completion requires relevant tests and Ruff, current command/config documentation,
  and explicit disclosure of any live integration or OCR behavior not exercised.
