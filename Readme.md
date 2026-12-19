<div align="center">
<img src="assets/owl-agent.svg" width="144" height="144" alt="Hooded owl, Webtoon Vision agent">

# WEBTOON // VISION

**Local rendering. Explicit egress. Resumable by design.**

`OCR → dedup merge → image-aware EN→FR → QA → glyph audit → shape-aware lettering → ZIP`

</div>

A structured toolkit and field manual for an AI agent translating webtoon speech balloons into French. No raw comic, font, model, credential or paid-artifact is bundled.

> A `200 OK` is not a finished page. Delivery requires layout validation and native-resolution visual checks.

## What ships

- **Configurable source retrieval**, per-chapter download, split-strip OCR and OCR-line clustering.
- **Vision + translation** on tight, padded native crops. OpenAI-compatible endpoint, explicit model ID, no provider discovery behind your back.
- **Duplicate-OCR merge** (`webtoon dedup`): >50% box overlap plus >0.7 text similarity on one page collapses to the union box and the longer transcription; the merged record stays as an explicit skip and translation keys are remapped.
- **Indexed, source-bound QA checkpoints**. Atomic writes, model identity validation and deterministic resume.
- **Actual lettering geometry**: interior segmentation, row-safe fitting, overflow rejection, luminance-based ink and dark halos on mixed panels.
- **Rotation for genuinely vertical signs**, with a separate `vertical.json` route.
- **Pre-render diagnostics**, CRC-verified chapter bundles, repository secret scanning and an opt-in, commit-pinned GitHub Actions recipe.
- **An original SVG agent avatar**: inline, local, no script, external resource or tracking pixel.

## Read the field manual first

- [`docs/architecture.md`](docs/architecture.md): data flow and artifact contracts.
- [`docs/field-notes.md`](docs/field-notes.md): real failure cases from a live series run, with fixes and evidence.
- [`docs/benchmarks.md`](docs/benchmarks.md): delivered-state counts for 16 chapters, recomputed from the final artifacts.
- [`docs/providers.md`](docs/providers.md): the provider contracts that survived contact, including the reasoning-starvation trace and the 401 `USER_INACTIVE` incident.
- [`docs/agent-guide.md`](docs/agent-guide.md): operating rules for autonomous coding/translation agents.
- [`PRIVACY.md`](PRIVACY.md): leave the machine / leave Git / leave the API-client boundary.
- [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md): assets and upstream dependencies.
- [`AGENTS.md`](AGENTS.md): repository-local agent onboarding; includes private setup and verification commands.

## Install

Tested locally with Python 3.12; package support starts at Python 3.11. No `sudo` required.

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
# Minimal tooling (OCR/translation configuration, geometry, archive, tests).
.venv/bin/pip install -e '.[dev]'
# Full local CPU render support in your own local environment:
.venv/bin/pip install -e '.[ocr,render]'
```

`rapidocr-onnxruntime`, OpenCV, fontTools and PyTorch are only needed for the stages that use them. Model weights and fonts are external local assets, deliberately not implicit downloads or Git submodules.

**Install is not a claim of working OCR/render assets.** Supply your authorized font and LaMa model paths in TOML. The repository does not mint or embed a provider key.

## One chapter config

```bash
mkdir -p .local
cp config/chapter.example.toml .local/chapter.toml
# Edit page_base_url, pages, source workdir, fonts, model, cover and credits locally.
```

Use an authorized source URL ending in the per-chapter directory, with pages at `<base>/<index>.jpg`. There is no built-in crawler or consensus-free model selection.

Load the secret **once**, without putting it in the repository:

```bash
# Interactive secret read: never echoed, never persisted by this command.
read -rsp 'Provider API key: ' WVP_API_KEY; echo; export WVP_API_KEY
```

Or load it from your own existing secret manager or local secret file. The config only stores the **name** of the environment variable (`WVP_API_KEY` by default), never its value.

## Per-stage execution

```bash
webtoon check .local/chapter.toml
webtoon prepare .local/chapter.toml   # download + RapidOCR + clustering/refinement
webtoon dedup .local/chapter.toml    # merge duplicate OCR records before vision
webtoon vision .local/chapter.toml   # image crop → exact JSON {en, fr}; resumable
webtoon qa .local/chapter.toml       # bounded QA batches; source hash + indexed resume
webtoon audit .local/chapter.toml    # blocking diagnostics, before committing CPU to render
webtoon render .local/chapter.toml
webtoon bundle .local/chapter.toml   # cover + rendered pages + credits; CRC verified
webtoon scan --repo .                # candidate credential locations, never their values
```

Run all stages serially with `webtoon run .local/chapter.toml`. Concurrent vision jobs are capped at **2**. UI/CLI rendering and OCR are CPU-bound; serialize renders rather than turning a queue into a load-average contest.

Raw chapters and rendered outputs stay in a **board-external workdir** (see `workdir`). Package `site-packages` placement may be inside your virtualenv, never inside the published Git tree.

### Resume behavior

- Vision results are written atomically every five jobs. Only matching-model, `ok: true` and structurally valid entries resume.
- QA records a schema version, the model ID, source hash and finished **indices**, not translated matching words.
- A wrong-size JSON array for a batch is an error. Never zip a truncated response to the wrong source.
- Rendering skips existing output pages. `--refresh` moves old pages to a timestamped backup before rendering.
- Translation fingerprints cannot silently resume a QA pass after a different source/model.

## Verification actually exercised on this project

- **18 unit tests**, source compilation, `ruff check src tests`, and `pyright` with no errors.
- Duplicate-OCR merge covered by unit tests: union box, longer transcription, skip marker, translation-key remap, idempotence and timestamped backups.
- Real package build plus an isolated-wheel installation test.
- Real local RapidOCR on a **two-page synthetic scene**: 4 detected boxes, French black-on-white and white-on-dark lettering, preflight pass, **2 real JPEG renders**, verified 4-entry archive. **Both rendered pages visually reviewed, no defects.**
- Real vertical canvas renderer on a local synthetic panel: `PARCHEMIN / VERTICAL.`, font 15px, 2 lines, native image review and no fitting/contrast defect.
- Original SVG rasterized with CairoSVG and visually reviewed after correcting a code-badge/eye overlap. No external font or remote dependency.
- Current repository secret scan: no high-confidence candidate credentials.

See [`tools/offline_smoke.py`](tools/offline_smoke.py) for the reproducible no-provider local render path and [`expectations/local-verification.json`](expectations/local-verification.json) for the sanitized evidence contract. These proofs are executed on synthetic input, **never** confused with validating 236 published source pages end-to-end without manual review.

## What can be shared publicly

Source, this field manual, schema documentation, original vector avatar, tests and sanitized aggregate counts. **Never publish the source pages, source crops, credentials, `.env`, API request dumps or private working directory.** See the sanitized evidence contract in [`expectations/published-evidence.schema.json`](expectations/published-evidence.schema.json).

For an AI build agent, this repository is a tool and a cautionary operating manual, not an autonomous permission engine. Respect upstream service terms, copyright and content rights.

## Field-tested reality

The geometry and reference processor come from live EN→FR chapter work spanning **236 source pages**, including dark narration boxes, CJK vertical boards, OCR duplicates and a provider switch after upstream account deactivation. Delivered-state counts (16 chapters, 2,541 bubbles, 2,253 QA-reviewed translations, 390 dark and 94 mixed-background bubbles) are in [`docs/benchmarks.md`](docs/benchmarks.md); the provider contracts are in [`docs/providers.md`](docs/providers.md). These are **case notes, not a universal benchmark**. Every chapter still requires a QA pass and source-to-render visual checks. Neither OCR similarity nor a green CI badge proves a page is perfect.

## Status

`0.2.0`, alpha. Strong defaults for security and resumability; a deliberately explicit CPU asset setup instead of hidden downloads. Local execution and unit suites are documented in [AGENTS.md](AGENTS.md).

The CI recipe is available at `tools/github-actions.yml`. To enable it, copy it to `.github/workflows/ci.yml`. The current push token intentionally avoids elevating its scopes to `workflow`; this copy is not yet an active CI job. Do not invent a provider/model combination that has not been tested on your endpoint.

## License

Code and the original SVG: [MIT](LICENSE). Third-party artwork, fonts, weights and titles keep their own rights; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
