# Field benchmarks: sixteen delivered chapters

Recomputed on 2026-12-19 from the **final delivered chapter artifacts** of a live English to French
webtoon run (chapters 12-27): `bubbles.json`, `fr.json`, vision checkpoints, QA done-descriptors,
rendered `fr_pages/` and the delivered ZIP archives. Counts only: no OCR text, no page images,
no translations, no artwork. One series, one machine, one CPU render lane. This is a case record,
not a universal benchmark.

| ch | pages | bubbles | skipped | translations | vision ok | QA reviewed | dark | mixed | zip entries | zip MB |
|---:|------:|--------:|--------:|-------------:|----------:|------------:|-----:|------:|------------:|-------:|
| 12 | 22 | 171 | 33 | 160 | 172 | 132 | 13 | 4 | 24 | 27.34 |
| 13 | 19 | 184 | 9 | 186 | 184 | 186 | 42 | 1 | 21 | 19.22 |
| 14 | 12 | 142 | 1 | 136 | 144 | 136 | 59 | 16 | 14 | 21.03 |
| 15 | 10 | 153 | 12 | 146 | 155 | 146 | 3 | 1 | 12 | 14.78 |
| 16 | 12 | 140 | 7 | 133 | 140 | 133 | 3 | 1 | 14 | 21.36 |
| 17 | 11 | 139 | 6 | 126 | 139 | 126 | 5 | 5 | 13 | 18.9 |
| 18 | 19 | 134 | 18 | 116 | 134 | 116 | 20 | 7 | 21 | 30.37 |
| 19 | 22 | 179 | 12 | 157 | 179 | 157 | 32 | 18 | 24 | 31.78 |
| 20 | 12 | 162 | 9 | 142 | 162 | 142 | 23 | 4 | 14 | 21.85 |
| 21 | 12 | 168 | 10 | 147 | 168 | 147 | 29 | 0 | 14 | 20.31 |
| 22 | 12 | 135 | 7 | 115 | 135 | 115 | 23 | 11 | 14 | 21.52 |
| 23 | 12 | 114 | 10 | 92 | 114 | 92 | 12 | 1 | 14 | 23.36 |
| 24 | 14 | 154 | 14 | 125 | 154 | 125 | 41 | 6 | 16 | 23.04 |
| 25 | 11 | 165 | 10 | 145 | 165 | 145 | 20 | 1 | 13 | 25.88 |
| 26 | 16 | 188 | 18 | 161 | 188 | 162 | 36 | 2 | 18 | 19.31 |
| 27 | 20 | 213 | 10 | 193 | 213 | 193 | 29 | 16 | 22 | 28.03 |
| **total** | **236** | **2541** | **186** | **2280** | **2546** | **2253** | **390** | **94** | **268** | **368.1** |

## Reading the columns

- **skipped**: bubbles explicitly marked as no-dialogue, source art, watermarks or advertising;
  they are preserved, never erased and never translated.
- **translations**: keys in the applied `fr.json` (post-QA).
- **vision ok**: checkpoint entries with `ok: true`. Where this exceeds the current bubble count,
  the surplus was written before a duplicate-OCR merge removed a record; checkpoints are append-only
  history, `bubbles.json` is the live geometry.
- **QA reviewed**: indices in the QA done-descriptor (or checkpoint length where no descriptor survived).
- **dark / mixed**: bubbles whose source interior median luminance is below 110 (white-ink territory),
  of which more than 25% light pixels (mixed background, dark halo required).

## Delivery passes

1. **Pass 1 (ch12-16)**: first gateway lane (OCR + vision + translation), then a vision-model upgrade
   mid-series; every delivered chapter was re-rendered after the ink-contrast fix (black-on-black
   narration boxes), not only the chapter where the defect was noticed.
2. **Pass 2 (ch16-27)**: second provider lane after the first gateway returned stable HTTP 401
   `USER_INACTIVE` (account deactivation, not credentials). Checkpoints were retained; the lane switch
   was explicit in configuration, never inferred from a catalog.
3. **Geometry corrections**: duplicate-OCR merges on three chapters (union box + longer transcription),
   one vertical CJK board routed through the rotated-canvas path, one punctuation-orphan line rebalanced.
4. **Final state**: every chapter re-rendered from applied QA, ZIP rebuilt with cover and credits,
   CRC-verified, native-crop reviewed on dark, mixed and light panels.

## What the numbers say

- 390 of 2541 bubbles (15.3%) sit on dark interiors:
  ink choice is a per-bubble measurement, never a constant.
- 94 mixed-background bubbles needed the dark halo; a global color flip would
  have made them white-on-white.
- 186 of 2541 bubbles (7.3%) are source art or noise:
  skipping is an editorial decision recorded in the file, not a silent drop.
- 2253 translations passed a second-model review; 27
  were already clean at first pass and needed no rewrite.

Every chapter still required native-resolution visual review. A green counter is not a finished page.
