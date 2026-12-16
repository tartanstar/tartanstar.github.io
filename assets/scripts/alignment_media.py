"""Pack the alignment section's media (templates/alignment.html).

Input: one recording's frames already drawn on the rectified left RGB
camera's 960 x 600 pixel grid, one directory per layer
(`<layer>/<k:04d>.webp`, transparent where a sensor has no data). They come
from the sync check pipeline, not from this repository; data/alignment.yaml
names the recording.

Writes, under `--out`:

- `<layer>.mp4`: the layer's frames. The outlines (`seg`) are white on
  black.
- `<layer>.webp`: frame `--poster`, shown before the videos are loaded.
- `manifest.json`: the frame count and rate, and each video's size.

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
FPS = 10
BG = np.array([0x20, 0x17, 0x10], np.uint8)  # #101720 (BGR), the view's


def load(frames: Path, m: str, k: int) -> np.ndarray:
    im = cv2.imread(str(frames / m / f"{k:04d}.webp"), cv2.IMREAD_UNCHANGED)
    if im.shape[2] == 3:
        im = np.dstack([im, np.full(im.shape[:2], 255, np.uint8)])
    return im


def flat(m: str, im: np.ndarray) -> np.ndarray:
    """A layer over the view's background, or the outlines over black."""
    if m == "seg":
        return cv2.cvtColor((im[..., 3] > 0).astype(np.uint8) * 255,
                            cv2.COLOR_GRAY2BGR)
    a = im[..., 3:4].astype(np.float32) / 255
    return (im[..., :3] * a + BG * (1 - a)).astype(np.uint8)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("frames", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--crf", type=int, default=32)
    ap.add_argument("--poster", type=int, default=100)
    a = ap.parse_args()
    n = len(list((a.frames / "rgb").glob("*.webp")))

    cover = np.array([(load(a.frames, "lidar_depth", k)[..., 3] > 0).mean()
                      for k in range(n)])
    low = np.flatnonzero(cover < np.median(cover) / 2)
    if len(low):
        raise SystemExit(f"lidar frames with little coverage: {low.tolist()}")

    a.out.mkdir(parents=True, exist_ok=True)
    size = {}
    for m in LAYERS:
        video = a.out / f"{m}.mp4"
        with tempfile.TemporaryDirectory() as tmp:
            for k in range(n):
                im = flat(m, load(a.frames, m, k))
                cv2.imwrite(f"{tmp}/{k:04d}.png", im)
                if k == a.poster:
                    cv2.imwrite(str(a.out / f"{m}.webp"), im,
                                [cv2.IMWRITE_WEBP_QUALITY, 85])
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS),
                 "-i", f"{tmp}/%04d.png", "-c:v", "libx264",
                 "-preset", "slow", "-crf", str(a.crf), "-pix_fmt", "yuv420p",
                 "-profile:v", "high", "-g", "30", "-movflags", "+faststart",
                 "-an", str(video)], check=True)
        size[m] = video.stat().st_size
        print(f"{m}: video {size[m] / 1e6:.1f} MB, still "
              f"{(a.out / f'{m}.webp').stat().st_size / 1e3:.0f} kB")

    manifest = {"frames": n, "fps": FPS, "poster": a.poster, "bytes": size}
    (a.out / "manifest.json").write_text(json.dumps(manifest))


if __name__ == "__main__":
    main()
