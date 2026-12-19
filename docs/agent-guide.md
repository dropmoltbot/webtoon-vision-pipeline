# Operating guide for AI agents

Use this as the source of operational truth when extending the toolkit. Do not blindly trust a prose summary of its code; exercise the parts you touch.

## Core contract

The toolkit must never require a private token, seed, API key or identification document in source, logs, chat output, tests or configuration examples. AI agents may read a credential only from the caller-designated environment variable, and only during a stage that actually uses it.

### Before writing anything

1. Read `AGENTS.md`, `Readme.md`, `PRIVACY.md` and this guide.
2. Establish which command and scope is being tested: `check`, `prepare`, `dedup`, `vision`, `qa`, `audit`, `render`, `bundle` or repository `scan`.
3. Inspect the actual host with inexpensive system tools. Do not assume RAM, GPU, layout library wrappers or network fragments are universal.
4. Check whether the chapter already has resumable checkpoint state. Do not rerun the whole batch merely because one apply function failed.
5. Keep deletions scoped: preserve rendered pages and use `--refresh` or a timestamped local backup instead.

### Golden rule

**A tool call, HTTP request or empty response is not evidence of a finished chapter.**

Detection facts, model results, rendering and visual proof are distinct. A renderer can draw perfectly positioned, invisible text. A geometry test can pass for the same OCR block twice. A provider can return all its tokens as reasoning and no translated JSON. Preserve these distinctions in logs and response documents.

## Agent implementation rules

### Credentials and egress

- Never use `curl` against broad credential catalogs to discover an alternate endpoint. Ask for a new explicit provider if the configured one dies.
- Never send `Authorization` in output/error messages, inline curl commands committed to history, traceback headers or environment dumps.
- Reject URL userinfo/query/fragment credentials in the OpenAI-compatible endpoint, and treat bare console URLs as something to validate, not as an API base.
- Do not send system images, secrets, user home trees or unrelated chapter content alongside a bubble. The vision request is one padded crop plus the translation prompt.
- Use the configured model. Preserve a resume result **only** if it is successful and valid for the same model. Never rename a checkpoint filename to pretend it came from another provider.

### Data handling and source fidelity

- OCR text is a potentially noisy transcript, never proof of what is visually in a balloon. Read the source image before translating when the provider has vision.
- Never invent text to fill a crop, use a stale English source merely because OCR malfunctions, or publish raw transcripts as a public example.
- URLs/watermarks and original advertising art are treated deliberately versus dialogue. Source-title translation and native localization conventions are configuration/editorial decisions, not free-form hallucination.
- Keep `idempotent=True` semantics: repeat a failed or interrupted command without producing cross-mixed checkpoint generations. The QA checkpoint additionally includes a **source hash** in its own metadata.
- Never write a wrong-size response batch by `zip(items, shorter_response)`. Reject length and type mismatches before changing local state.

### Geometry and visual quality

- Fit text into validated row intervals (left *and* right), not a rectangular approximation. If no glyph-size candidate fits, fail; never fall back to a giant overflowing line.
- Use original image luminance for text ink, not assumptions based on background after inpainting. Use halos when the background transitions between light and dark.
- Inspect **native, tight crops** with sufficient context around the box. A downscaled 16,000px strip only proves a file exists.
- Route true vertical inscriptions to `vertical.json`; do not treat a tall webtoon page as vertical handwriting.
- Legacy font machines lack some glyphs; use a font-coverage audit and manually retained diacritic logic. Make sure the accent/hand-written cedilla shares the same ink as the line.

### Background execution

- Use at most two parallel vision workers by default, serialize renders and do not start duplicate jobs after a background hand-off.
- For long jobs, expect to receive completion notification rather than starting a second identical worker every time progress is slow.
- Avoid loose `pkill -f '<pattern>'` in a command that itself contains that pattern. Kill by PID (or a precisely filtered command line) and check who else your pattern can match.
- If the primitive renderer hangs/fails, inspect the traceback/log and checkpoint before rerunning. A skipped output page in the resume loop is expected, not an empty chapter.

### Before a push

Run the complete local tests, package build, source compilation, SVG render and `webtoon scan --repo .`. Inspect `git diff --cached --name-status` and `git diff --cached --check`, and audit content instead of relying only on regex matching. Never silently publish a raw artifact, large binary or log generated from the user's private workdir.

The remote "push succeeded" line is not repository-state confirmation. Read the remote URL, default branch, head SHA and file listing via Git/GitHub API. Check **the pushed commit is what you tested**.

## Version 0.1 boundaries worth improving

- `fr.json` is a legacy text-keyed mapping. Moving to canonical indexed records would avoid duplicate-OCR string ambiguity; use a migration, don't change live checkpoints silently.
- Rigorous confidence scoring (OCR + visual lexicon + translation review) belongs on the backlog, not fabricated into a faux percentage.
- Vertical source recognition remains a human/agent-reviewed list: the narrow-box heuristic alone is insufficient. Font character probing should prefer rendering tools over general unicode-range guesses.
- Tested vendor examples are not endorsements. Introduce new provider interfaces with one live request, not a new abstraction claiming unseen correctness.
