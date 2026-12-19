# Field notes from live English → French lettering

This records a real working session, not a fictional product benchmark: **BHKY, chapters 12–27, 236 source pages** with local CPU rendering. Multiple delivery passes taught lessons that text-only model tests fail to reveal. The corresponding archive pages are intentionally not in this repository.

## 1. A model that is correct on paper can be invisible in production

### Black ink on black narration boxes

The renderer drew `(0,0,0)` in every box. A flood-fill/fitting success says nothing about contrast. A dedicated audit counted dark source regions chapter by chapter; the delivered state carries **390 dark and 94 mixed-background bubbles** across the sixteen chapters ([benchmarks](benchmarks.md)). The first three chapters exposed the defect immediately after passing a layout test, but French over dark original lettering was unreadable.

**Fix:** `ink_for(gray, box)` selects the ink from the median original luminance inside the intended box. White ink at median <110, black otherwise. The same color must be used for manually drawn cedillas. Check native crops before shipping, and reprocess **every affected already-delivered chapter**, not only the one where the defect was noticed.

### Mixed black and white backgrounds

Median luminance is not enough if a bubble encloses both a white balloon and a black panel: the first translated row can become white on white.

**Fix:** white ink gets a dark halo `stroke_width=max(1, font.size//14)` on mixed backgrounds. These need visual checks, not a global color flip and no inspection.

## 2. Long vision reasoning can produce empty output without an HTTP error

On first Nebius Token Factory evaluation, `nvidia/Nemotron-3.5-Super-VL` consumed its output budget in `reasoning_content` and returned `content: ''` with `finish_reason: 'length'`. A 2,000 cap was starved on ordinary bubbles; some ambiguous OCR fragments still spun to 12k–25k reasoning characters at 4k–8k.

**Fix:** test end-to-end with actual images before a long batch. Use `max_tokens: 4000` for the proven vision flow; preserve `finish_reason` and inspect reasoning length. After **two** no-content JSON failures, retry with:

```json
{"chat_template_kwargs": {"enable_thinking": false}}
```

`reasoning_effort: low` did not fix the observed loop. Catch budget starvation as a retryable model-output error, not a valid empty translation.

## 3. Provider access and provider model quality are different contracts

An upstream gateway changed from usable image+translation calls to a stable HTTP 401 with `USER_INACTIVE`. That is **account deactivation**, not missing user credentials, and repeated requests will not eventually heal it.

**Fix:** stop the dead-lane retries, retain resume points, fail loudly, and move to a separately validated provider/model rather than passing off old translations as new-provider results. This toolkit neither auto-switches models nor scans credential stores to find a hidden alternative. Model IDs are explicit in TOML, not inferred from endpoint marketing.

For text-only QA, the field flow used `deepseek-ai/DeepSeek-V4-Pro-0813`, `max_tokens: 8000`, temperature `0`, and bounded batches. An observed wrong-length batch (`8 != 10`) had to remain an error; accepting it would potentially rewrite the wrong speech.

**Indexed resume + source hashes** are now required for QA. Pinning by a matching provider-name alone is too weak. The full provider contract, including the reasoning-starvation trace and the QA batch-length rule, is in [providers](providers.md).

## 4. OCR boxes are not safe layout coordinates

RapidOCR needed slices (~1500px high, stride 1300) to avoid downscaled full-strip garbage. Re-OCR around each detected cluster at x2 restores lines that strip-level OCR misses. Coordinates and text remain source-derived guesses, not actual vector balloons.

### Duplicates must be merged before rendering

Refine passes created near-identical records for one text area. Each individual fit could pass, then the renderer overprinted the two. A visible artifact looked like `E POUR` over another line.

**Detection:** >50% overlap of the smaller box with >0.7 normalized text similarity. Verify the source crop, merge to the complete transcription and use their coordinate union. The merge now ships as `webtoon dedup`: union box, longer transcription, loser kept as `skip_reason: duplicate_merged`, translation keys remapped, timestamped backups, idempotent re-runs. Do not blindly intersect only lines inside a single bubble, and do not confuse a large legitimately tall panel with a duplicate.

A single prose block can also be incorrectly split into three when line spacing is large. OCR block reconstruction is an editorial/geometry task, not a translation-model concern.

### Watermarks, noise and tiny text

Real examples that failed safe fitting included `Flamecomics.com` in a 129×23 region and an `UL` noise fragment in 23×22. A forced 8px line or arbitrary overflow is not a valid release.

**Fix:** fail closed (`LayoutError`) for meaningful content. Explicitly inspect and skip tiny watermark/noise artifacts as preserved source art; do not silently erase artwork. `-skip` is not the same as a translation.

## 5. Unsupported glyph = question mark on the page

A decorative `※` in a translated sentence was missing from the selected font, leading to a question-mark-looking glyph that affected the perceived character name. Korean/Chinese OCR-only strings can leak into font rendering if only BOM/cmap safety is treated as a Unicode concern.

**Fix:** filter at provider output boundaries, then audit every translated string against fontTools cmap coverage with an explicit punctuation/accents policy. QA can reintroduce a character after an earlier clean pass, so checking only once is not enough.

## 6. Vertical text needs its own channel

One narrow CJK board in ch26 was rejected by the normal horizontal fitter. Merely marking that a drawable string exists is not typesetting.

The handled flow: inspect the source to establish text and geometry, create an explicit `vertical.json` entry, cleanup the lettering area, rotate 90°, fit French text to the real rotated dimensions, draw and rotate it back. Retain native-resolution QA and a local vertical fixture in upcoming work. Upright speech bubbles that happen to be tall should not be swept into this route.

## 7. Punctuation orphans are a layout bug even when text fits

A French edit moved `?!` to an otherwise empty fourth line. This was not a wrong translation but was visibly poor lettering.

**Fix:** evaluate final lines and glyph bounds; shorten or rephrase with correct meaning when appropriate. After the edit, check punctuation deliberately on the final crop. A formal "no overflow" predicate doesn't cover editorial line balance yet.

## 8. Good task state beats cheap throughput

- One CPU renderer at a time. LaMa plus OCR drove the host toward high load averages and needlessly inflated chapter times.
- Small thread pools for image responses (2), atomic progress persistence, retry on 429/5xx/network failures with bounded sleeps, and idempotent summaries.
- A checkpoint covering *all bubbles* is not proof they succeeded, and a successful request does not guarantee its answer contains JSON.
- Source/data rewriting bugs are often structurally unimportant to the model but catastrophic locally: variable shadowing (`t0` timer/string), malformed conditional defaults in apply steps, and stale render pages are each avoidable with end-to-end tests.
- Report HTTP status plus real payload shape. Never let plausible output become evidence of a completed action.

## Definition of done after a chapter run

1. Source page count is complete and files decode.
2. Every bubble is translated, explicitly skipped, or blocked as a real review error.
3. Model IDs at each checkpoint match the chosen settings.
4. No invalid glyph or vertical content reaches the horizontal fitter.
5. No duplicate OCR overprint / unsafe fitting / contrast loss.
6. Cover → ordered pages → credits is present in a verified ZIP.
7. Native resolution visual checks, including dark and mixed panels.
8. Any re-delivery uses fresh pages from the applied QA, never a stale image cache.

This is an agent aid, not an excuse to automate away reading the result.
