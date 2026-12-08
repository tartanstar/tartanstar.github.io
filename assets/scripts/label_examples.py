"""Render the landing page's label examples: segmentation, depth and pose.

Shows each label at the same four moments as the sensor examples
(`sensor_examples.py`): the RGB frames of the paper's hero figure, which
`FRAMES` lists by index. Everything is drawn in the frame of the depth and
segmentation labels: the left RGB camera, rectified as in the depth pipeline
(the SDK's `StereoRectify`) and scaled to the disparity's 960 x 600.

- RGB: the raw left image, faces blurred (as `_blur_faces` in
  `tstk/scratch/hero.py`, from the frame's pose labels), then rectified and
  scaled.
- Semantic segmentation: the panoptic labels reduced to the SDK's coarse
  classes (`Semseg`), in the figures' colors (`COARSE` in the figures
  repo's `calibration_and_labels.py`), blended over the RGB at `ALPHA`;
  void is left unblended.
- Depth: stereo depth from the disparity labels, magma over log depth
  between its 2nd and 98th percentiles, near bright; pixels without
  disparity are dark.
- Human pose: the skeletons over the RGB, white lines with a black outline
  and yellow joints, for joints with confidence at least `JOINT_CONF`;
  keypoints are rectified like the image.

Writes `docs/images/labels/<label>-<k>.webp`, `k` = 1 to 4 in scene order,
and prints the classes shown (for the page's legend). Reads one frame of
each label per scene; run from `assets/`:

    uv run python scripts/label_examples.py
"""

from pathlib import Path

import cv2
import matplotlib as mpl
import numpy as np
import tyro
from PIL import Image

from tartanstar import sensors, types
from tartanstar.transforms import Semseg, StereoRectify
from tartanstar.types._utils import unbatch

# `assets/`; the site's images are in `../docs/images/`.
ASSETS = Path(__file__).resolve().parent.parent

# Scenes, in `sensor_examples.py`'s order: (trace, left RGB frame). These
# are the frames of the hero figure's panels.
FRAMES = [
    ("2026-10-20-15-09-44", 3165),  # construction site
    ("2026-05-04-21-24-35", 9006),  # night path
    ("2026-06-30-19-12-42", 11190),  # forest
    ("2026-05-08-15-27-23", 979),  # lobby
]

# Coarse classes in id order and their colors, as `COARSE` in the figures
# repo's `calibration_and_labels.py`.
COARSE = [
    ("void", (0, 0, 0)), ("ground", (152, 251, 152)),
    ("floor", (128, 64, 128)), ("stairs", (250, 170, 30)),
    ("wall", (70, 70, 70)), ("ceiling", (64, 170, 160)),
    ("pole", (153, 153, 153)), ("vegetation", (107, 142, 35)),
    ("water", (0, 150, 220)), ("sky", (70, 130, 180)),
    ("person", (220, 20, 60)), ("vehicle", (0, 0, 142)),
    ("cycle", (119, 11, 32)), ("large_vehicle", (0, 60, 100)),
    ("object", (190, 153, 153)),
]
# COCO keypoint pairs joined by the skeleton, and the minimum confidence of
# a drawn joint, as in `calibration_and_labels.py`.
SKELETON = [
    (15, 13), (13, 11), (16, 14), (14, 12), (11, 12), (5, 11), (6, 12),
    (5, 6), (5, 7), (6, 8), (7, 9), (8, 10), (1, 2), (0, 1), (0, 2), (1, 3),
    (2, 4), (3, 5), (4, 6)]
JOINT_CONF = 0.4
JOINT_COLOR = (255, 210, 0)
# Minimum detection confidence of a person whose face is blurred, and the
# blur's size, as the figure's exporter (`tstk/scratch/hero_export.py`).
FACE_CONFIDENCE = 0.25
FACE_SCALE = 1.0
# Opacity of the class colors over the RGB.
ALPHA = 0.6
# Classes covering less of a frame than this are left out of the legend.
LEGEND_MIN = 0.01
# Size of the saved images (as the RGB sensor examples), and the sizes of
# the pose lines and joints in its pixels (it is shown at about half size).
SIZE = (640, 400)
LINE, OUTLINE, JOINT, EDGE = 2.5, 4.0, 2.5, 3.5


def _nearest(ts: np.ndarray, t: float) -> int:
    """Index of the timestamp in `ts` nearest `t`."""
    j = int(np.clip(np.searchsorted(ts, t), 1, len(ts) - 1))
    return j - 1 if t - ts[j - 1] < ts[j] - t else j


def rectify_left(
    intrinsics: types.StereoIntrinsics[np.ndarray],
) -> tuple[np.ndarray, np.ndarray]:
    """Rectification rotation `R1` and projection `P1` of the left camera.

    The same `cv2.stereoRectify` call as the SDK's
    `StereoRectifyMap.from_intrinsics`, which only keeps the remap.
    """
    rx, cv, rz = (
        float(unbatch(v))
        for v in (intrinsics.rx, intrinsics.cv, intrinsics.rz))
    cx, sx = np.cos(rx), np.sin(rx)
    cy, sy = np.cos(cv), np.sin(cv)
    cz, sz = np.cos(rz), np.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    T = np.array([
        -unbatch(intrinsics.baseline), unbatch(intrinsics.ty),
        unbatch(intrinsics.tz)], dtype=np.float64).reshape(3, 1)

    def _dist(c: types.CameraIntrinsics[np.ndarray]) -> np.ndarray:
        # `cv2.stereoRectify` has no fisheye model; the SDK treats it as
        # pinhole.
        return (unbatch(c.dist_coeffs) if c.dist_model == "radtan"
                else np.zeros(4, dtype=np.float64))

    size = (intrinsics.left.size[1], intrinsics.left.size[0])
    R1, _, P1, _, _, _, _ = cv2.stereoRectify(
        unbatch(intrinsics.left.camera_matrix), _dist(intrinsics.left),
        unbatch(intrinsics.right.camera_matrix), _dist(intrinsics.right),
        size, Rz @ Rx @ Ry, T, flags=cv2.CALIB_ZERO_DISPARITY)
    return R1, P1


def blur_faces(
    img: np.ndarray, pose: types.HumanPose[np.ndarray],
) -> np.ndarray:
    """Blur an ellipse around the head of each detected person.

    As `_blur_faces` in `tstk/scratch/hero.py`: the head is at the
    confidence-weighted mean of the face keypoints, sized by the larger of
    their spread and a fraction of the bounding box.
    """
    out = img.astype(np.float32)
    for d in range(int(pose.n_detections[0, 0])):
        if pose.bbox_confidence[0, 0, d] < FACE_CONFIDENCE:
            continue
        kp = pose.keypoints[0, 0, d, :5]
        w = pose.confidence[0, 0, d, :5] + 1e-3
        cx, cy = (kp * w[:, None]).sum(axis=0) / w.sum()
        x1, y1, x2, y2 = pose.bboxes[0, 0, d]
        confident = kp[w > 0.3]
        spread = float(np.ptp(confident[:, 0])) if len(confident) > 1 else 0.0
        r = FACE_SCALE * max(spread, 0.2 * (x2 - x1), 0.07 * (y2 - y1))

        pad = round(2 * r)
        cx, cy = round(cx), round(cy - 0.2 * r)
        xa, xb = max(cx - pad, 0), min(cx + pad, img.shape[1])
        ya, yb = max(cy - pad, 0), min(cy + pad, img.shape[0])
        if xa >= xb or ya >= yb:
            continue
        mask = np.zeros((yb - ya, xb - xa), dtype=np.float32)
        cv2.ellipse(
            mask, (cx - xa, cy - ya), (round(0.9 * r), round(1.15 * r)),
            0, 0, 360, 1.0, -1)
        mask = np.clip(2 * cv2.GaussianBlur(mask, (0, 0), 0.15 * r), 0, 1)
        crop = out[ya:yb, xa:xb]
        blurred = cv2.GaussianBlur(crop, (0, 0), 0.15 * r)
        crop += (blurred - crop) * mask[..., None]
    return out.astype(np.uint8)


def semantics(rgb: np.ndarray, label: np.ndarray) -> np.ndarray:
    """Class colors blended over the RGB; void is left as is."""
    colors = np.array([c for _, c in COARSE], dtype=np.float32)[label]
    a = np.where(label > 0, ALPHA, 0.0)[..., None]
    return (rgb * (1 - a) + colors * a).astype(np.uint8)


def depth(z: np.ndarray) -> np.ndarray:
    """Magma over log depth between its 2nd and 98th percentiles, near
    bright; no disparity (NaN) dark."""
    lz = np.log(z)
    a, b = np.percentile(lz[np.isfinite(lz)], [2, 98])
    x = np.nan_to_num(np.clip((b - lz) / (b - a), 0, 1))
    return (mpl.colormaps["magma"](x)[..., :3] * 255).astype(np.uint8)


def pose(rgb: np.ndarray, poses: np.ndarray, scale: float) -> np.ndarray:
    """Skeletons over the RGB, sized in pixels of the image resized by
    `scale`; drawn 4x supersampled for smooth edges."""
    ss = 4
    h, w = rgb.shape[:2]
    big = cv2.resize(rgb, (w * ss, h * ss), interpolation=cv2.INTER_NEAREST)
    line, outline = (round(v / scale * ss) for v in (LINE, OUTLINE))
    # Fixed-point bits for sub-pixel coordinates, which also scale radii.
    shift = 2
    joint, edge = (
        round(v / scale * ss * (1 << shift)) for v in (JOINT, EDGE))

    def pt(p: np.ndarray) -> tuple[int, int]:
        return tuple(int(v) for v in np.round(p[:2] * ss * (1 << shift)))

    for p in poses:
        ok = p[:, 2] >= JOINT_CONF
        bones = [(a, b) for a, b in SKELETON if ok[a] and ok[b]]
        for width, color in ((outline, (0, 0, 0)), (line, (255, 255, 255))):
            for a, b in bones:
                cv2.line(big, pt(p[a]), pt(p[b]), color, width, cv2.LINE_AA,
                         shift)
        for q in p[ok]:
            cv2.circle(big, pt(q), edge, (0, 0, 0), -1, cv2.LINE_AA, shift)
            cv2.circle(big, pt(q), joint, JOINT_COLOR, -1, cv2.LINE_AA, shift)
    return cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA)


def scene(trace: Path, index: int) -> dict[str, np.ndarray]:
    """Load the labels of left RGB frame `index` of `trace`, and its RGB, in
    the disparity's rectified frame."""
    rgb_sensor = sensors.StereoH265(str(trace / "rgb"))
    stereo = rgb_sensor[index]
    t = float(rgb_sensor.metadata.timestamps[index])
    # Pose labels are on the same frames as the RGB camera.
    detections = sensors.HumanPose(str(trace / "_pose"))[index]
    disparity = sensors.Disparity(str(trace / "_disparity"))
    disp = disparity[_nearest(disparity.metadata.timestamps, t)]
    panoptic = sensors.Panoptic(str(trace / "_panoptic"))
    seg = panoptic[_nearest(panoptic.metadata.timestamps, t)]

    # Blur faces in the raw left image (pose labels are in its pixels), then
    # rectify the pair and scale the left image to the disparity's size,
    # checking that this is the disparity's rectification.
    raw = stereo.image[0, 0]
    half = raw.shape[1] // 2
    raw[:, :half] = blur_faces(raw[:, :half], detections)
    rect = StereoRectify()(stereo).image[0, 0][:, :half]
    R1, P1 = rectify_left(stereo.intrinsics)
    k_disp = unbatch(disp.intrinsics.left.camera_matrix)
    h, w = disp.image.shape[-2:]
    s = w / rect.shape[1]
    if not np.allclose(P1[:2, :3] * s, k_disp[:2], atol=0.5):
        raise ValueError(
            f"{trace.name}: the rectification differs from the disparity's "
            f"({P1[:2, :3] * s} vs {k_disp[:2]})")
    rgb = cv2.resize(rect, (w, h), interpolation=cv2.INTER_AREA)

    # Rectify the keypoints the same way.
    n = int(detections.n_detections[0, 0])
    poses = np.zeros((n, 17, 3), dtype=np.float64)
    if n:
        left = stereo.intrinsics.left
        k, d = unbatch(left.camera_matrix), unbatch(left.dist_coeffs)
        pts = detections.keypoints[0, 0, :n].astype(np.float64).reshape(
            -1, 1, 2)
        if left.dist_model == "equidistant":
            pts = cv2.fisheye.undistortPoints(pts, k, d, R=R1, P=P1)
        else:
            pts = cv2.undistortPoints(pts, k, d, R=R1, P=P1)
        poses[..., :2] = pts.reshape(n, 17, 2) * s
        poses[..., 2] = detections.confidence[0, 0, :n]

    # Panoptic labels share the disparity's rectification, at another size.
    label = Semseg.from_classmap()(seg).classes[0, 0]
    label = cv2.resize(label, (w, h), interpolation=cv2.INTER_NEAREST)
    disp_px = disp.image[0, 0] / 256.0
    baseline = float(unbatch(disp.intrinsics.baseline)) * 1e-3
    with np.errstate(divide="ignore"):
        z = np.where(
            disp_px > 0, k_disp[0, 0] * baseline / disp_px, np.nan)
    return {"rgb": rgb, "label": label, "depth": z, "pose": poses}


def main(
    data: Path = Path("/data1/projects/tartanstar/extracted"),
    quality: int = 80,
    out: Path = ASSETS.parent / "docs" / "images" / "labels",
) -> int:
    """Draw, downscale and save each label of each scene.

    Args:
        data: directory containing the extracted traces.
        quality: WebP quality.
        out: output directory.
    """
    out.mkdir(parents=True, exist_ok=True)
    shown: set[int] = set()
    for k, (name, index) in enumerate(FRAMES, start=1):
        print(f"Scene {k}: {name} #{index}")
        x = scene(data / name, index)
        label = x["label"]
        frac = np.bincount(label.ravel(), minlength=len(COARSE)) / label.size
        shown |= {int(c) for c in np.flatnonzero(frac >= LEGEND_MIN) if c}
        scale = SIZE[0] / x["rgb"].shape[1]
        panels = {
            "semantics": semantics(x["rgb"], label),
            "depth": depth(x["depth"]),
            "pose": pose(x["rgb"], x["pose"], scale),
        }
        for label_name, img in panels.items():
            pil = Image.fromarray(img).resize(SIZE, Image.Resampling.LANCZOS)
            path = out / f"{label_name}-{k}.webp"
            pil.save(path, format="WEBP", quality=quality, method=6)
            print(f"  {path.name}: {pil.width}x{pil.height}, "
                  f"{path.stat().st_size / 1e3:.0f} KB")

    print("Classes shown (>= {:.0%} of a frame):".format(LEGEND_MIN))
    for c in sorted(shown):
        name, (r, g, b) = COARSE[c]
        print(f"  - {{ name: {name}, color: \"#{r:02x}{g:02x}{b:02x}\" }}")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
