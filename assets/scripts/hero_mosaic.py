"""Render the landing page's hero background: a mosaic of sensor tiles.

Each tile is a random moment from a random trace, shown as one randomly
chosen modality and center-cropped to a square; tiles are placed edge to
edge, with no gaps:

- RGB: left image of the stereo pair.
- Lidar: range rectified onto an ideal 24mm (35mm-equivalent) pinhole camera
  at the left RGB camera, colormapped (turbo) linearly in inverse depth.
- Radar: range-doppler log power, summed over virtual antennas (viridis),
  with near range at the bottom; as many doppler bins as range bins, so the
  spectrum is square.
- Thermal: left thermal camera, contrast-stretched between the 1st and 99th
  percentiles (inferno).
- Event: left event camera polarity image; red is positive, blue is
  negative, and gray is no event.

Each tile's modality is chosen at random by `weights`. Each modality then draws
its traces from successive shuffles of the traces with its data on disk (event
data is only on disk for some traces), so within a modality, each trace
appears once before any appears twice; a trace can still appear under several
modalities. Each moment is a uniformly random valid RGB frame from the middle
90% of its trace (a keyframe, for RGB tiles); other modalities use their frame
nearest in time.

The output format follows the extension of `out`. This decodes one frame per
tile from the full-resolution dataset, so run it as a Slurm job (see the
cluster rules), e.g. from `assets/`:

    sbatch -p cpu --time=0:10:00 --cpus-per-task=8 --mem=8G \\
        --wrap "uv run python scripts/hero_mosaic.py --workers 8"
"""

# ruff: noqa: E402
import math
import os

# One thread per worker process, so `workers` matches the CPUs allocated;
# this must be set before numpy is imported.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

from multiprocessing import Pool
from pathlib import Path
from typing import Literal

import cv2
import matplotlib as mpl
import numpy as np
import tyro
from jaxtyping import Float32, Float64, Int8, UInt8, UInt16
from PIL import Image

from tartanstar import sensors, types
from tartanstar.transforms import EventImage, LidarRectify, RadarSpectrum
from tartanstar.utils.extrinsics import get_transform

cv2.setNumThreads(1)

# `assets/`; outputs go in its (git-ignored) `scratch/`.
ASSETS = Path(__file__).resolve().parent.parent

Modality = Literal["rgb", "lidar", "radar", "thermal", "event"]

# Files (relative to a trace) that each modality reads; traces without them
# are not sampled for that modality. RGB is also the time reference of every
# tile.
_RGB = ("rgb/meta.npz",)
REQUIRED: dict[Modality, tuple[str, ...]] = {
    "rgb": _RGB,
    "lidar": _RGB + ("lidar/meta.npz",),
    "radar": _RGB + ("radar/meta.npz",),
    "thermal": _RGB + ("thermal_left/meta.npz",),
    "event": _RGB + ("event_left/events.h5",),
}

# Default relative frequency of each modality.
WEIGHTS: dict[Modality, float] = {
    "rgb": 0.37, "lidar": 0.25, "radar": 0.08, "thermal": 0.15,
    "event": 0.15,
}

# 8-bit RGB for negative, no, and positive events.
EVENT_COLORS = np.array(
    [[40, 90, 220], [128, 128, 128], [220, 40, 40]], dtype=np.uint8)


def _nearest(ts: Float64[np.ndarray, "N"], t: float) -> int:
    """Index of the timestamp in `ts` nearest `t`."""
    j = int(np.clip(np.searchsorted(ts, t), 1, len(ts) - 1))
    return j - 1 if t - ts[j - 1] < ts[j] - t else j


def _square(img: np.ndarray) -> np.ndarray:
    """Center-crop an image to a square."""
    h, w = img.shape[:2]
    s = min(h, w)
    y, x = (h - s) // 2, (w - s) // 2
    return img[y:y + s, x:x + s]


def _colormap(
    x: Float32[np.ndarray, "height width"], cmap: str
) -> UInt8[np.ndarray, "height width 3"]:
    """Apply a matplotlib colormap to an image in `[0, 1]`."""
    return (mpl.colormaps[cmap](x)[..., :3] * 255).astype(np.uint8)


def _stretch(
    img: np.ndarray, lo: float = 1.0, hi: float = 99.0
) -> Float32[np.ndarray, "height width"]:
    """Contrast-stretch an image to `[0, 1]` between two percentiles."""
    a, b = np.percentile(img, [lo, hi])
    return np.clip(
        (img.astype(np.float32) - a) / max(float(b - a), 1e-6), 0, 1)


def _merge(data: types.Event[np.ndarray]) -> types.Event[np.ndarray]:
    """Concatenate the valid events of all frames into a single frame."""
    n = data.n[0]

    def _cat(x: np.ndarray) -> np.ndarray:
        return np.concatenate([x[0, i, :k] for i, k in enumerate(n)])[
            None, None]

    return types.Event(
        t=_cat(data.t), x=_cat(data.x), y=_cat(data.y), p=_cat(data.p),
        n=n.sum(keepdims=True)[None].astype(np.uint32),
        timestamps=data.timestamps[:, -1:], intrinsics=data.intrinsics)


def _rgb(trace: Path, index: int) -> UInt8[np.ndarray, "height width 3"]:
    """Left RGB image."""
    img = sensors.StereoH265(str(trace / "rgb"))[index].image[0, 0]
    return img[:, :img.shape[1] // 2]


def _lidar(
    trace: Path, t: float, size: int, depth: tuple[float, float],
) -> UInt8[np.ndarray, "size size 3"]:
    """Lidar inverse depth at the left RGB camera; missing returns are black.
    """
    lidar = sensors.LidarDepth(str(trace / "lidar"))
    scan = lidar[_nearest(lidar.metadata.timestamps, t)]
    rectify = LidarRectify(
        lidar_to_cam=get_transform(
            "os_dome_lidar", "zed_left_camera_frame_optical"
        ).astype(np.float64),
        intrinsics=types.CameraIntrinsics.from_35mm(
            focal_length=24.0, width=size, height=size))
    rng = rectify(scan).rng[0, 0]
    near, far = 1 / depth[0], 1 / depth[1]
    inv = 1 / np.maximum(rng, 1e-3)
    rgb = _colormap(np.clip((inv - far) / (near - far), 0, 1), "turbo")
    rgb[rng <= 0] = 0
    return rgb


def _radar(
    trace: Path, t: float, bins: tuple[int, int],
) -> UInt8[np.ndarray, "range range 3"]:
    """Range-doppler log power of the frame centered on `t`.

    Without windowing or padding, the elevation-azimuth FFT is unitary up to
    scale, so summing its power is a non-coherent sum over virtual antennas.
    The zero-doppler bin (static clutter) is excluded when setting the
    colormap limits.
    """
    near, far = bins
    window = far - near
    radar = sensors.Radar(str(trace / "radar"), window=window)
    # Aggregated radar frames are timestamped at their first chirp; center
    # the window on `t` instead.
    chirp = float(radar.metadata.modulation.frame_period[0]) * 1e-3
    data = radar[_nearest(radar.metadata.timestamps, t - window / 2 * chirp)]
    spectrum = RadarSpectrum()(data).spectrum[0, 0, ..., near:far, :]
    rd = np.sum(spectrum ** 2, axis=-1).sum(axis=(1, 2)).T[::-1]
    db = 10 * np.log10(np.maximum(rd, 1e-12))
    a, b = np.percentile(np.delete(db, rd.shape[1] // 2, axis=1), [50, 99.9])
    return _colormap(np.clip((db - a) / (b - a), 0, 1), "viridis")


def _thermal(trace: Path, t: float) -> UInt8[np.ndarray, "height width 3"]:
    """Nearest left thermal frame that is not a flat-field correction."""
    thermal = sensors.Thermal(str(trace / "thermal_left"))
    candidates = np.flatnonzero(~thermal.metadata.ffc_status)
    i = candidates[_nearest(thermal.metadata.timestamps[candidates], t)]
    image: UInt16[np.ndarray, "H W"] = thermal[i].image[0, 0]
    return _colormap(_stretch(_square(image)), "inferno")


def _event(
    trace: Path, t: float, window: float,
) -> UInt8[np.ndarray, "height width 3"]:
    """Left event camera polarities over the `window` ms before `t`."""
    path = str(trace / "event_left")
    ts = sensors.Event(path).metadata.timestamps
    # Windows longer than one event frame need preceding frames as well.
    period = float(np.median(np.diff(ts))) * 1e3
    event = sensors.Event(path, past=math.ceil(window / period))
    p: Int8[np.ndarray, "H W"] = EventImage(window_ms=window)(
        _merge(event[_nearest(ts, t)])).p[0, 0]
    return EVENT_COLORS[p.astype(np.int64) + 1]


def _tile(
    trace: Path, modality: Modality, seed: int, size: int,
    depth: tuple[float, float], radar_bins: tuple[int, int],
    event_window: float,
) -> UInt8[np.ndarray, "size size 3"]:
    """Render one tile at a random moment of a trace."""
    rng = np.random.default_rng(seed)
    meta = sensors.StereoH265(str(trace / "rgb")).metadata
    lo, hi = round(0.05 * len(meta.valid)), round(0.95 * len(meta.valid))
    # A few traces have no synchronized frames; their images are fine.
    valid = meta.valid[lo:hi]
    if not valid.any():
        valid = np.ones(hi - lo, dtype=bool)
    if modality == "rgb":
        # A keyframe decodes from its own packet, without the rest of its
        # group of pictures (one second), which is ~10x faster.
        keyframe = meta.keyframes[lo:hi] == 0
        valid = valid & keyframe if (valid & keyframe).any() else keyframe
    index = int(rng.choice(lo + np.flatnonzero(valid)))
    t = float(meta.timestamps[index])

    if modality == "rgb":
        img = _rgb(trace, index)
    elif modality == "lidar":
        img = _lidar(trace, t, 2 * size, depth)
    elif modality == "radar":
        img = _radar(trace, t, radar_bins)
    elif modality == "thermal":
        img = _thermal(trace, t)
    else:
        img = _event(trace, t, event_window)
    img = _square(img)
    interp = cv2.INTER_AREA if img.shape[0] >= size else cv2.INTER_CUBIC
    return cv2.resize(img, (size, size), interpolation=interp)


def main(
    data: Path = Path("/data1/projects/tartanstar/extracted"),
    cols: int = 36, rows: int = 20, tile: int = 80,
    weights: dict[Modality, float] = WEIGHTS,
    seed: int = 0, depth: tuple[float, float] = (1.0, 50.0),
    radar_bins: tuple[int, int] = (16, 256), event_window: float = 10.0,
    quality: int = 80, workers: int = 8,
    out: Path = ASSETS / "scratch" / "hero-mosaic.png",
) -> int:
    """Sample, render, and save the mosaic.

    Args:
        data: directory containing the extracted traces; every trace in it
            is sampled.
        cols: number of tile columns.
        rows: number of tile rows.
        tile: side of each tile, in pixels.
        weights: relative frequency of each modality; modalities that are
            left out (or have zero weight) are not shown.
        seed: random seed for the traces, moments, and modalities.
        depth: near and far depths (m) of the lidar colormap.
        radar_bins: `[start, stop)` range bins of the radar; the doppler
            bins (chirps per frame) match their number.
        event_window: time window of the event images, in ms.
        quality: quality of lossy output formats (WebP, JPEG).
        workers: number of rendering processes.
        out: output image; its extension sets the format.
    """
    rng = np.random.default_rng(seed)
    names = sorted(
        d for d in os.listdir(data)
        if not d.startswith(".") and (data / d).is_dir())
    n = cols * rows
    modalities: list[Modality] = [m for m, w in weights.items() if w > 0]
    p = np.array([weights[m] for m in modalities], dtype=np.float64)
    choice: list[Modality] = [
        modalities[i]
        for i in rng.choice(len(modalities), size=n, p=p / p.sum())]
    seeds = rng.integers(0, 2**31, size=n)

    # Each modality draws from the traces that have its data on disk, in
    # successive shuffles of those traces.
    orders: dict[Modality, list[str]] = {}
    for m in modalities:
        eligible = [
            d for d in names
            if all((data / d / f).exists() for f in REQUIRED[m])]
        if not eligible:
            raise ValueError(f"No trace in {data} has {m} data.")
        count = choice.count(m)
        orders[m] = []
        while len(orders[m]) < count:
            orders[m] += list(rng.permutation(eligible))
        print(f"{m}: {count} tiles from {len(eligible)} traces")
    traces = [orders[m].pop() for m in choice]

    tasks = [
        (data / name, m, int(s), tile, depth, radar_bins, event_window)
        for name, m, s in zip(traces, choice, seeds)]
    with Pool(workers) as pool:
        tiles = pool.starmap(_tile, tasks, chunksize=1)

    # Tiles are placed edge to edge, row by row.
    canvas = (
        np.stack(tiles).reshape(rows, cols, tile, tile, 3)
        .transpose(0, 2, 1, 3, 4).reshape(rows * tile, cols * tile, 3))

    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(canvas).save(out, quality=quality)
    print(f"Wrote {out}: {canvas.shape[1]}x{canvas.shape[0]}, "
          f"{out.stat().st_size / 1e3:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
