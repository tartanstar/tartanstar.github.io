"""Compress the mosaic master into the landing page's hero background.

Saves the master rendered by `hero_mosaic.py` as lossy WebP for the site,
optionally downscaled by an integer factor (averaging each block of pixels,
so tiles stay aligned to whole pixels when the tile size is divisible by it).

At full resolution, quality 50 is about 40% smaller than 80 with little
visible loss; below about 40, the fine texture of the event tiles smears.

Usage, from `assets/`:

    uv run python scripts/hero_compress.py
"""

from pathlib import Path

import tyro
from PIL import Image

# `assets/`; the master is in its (git-ignored) `scratch/`.
ASSETS = Path(__file__).resolve().parent.parent


def main(
    master: Path = ASSETS / "scratch" / "hero-mosaic.png",
    downscale: int = 1, quality: int = 50,
    out: Path = ASSETS.parent / "docs" / "images" / "hero-mosaic.webp",
) -> int:
    """Downscale and save the hero background.

    Args:
        master: mosaic master.
        downscale: integer factor to shrink each side of the master by.
        quality: WebP quality.
        out: output image.
    """
    img = Image.open(master)
    if downscale > 1:
        img = img.reduce(downscale)
    # The slowest encoder setting compresses best, at no cost in quality.
    img.save(out, format="WEBP", quality=quality, method=6)
    print(f"Wrote {out}: {img.width}x{img.height}, "
          f"{out.stat().st_size / 1e3:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
