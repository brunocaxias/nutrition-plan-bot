# Running the App Step by Step

This is the beginner-friendly guide for installing, starting, and using the
nutrition plan bot. Docker Compose is the recommended way to run it.

## Where the nutritionist PDF goes

Send the PDF **as a document in your private Telegram chat with the bot**. You do
not need to copy it into the project folder or server manually.

The bot downloads an accepted PDF and stores it automatically in its private
Docker data volume under `/data/pdfs`. It also creates a draft in its SQLite
database. Manually copying a PDF into that directory will not import it because
the corresponding draft and source records would be missing.

The upload limits are:

- PDF format only.
- At most 20 MB.
- At most 200 pages.
- No password-protected or encrypted PDFs.

## 1. Prepare the accounts and keys

You need three external-account values and one locally generated secret before
starting:

1. A Telegram bot token. In Telegram, open the official `@BotFather`, run
   `/newbot`, and follow its instructions.
2. Your numeric Telegram user ID. This is a number, not your `@username`.
3. A DeepSeek API key with available credit.

The bot accepts messages only from the configured numeric user ID in a direct,
private conversation. It deliberately ignores groups and all other accounts.

If you do not know your numeric Telegram user ID, send one message to your new
bot before starting this application. Then run the following local helper and
enter the bot token when prompted. It uses Telegram's official Bot API and prints
the IDs that have messaged the bot without writing the token to a file:

```bash
python3 - <<'PY'
import getpass
import json
import urllib.request

token = getpass.getpass("Telegram bot token: ")
url = f"https://api.telegram.org/bot{token}/getUpdates"
with urllib.request.urlopen(url, timeout=20) as response:
    updates = json.load(response)

seen = set()
for update in updates.get("result", []):
    message = update.get("message", {})
    sender = message.get("from", {})
    if sender.get("id") not in seen:
        seen.add(sender.get("id"))
        print("User ID:", sender.get("id"), "Username:", sender.get("username"))
PY
```

## 2. Install the runtime prerequisite

Install Docker Engine with the Docker Compose plugin on the computer or home
server that will keep the bot running. The server needs outbound internet access
to Telegram and DeepSeek. It does not need a public inbound port, domain, reverse
proxy, or TLS certificate.

Confirm Docker and Compose are available:

```bash
docker --version
docker compose version
```

## 3. Open the project folder

In a terminal, enter the project directory:

```bash
cd /mnt/Dump/Coding/Projects/nutrition-plan-bot
```

If the project is on another computer, use its actual path instead.

## 4. Create the private configuration file

Copy the provided template and make the copy private:

```bash
cp .env.example .env
chmod 600 .env
```

Open `.env` in a text editor and fill these three required values:

```dotenv
NUTRITION_BOT_TELEGRAM_BOT_TOKEN=replace_with_botfather_token
NUTRITION_BOT_AUTHORIZED_USER_ID=replace_with_your_numeric_user_id
NUTRITION_BOT_DEEPSEEK_API_KEY=replace_with_deepseek_api_key
```

Generate a local secret for the self-hosted search service and put it in `.env`.
This is not an account password or paid-service API key:

```dotenv
NUTRITION_BOT_SEARXNG_SECRET=replace_with_a_random_local_secret
```

Generate the value without displaying it in your shell history:

```bash
openssl rand -hex 32
```

Restaurant, fast-food, branded-product, and other current online research then
works through the local SearXNG container. No search-provider account is needed.

Keep the remaining values from `.env.example` unchanged for the first run. In
particular, the configured model is `deepseek-v4-pro` and the data directory is
`/data` inside the container.

Every operator-tunable processing and deployment limit is listed in
`.env.example`. You can copy a setting into `.env`, change only its value, and
recreate the container. The main groups are:

- `PDF_*`: size, pages, OCR pixels, text threshold, render scale, languages,
  per-page OCR timeout, and total extraction timeout.
- `PLAN_PARSER_*`, `PLAN_IMPORT_*`, and `PLAN_QUESTION_*`: parser input/retry,
  whole-import, and grounded-plan-question context limits. The default import timeout
  is 600 seconds (10 minutes).
- `DEEPSEEK_*`: output-token, request-timeout, and connection-timeout limits.
- `SEARXNG_*`: local search URL, result count, request timeout, secret, and its
  container CPU/RAM limits.
- `SUBSTITUTION_HISTORY_LIMIT` and `TELEGRAM_CONCURRENCY_LIMIT`: response-history
  and update-processing limits.
- `CONTAINER_*` and `HEALTHCHECK_*`: Docker CPU, memory, temporary storage,
  shutdown, and health-check limits.

Every name receives the `NUTRITION_BOT_` prefix shown in `.env.example`. For
example, `NUTRITION_BOT_PLAN_IMPORT_TIMEOUT_SECONDS=900` allows 15 minutes.
Telegram's hosted Bot API still has a fixed 20 MB download ceiling, so
`NUTRITION_BOT_PDF_MAX_SIZE_MB` can be lowered but not raised above 20.

Never commit `.env`, paste it into chat, or include it in support logs. The file
is already excluded by `.gitignore`.

## 5. Validate and start the bot

Validate the Compose configuration, build the image, and start it in the
background:

```bash
docker compose config --quiet
docker compose up --detach --build
```

Check its status and health:

```bash
docker compose ps
docker compose exec bot python -m nutrition_plan_bot.healthcheck
```

The health command should print `healthy`. On first startup, the application also
creates or updates the database and loads the bundled TACO food catalog. Compose
also starts SearXNG internally; it has no port open on your computer.

If the container does not become healthy, inspect the redacted operational logs:

```bash
docker compose logs --tail=100 bot
```

## 6. Confirm Telegram communication

Using the Telegram account whose numeric ID is in `.env`:

1. Open a direct, private conversation with the bot.
2. Send `/start` or `/help`.
3. Confirm that the bot returns its command list.

The bot will not answer from another account, a group, or a channel.

## 7. Send and activate the nutrition plan

In the same private Telegram chat:

1. Attach the nutritionist PDF as a Telegram **file/document** and send it.
2. The bot immediately confirms that it received the PDF. That same message is
   updated as the bot downloads it, checks it, extracts text, uses OCR when
   necessary, structures the plan with AI, and saves the draft. These are honest
   processing stages rather than an estimated percentage, because each PDF can
   spend a very different amount of time in OCR and AI processing.
3. The bot replies with a draft ID, for example `Draft #1`.
4. Open the plan reader. It shows one meal at a time without source-page or
   technical-validation clutter:

   ```text
   /plan 1
   /plan 1 1
   ```

   The first command lists meals. The second opens meal 1. The message includes
   the command for the next meal.
5. Review only the unresolved items:

   ```text
   /review 1
   ```

   This gives a short count and the first few items. Open one item at a time
   with `/review 1 ITEM`, for example `/review 1 1`. Use
   `/review_details 1` only when you need the full source-page and technical
   audit trail.
6. Compare the plan with the original PDF. If a review item needs a correction,
   it gives the exact correction command. For example:

   ```text
   /correct 1 meals[0].target_macros.protein_g=40
   ```

7. Run `/review 1` again after each correction. Review notes do not prevent
   activation: they indicate values that cannot be used for exact calculations.
8. Once the meal reader matches the written PDF, activate it:

   ```text
   /activate 1
   ```

Replace `1` with the draft ID returned by your bot. A newly uploaded PDF never
becomes active automatically. Until activation, it cannot replace the current
plan or control nutrition answers.

An active plan with unresolved quantities remains safe to read and use for its
explicit written guidance. Grocery lists refuse only the selected option with an
unknown amount, and substitution comparisons refuse a meal without confirmed
macro targets. This prevents incomplete data from becoming a misleading
calculation.

## 8. Use the active plan

Useful commands include:

```text
/plans
/plan 1
/plan 1 2
/review 1
/review 1 1
/review_details 1
/groceries 7 Breakfast=Option 1;Lunch=Option 2
/skip
/substitutions
/profile
```

After `/start` or `/help`, Telegram also shows buttons for **My plan**,
**Review draft**, **Groceries**, and **Help**. The buttons are shortcuts; the
commands remain available whenever you need a specific plan, meal, or review
item.

Meal and option names in `/groceries` must match the active plan. You can also
write grocery, skipped-meal, and substitution requests naturally. For the
current Option A substitution flow, you must provide the candidate ingredients
and their gram quantities; the bot evaluates them but does not invent a recipe.
For example:

```text
For Lunch, evaluate Candidate A made from 150 g grilled chicken and 100 g cooked rice.
```

You can also ask ordinary questions about the active plan in Portuguese or English.
For example:

```text
Liste para mim minhas opções de café da manhã do plano.
What does my plan say about the pre-workout meal?
```

The answer is restricted to the plan stored by the bot and includes the relevant PDF
page. If the plan does not state something, the bot says so rather than guessing.

Use `/profile` to view your private context or update it, for example:

```text
/profile weight_kg=80; body_fat_pct=18; goal=reduce body fat; preferences=less ultra-processed food; avoid=high-acidity foods
```

The bot uses only profile values relevant to your question. It can also look up
current restaurant or branded-product information through its local SearXNG
instance. Those answers list the online sources used; your profile, remembered
context, and PDF text are never sent to SearXNG. SearXNG itself queries public
search engines, so the generic search terms can be seen by those engines.

If a food is unavailable in the plan or bundled TACO catalog, add confirmed
product-label values per 100 g. The value order is kcal, protein, carbohydrates,
and fat:

```text
/add_food Product name|Preparation|250|20|30|6
```

This bot handles plan logistics, not diagnosis, treatment, or medical advice.
Contact the nutritionist for decisions outside the written plan.

## 9. Stop, restart, or update the app

Restart without deleting data:

```bash
docker compose restart
```

Stop and later start it again:

```bash
docker compose stop bot
docker compose start
```

Rebuild after updating the source:

```bash
docker compose up --detach --build
```

The database and accepted PDFs remain in the named Docker volume
`nutrition-plan-bot-data`. Do not run `docker compose down --volumes` unless you
intend to destroy that stored data. Follow
[05-operations.md](05-operations.md) for backup and restore procedures before
important updates.

## 10. Delete personal data intentionally

To remove live plans, retained PDFs, saved substitutions, and custom food data,
send this exact command in the private Telegram chat:

```text
/delete_all CONFIRM
```

This does not remove operator-created backup archives. Delete those separately
when required.

## Common problems

For the complete mapping of current messages, technical causes, and whether data
is saved, see [08-error-catalog.md](08-error-catalog.md).

- **The bot does not answer:** confirm you are using the configured account in a
  private chat and that `NUTRITION_BOT_AUTHORIZED_USER_ID` is the numeric ID.
- **The container exits:** run `docker compose logs --tail=100 bot` and verify the
  three account values plus `NUTRITION_BOT_SEARXNG_SECRET` in `.env`.
- **The PDF is rejected:** confirm it is an unencrypted PDF under 20 MB and 200
  pages.
- **Plan import exceeds its total time limit:** raise
  `NUTRITION_BOT_PLAN_IMPORT_TIMEOUT_SECONDS` in `.env` (for example, use `900`
  for 15 minutes), then run
  `docker compose up --detach --build --force-recreate bot`.
- **Draft activation is blocked:** run `/review ID`, correct every listed field
  using its exact path, and review again.
- **DeepSeek requests fail:** verify the API key has credit and that the server
  can reach `https://api.deepseek.com`.
- **The wrong plan is active:** use `/plans`, review the intended draft ID, then
  activate that exact version. Previous versions are preserved.
