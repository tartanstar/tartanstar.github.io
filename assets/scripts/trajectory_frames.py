"""Render the frames along each scene of the landing page's 3D views.

The scenes are those of `trajectory_examples.py`. Each gets `count` moments
where something is going on: valid RGB keyframes (one a second) between 5%
and 95% of the way along its path, scored by the people and vehicles in
them (`score`, from their pose and panoptic labels), and picked greedily,
the best first, at least half the even spacing apart along the path (so
they still cover it). Every sensor is shown at its frame nearest in time,
as in the hero mosaic (`hero_mosaic.py`, whose rendering this reuses), whole,
in its own aspect (`SIZES`):

- RGB: both images of the stereo pair, faces blurred. The left's are
  blurred from the frame's pose labels (as the label examples,
  `label_examples.py`); the labels are in the left image's pixels, so for
  the right each person's head is found by matching it along its rows
  (`shift_pose`), and where no match is good, blurred over the whole range
  it could be in.
- Lidar: range, in a square equirectangular (spherical) image `LIDAR_FOV`
  across and down about the left RGB camera's axes (`lidar`), colormapped
  (turbo) linearly in inverse range.
- Radar: log power (viridis) over range, near range at the bottom, and
  Doppler velocity (`radar_doppler`) or azimuth (`radar_azimuth`), each
  stretched to its size rather than cropped (`radar`).
- Thermal: both cameras, each contrast-stretched between its 1st and 99th
  percentiles (inferno).
- Event: both cameras' polarity images; red is positive, blue is negative,
  and gray is no event. Event data is only on disk for some traces; a scene
  without it has no event images, unless `--remote` names a copy of the
  dataset to read it from (`with_remote`).

A sensor that has no frame within `TOLERANCE` of a moment (a camera that
dropped out for part of a trace, say) is left out of that moment.

Writes, to `docs/trajectories/<k>/`, `k` = 1 to 4 in scene order:

- `<i>-<sensor>.webp`, `i` = 0 to `count - 1` along the path, and
  `<i>-thumb.webp`, a small copy of the left RGB;
- `frames.json`: `frames`, each with `position` (x, y, z in the map's
  world frame, m) and `sensors`, those it has an image of.

These are read by `docs/javascripts/trajectory.js`. To check the picks
first, `--sheet-dir <dir>` only picks them, and saves a contact sheet of their
left RGB images (faces not blurred: not for the site). Rendering decodes a
frame of each sensor per moment from the full-resolution dataset, so run it
as a Slurm job (see the cluster rules), e.g. from `assets/`:

    sbatch -p cpu --time=0:20:00 --cpus-per-task=8 --mem=16G \\
        --wrap "uv run python scripts/trajectory_frames.py --workers 8"

The event data missing from disk is in the dataset's copy on airlab storage.
A read-only mount of it, made in the job (a mount is only seen on its own
node), is enough, as only a few milliseconds of events are read a moment:

    sbatch -p cpu --time=0:20:00 --cpus-per-task=8 --mem=16G --wrap '
        m=$(mktemp -d) && rclone mount airlab:/tartanstar/extracted $m \\
            --read-only --vfs-cache-mode off --buffer-size 1M \\
            --daemon --daemon-wait 30s &&
        uv run python scripts/trajectory_frames.py --workers 8 --remote $m
        s=$?; fusermount -u $m; exit $s'
"""

# ruff: noqa: E402, I001
import dataclasses
import json
import math
import tempfile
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
from tartanstar.utils.extrinsics import get_transform
from tartanstar.transforms import EventImage, RadarSpectrum
from tartanstar.utils.classes import VIPSEG_CLASSES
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
    "radar_doppler": ("radar/meta.npz",),
    "radar_azimuth": ("radar/meta.npz",),
    "thermal_left": ("thermal_left/meta.npz",),
    "thermal_right": ("thermal_right/meta.npz",),
    "event_left": ("event_left/events.h5",),
    "event_right": ("event_right/events.h5",),
}
# Fractions of the path between which the moments are spread.
SPAN = (0.05, 0.95)
# Sizes (width, height) of the saved images, by the start of the sensor's
# name: each camera's own aspect (RGB 1920 x 1200, thermal 640 x 512, and
# event 1280 x 720), and for the others, a square (lidar) and 2:3 (radar). The thumbnails, of the left RGB, are cropped to 4:3.
SIZES = {
    "rgb": (480, 300),
    "thermal": (480, 384),
    "event": (480, 270),
    "lidar": (480, 480),
    "radar_doppler": (320, 480),
    "radar_azimuth": (320, 480),
}
THUMB = (240, 180)
# Near and far depths (m) of the lidar colormap, the radar's `[start, stop)`
# range bins, and the event images' window (ms), as the hero mosaic.
DEPTH = (1.0, 50.0)
# Field of view (deg) across the lidar's images; down, it is in proportion.
LIDAR_FOV = 180.0
RADAR_BINS = (16, 256)
# The radar's Doppler bins (chirps, as many as its FFT's size) and azimuth
# bins (its FFT's size; the virtual array is zero-padded to it).
DOPPLER_BINS = 128
AZIMUTH_BINS = 128
EVENT_WINDOW = 10.0
# The most a head can shift left between the stereo images (px; a person
# half a meter away), the rows searched around its own (the images are not
# rectified), and the least correlation of a match.
MAX_SHIFT = 200
ROWS = 12
MATCH = 0.5
# The furthest a sensor's frame may be from a moment (s).
TOLERANCE = 0.5
# Scoring: a person (a pose detection of at least `PERSON_CONFIDENCE`, in
# the thumbnail's 4:3 crop) counts up to 1, in proportion to their height up to
# `PERSON_HEIGHT` (px, of 1200), so that close ones count more; a vehicle (a
# panoptic segment of at least `SEGMENT_SCORE` of 255) counts its weight.
# Cars and trucks are mostly parked, so a row of them should not outweigh a
# person: they count little, and at most `MAX_PARKED` in all.
PERSON_CONFIDENCE = 0.5
PERSON_HEIGHT = 300.0
SEGMENT_SCORE = 200
VEHICLES = {"bus": 1.0, "bicycle": 1.0, "motorcycle": 1.0}
PARKED = {"car": 0.15, "truck": 0.15}
MAX_PARKED = 1.0
# Moments are at least this fraction of the even spacing apart.
MIN_GAP = 0.5


def _size(name: str) -> tuple[int, int]:
    """The size of a sensor's saved images."""
    return next(v for k, v in SIZES.items() if name.startswith(k))


def _crop(img: np.ndarray) -> np.ndarray:
    """Center-crop an image to `THUMB`'s aspect."""
    h, w = img.shape[:2]
    aspect = THUMB[0] / THUMB[1]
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


def lidar(trace: Path, t: float) -> np.ndarray:
    """The lidar's range around the left RGB camera, at twice its size.

    Each pixel is a direction, its column the azimuth and its row the
    elevation about the camera's axes, evenly over `LIDAR_FOV` (deg) across
    and in proportion down, and shows the range of the nearest beam and tick
    of the scan (as `LidarRectify`, which makes pinhole images). The dome
    lidar faces forward, and sees the half of the sphere ahead of it:
    directions outside that, and missing returns, are black.
    """
    camera = sensors.LidarDepth(str(trace / "lidar"))
    scan = camera[mosaic._nearest(camera.metadata.timestamps, t)]
    w, h = (2 * n for n in _size("lidar"))
    half = math.radians(LIDAR_FOV) / 2
    az, el = np.meshgrid(
        ((np.arange(w) + 0.5) / w * 2 - 1) * half,
        (1 - (np.arange(h) + 0.5) / h * 2) * half * h / w)
    # In the camera's optical frame (x right, y down, z forward), then the
    # lidar's.
    rays = np.stack(
        [np.cos(el) * np.sin(az), -np.sin(el), np.cos(el) * np.cos(az)], -1)
    rotation = get_transform(
        "os_dome_lidar", "zed_left_camera_frame_optical")[:3, :3]
    x, y, z = np.moveaxis(rays @ rotation, -1, 0)

    intrinsics = scan.intrinsics
    alt = np.deg2rad(np.asarray(intrinsics.beam_altitude, np.float64).ravel())
    offset = np.deg2rad(
        np.asarray(intrinsics.beam_azimuth, np.float64).ravel())
    columns = int(np.asarray(intrinsics.columns).ravel()[0])
    elevation = np.arctan2(z, np.hypot(x, y))
    order = np.argsort(alt)
    sorted_alt = alt[order]
    k = np.clip(np.searchsorted(sorted_alt, elevation), 1, len(alt) - 1)
    k -= (elevation - sorted_alt[k - 1]) < (sorted_alt[k] - elevation)
    beam = order[k]
    # The encoder angle decreases along the scan's columns.
    encoder = (np.arctan2(y, x) + offset[beam]) % (2 * np.pi)
    tick = np.round(
        columns * (1 - encoder / (2 * np.pi))).astype(np.int64) % columns
    rng = scan.rng[0, 0][beam, tick] * 1e-3
    gap = np.median(np.diff(sorted_alt))
    rng[elevation < sorted_alt[0] - gap / 2] = 0

    near, far = 1 / DEPTH[0], 1 / DEPTH[1]
    inv = 1 / np.maximum(rng, 1e-3)
    rgb = mosaic._colormap(
        np.clip((inv - far) / (near - far), 0, 1).astype(np.float32), "turbo")
    rgb[rng <= 0] = 0
    return rgb


def radar(trace: Path, t: float) -> dict[str, np.ndarray]:
    """Range-Doppler and range-azimuth log power of `DOPPLER_BINS` chirps
    centered on `t`, over `RADAR_BINS`, near range at the bottom.

    As in `hero_mosaic._radar`: without windowing, the azimuth FFT (padded to
    `AZIMUTH_BINS`) and elevation beamforming keep the power of the virtual
    antennas up to scale, so summing over them is a non-coherent sum; the
    range-azimuth image sums over Doppler too. Each is colormapped between
    its median and 99.9th percentile, the range-Doppler image's without the
    zero-Doppler bin (static clutter). Azimuth increases to the right, as in
    the camera images.
    """
    near, far = RADAR_BINS
    camera = sensors.Radar(str(trace / "radar"), window=DOPPLER_BINS)
    # Aggregated frames are timestamped at their first chirp.
    chirp = float(camera.metadata.modulation.frame_period[0]) * 1e-3
    data = camera[mosaic._nearest(
        camera.metadata.timestamps, t - DOPPLER_BINS / 2 * chirp)]
    spectrum = RadarSpectrum(size={"azimuth": AZIMUTH_BINS})(
        data).spectrum[0, 0, ..., near:far, :]
    # Doppler, elevation, azimuth, range.
    power = np.sum(spectrum ** 2, axis=-1)
    rd = power.sum(axis=(1, 2)).T[::-1]
    ra = power.sum(axis=(0, 1)).T[::-1]

    def colormap(p: np.ndarray, ref: np.ndarray) -> np.ndarray:
        db = 10 * np.log10(np.maximum(p, 1e-12))
        a, b = np.percentile(10 * np.log10(np.maximum(ref, 1e-12)), [50, 99.9])
        return mosaic._colormap(
            np.clip((db - a) / (b - a), 0, 1).astype(np.float32), "viridis")

    return {
        "radar_doppler": colormap(
            rd, np.delete(rd, rd.shape[1] // 2, axis=1)),
        "radar_azimuth": colormap(ra, ra),
    }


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


def with_remote(trace: Path, remote: Path, tmp: Path) -> Path:
    """A trace, as a directory of links to it in `tmp`, in which each event
    camera without `events.h5` on disk reads it from `remote` (a copy of the
    dataset, such as a read-only mount of it).

    The rest of each camera, its metadata, is still read from disk: it may
    have been extracted again since the copy was made (the events themselves
    have the same checksum).
    """
    out = tmp / trace.name
    out.mkdir()
    for src in trace.iterdir():
        far = remote / trace.name / src.name / "events.h5"
        if (src.name.startswith("event") and not (src / "events.h5").exists()
                and far.exists()):
            (out / src.name).mkdir()
            for f in src.iterdir():
                (out / src.name / f.name).symlink_to(f)
            (out / src.name / "events.h5").symlink_to(far)
        else:
            (out / src.name).symlink_to(src)
    return out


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
        ts = sensors.Radar(str(trace / "radar")).metadata.timestamps
    return bool(len(ts)) and abs(ts[mosaic._nearest(ts, t)] - t) <= TOLERANCE


def score(trace: Path, frames: np.ndarray) -> np.ndarray:
    """How much is going on in each of `frames` (RGB frame indices), and
    the people and vehicles counted, `[len(frames), 3]`."""
    out = np.zeros((len(frames), 3))
    pose = trace / "_pose"
    if (pose / "meta.npz").exists():
        offset = np.load(pose / "meta.npz")["offset"]
        boxes = np.load(pose / "bboxes.npz")
        bb, conf = boxes["bboxes"], boxes["confidence"]
        width = 1920
        lo = (width - 1200 * THUMB[0] / THUMB[1]) / 2
        for j, i in enumerate(frames):
            b = bb[offset[i]:offset[i + 1]]
            c = conf[offset[i]:offset[i + 1]]
            x = (b[:, 0] + b[:, 2]) / 2
            keep = (c >= PERSON_CONFIDENCE) & (x >= lo) & (x <= width - lo)
            h = b[keep, 3] - b[keep, 1]
            out[j, 1] = np.minimum(h / PERSON_HEIGHT, 1).sum()
    panoptic = trace / "_panoptic"
    if (panoptic / "meta.npz").exists():
        meta = np.load(panoptic / "meta.npz")
        seg, cls, sc = meta["seg_offsets"], meta["classes"], meta["scores"]
        moving, parked = np.zeros(256), np.zeros(256)
        for weight, kinds in [(moving, VEHICLES), (parked, PARKED)]:
            for name, w in kinds.items():
                weight[VIPSEG_CLASSES.index(name)] = w
        for j, i in enumerate(frames):
            k = slice(seg[i], seg[i + 1])
            sure = sc[k] >= SEGMENT_SCORE
            out[j, 2] = (moving[cls[k]] * sure).sum() + min(
                (parked[cls[k]] * sure).sum(), MAX_PARKED)
    out[:, 0] = out[:, 1] + out[:, 2]
    return out


def moments(
    trace: Path, count: int,
) -> list[tuple[int, float, list[float], np.ndarray]]:
    """Pick `count` RGB frames along a trace's path where something is
    going on.

    Returns:
        Each frame's index, timestamp, position (m) and score (`score`), in
        order along the path.
    """
    odometry = np.load(trace / "_trajectory" / "odometry.npz")
    ts, pos = odometry["timestamps"], odometry["pos"].astype(np.float64)
    walked = np.concatenate(
        [[0], np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))])
    meta = sensors.StereoH265(str(trace / "rgb")).metadata
    # A keyframe decodes from its own packet, which is much faster.
    ok = (meta.keyframes == 0) & (meta.timestamps >= ts[0]) & (
        meta.timestamps <= ts[-1])
    ok = ok & meta.valid if (ok & meta.valid).any() else ok
    frames = np.flatnonzero(ok)
    at = np.interp(meta.timestamps[frames], ts, walked)
    lo, hi = walked[-1] * np.array(SPAN)
    inside = (at >= lo) & (at <= hi)
    frames, at = frames[inside], at[inside]
    scores = score(trace, frames)

    # The best first; among equals (as when nothing is going on), the one
    # furthest along the path from those picked.
    gap = MIN_GAP * (hi - lo) / count
    free = np.ones(len(frames), dtype=bool)
    picked: list[int] = []
    while len(picked) < count and free.any():
        far = (np.abs(at[:, None] - at[picked]).min(axis=1) if picked
               else np.zeros(len(at)))
        j = int(np.lexsort((far, np.where(free, scores[:, 0], -1)))[-1])
        picked.append(j)
        free &= np.abs(at - at[j]) >= gap
    out = []
    for j in sorted(picked, key=lambda j: at[j]):
        index = int(frames[j])
        t = float(meta.timestamps[index])
        out.append((index, t, [
            round(float(np.interp(t, ts, pos[:, axis])), 2)
            for axis in range(3)], scores[j]))
    return out


def sheet(trace: Path, picked: list, path: Path) -> None:
    """Save the left RGB images of the moments picked, cropped as the
    thumbnails (as scored), in a grid, each captioned with its score."""
    from PIL import ImageDraw

    w, h = 2 * THUMB[0], 2 * THUMB[1]

    rgb = sensors.StereoH265(str(trace / "rgb"))
    tiles = []
    for index, _, _, s in picked:
        pair = rgb[index].image[0, 0]
        tile = Image.fromarray(_crop(pair[:, :pair.shape[1] // 2])).resize(
            (w, h), Image.Resampling.LANCZOS)
        ImageDraw.Draw(tile).text(
            (6, 6), f"{s[0]:.1f}: {s[1]:.1f} people, {s[2]:.1f} vehicles",
            fill="white", stroke_width=2, stroke_fill="black")
        tiles.append(tile)
    cols = 5
    grid = Image.new(
        "RGB", (cols * w, math.ceil(len(tiles) / cols) * h))
    for i, tile in enumerate(tiles):
        grid.paste(tile, ((i % cols) * w, (i // cols) * h))
    grid.save(path, quality=80)


def render(
    trace: Path, index: int, t: float, names: list[str], out: Path, i: int,
) -> None:
    """Render and save every sensor of one moment."""
    pair = stereo(trace, index) if "rgb_left" in names else {}
    spectra = radar(trace, t) if any(
        n.startswith("radar") for n in names) else {}
    for name in names:
        if name in pair:
            img = pair[name]
        elif name == "lidar":
            img = lidar(trace, t)
        elif name.startswith("radar"):
            img = spectra[name]
        elif name.startswith("thermal"):
            img = thermal(trace, name, t)
        else:
            img = event(trace, name, t)
        _save(img, _size(name), out / f"{i}-{name}.webp")
        if name == "rgb_left":
            _save(_crop(img), THUMB, out / f"{i}-thumb.webp")


def main(
    data: Path = Path("/data1/projects/tartanstar/extracted"),
    count: int = 10, workers: int = 8, scenes: list[int] | None = None,
    frames: list[int] | None = None, index_only: bool = False,
    sheet_dir: Path | None = None, remote: Path | None = None,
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
        sheet_dir: only pick the moments, and save a contact sheet of each
            scene's, `<k>.jpg`, here.
        remote: a copy of `data` to read the event data missing from it
            from, such as a read-only mount of the dataset's remote copy.
        out: output directory.
    """
    tasks = []
    links = tempfile.TemporaryDirectory()
    for k, name in enumerate(SCENES, start=1):
        if scenes and k not in scenes:
            continue
        trace = data / name
        if remote is not None:
            trace = with_remote(trace, remote, Path(links.name))
        names = [
            s for s, files in SENSORS.items()
            if all((trace / f).exists() for f in files)]
        picked = moments(trace, count)
        print(f"Scene {k}: {name}: scores " + ", ".join(
            f"{s[0]:.1f}" for *_, s in picked))
        if sheet_dir is not None:
            sheet_dir.mkdir(parents=True, exist_ok=True)
            sheet(trace, picked, sheet_dir / f"{k}.jpg")
            continue
        has = [[s for s in names if covered(trace, s, t)]
               for _, t, _, _ in picked]
        (out / str(k)).mkdir(parents=True, exist_ok=True)
        (out / str(k) / "frames.json").write_text(json.dumps({
            "frames": [
                {"position": p, "sensors": h}
                for (_, _, p, _), h in zip(picked, has)]}) + "\n")
        print(f"  sensors: {', '.join(names)}")
        for i, h in enumerate(has):
            if len(h) < len(names):
                print(f"  moment {i}: no "
                      f"{', '.join(s for s in names if s not in h)}")
        tasks += [
            (trace, index, t, h, out / str(k), i)
            for i, ((index, t, _, _), h) in enumerate(zip(picked, has))
            if not frames or i in frames]
    if index_only or sheet_dir is not None:
        return 0
    with links, Pool(workers) as pool:
        pool.starmap(render, tasks, chunksize=1)
    print(f"Wrote {len(tasks)} moments to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
