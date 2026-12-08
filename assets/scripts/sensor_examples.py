"""Render the landing page's sensor examples: four scenes per sensor.

The scenes are the rows of the paper's hero figure (`hero_v3.ROWS` in the
figures repo): a construction site, a night path, a forest, and a lobby. Their
panels are read from the figures repo's exports, so this needs no dataset
access:

- `hero_panels.npz`: RGB, thermal and event of the night path, forest and
  lobby (rows 1, 3 and 4).
- `hero_v3_rows.npz`: lidar and radar of the same rows.
- `hero_v3_new_rows.npz`: every panel of the construction site.

Lidar is instead from a square export of the same four moments (`lidar`),
made with `scratch/hero_export.py` in `tstk`:

    uv run python scratch/hero_export.py \\
        --data /data1/projects/tartanstar/extracted --projection spherical \\
        --fov 180 180 --size 640 640 --panels lidar \\
        --frames 2026-10-20-15-09-44:rgb:3165 \\
            2026-05-04-21-24-35:thermal_left:9004 \\
            2026-06-30-19-12-42:rgb:11190 2026-05-08-15-27-23:rgb:979 \\
        --out <this repo>/assets/scratch/lidar_square.npz

Each panel is colorized as in the figure (`hero.py`, `hero_v3.py`):

- RGB: left image of the stereo pair (faces blurred by the exporter).
- Lidar: a 180 x 180 degree equirectangular range image facing the RGB
  camera, colormapped (turbo) linearly in inverse depth.
- Radar: range-doppler (viridis, log power) beside range-azimuth (viridis,
  fourth root of power), each stretched to half a square, near range at the
  bottom.
- Thermal: left camera, contrast-stretched between the 1st and 99th
  percentiles (inferno).
- Event: polarity image, cropped to 3:2; red is positive, blue is negative,
  and gray is no event.

Writes `docs/images/sensors/<sensor>-<k>.webp`, `k` = 1 to 4 in scene order.
Usage, from `assets/`:

    uv run python scripts/sensor_examples.py
"""

from pathlib import Path

import matplotlib as mpl
import numpy as np
import tyro
from PIL import Image

# `assets/`; the site's images are in `../docs/images/`.
ASSETS = Path(__file__).resolve().parent.parent

# Scenes, in order: (export, row). "new" is `hero_v3_new_rows.npz`; "hero" is
# `hero_panels.npz` with lidar and radar from `hero_v3_rows.npz`.
SCENES = [("new", 0), ("hero", 1), ("hero", 3), ("hero", 4)]

# Near and far depths (m) of the lidar colormap.
DEPTH = (1.0, 50.0)
# Range-azimuth colormap floor and ceiling: percentiles of its sqrt magnitude.
RA_RANGE = (10.0, 99.9)
# Width / height of the (cropped) event panels.
EVENT_ASPECT = 3 / 2
# 8-bit RGB for negative, no, and positive events.
EVENT_COLORS = np.array(
    [[40, 90, 220], [128, 128, 128], [220, 40, 40]], dtype=np.uint8)
# Longest side of the saved panels: about twice their displayed size.
MAX_SIDE = 640


def _colormap(x: np.ndarray, cmap: str) -> np.ndarray:
    """Apply a matplotlib colormap to an image in `[0, 1]`."""
    return (mpl.colormaps[cmap](x)[..., :3] * 255).astype(np.uint8)


def _stretch(img: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Contrast-stretch an image to `[0, 1]` between two percentiles."""
    a, b = np.percentile(img, [lo, hi])
    return np.clip(
        (img.astype(np.float32) - a) / max(float(b - a), 1e-6), 0, 1)


def lidar(rng: np.ndarray) -> np.ndarray:
    """Inverse depth between `DEPTH`; missing returns are black."""
    rng = rng.astype(np.float32)
    near, far = 1 / DEPTH[0], 1 / DEPTH[1]
    inv = 1 / np.maximum(rng, 1e-3)
    rgb = _colormap(np.clip((inv - far) / (near - far), 0, 1), "turbo")
    rgb[rng <= 0] = 0
    return rgb


def radar(rd: np.ndarray, ra: np.ndarray) -> np.ndarray:
    """Range-doppler beside range-azimuth, near range at the bottom.

    The zero-doppler bin (static clutter) is excluded when setting the
    range-doppler colormap limits. Each half is stretched to half of a
    `MAX_SIDE` square with nearest-neighbor sampling, so bins stay sharp.
    """
    rd = rd[::-1]
    db = 10 * np.log10(np.maximum(rd, 1e-12))
    a, b = np.percentile(np.delete(db, rd.shape[1] // 2, axis=1), [50, 99.9])
    rd_rgb = _colormap(np.clip((db - a) / (b - a), 0, 1), "viridis")
    x = np.sqrt(np.sqrt(np.maximum(ra[::-1], 0)))
    ra_rgb = _colormap(_stretch(x, *RA_RANGE), "viridis")

    h, w = MAX_SIDE, MAX_SIDE // 2
    halves = [
        Image.fromarray(img).resize((w, h), Image.Resampling.NEAREST)
        for img in (rd_rgb, ra_rgb)]
    return np.concatenate([np.asarray(img) for img in halves], axis=1)


def thermal(image: np.ndarray) -> np.ndarray:
    """Contrast-stretch with the inferno colormap."""
    return _colormap(_stretch(image, 1.0, 99.0), "inferno")


def event(p: np.ndarray) -> np.ndarray:
    """Colorize polarities, cropping both sides to `EVENT_ASPECT`."""
    crop = (p.shape[1] - round(p.shape[0] * EVENT_ASPECT)) // 2
    return EVENT_COLORS[p[:, crop:p.shape[1] - crop].astype(np.int64) + 1]


def scene(
    panels, extra, i: int, rng: np.ndarray,
) -> dict[str, np.ndarray]:
    """Colorize the panels of row `i`, with radar from `extra` and lidar
    range `rng`."""
    return {
        "rgb": panels[f"rgb/{i}"],
        "lidar": lidar(rng),
        "radar": radar(extra[f"radar/{i}"], extra[f"radar_ra/{i}"]),
        "thermal": thermal(panels[f"thermal/{i}"]),
        "event": event(panels[f"event/{i}"]),
    }


def main(
    figures: Path = Path.home() / "tex/artifacts/tartanstar-figures/src",
    lidar_square: Path = ASSETS / "scratch" / "lidar_square.npz",
    quality: int = 80,
    out: Path = ASSETS.parent / "docs" / "images" / "sensors",
) -> int:
    """Colorize, downscale and save every sensor's examples.

    Args:
        figures: the figures repo's `src/`, holding the exported panels.
        lidar_square: square lidar export of the scenes, in order.
        quality: WebP quality.
        out: output directory.
    """
    hero = np.load(figures / "hero_panels.npz")
    rows = np.load(figures / "hero_v3_rows.npz")
    new = np.load(figures / "hero_v3_new_rows.npz")
    square = np.load(lidar_square)
    for key in ("trace", "index"):
        if not np.array_equal(hero[key], rows[key]):
            raise ValueError(f"hero_v3_rows.npz rows differ ({key})")

    out.mkdir(parents=True, exist_ok=True)
    for k, (source, i) in enumerate(SCENES, start=1):
        base, extra = (new, new) if source == "new" else (hero, rows)
        trace = base["trace"][i]
        if square["trace"][k - 1] != trace:
            raise ValueError(f"{lidar_square.name}: scene {k} is not {trace}")
        panels = scene(base, extra, i, square[f"lidar/{k - 1}"])
        print(f"Scene {k}: {trace}")
        for name, img in panels.items():
            _save(img, out / f"{name}-{k}.webp", quality)
    return 0


def _save(img: np.ndarray, path: Path, quality: int) -> None:
    """Downscale to `MAX_SIDE` and save as WebP."""
    pil = Image.fromarray(img)
    scale = MAX_SIDE / max(pil.size)
    if scale < 1:
        pil = pil.resize(
            (round(pil.width * scale), round(pil.height * scale)),
            Image.Resampling.LANCZOS)
    pil.save(path, format="WEBP", quality=quality, method=6)
    print(f"  {path.name}: {pil.width}x{pil.height}, "
          f"{path.stat().st_size / 1e3:.0f} KB")


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
