# Operations Guide

For first-time setup and normal Telegram usage, start with
[07-running-the-app.md](07-running-the-app.md). This document focuses on server
maintenance, backups, restores, and updates.

This deployment is intentionally limited to one private home server. The bot uses
Telegram long polling, so the host needs outbound HTTPS access but no inbound port,
reverse proxy, or TLS certificate.

## First deployment

Prerequisites are Docker Engine with the Compose plugin and enough disk space for
the SQLite database, retained PDFs, and container image.

```bash
cp .env.example .env
chmod 600 .env
```

Fill the three required values in `.env`: the Telegram bot token, the one allowed
numeric Telegram user ID, and the DeepSeek API key. Never commit or paste this file
into logs or support messages.

PDF validation, OCR, and AI parsing share one configurable total timeout. It
defaults to 600 seconds. Set `NUTRITION_BOT_PLAN_IMPORT_TIMEOUT_SECONDS=900` in
`.env` if a difficult scanned document needs up to 15 minutes, then recreate the
container with `docker compose up --detach --build --force-recreate bot`.

All operator-tunable limits are centralized in `.env.example`, including PDF,
OCR, parser, DeepSeek, history, Telegram concurrency, container resources, and
health-check timings. Do not edit Python constants to tune a deployment. After
changing `.env`, validate and recreate the service:

```bash
docker compose config --quiet
docker compose up --detach --build --force-recreate bot
```

Build and start the bot:

```bash
docker compose up --detach --build
docker compose ps
docker compose logs --tail=100 bot
```

The image runs as UID/GID `10001`, stores all mutable state in the named
`nutrition-plan-bot-data` volume at `/data`, and includes Tesseract English and
Portuguese language packs. The entrypoint applies `alembic upgrade head` before it
executes the long-polling process. Direct application startup applies the same
packaged migration head, so it cannot create an unversioned production schema.
No host port is published.

## Health and routine updates

The container health check does not contact Telegram or DeepSeek. It verifies that
`/data` is writable, SQLite passes `PRAGMA quick_check`, and the database revision
matches the packaged Alembic migration head.

```bash
docker compose ps
docker compose exec bot python -m nutrition_plan_bot.healthcheck
docker compose logs --since=30m bot
```

To update, take a backup first, then rebuild. Compose sends `SIGTERM`, allows 30
seconds for graceful shutdown, and starts only after migrations succeed.

```bash
docker compose up --detach --build
```

If startup fails, inspect `docker compose logs bot`; migration failures leave the
bot stopped instead of running against a partial schema. Roll back by restoring the
pre-update backup and rebuilding the previously known-good source revision.

## Backup

Stop the bot so the SQLite database and PDF directory are copied as one consistent
snapshot. The commands use the already-built application image and create a dated
archive under `./backups`.

```bash
docker compose stop bot
install -d -m 0700 backups
BACKUP="nutrition-data-$(date +%Y%m%d-%H%M%S).tgz"
docker run --rm --user 0:0 --entrypoint sh \
  -v nutrition-plan-bot-data:/data:ro \
  -v "$PWD/backups":/backup \
  nutrition-plan-bot:local \
  -c 'umask 077; tar -czf "/backup/$1" -C /data .' sh "$BACKUP"
docker compose start bot
```

Copy archives to another physical disk. They contain personal nutrition data and
should be encrypted before off-site storage.

`/delete_all CONFIRM` removes live application data only. Backups are deliberately
outside the bot's managed data volume; delete them manually when they should no
longer exist.

## Restore

Restoring replaces the entire persistent volume. Keep the current volume or a
fresh backup until the restored bot passes its health check. Set `BACKUP` to the
archive filename in `./backups` before running these commands.

```bash
BACKUP=nutrition-data-YYYYMMDD-HHMMSS.tgz
docker compose down
docker volume rm nutrition-plan-bot-data
docker volume create nutrition-plan-bot-data
docker run --rm --user 0:0 --entrypoint sh \
  -v nutrition-plan-bot-data:/data \
  -v "$PWD/backups":/backup:ro \
  nutrition-plan-bot:local \
  -c "tar -xzf /backup/$BACKUP -C /data && chown -R 10001:10001 /data"
docker compose up --detach
docker compose exec bot python -m nutrition_plan_bot.healthcheck
```

Do not restore only `nutrition.db` while leaving PDFs from another snapshot; plan
records refer to files in the same `/data` volume.

## Release validation

Before deploying a new revision, run the automated release gates in
`06-validation-matrix.md`. After deployment, complete its manual home-server
checklist. The bot is not accepted for real plan decisions until a representative
nutritionist PDF has also passed the documented page-by-page review.
