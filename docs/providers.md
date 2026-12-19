# Provider contracts that survived contact

Two inference lanes carried a live 16-chapter EN→FR run. This file records what each lane actually
did, including the failures, because a catalog entry is not a contract and a `200 OK` is not a page.

## Lane history

| Lane | Stages | Chapters | Outcome |
|---|---|---|---|
| Gateway A (image-capable chat model) | OCR read + translation, later QA | 12-16 | Delivered; upgraded mid-series when the first vision model proved too weak on ambiguous crops |
| Gateway A, second vision model | vision + translation | 15-16 | Delivered; lane died later (see below) |
| Token Factory lane, VL model | vision + translation | 16-27 | Delivered after the reasoning-starvation fix below |
| Token Factory lane, text model | QA review | 16-27 | Delivered; batches of 10, strict length rule |

## The vision request contract

- One padded crop per request: box ±18 px, capped at 900 px on the long edge, JPEG quality 91.
- One prompt plus one image per request. No system images, no home trees, no unrelated chapter content.
- Strict output: a JSON object `{"en": "...", "fr": "..."}`. Both strings empty means "no readable
  dialogue", which becomes an explicit skip, never a blank paint-over.
- The model reads the image; the OCR transcript is a hint, not the source of truth.

## Reasoning starvation: the failure that looks like success

On first contact, the VL model consumed its whole output budget in `reasoning_content` and returned
`content: ''` with `finish_reason: 'length'`. No HTTP error. A checkpoint written from that response
would have been an empty translation wearing a success flag.

Observed traces on ambiguous OCR fragments:

- `max_tokens: 4000` → 12,072 reasoning characters, empty content.
- `max_tokens: 8000` → 25,057 reasoning characters, empty content.
- `reasoning_effort: low` → did **not** stop the loop.
- `chat_template_kwargs: {"enable_thinking": false}` → returned content. Fixed.

**Rules adopted:**

1. Treat budget starvation (`finish_reason: 'length'` with empty content) as a retryable
   model-output error, never as a valid empty translation.
2. After two consecutive no-content failures, retry the same crop with thinking disabled.
3. Preserve `finish_reason` and reasoning length in the checkpoint history.
4. Test end-to-end with real images before a long batch. A text-only probe proves nothing about a
   vision lane.

## The QA contract

- Text only, batches of 10, `max_tokens: 8000`, temperature 0.
- The response must be a JSON array of exactly the batch length. An observed `8 != 10` batch was
  rejected as an error; zipping a short response onto the batch would have rewritten the wrong speech.
- Resume is pinned by schema version, model id, SHA-256 of the ordered source mapping and the list of
  finished indices. A model or source change starts a fresh pass instead of mixing generations.

## The 401 that was not a credentials problem

Gateway A eventually returned stable HTTP 401 with `USER_INACTIVE`. That is account deactivation.
Repeated requests never heal it, and it is not a missing or rotated key.

**Rules adopted:** stop the dead lane's retries, retain every checkpoint, fail loudly, and move to a
separately validated lane. Never rename a checkpoint file to pretend it came from another provider,
and never pass old translations off as new-provider results. The toolkit does not auto-switch models
and does not scan credential stores for a hidden alternative; model ids are explicit in TOML.

## Retry policy

- Five attempts per bubble, backoff `min(4 * attempt, 20)` seconds.
- No retry on 400, 401, 403, 404, 410, 422: those are decisions, not weather.
- Thinking enabled for the first two attempts, disabled afterwards (see starvation above).
- Network failures and 429/5xx retry; empty-content JSON retries; malformed JSON retries.

## Checkpoint identities

- Vision entry: `{index, ok, en, fr, model}`. Resume only `ok: true`, structurally valid, **and
  matching the configured model id**.
- QA descriptor: `{version, model, source_hash, done: [indices]}`.
- Checkpoint filenames keep the historical lane suffix; the model identity inside the entry is the
  truth. Do not infer a model from a filename.

## What this file is not

It is not an endorsement of any vendor, and not a benchmark. Model ids move, quotas move, accounts
move. Re-probe every lane with real images and real crops before trusting it with a chapter.
