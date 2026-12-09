"""Render the frames along each scene of the landing page's 3D views.

The scenes are those of `trajectory_examples.py`. Each gets `count` moments,
evenly spaced along its path (by distance walked, between 5% and 95%), each
at the nearest valid RGB keyframe; every sensor is shown at its frame
nearest in time, as in the hero mosaic (`hero_mosaic.py`, whose rendering
this reuses), center-cropped to 4:3:

- RGB: both images of the stereo pair, faces blurred. The left's are
  blurred from the frame's pose labels (as the label examples,
  `label_examples.py`); the labels are in the left image's pixels, so for
  the right each person's head is found by matching it along its rows
  (`shift_pose`), and where no match is good, blurred over the whole range
  it could be in.
- Lidar: range rectified onto an ideal 24mm (35mm-equivalent) pinhole camera
  at the left RGB camera, colormapped (turbo) linearly in inverse depth.
- Radar: range-doppler log power (viridis), near range at the bottom,
  stretched to 4:3 rather than cropped.
- Thermal: both cameras, each contrast-stretched between its 1st and 99th
  percentiles (inferno).
- Event: both cameras' polarity images; red is positive, blue is negative,
  and gray is no event. Event data is only on disk for some traces; a scene
  without it has no event images.

A sensor that has no frame within `TOLERANCE` of a moment (a camera that
dropped out for part of a trace, say) is left out of that moment.

Writes, to `docs/trajectories/<k>/`, `k` = 1 to 4 in scene order:

- `<i>-<sensor>.webp`, `i` = 0 to `count - 1` along the path, and
  `<i>-thumb.webp`, a small copy of the left RGB;
- `frames.json`: `frames`, each with `position` (x, y, z in the map's
  world frame, m) and `sensors`, those it has an image of.

These are read by `docs/javascripts/trajectory.js`. This decodes a frame of
each sensor per moment from the full-resolution dataset, so run it as a
Slurm job (see the cluster rules), e.g. from `assets/`:

    sbatch -p cpu --time=0:20:00 --cpus-per-task=8 --mem=16G \\
        --wrap "uv run python scripts/trajectory_frames.py --workers 8"
"""

# ruff: noqa: E402, I001
import dataclasses
import json
import math
from multiprocessing import Pool
from pathlib import Path

# Sets one thread per process, before numpy is imported.
import hero_mosaic as mosaic

import cv2
import numpy as np
import tyro
from PIL import Image

from label_examples import blur_faces
from tartanstar import sensors, types
from tartanstar.transforms import EventImage
from trajectory_examples import SCENES

# `assets/`; the site's files are in `../docs/`.
ASSETS = Path(__file__).resolve().parent.parent

# Sensors, in the page's order, and the files (relative to a trace) each
# reads; a scene has the sensors whose files are on disk.
_RGB = ("rgb/meta.npz", "_pose/meta.npz")
SENSORS = {
    "rgb_left": _RGB,
    "rgb_right": _RGB,
    "lidar": ("lidar/meta.npz",),
    "radar": ("radar/meta.npz",),
    "thermal_left": ("thermal_left/meta.npz",),
    "thermal_right": ("thermal_right/meta.npz",),
    "event_left": ("event_left/events.h5",),
    "event_right": ("event_right/events.h5",),
}
# Fractions of the path between which the moments are spread.
SPAN = (0.05, 0.95)
# Sizes of the saved images and thumbnails (4:3).
SIZE = (480, 360)
THUMB = (240, 180)
# Near and far depths (m) of the lidar colormap, the radar's `[start, stop)`
# range bins, and the event images' window (ms), as the hero mosaic.
DEPTH = (1.0, 50.0)
RADAR_BINS = (16, 256)
EVENT_WINDOW = 10.0
# The most a head can shift left between the stereo images (px; a person
# half a meter away), the rows searched around its own (the images are not
# rectified), and the least correlation of a match.
MAX_SHIFT = 200
ROWS = 12
MATCH = 0.5
# The furthest a sensor's frame may be from a moment (s).
TOLERANCE = 0.5


def _crop(img: np.ndarray) -> np.ndarray:
    """Center-crop an image to `SIZE`'s aspect."""
    h, w = img.shape[:2]
    aspect = SIZE[0] / SIZE[1]
    cw, ch = min(w, round(h * aspect)), min(h, round(w / aspect))
    y, x = (h - ch) // 2, (w - cw) // 2
    return img[y:y + ch, x:x + cw]


def _save(img: np.ndarray, size: tuple[int, int], path: Path) -> None:
    """Resize and save an image as WebP."""
    Image.fromarray(img).resize(size, Image.Resampling.LANCZOS).save(
        path, format="WEBP", quality=80, method=6)


def shift_pose(
    left: np.ndarray, right: np.ndarray, pose: types.HumanPose[np.ndarray],
) -> list[types.HumanPose[np.ndarray]]:
    """Move pose labels from the left image to the right.

    Each detection's head (the box around its face keypoints, or the top of
    its bounding box) is matched in the right image along its rows, and its
    keypoints and box moved by the offset found.

    Returns:
        Labels to blur the right image's faces with, one after the other:
        the moved ones, and, if a detection had no good match, copies with
        it at every offset it could have, a head's width apart.
    """
    gray = [cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) for img in (left, right)]
    h, w = gray[0].shape
    keypoints, bboxes = pose.keypoints.copy(), pose.bboxes.copy()
    sweeps = []
    for d in range(int(pose.n_detections[0, 0])):
        x1, y1, x2, y2 = pose.bboxes[0, 0, d]
        face = pose.keypoints[0, 0, d, :5]
        face = face[pose.confidence[0, 0, d, :5] > 0.3]
        r = max(0.2 * (x2 - x1), 0.07 * (y2 - y1), 8.0)
        if len(face):
            cx, cy = face.mean(axis=0)
        else:
            cx, cy = (x1 + x2) / 2, y1 + r
        xa, xb = int(max(cx - 1.5 * r, 0)), int(min(cx + 1.5 * r, w))
        ya, yb = int(max(cy - 1.5 * r, 0)), int(min(cy + 1.5 * r, h))
        if xb - xa < 8 or yb - ya < 8:
            continue
        x0, y0 = max(xa - MAX_SHIFT, 0), max(ya - ROWS, 0)
        score = cv2.matchTemplate(
            gray[1][y0:min(yb + ROWS, h), x0:xb], gray[0][ya:yb, xa:xb],
            cv2.TM_CCOEFF_NORMED)
        _, best, _, (mx, _) = cv2.minMaxLoc(score)
        if best >= MATCH:
            keypoints[0, 0, d, :, 0] += x0 + mx - xa
            bboxes[0, 0, d, [0, 2]] += x0 + mx - xa
        else:
            sweeps += [(d, -dx) for dx in np.arange(0, MAX_SHIFT + r, r)]
    out = [dataclasses.replace(pose, keypoints=keypoints, bboxes=bboxes)]
    for d, dx in sweeps:
        k, b = pose.keypoints.copy(), pose.bboxes.copy()
        k[0, 0, d, :, 0] += dx
        b[0, 0, d, [0, 2]] += dx
        only = np.zeros_like(pose.bbox_confidence)
        only[0, 0, d] = pose.bbox_confidence[0, 0, d]
        out.append(dataclasses.replace(
            pose, keypoints=k, bboxes=b, bbox_confidence=only))
    return out


def stereo(trace: Path, index: int) -> dict[str, np.ndarray]:
    """Both RGB images of a frame, faces blurred."""
    pair = sensors.StereoH265(str(trace / "rgb"))[index].image[0, 0]
    half = pair.shape[1] // 2
    left, right = pair[:, :half].copy(), pair[:, half:].copy()
    pose = sensors.HumanPose(str(trace / "_pose"))[index]
    moved = shift_pose(left, right, pose)
    for labels in moved:
        right = blur_faces(right, labels)
    return {"rgb_left": blur_faces(left, pose), "rgb_right": right}


def event(trace: Path, side: str, t: float) -> np.ndarray:
    """An event camera's polarities over `EVENT_WINDOW` before `t`, as
    `hero_mosaic._event`."""
    path = str(trace / side)
    ts = sensors.Event(path).metadata.timestamps
    period = float(np.median(np.diff(ts))) * 1e3
    camera = sensors.Event(path, past=math.ceil(EVENT_WINDOW / period))
    p = EventImage(window_ms=EVENT_WINDOW)(
        mosaic._merge(camera[mosaic._nearest(ts, t)])).p[0, 0]
    return mosaic.EVENT_COLORS[p.astype(np.int64) + 1]


def thermal(trace: Path, side: str, t: float) -> np.ndarray:
    """A thermal camera's nearest frame that is not a flat-field
    correction."""
    camera = sensors.Thermal(str(trace / side))
    steady = np.flatnonzero(~camera.metadata.ffc_status)
    j = steady[mosaic._nearest(camera.metadata.timestamps[steady], t)]
    return mosaic._colormap(
        mosaic._stretch(camera[j].image[0, 0]), "inferno")


def covered(trace: Path, name: str, t: float) -> bool:
    """Whether a sensor has a frame within `TOLERANCE` of `t`."""
    if name.startswith("rgb"):
        return True
    if name.startswith("thermal"):
        meta = sensors.Thermal(str(trace / name)).metadata
        ts = meta.timestamps[~meta.ffc_status]
    elif name.startswith("event"):
        ts = sensors.Event(str(trace / name)).metadata.timestamps
    elif name == "lidar":
        ts = sensors.LidarDepth(str(trace / name)).metadata.timestamps
    else:
        ts = sensors.Radar(str(trace / name)).metadata.timestamps
    return bool(len(ts)) and abs(ts[mosaic._nearest(ts, t)] - t) <= TOLERANCE


def moments(trace: Path, count: int) -> list[tuple[int, float, list[float]]]:
    """Pick `count` RGB frames along a trace's path.

    Returns:
        Each frame's index, timestamp and position (m).
    """
    odometry = np.load(trace / "_trajectory" / "odometry.npz")
    ts, pos = odometry["timestamps"], odometry["pos"].astype(np.float64)
    walked = np.concatenate(
        [[0], np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))])
    targets = walked[-1] * np.linspace(*SPAN, count)
    meta = sensors.StereoH265(str(trace / "rgb")).metadata
    # A keyframe decodes from its own packet, which is much faster.
    ok = (meta.keyframes == 0) & (meta.timestamps >= ts[0]) & (
        meta.timestamps <= ts[-1])
    ok = ok & meta.valid if (ok & meta.valid).any() else ok
    frames = np.flatnonzero(ok)
    out = []
    for target in targets:
        t = ts[np.searchsorted(walked, target)]
        index = int(frames[mosaic._nearest(meta.timestamps[frames], t)])
        t = float(meta.timestamps[index])
        out.append((index, t, [
            round(float(np.interp(t, ts, pos[:, axis])), 2)
            for axis in range(3)]))
    return out


def render(
    trace: Path, index: int, t: float, names: list[str], out: Path, i: int,
) -> None:
    """Render and save every sensor of one moment."""
    pair = stereo(trace, index) if "rgb_left" in names else {}
    for name in names:
        if name in pair:
            img = pair[name]
        elif name == "lidar":
            img = mosaic._lidar(trace, t, 2 * SIZE[0], DEPTH)
        elif name == "radar":
            img = cv2.resize(
                mosaic._radar(trace, t, RADAR_BINS), SIZE,
                interpolation=cv2.INTER_NEAREST)
        elif name.startswith("thermal"):
            img = thermal(trace, name, t)
        else:
            img = event(trace, name, t)
        _save(_crop(img), SIZE, out / f"{i}-{name}.webp")
        if name == "rgb_left":
            _save(_crop(img), THUMB, out / f"{i}-thumb.webp")


def main(
    data: Path = Path("/data1/projects/tartanstar/extracted"),
    count: int = 10, workers: int = 8, scenes: list[int] | None = None,
    frames: list[int] | None = None, index_only: bool = False,
    out: Path = ASSETS.parent / "docs" / "trajectories",
) -> int:
    """Pick, render and save the frames of every scene.

    Args:
        data: directory containing the extracted traces.
        count: number of moments per scene.
        workers: number of rendering processes.
        scenes: only these scenes (from 1); all by default.
        frames: only these moments (from 0) of each; all by default.
        index_only: write each scene's `frames.json` only, which reads no
            sensor data but timestamps.
        out: output directory.
    """
    tasks = []
    for k, name in enumerate(SCENES, start=1):
        if scenes and k not in scenes:
            continue
        trace = data / name
        names = [
            s for s, files in SENSORS.items()
            if all((trace / f).exists() for f in files)]
        picked = moments(trace, count)
        has = [[s for s in names if covered(trace, s, t)]
               for _, t, _ in picked]
        (out / str(k)).mkdir(parents=True, exist_ok=True)
        (out / str(k) / "frames.json").write_text(json.dumps({
            "frames": [
                {"position": p, "sensors": h}
                for (_, _, p), h in zip(picked, has)]}) + "\n")
        print(f"Scene {k}: {name}: {', '.join(names)}")
        for i, h in enumerate(has):
            if len(h) < len(names):
                print(f"  moment {i}: no "
                      f"{', '.join(s for s in names if s not in h)}")
        tasks += [
            (trace, index, t, h, out / str(k), i)
            for i, ((index, t, _), h) in enumerate(zip(picked, has))
            if not frames or i in frames]
    if index_only:
        return 0
    with Pool(workers) as pool:
        pool.starmap(render, tasks, chunksize=1)
    print(f"Wrote {len(tasks)} moments to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
