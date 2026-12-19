# Architecture and trusted boundaries

## One serial lane per chapter

```text
 authorized source URL
           │
           ▼
 [prepare] ─── local JPEGs ── RapidOCR ── OCR boxes ── union-find ── bubbles.json
           │                              + local re-OCR (x2 crops)
           ▼
 [dedup]   ─── >50% overlap + >0.7 similarity ── union box, longer text, loser skipped
           ▼
 [vision]  ── box±18px crop ── JPEG JPEG/base64, 900px cap ── OpenAI-compatible vision
           │                              (provider key only from named env var)
           ├────────► vision_nebius.json: atomic checkpoint, provider id, EN/FR pair
           └────────► fr.json: per-OCR-string translation map; explicit skip flags
           ▼
   [QA]  ─── text only, batch of 10 ── independent translation model
           ├────────► fr_qa_nebius.json + indexed, hashed resume descriptor
           └────────► fr.before_qa.json backup (never silently overwrite a different source)
           ▼
 [audit] ─── missing keys / duplicates / tiny artifacts / luminance / verticals / glyphs
           │                     blocking defects ⇒ NO RENDER
           ▼
 [render] ── shape-aware flood-fill ── constrained fit + actual glyph bbox
           │                     ink from ORIGINAL luminance, halo on mixed backgrounds
           ├────────► [vertical.json] ── rotate ── bounded fit ── paste back
           └────────► fr_pages/<N>.jpg
           ▼
 [bundle] ── cover + pages + credits ── contiguous names, JPEG decode, ZIP CRC
           │
           ▼
   native-resolution crop QA (the thing HTTP success cannot prove)
```

No public data outbound except to the **configured content source** and **configured provider endpoint**. Runtime assistant telemetry is outside this toolkit. The code itself has no analytics, beacons, telemetry, provider harvesting, dotfile discovery or project auto-publication.

## Configuration boundary

`config/chapter.example.toml` is the contract. `config/local*.toml` and `.local/` are ignored. A workdir or output archive inside the public Git root is rejected by validation, not merely discouraged. Paths intended for public code and local assets are therefore kept distinct.

Provider resolution is constrained to HTTPS. The code rejects embedded URL credentials, user info, query tokens and URL fragments, as well as private, loopback, link-local or reserved address targets. Local HTTP requires `allow_local_http: true`. This is egress guidance, not an absolute DNS-rebinding security boundary.

The legacy CPU subprocess receives a **minimal environment**, without provider credential variables. Inference stages are imported separately, in the same host process as the caller, and read only the variable named by `key_env`.

## Required local JSON artifacts

### `bubbles.json`

```json
[
  {
    "page": 0,
    "box": [100, 200, 340, 380],
    "text": "source text from OCR; may be noisy",
    "skip": false
  }
]
```

`page` is an integer index. Coordinates use the original image, `x0 < x1` and `y0 < y1`. Skipped art/no-dialogue entries are not painted over. `skip_reason` may record why a bubble was skipped; `duplicate_merged` is written by `webtoon dedup`.

### `vision_nebius.json`

Checkpoint names retain the `nebius` suffix inherited from the working base URL; the model itself is configuration-controlled. Do **not** infer the model from the filename.

Each entry has `{index, ok, en, fr, model}`. Only a structurally valid `ok: true` result with the **current model identity** resumes. Missing/failed results must be retried, never counted as complete translations.

### `fr.json`

A JSON object `{ocr_text: current_french}`. This is the legacy layout contract; exact OCR strings may duplicate between source bubbles. Generic users should treat stable bubble indices as the authoritative checkpoint identifiers; changing the mapping is a schema migration, not a silent rewrite.

Backup files are written before a QA result or an OCR text-key change replaces its contents. Keep backups local.

### `fr_qa_done.json`

```json
{
  "version": 1,
  "model": "your-explicit-model-id",
  "source_hash": "<sha256 of the ordered source mapping>",
  "done": [0, 1, 2]
}
```

The **hash and complete indices** pin a partial QA run to its inputs. A model or source change starts a fresh pass instead of mixing models or applying stale translations.

### `vertical.json`

```json
[
  {"page": 6, "box": [678, 2018, 751, 2305], "fr": "French text for this vertical sign"}
]
```

Vertical CJK signs and other truly narrow columns are routed out of the horizontal fitter. Each block is explicitly verified, rotated on a new canvas, fitted to its real available size, drawn and pasted back. Do not automatically apply this route to upright high-aspect-ratio comic panels just because they are tall.

### `fr_pages/`

Only successfully validated/rendered pages. Missing numbers mean incomplete work, not a smaller chapter. Re-running a pipeline after changing translations without preserving old pages first would silently reuse stale pages; use `--refresh`.

## Reference processor

The `reference/` directory is intentionally executable code, not a fictionally abstract SDK:

- `legacy_renderer.py`: current CPU OCR, clustering, refinement, LaMa cleanup, coloring and typesetting. Its command entry point reads only the orchestrator-provided `WVP_*` variables.
- `lettering.py`: internal OpenCV segmentation, `RowBands`, safe fitting with explicit glyph bboxes, no blind single-line fallback, luminance-based ink selection.
- `overlay_vertical.py`: bounded vertical layout on a rotated canvas with LaMa cleanup.
- `audit.py`: real pre-render rule diagnostics. Outputs contain bounded local OCR snippets; share aggregate counts only when publishing a test report.

The clean orchestration modules (`config`, `dedup`, `provider`, `store`, `privacy`, `archive`, `cli`) are separate from provider inference policy and legacy CPU implementation to make those boundaries auditable, rather than hide key handling inside the comic scripts.

## Completion gates

1. Responses parsed into the required schema and type checked.
2. Every bubble accounted for, including explicit skipped source art.
3. Font coverage and overflow diagnostics done before CPU render.
4. Expected page count and all ZIP entries validated with CRC.
5. **Visual QA of native crops** for accents, clipping, interline spacing, legibility, source residue and contrast.
6. Changes verified on disk, by command output and, for a remote push, by remote API readback.
