"""Draw the overall report's thumbnail and preview images.

- resources/thumbnail.png: the weather, patrol effort, wildlife and logistics reports'
  thumbnails in a 2 x 2 grid. Each is drawn from synthetic data (over MEP-DEV test regions
  for the maps), so no image shows Mara North's boundaries or records.
- resources/preview-word-report.png and docs/assets/word-report.png: pages of the Word
  report from the `mock` test case (synthetic data). Open the report in Microsoft Word, save
  it as PDF, draw the pages you want as PNG (any PDF viewer's export will do) and pass them
  in order. Use pages without maps only: the mock maps are drawn over Mara North.

    python dev/thumbnail/make_thumbnail.py --pages cover.png weather.png logistics.png
"""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO.parent
SIZE = (2560, 1440)
GRID = [
    "mnc-weather-report",
    "mnc-patrol-effort",
    "mnc-wildlife-report",
    "mnc-logistics-report",
]
GAP = 16
BG = "#f4f6f3"


def thumbnail() -> None:
    w, h = (SIZE[0] - GAP) // 2, (SIZE[1] - GAP) // 2
    sheet = Image.new("RGB", SIZE, BG)
    for i, folder in enumerate(GRID):
        with Image.open(WORKFLOWS / folder / "resources" / "thumbnail.png") as im:
            tile = ImageOps.fit(im.convert("RGB"), (w, h), Image.LANCZOS)
        sheet.paste(tile, ((i % 2) * (w + GAP), (i // 2) * (h + GAP)))
    # 256 colours: the satellite maps make a full-colour PNG over 3 MB.
    sheet.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(
        REPO / "resources" / "thumbnail.png", optimize=True
    )


def pages(files: list[Path]) -> Image.Image:
    imgs = [Image.open(f).convert("RGB") for f in files]
    h = max(im.height for im in imgs)
    pad = 60
    sheet = Image.new(
        "RGB", (sum(im.width for im in imgs) + pad * (len(imgs) + 1), h + 2 * pad), BG
    )
    x = pad
    for im in imgs:
        shadow = Image.new("RGB", (im.width, im.height), "#c9cfc7")
        sheet.paste(shadow, (x + 8, pad + 8))
        sheet.paste(im, (x, pad))
        ImageDraw.Draw(sheet).rectangle(
            [x, pad, x + im.width - 1, pad + im.height - 1], outline="#9aa39b"
        )
        x += im.width + pad
    return sheet


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--pages", type=Path, nargs="*", help="pages of the mock Word report, as PNG"
    )
    args = ap.parse_args()
    (REPO / "resources").mkdir(exist_ok=True)
    (REPO / "docs" / "assets").mkdir(parents=True, exist_ok=True)
    thumbnail()
    if args.pages:
        sheet = pages(args.pages)
        sheet.thumbnail((2560, 2560), Image.LANCZOS)
        sheet.save(REPO / "resources" / "preview-word-report.png", optimize=True)
        sheet.save(REPO / "docs" / "assets" / "word-report.png", optimize=True)


if __name__ == "__main__":
    main()
