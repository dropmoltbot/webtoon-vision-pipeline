# Third-party assets and notices

## Deliberately not included

The repository does **not** bundle:

- BHKY or other comic scanned pages, panels, chapters or extracted crops.
- MGEKO, Lagoon Scans, AsuraScans, Flamecomics or publisher banners, marks and cover artwork.
- Anime Ace font binaries or any other webtoon font binary.
- `big-lama.pt`, the LaMa TorchScript model, OCR model packs or other model weights.
- Vendor SDK credentials, request captures or endpoint-specific debug transcripts.

Mentioned titles, publisher names and model IDs are technical citations only. They are not claims of affiliation or ownership. Respect upstream copyright and distribution rights when retrieving and localizing pages.

## External runtime components

- **Pillow** and **NumPy** for image processing/numeric crops.
- **OpenCV (headless)** for bubble flood-fill segmentation.
- **RapidOCR ONNX Runtime** for reference OCR detection.
- **PyTorch / LaMa** for content-aware cleanup. Upstream model/repo to investigate before fetching: `https://github.com/enesmsahin/simple-lama-inpainting`.
- **fontTools** for glyph cmap audits and font-handling diagnostics.

Each dependency keeps its own license and notices. Installing extra packages does not imply auto-permission to redistribute their binaries. A provider's model descriptions and tariffs are operational dependencies, potentially changing out of band.

## Avatar and vector identity

`assets/owl-agent.svg` is original vector artwork released with this repository's MIT license. It uses local geometry, no external stylesheet, raster image, JavaScript, custom font file, tracking or remote reference. Public text embedded in the SVG is only the local-software label `>_ see.glyphs` and version `v0.1`.

## Privacy and source hygiene

Public examples do not embed scanned text, private URLs, secret manager paths, marketplace screenshots or publisher watermarked artifacts. Config URLs point to documented public provider hosts; they do not establish ownership of assets accessed through those hosts. Source retrieval requires that the operator is allowed to retrieve and process the selected pages.
