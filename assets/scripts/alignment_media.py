"""Pack the alignment section's media (templates/alignment.html).

<<<<<<< HEAD
Input: one recording's frames already drawn on the rectified left RGB
camera's 960 x 600 pixel grid, one directory per layer
(`<layer>/<k:04d>.webp`, transparent where a sensor has no data). They come
from the sync check pipeline, not from this repository; data/alignment.yaml
names the recording.

Writes, under `--out`:

- `video.mp4`: each frame is a 3 x 2 grid of the layers at half size, rows
  `PITCH` px apart so no 16 px macroblock spans two layers. The page crops
  the layers out of the one decoded frame. The outlines tile is white on
  black.
- `poster.webp`: frame `--poster` of the same grid, shown before the video
  is loaded.
- `manifest.json`: the grid's layout.

Fails if a lidar frame has much less coverage than the median.

    uv run python scripts/alignment_media.py <frames dir> --out ../docs/alignment
=======
The input is one recording's frames already rendered onto the rectified
left RGB camera's pixel grid (960 x 600), one directory per layer
(`LAYERS`, `<layer>/<k:04d>.webp`, RGBA where a sensor has no data), and
their `render_stats.json` (per-frame times). They come from the sync check
pipeline (target-based extrinsics with the targetless corrections, capture
times from the corrected stamps), not from this repository; see the
section's data file, data/alignment.yaml, for which recording and window.

Writes, under `--out` (docs/alignment/):

- `video.mp4`: every frame is a 3 x 2 grid of the layers at half size
  (`TILE`), rows on a `PITCH` px pitch so that no 16 px macroblock spans
  two layers. The page crops the layers it shows out of the one decoded
  frame, so they can't drift apart. Where a sensor has no data is the
  view's background (H.264 has no alpha); the outlines are white on black,
  drawn additively. H.264 High, yuv420p, a keyframe every 10 frames, so a
  seek decodes at most 9.
- `stills/<k:04d>.webp`: every `--every`th frame at full size, the layers
  stacked (lossy color, lossless alpha), for the loupe while paused and
  the still shown before the video is loaded (`--poster`, a multiple of
  `--every`).
- `manifest.json`: the frames' times and each sensor's offset from the RGB
  capture time, and where everything is.

    python alignment_media.py <frames dir> <render_stats.json> --out ../../docs/alignment
>>>>>>> 3c5079799be7d379080ec16a9293252f1921ebde
"""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

LAYERS = ["lidar_depth", "lidar_int", "rgb", "thermal", "events", "seg"]
<<<<<<< HEAD
TILE = (480, 300)
PITCH = 320
COLS = 3
FPS = 10
BG = np.array([0x20, 0x17, 0x10], np.uint8)  # #101720 (BGR), the view's


def load(frames: Path, m: str, k: int) -> np.ndarray:
    im = cv2.imread(str(frames / m / f"{k:04d}.webp"), cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 3:
        im = np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])
    return im


def tile(m: str, im: np.ndarray) -> np.ndarray:
    """A layer at half size over the background; the outlines as the max
    of each 2 x 2 block, so a 1 px line stays 1 px and full bright."""
    if m == "seg":
        a = (im[..., 3] > 0).astype(np.uint8) * 255
        a = a.reshape(TILE[1], 2, TILE[0], 2).max(axis=(1, 3))
        return cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    a = im[..., 3:4].astype(np.float32) / 255
    flat = (im[..., :3] * a + BG * (1 - a)).astype(np.uint8)
    return cv2.resize(flat, TILE, interpolation=cv2.INTER_AREA)


def grid(frames: Path, k: int) -> np.ndarray:
    g = np.empty((PITCH * 2, TILE[0] * COLS, 3), np.uint8)
    g[:] = BG
    for i, m in enumerate(LAYERS):
        r, c = divmod(i, COLS)
        x, y = c * TILE[0], r * PITCH
        if m == "seg":
            g[y:y + PITCH, x:x + TILE[0]] = 0
        g[y:y + TILE[1], x:x + TILE[0]] = tile(m, load(frames, m, k))
    return g
=======
W, H = 960, 600
TILE = (480, 300)
PITCH = 320
COLS = 3
BG = np.array([0x20, 0x17, 0x10], np.uint8)  # #101720 (BGR), the view's


def flat(im: np.ndarray) -> np.ndarray:
    """BGR(A) to BGR over the view's background."""
    if im.shape[2] == 4:
        a = im[..., 3:4].astype(np.float32) / 255
        return (im[..., :3] * a + BG * (1 - a)).astype(np.uint8)
    return im


def outlines(im: np.ndarray) -> np.ndarray:
    """The outlines' alpha at half size, by the max of each 2 x 2 block, so
    a 1 px line stays 1 px and full bright (averaging would gray it)."""
    m = (im[..., 3] > 0).astype(np.uint8) * 255
    m = m.reshape(TILE[1], 2, TILE[0], 2).max(axis=(1, 3))
    return cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)
>>>>>>> 3c5079799be7d379080ec16a9293252f1921ebde


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("frames", type=Path)
<<<<<<< HEAD
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--crf", type=int, default=28)
    ap.add_argument("--poster", type=int, default=100)
    a = ap.parse_args()
    n = len(list((a.frames / "rgb").glob("*.webp")))

    cover = np.array([(load(a.frames, "lidar_depth", k)[..., 3] > 0).mean()
                      for k in range(n)])
    low = np.flatnonzero(cover < np.median(cover) / 2)
    if len(low):
        raise SystemExit(f"lidar frames with little coverage: {low.tolist()}")

    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(n):
            g = grid(a.frames, k)
            cv2.imwrite(f"{tmp}/{k:04d}.png", g)
            if k == a.poster:
                cv2.imwrite(str(a.out / "poster.webp"), g,
                            [cv2.IMWRITE_WEBP_QUALITY, 85])
        video = a.out / "video.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS),
             "-i", f"{tmp}/%04d.png", "-c:v", "libx264", "-preset", "slow",
             "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-profile:v", "high",
             "-g", "30", "-movflags", "+faststart", "-an", str(video)],
            check=True)

    manifest = {
        "frames": n, "fps": FPS, "poster": a.poster, "tile": list(TILE),
        "pitch": PITCH, "cols": COLS, "layers": LAYERS,
    }
    (a.out / "manifest.json").write_text(json.dumps(manifest))
    print(f"video {video.stat().st_size / 1e6:.1f} MB, "
          f"poster {(a.out / 'poster.webp').stat().st_size / 1e3:.0f} kB")
=======
    ap.add_argument("stats", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--crf", type=int, default=28)
    ap.add_argument("--every", type=int, default=10)
    ap.add_argument("--poster", type=int, default=100)
    a = ap.parse_args()
    assert a.poster % a.every == 0
    stats = json.loads(a.stats.read_text())
    n = len(stats["frames"])
    (a.out / "stills").mkdir(parents=True, exist_ok=True)

    def load(m: str, k: int) -> np.ndarray:
        im = cv2.imread(str(a.frames / m / f"{k:04d}.webp"),
                        cv2.IMREAD_UNCHANGED)
        if im.shape[2] == 3:
            im = np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])
        return im

    with tempfile.TemporaryDirectory() as tmp:
        for k in range(n):
            ims = {m: load(m, k) for m in LAYERS}
            grid = np.empty((PITCH * 2, TILE[0] * COLS, 3), np.uint8)
            grid[:] = BG
            for i, m in enumerate(LAYERS):
                r, c = divmod(i, COLS)
                x, y = c * TILE[0], r * PITCH
                if m == "seg":
                    grid[y:y + PITCH, x:x + TILE[0]] = 0
                    tile = outlines(ims[m])
                else:
                    tile = cv2.resize(flat(ims[m]), TILE,
                                      interpolation=cv2.INTER_AREA)
                grid[y:y + TILE[1], x:x + TILE[0]] = tile
            cv2.imwrite(f"{tmp}/{k:04d}.png", grid)
            if k % a.every == 0:
                bands = []
                for m in LAYERS:
                    im = ims[m]
                    if m == "seg":  # white, so only the alpha matters
                        im = np.dstack([np.full((H, W, 3), 255, np.uint8),
                                        im[..., 3]])
                    bands.append(im)
                cv2.imwrite(str(a.out / "stills" / f"{k:04d}.webp"),
                            np.vstack(bands), [cv2.IMWRITE_WEBP_QUALITY, 80])
        video = a.out / "video.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-framerate", "10",
             "-i", f"{tmp}/%04d.png", "-c:v", "libx264", "-preset", "slow",
             "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-profile:v", "high",
             "-g", "10", "-keyint_min", "10", "-sc_threshold", "0",
             "-movflags", "+faststart", "-an", str(video)], check=True)

    f0 = stats["frames"]
    manifest = {
        "n": n, "fps": 10, "w": W, "h": H, "poster": a.poster,
        "video": {"src": "video.mp4", "bytes": video.stat().st_size,
                  "tile": list(TILE), "pitch": PITCH, "cols": COLS,
                  "layers": LAYERS},
        "stills": {"dir": "stills", "every": a.every, "layers": LAYERS},
        "event_ms": stats["event_ms"],
        # Each frame: seconds into the window, and the thermal frame's and
        # the lidar render's offsets from the RGB capture time (ms).
        "frames": [[round(f["t_rel"], 2), round(f["thermal_dt_ms"], 3),
                    round(f["lidar"]["ts_dt_ms"], 3)] for f in f0],
    }
    (a.out / "manifest.json").write_text(
        json.dumps(manifest, separators=(",", ":")))
    print(f"video {video.stat().st_size / 1e6:.1f} MB, "
          f"{len(list((a.out / 'stills').glob('*.webp')))} stills")
>>>>>>> 3c5079799be7d379080ec16a9293252f1921ebde


if __name__ == "__main__":
    main()
