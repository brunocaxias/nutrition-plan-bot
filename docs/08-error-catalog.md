# Error Catalog and Technical Meaning

This document maps the application's current error behavior as implemented. It
is a factual snapshot, not yet a redesign of the messages. Its purpose is to
make each message understandable and provide a source of truth for a later
error-message improvement plan.

## How to use this catalog

There are three places where an error can appear:

1. **Telegram:** the bot sends the message directly to the authorized user.
2. **Container logs:** the application records a short, redacted event. View it
   with `docker compose logs --tail=100 bot`.
3. **Health check or startup output:** Docker reports the container as unhealthy
   or restarting. Run
   `docker compose exec bot python -m nutrition_plan_bot.healthcheck` when the
   container is running.

The tables use these persistence labels:

- **No new import:** no new draft is added to SQLite. A newly stored PDF is
  deleted during rollback. Existing plans remain unchanged.
- **No change:** the operation validates before writing, or its database
  transaction rolls back.
- **Possible partial cleanup:** deletion spans independent stores and cannot be
  rolled back as one unit.
- **Not knowable from the message:** the generic message represents several
  possible failures, so the logs and database state must be inspected.

## What Telegram exposes

The Telegram boundary sends the original text for expected AI errors,
`LookupError`, and `ValueError`. All other exception types are replaced with:

> The request could not be completed safely. Try again later.

The logs do not contain the PDF text, AI response, API key, filename, patient
identity, field values, unknown extra-field names, or original exception message.
They normally record only bounded event metadata. Parser validation failures also
include one static reason code per failed attempt.

Messages from any Telegram account other than the configured user, and messages
sent in groups, are silently ignored. The sender receives no authorization
error.

## PDF receipt and Telegram download errors

| Message sent to Telegram | Technical meaning | Persistence | What to check now |
| --- | --- | --- | --- |
| `Only PDF nutrition plans are supported.` | The Telegram attachment neither declares the PDF MIME type nor has a `.pdf` filename. | No new import | Send the plan as a PDF document, not an image or another file type. |
| `PDF exceeds the configured N MB size limit.` | Telegram reported a file size over `NUTRITION_BOT_PDF_MAX_SIZE_MB`, or the downloaded bytes exceeded it. Telegram's hosted Bot API imposes a separate 20 MB ceiling. | No new import | Check the configured size and the actual file size. |
| `Telegram could not download the PDF. Please send it again.` | Telegram returned no file or the download request raised an exception before application processing started. | No new import | Retry, then check internet connectivity, the bot token, and `telegram_pdf_download_failed` in the logs. |
| `Telegram download did not return bytes` | The Telegram library returned an unexpected file-like result. This conversion currently occurs outside the normal error wrapper, so the handler may fail without sending this text reliably. | No new import | Treat this as a code defect or Telegram-library incompatibility. |

`PDF received. Downloading it now...` and the later stage updates are progress
messages, not proof that a draft has been saved. A draft exists only after the
final success message identifies its draft number.

## PDF validation, storage, and text extraction errors

Every error in this table is normally sent exactly as written. If it happens
during a new import, the application does not create a draft and attempts to
delete the newly stored PDF.

| Message sent to Telegram | Technical meaning | What to check now |
| --- | --- | --- |
| `content is not a valid PDF` | The bytes do not begin like a PDF, or PyMuPDF cannot parse the file structure. A `.pdf` extension alone is insufficient. | Open and re-export the document with a PDF reader. |
| `password-protected PDFs are not supported` | The PDF is encrypted or requires a password. | Export an unencrypted copy. |
| `PDF page count exceeds the configured limit` | The document has more pages than `NUTRITION_BOT_PDF_MAX_PAGES`. | Increase the configured page limit if the document is trusted, then recreate the container. |
| `PDF has no pages` | The PDF container opened successfully but contains zero pages. | Re-export the original document. |
| `PDF exceeds the configured size limit` | The stored or extracted file is larger than the configured byte limit. This is a second server-side check after Telegram's check. | Check `NUTRITION_BOT_PDF_MAX_SIZE_MB`. It cannot exceed Telegram's 20 MB hosted limit. |
| `PDF storage is unavailable` | The `/data/pdfs` directory could not be created or secured. Common causes are volume permissions, a read-only/missing mount, or disk failure. | Check the `nutrition-plan-bot-data` volume, free disk space, and container logs. |
| `PDF could not be stored` | Creating, writing, syncing, renaming, or securing the temporary PDF failed. | Check disk space, filesystem health, and volume permissions. |
| `managed PDF path is unsafe` | The expected managed path is a symlink, directory, or path outside the configured PDF root. This is a safety check. | Inspect `/data/pdfs` for unexpected filesystem entries. Do not bypass the check. |
| `PDF validation process failed` | The isolated subprocess used to validate the PDF exited unexpectedly or returned an invalid result. | Check memory/CPU pressure and container logs. |
| `PDF file does not exist` | Text extraction began but the managed PDF path was missing. | Check for manual volume changes or concurrent deletion. |
| `PDF could not be opened` | PyMuPDF failed to open a file that had already passed the earlier storage step. | Check for corruption or a changed file in `/data/pdfs`. |
| `PDF text extraction failed on page N` | Native text extraction raised an exception on page `N`. | Inspect or re-export that page. |
| `OCR failed on page N` | The page had too little native text and Tesseract OCR failed or exceeded its per-page timeout. | Check scan quality, installed OCR languages, and `NUTRITION_BOT_PDF_OCR_TIMEOUT_SECONDS`. |
| `page N has no usable text` | Both native extraction and OCR produced fewer usable characters than `NUTRITION_BOT_PDF_MIN_TEXT_CHARACTERS`. | Check whether the page is blank, very low quality, or uses unsupported writing. |
| `PDF extraction exceeded its cumulative time limit` | Native extraction plus OCR exceeded `NUTRITION_BOT_PDF_EXTRACTION_TIMEOUT_SECONDS`. | Increase that setting for a trusted, OCR-heavy plan. |
| `PDF page exceeds the OCR render limit` | Rendering one scanned page at the configured scale would exceed `NUTRITION_BOT_PDF_MAX_OCR_PIXELS`. | Raise the pixel limit, lower `NUTRITION_BOT_PDF_OCR_SCALE`, or re-export the page at a smaller resolution. |
| `PDF extraction process failed` | The isolated extraction subprocess crashed or returned an invalid result. This often points to resource exhaustion or a native-library failure. | Check memory, CPU, Docker restarts, and logs. |

Native-text extraction uses word coordinates to restore visual order. PyMuPDF
tables are accepted only when they contain a credible multi-row, multi-column,
sufficiently populated structure. Accepted tables are serialized with explicit
`[[TABLE_START]]`, `[[ROW_START]]`, `[[CELL_START]]`, `[[CELL_END]]`,
`[[ROW_END]]`, and `[[TABLE_END]]` markers, merged with surrounding prose in
visual order, and removed from the ordinary word stream to prevent duplicate
cell text. Sparse detections and table-detection failures safely fall back to the
spatial word stream. Structural markers never contribute to the native-text
usability threshold, so a table with too little actual cell/prose text still
falls back to OCR. The extractor temporarily uses PyMuPDF's supported
`PYMUPDF_SUGGEST_LAYOUT_ANALYZER=0` switch only around `find_tables()` and then
restores the previous value; this prevents its layout-package recommendation
from contaminating JSON operational logs without suppressing other output. OCR
selection and all existing extraction limits are unchanged.

Deletion-specific storage messages are described separately because their data
effect differs:

| Message | Technical meaning | Persistence |
| --- | --- | --- |
| `managed PDF could not be deleted` | Rollback could not remove one managed PDF. | The draft is not created, but an orphaned PDF may remain. |
| `managed PDFs could not be deleted` | `/delete_all CONFIRM` could not delete one or more managed files. | Possible partial cleanup: database rows may already be gone while some PDFs remain. |

## Complete import timeout

| Message sent to Telegram | Technical meaning | Persistence | What to check now |
| --- | --- | --- | --- |
| `plan import exceeded its total time limit` | PDF validation, text/OCR extraction, and AI structuring did not finish within `NUTRITION_BOT_PLAN_IMPORT_TIMEOUT_SECONDS`. Despite the current wording, hashing, duplicate lookup, progress reporting, and final database save are outside the timed block. | No new import; the new PDF is deleted unless cleanup itself fails. | Raise the limit in `.env`, then run `docker compose up --detach --build --force-recreate bot`. Also ensure the nested PDF and DeepSeek timeouts are not lower than the time they need. |

## DeepSeek and AI response errors

| Message sent to Telegram | Technical meaning | Import behavior | What to check now |
| --- | --- | --- | --- |
| `AI JSON response was truncated` | DeepSeek ended the completion with `finish_reason=length`; the configured output-token allowance was exhausted before the JSON finished. This is about response length, not the PDF's file size. | No new import. The plan parser does not retry this error. | Raise `NUTRITION_BOT_DEEPSEEK_MAX_TOKENS`, recreate the container, and retry. |
| `AI provider authentication failed` | DeepSeek returned HTTP 401. The API key is missing, invalid, revoked, or not accepted. | No new import. | Correct `NUTRITION_BOT_DEEPSEEK_API_KEY` and recreate the container. |
| `AI provider is temporarily unavailable` | One of several conditions occurred: a network/timeout error, HTTP 429, HTTP 500/503, or DeepSeek's `insufficient_system_resource` finish reason. The current message does not distinguish them. | No new import. | Retry once; then check connectivity, provider availability, rate limits, credits, and request/connect timeouts. |
| `AI provider rejected the request` | DeepSeek returned an HTTP error other than 401, 429, 500, or 503. The response body and status are not exposed to Telegram. | No new import. | Check model availability, account permissions, request compatibility, and logs. |
| `AI provider returned an invalid completion envelope` | The HTTP response was successful, but expected fields such as `choices`, `finish_reason`, or message content were absent or had the wrong type. | During plan import this is retried and normally becomes `AI output failed strict plan validation`; a natural-language request can show this exact message. | Retry and check for a provider API-format change. |
| `AI provider did not return a valid JSON object` | The response content was malformed JSON or valid JSON whose top level was not an object. | During plan import this is retried and normally becomes `AI output failed strict plan validation`; a natural-language request can show this exact message. | Retry. Repeated failures indicate model/provider-format trouble. |
| `AI provider response did not complete normally` | DeepSeek returned a finish reason other than `stop`, `length`, or `insufficient_system_resource`. | No new import. | Retry and inspect provider status or model compatibility. |

For ordinary questions about an active plan, an invalid intent-classifier response no longer
reaches Telegram as `AI intent output failed strict validation`. The bot falls back to its
grounded plan-question flow. That flow only answers from the saved structured plan and accepts
only source pages that exist in that plan. If its output cannot pass those checks, Telegram says:

| Message sent to Telegram | Technical meaning | Persistence | What to check now |
| --- | --- | --- | --- |
| `I could not safely answer that from the stored plan. Try /plan to read it directly, or ask your nutritionist if the PDF is unclear.` | The active stored plan was invalid or too large for the configured question context, or the AI answer had an invalid structure, missing source page, or a page not present in the plan. | No change. | Use `/plan` to inspect the relevant meal. If the document is valid but unusually large, raise `NUTRITION_BOT_PLAN_QUESTION_MAX_CONTEXT_CHARACTERS`, recreate the container, and retry. |

The PDF is converted locally to page text using PyMuPDF and Tesseract when OCR
is needed. DeepSeek receives that extracted text and produces structured JSON;
it does not receive or parse the original PDF binary directly.

## Conversational context and web research

| Message sent to Telegram | Technical meaning | What to check now |
| --- | --- | --- |
| `Para responder isso com segurança, preciso pesquisar uma fonte atual. A pesquisa local não está disponível agora. Tente novamente mais tarde.` | The chat needs current external evidence, but its local SearXNG service is not configured in the running application. | Ensure the Compose SearXNG service is running, set `NUTRITION_BOT_SEARXNG_SECRET`, then recreate the stack. |
| `Não encontrei fontes online confiáveis suficientes para responder isso.` | SearXNG returned no usable HTTPS source results. | Try a more specific product, restaurant, country, or portion. |
| `A pesquisa online local está temporariamente indisponível. Tente novamente mais tarde.` | SearXNG could not be reached, or it received a transient error from its own service or a search engine. | Retry later; run `docker compose logs --tail=100 searxng` and check outbound internet access. |
| `Não consegui responder isso com segurança usando o contexto salvo.` | The conversational model returned an invalid response or cited a PDF page outside the stored plan. | Rephrase the question or inspect the plan with `/plan`; repeated failures require logs and prompt review. |

## Plan parser and strict validation errors

| Message sent to Telegram | Technical meaning | Persistence | What to check now |
| --- | --- | --- | --- |
| `extracted document exceeds the parser input limit` | Extracted page text contains more characters than `NUTRITION_BOT_PLAN_PARSER_MAX_DOCUMENT_CHARACTERS`. This is a character/input limit, not a PDF-byte limit. | No new import. | Raise that setting for a trusted document or reduce irrelevant pages. Expect higher AI token use. |
| `AI output failed strict plan validation` | All configured parser attempts failed. The cause category can be a schema mismatch, missing/extra fields, malformed JSON/envelope, an invalid cited page, an ungrounded rule or context-bound numeric value, or a required null without its blocking ambiguity path. | No new import. | Inspect the `plan_parser_attempt_failed` reason codes. Retry once; repeated failures in the same category indicate a stable extraction, prompt, provider, or grounding problem. |

The internal messages `plan output cites a page outside the document` and
`plan rule is not grounded in one cited source unit` are intentionally collapsed into
`AI output failed strict plan validation` after retries. They are not currently
sent to Telegram.

Each failed attempt emits `plan_parser_attempt_failed` with `operation=plan_parser`
and exactly one of these bounded `reason_code` values:

| Reason code | Safe diagnostic meaning |
| --- | --- |
| `response_format` | The provider response was not a valid JSON object/envelope. |
| `schema_missing` | At least one required Pydantic field was absent. |
| `schema_extra` | At least one forbidden extra field was present. The field name is not logged. |
| `schema_type` | A field used the wrong JSON/Pydantic type. |
| `schema_value` | Types were parseable, but a strict value constraint failed, including invalid decimal text. |
| `source_page_out_of_range` | A citation referenced a page not present in the extracted document. |
| `ungrounded_rule` | A complete rule did not occur within one cited ordinary line, table cell, or table row. |
| `ungrounded_numeric` | A non-null quantity or macro value did not have conservative exact, context-bound evidence in one cited source line, table cell, or table row. |

The retry instruction is fixed for each category and never incorporates the
provider exception, validation input, field path, or source content. The final
Telegram-facing message remains unchanged.

After schema validation, grounding removes every extractor-added table, row, and
cell marker from evidence. Markers therefore cannot make a rule or numeric value
appear grounded. Rule and numeric evidence are evaluated in bounded source
units: one ordinary source line, one table cell, or one complete table row.
Evidence is never joined across ordinary lines or across table rows. A rule may
span cells within one serialized row, but it must occur completely within that
row.

If the AI supplies a quantity that is absent from the cited PDF source, the
application replaces it with `null` and adds a blocking review item. When the
exact quantity and unit occur in the cited source but a complex table layout
prevents proving its individual food pairing, the value is retained as
best-effort data and one non-blocking `quantity_association` review note is
added. The three main macros remain strict. The parser also tells the AI to
retain the full source item phrase rather than translate, rename, shorten, or
split it.

Every non-null meal or item macro, including source-reported kcal, must occur as
an exact numeric token in a source unit that contains a conservative Portuguese
or English alias for that specific macro. Single-letter aliases are not used.
The candidate number and macro label must be uniquely nearest to one another;
another macro's nearby number cannot ground the field. A preceding quantity and
unit separated from a later macro label by a clause boundary are not treated as
that macro's value. A macro label structurally associated with words such as
`unavailable`, `missing`, or their supported Portuguese equivalents cannot ground
a number.

For every non-null item quantity, the parser first attempts to associate the
value with the item's exact name in one source unit, which must also contain the
parsed unit when one is present. A recognized English or Portuguese serving,
portion, quantity, amount, or weight label can structurally bind the quantity
when another number appears closer to the item name. The candidate number,
quantity label, parsed unit, and exact item name must resolve to the same item
context. Item contexts follow exact option-item mentions across comma-,
semicolon-, sentence-, and table-cell boundaries; encountering a sibling item
starts that sibling's context. Any candidate structurally bound to a macro label
is excluded from item-quantity evidence. Item names and units are matched
deterministically without translation or fuzzy matching. A number belonging to
another item or macro does not count as strict item evidence merely because it
occurs on the same page, source line, or table row.

If the AI supplies a quantity that has no matching number-and-unit token in the
cited source, the import remains a draft: that quantity is replaced with `null`
and an automatic blocking review item is added. If the number-and-unit token is
present but a complex table prevents proving its individual item pairing, the
quantity is retained as best-effort data with one non-blocking
`quantity_association` review note. The parser also tells the AI to retain the
full source item phrase rather than translate, rename, shorten, or split it.

Likewise, a rule is retained only when its complete text occurs in one ordinary
line, table cell, or table row. A generated rule that cannot meet that proof is
omitted and recorded as a non-blocking review note, rather than being treated as
an instruction or causing the entire import to fail.

Dot-decimal source tokens must match exactly. A comma token is equivalent to a
dot token only when every digit is unchanged and the separator is conservative
and unambiguous; a three-digit fractional/grouping suffix is rejected unless the
whole part is zero. Numbers participating in fractions or common range notation
are also rejected. The application never calculates, rounds, translates, or
changes digits. False rejection into retry and a blocking ambiguity is preferred
to accepting a value with uncertain association.

After schema validation, code completes ambiguity coverage deterministically.
Each null required meal target macro receives a blocking review item at its exact
path, for example `meals[0].target_macros.protein_g`; a completely absent
`target_macros` object receives one parent item at `meals[0].target_macros`.
Each null item quantity receives an item-level path such as
`meals[0].options[0].items[0].quantity`. This happens even when the AI returns
an empty `ambiguities` array, so an otherwise valid PDF import is not rejected
for omitted bookkeeping. Optional `stated_macros` values that are absent from
the source do not require ambiguities. Failed numeric evidence still causes a
category-specific retry. No source content, field value, field path, or exception
text is included in the retry instruction or operational logs.

## Plan review, correction, and activation errors

These operations do not alter an active plan when validation fails. Database
writes use transactions.

| Message sent to Telegram | Technical meaning | Persistence |
| --- | --- | --- |
| `command requires a numeric plan ID` | `/review` or `/activate` was sent without an ID. | No change. |
| `plan ID must be an integer` | The supplied plan ID is not a whole number. | No change. |
| `plan version N was not found` | No database row exists for that plan ID. | No change. |
| `stored plan payload is invalid` | A saved plan row no longer matches the current strict plan schema. This suggests old, corrupted, or manually modified data. | No change. |
| `only draft plans can be activated, got STATUS` | The selected plan is already active or superseded rather than a draft. | No change. |
| `use /correct ID FIELD_PATH=VALUE` | `/correct` is missing its ID or correction section. | No change. |
| `correction must use FIELD_PATH=VALUE` | The correction section has no usable `=` assignment. | No change. |
| `only draft plans can be corrected` | The selected plan is active or superseded. | No change. |
| `correction value cannot be empty` | The application received an empty correction value. The Telegram command parser normally catches this earlier. | No change. |
| `field is not safely correctable` | The final field name is outside the correction allowlist, or the field path could not be safely classified. | No change. |
| `only a field flagged during review can be corrected` | The path was not listed as a review ambiguity or blocking issue. This prevents arbitrary plan editing. | No change. |
| `correction does not satisfy the plan schema` | The supplied value has the wrong type, format, range, or leaves the resulting plan structurally invalid. | No change. |
| `field path cannot be empty` | No path reached the correction service. | No change. |
| `field path is invalid` | The path does not use the supported syntax such as `meals[0].target_macros.protein_g`. | No change. |
| `field path does not resolve to a plan field` | A path segment tries to traverse a value that is not an object/list of the expected kind. | No change. |
| `field path does not resolve to a scalar plan field` | The path ends at a container instead of one editable value. | No change. |
| `field path does not exist` | A named key or list index is absent. | No change. |

## Grocery-list errors

| Message sent to Telegram | Technical meaning | Persistence |
| --- | --- | --- |
| `use /groceries DAYS Meal=Option;...` | The command has no day count. | No change. |
| `grocery day count must be an integer` | The day count cannot be parsed as a whole number. | No change. |
| `grocery day count must be positive` | The day count is zero or negative. | No change. |
| `menu selections must use Meal=Option` | At least one selection has invalid command syntax. | No change. |
| `there is no active plan` | A draft may exist, but no plan has been explicitly activated. | No change. |
| `active plan payload is invalid` | The active database row no longer validates against the current plan schema. | No change. |
| `menu selection references an unknown meal` | A supplied meal name is not in the active plan. | No change. |
| `selected meal option has an unresolved quantity; review it before creating a grocery list` | The selected active option has a missing quantity or unit, so aggregation would be incomplete and unsafe. | No change. |
| `select one option for MEAL` | The meal has multiple choices and no selection was provided. | No change. |
| `option 'OPTION' was not found for meal MEAL` | The selected option name does not match exactly one option in that meal. | No change. |

## Substitution and natural-language errors

| Message sent to Telegram | Technical meaning | Persistence |
| --- | --- | --- |
| `AI intent output failed strict validation` | DeepSeek's classification of the natural-language message did not match the required intent schema. | No change. |
| `intent is not a complete substitution request` | Internal routing reached substitution evaluation without a complete meal/candidate description. | No change. |
| `there is no active plan` | Substitution or skipped-meal guidance requires an explicitly active plan. | No change. |
| `active plan payload is invalid` | The active plan no longer matches the strict schema. | No change. |
| `meal 'NAME' was not found` | The requested target meal does not match exactly one meal in the active plan. | No substitution history is saved. |
| `target meal has no confirmed macros` | The selected meal lacks a complete confirmed macro target, so equivalence cannot be calculated safely. | No substitution history is saved. |
| `food 'NAME' was not found` | An ingredient cannot be resolved in the custom-label or TACO food catalog. | No substitution history is saved. |
| `food preparation must be specified` | The catalog has multiple preparations for that food and the request did not identify one. | No substitution history is saved. |
| `food reference is ambiguous` | More than one catalog item matches the supplied food and preparation. | No substitution history is saved. |

`I need clarification:` is not an exception. It means the natural-language AI
recognized a supported request but identified missing or conflicting details.
Likewise, the response directing medical questions to the nutritionist is an
intent boundary, not a system failure.

## Custom food errors

| Message sent to Telegram | Technical meaning | Persistence |
| --- | --- | --- |
| `use /add_food Name\|Preparation\|kcal\|protein\|carbs\|fat` | The command does not contain exactly six non-empty pipe-separated values. | No change. |
| `calories/protein_g/carbohydrates_g/fat_g cannot be negative` | One supplied nutrition value is below zero. The exact field name replaces the prefix. | No change. |
| `calories/protein_g/carbohydrates_g/fat_g must be finite` | One value is infinity or not a finite decimal. The exact field name replaces the prefix. | No change. |
| `The request could not be completed safely. Try again later.` for non-numeric nutrition values | Python's decimal conversion raises a type that the Telegram expected-error list does not catch. The useful parsing detail is lost. | No custom food is saved. |

## Stored-data consistency errors

These messages are not expected during normal use. They can be sent exactly as
written by `/substitutions` if saved substitution data is corrupt, incomplete,
manually edited, or incompatible with the running application version:

- `saved substitution candidate is invalid`
- `saved substitution candidate ingredients are invalid`
- `saved substitution comparison is invalid`
- `saved substitution difference is invalid`
- `saved substitution ingredients are invalid`
- `saved substitution macros are invalid`
- `saved substitution timestamp is missing`

The read fails without changing the stored rows. Back up the database before
attempting repair. Similar low-level type/invariant failures while rebuilding a
plan or food object can fall into either a specific `ValueError` or the generic
safe message; they indicate stored-data or application-version inconsistency,
not an ordinary command mistake.

## Deletion errors and partial deletion risk

`Deletion cancelled. Use /delete_all CONFIRM to delete local personal data.` is
not an error. It is a safety response when the exact confirmation word is absent.

With the correct confirmation, deletion currently proceeds in this order:

1. plan database rows;
2. substitution/custom-food stores;
3. managed PDF files.

These stores are not enclosed in one cross-store transaction. A failure after an
earlier step can therefore leave a partially deleted state. Known PDF messages
are `managed PDFs could not be deleted`; other unexpected deletion failures use
the generic safe message. Operator-created backup archives are never deleted by
the Telegram command.

## Generic Telegram error

| Message sent to Telegram | Technical meaning | Persistence | What to check now |
| --- | --- | --- | --- |
| `The request could not be completed safely. Try again later.` | Any exception not classified as an expected AI, lookup, or value error. Examples include database/SQLAlchemy failures, invalid decimal syntax, unexpected Telegram result types, OS/process defects, and programming errors. | Not knowable from the message. Database transactions normally roll back, but deletion or filesystem operations may already have completed partly. | Immediately inspect `docker compose logs --tail=100 bot`, note the command/PDF and time, and avoid repeating destructive operations until the cause is known. |

The related log entry is `request_failed`. It currently contains the exception
class but no user-visible error code, processing stage, correlation ID, or
underlying exception message.

Two response-construction errors, `Telegram response cannot be empty` and
`Telegram message limit must be positive`, occur after the current normal error
wrapper. They should be treated as internal defects; Telegram may receive no
useful reply. The message-limit error cannot occur with normal configuration
because the limit is a fixed positive constant.

## Startup and configuration errors

These errors occur before Telegram polling is available. They appear in
`docker compose logs bot`, usually inside a Pydantic validation report.

| Log text or pattern | Technical meaning | What to check now |
| --- | --- | --- |
| Required-field validation for `telegram_bot_token`, `authorized_user_id`, or `deepseek_api_key` | One of the three required `.env` values is absent or cannot be parsed. | Compare `.env` with `.env.example`. |
| `secret cannot be empty` | The Telegram token or DeepSeek key is blank/whitespace. | Fill the corresponding secret. |
| `value cannot be empty` | The DeepSeek model or OCR language setting is blank. | Restore a valid model or language list. |
| `Input should be greater than 0` or equivalent positive-number validation | A configurable numeric limit is zero or negative. | Correct the named `NUTRITION_BOT_*` setting. |
| `Input should be less than or equal to 20` | `NUTRITION_BOT_PDF_MAX_SIZE_MB` exceeds Telegram's hosted 20 MB limit. | Use 20 or less. |
| `base URL must be a valid HTTPS URL` | The DeepSeek base URL is malformed or not HTTPS. | Restore `https://api.deepseek.com` unless intentionally using a compatible secure endpoint. |
| `base URL must be a valid HTTPS URL without credentials or query data` | The base URL embeds credentials, a query, or other prohibited components. | Put the API key only in its secret setting and use a clean base URL. |
| `could not read the TACO workbook` | The bundled food workbook is missing, unreadable, or malformed. | Verify application files/image and inspect the preceding exception class. |
| `TACO food description cannot be blank` | A source row in the bundled workbook has no usable food description. | Restore or correct the bundled workbook. |
| `missing TACO worksheet '...'` | The workbook does not contain the expected worksheet. | Restore the bundled, expected workbook. |
| `bundled TACO workbook did not produce the expected catalog` | Import completed but did not create the required catalog contents. | Treat the image/data bundle as invalid. |

After changing `.env`, apply it with:

```bash
docker compose up --detach --build --force-recreate bot
```

## Health-check errors

The health-check command prefixes these messages with `unhealthy:`. They are not
sent to Telegram.

| Health-check message | Technical meaning |
| --- | --- |
| `Alembic config does not exist: PATH` | The migration configuration is missing from the runtime image/path. |
| `no Alembic migration head is defined` | The packaged migrations contain no current schema revision. |
| `data directory does not exist: PATH` | The configured `/data` directory or volume mount is absent. |
| `data directory is not writable: PATH` | The application cannot create a probe file in the data volume. |
| `data directory write probe could not be removed` | The probe was created but filesystem cleanup failed. |
| `database health timeout must be positive` | The health-check database timeout is zero or negative. |
| `SQLite database does not exist: PATH` | Startup did not create the database, or the wrong volume/path is mounted. |
| `SQLite quick check failed` | SQLite's integrity check did not return `ok`; database corruption is possible. |
| `SQLite database health query failed` | SQLite could not open/query the file or read migration state. |
| `database migration revision does not match the packaged migration head` | The database schema version differs from the application image's expected version. |
| `NUTRITION_BOT_HEALTHCHECK_DATABASE_TIMEOUT_SECONDS must be a positive number` | The environment value cannot be parsed as a positive number. |

## Redacted operational log events

| Event in Docker logs | Meaning |
| --- | --- |
| `request_rejected` | Telegram received an expected AI, lookup, or value error and sent its exact text to the user. |
| `request_failed` | Telegram replaced an unexpected exception with the generic safe message. |
| `telegram_pdf_download_failed` | Downloading the attachment from Telegram raised an exception. |
| `telegram_progress_update_failed` | Editing a progress message failed. Import continues. |
| `telegram_status_replacement_failed` | Editing the existing status message failed; the bot attempts to send a new message. |
| `plan_import_progress_callback_failed` | A progress update failed. Import continues. |
| `plan_parser_attempt_failed` | One parser attempt failed strict response, schema, or grounding validation. Inspect its bounded `reason_code`; no source or output content is logged. |

`RedactedJsonFormatter` emits `reason_code` only when it is one of the values in
the table above. Identifier-shaped unknown values are dropped rather than logged.

## Data saved when an import fails

For a new PDF import, the normal sequence is:

1. calculate its hash and check for an existing plan;
2. validate and save the PDF;
3. extract text/OCR;
4. ask DeepSeek for structured JSON;
5. validate the result;
6. create the draft database row.

Steps 2 through 5 happen before the draft row is created. If any of them fails,
the application deletes the newly saved PDF and does not insert a draft. Existing
active, draft, and historical plans are not changed. If the final database insert
fails, its transaction rolls back and the application also attempts to delete
the PDF.

Two exceptions to remember:

- If rollback deletion itself fails, an orphaned PDF can remain without a draft.
- If the same PDF hash was imported successfully before, the application returns
  the existing plan immediately and does not create another record.

The Docker database is `/data/nutrition.db` and PDFs are under `/data/pdfs`
inside the `nutrition-plan-bot-data` named volume.

## Current diagnostic weaknesses to address later

This catalog exposes the main reasons the current responses often feel
unhelpful:

- one generic message represents many unrelated technical failures;
- messages have no stable error code or incident/correlation ID;
- the final error usually omits the stage that failed;
- `AI provider is temporarily unavailable` combines network, rate-limit,
  provider-server, and resource failures;
- `AI output failed strict plan validation` still hides the category from the
  Telegram response, although parser logs now expose a bounded safe reason code;
- most non-parser redacted logs retain only an exception class and limited safe
  diagnostic context;
- invalid custom-food numbers fall into the generic error;
- one unexpected Telegram download result can escape the normal response wrapper;
- cleanup operations can partially complete without a summary of what was and
  was not deleted.

These are candidates for the later error-message redesign plan. No behavior is
changed by this document.
