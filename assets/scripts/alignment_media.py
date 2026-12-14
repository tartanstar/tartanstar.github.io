"""Pack the alignment section's media (templates/alignment.html).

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
- `poster.webp`: frame `--poster` of the same grid at full size (`SCALE`
  times the video's), shown before the video is loaded.
- `manifest.json`: the grid's layout (the video's; the poster's is `scale`
  times it).

Fails if a lidar frame has much less coverage than the median.

    uv run python scripts/alignment_media.py <frames dir> --out ../docs/alignment
"""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

LAYERS = ["lidar_depth", "lidar_int", "rgb", "thermal", "events", "seg"]
TILE = (480, 300)
PITCH = 320
COLS = 3
FPS = 10
SCALE = 2  # poster / video
BG = np.array([0x20, 0x17, 0x10], np.uint8)  # #101720 (BGR), the view's


def load(frames: Path, m: str, k: int) -> np.ndarray:
    im = cv2.imread(str(frames / m / f"{k:04d}.webp"), cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 3:
        im = np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])
    return im


def tile(m: str, im: np.ndarray, s: int) -> np.ndarray:
    """A layer over the background at 1 / `s` of full size; the outlines as
    the max of each s x s block, so a 1 px line stays 1 px and full bright."""
    h, w = im.shape[0] // s, im.shape[1] // s
    if m == "seg":
        a = (im[..., 3] > 0).astype(np.uint8) * 255
        a = a.reshape(h, s, w, s).max(axis=(1, 3))
        return cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    a = im[..., 3:4].astype(np.float32) / 255
    flat = (im[..., :3] * a + BG * (1 - a)).astype(np.uint8)
    return cv2.resize(flat, (w, h), interpolation=cv2.INTER_AREA)


def grid(frames: Path, k: int, s: int) -> np.ndarray:
    """Frame `k` as the 3 x 2 grid at `SCALE / s` times the video's size."""
    tw, th, p = (v * SCALE // s for v in (*TILE, PITCH))
    g = np.empty((p * 2, tw * COLS, 3), np.uint8)
    g[:] = BG
    for i, m in enumerate(LAYERS):
        r, c = divmod(i, COLS)
        x, y = c * tw, r * p
        if m == "seg":
            g[y:y + p, x:x + tw] = 0
        g[y:y + th, x:x + tw] = tile(m, load(frames, m, k), s)
    return g


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("frames", type=Path)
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
            cv2.imwrite(f"{tmp}/{k:04d}.png", grid(a.frames, k, SCALE))
            if k == a.poster:
                cv2.imwrite(str(a.out / "poster.webp"), grid(a.frames, k, 1),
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
        "pitch": PITCH, "cols": COLS, "layers": LAYERS, "scale": SCALE,
    }
    (a.out / "manifest.json").write_text(json.dumps(manifest))
    print(f"video {video.stat().st_size / 1e6:.1f} MB, "
          f"poster {(a.out / 'poster.webp').stat().st_size / 1e3:.0f} kB")


if __name__ == "__main__":
    main()
