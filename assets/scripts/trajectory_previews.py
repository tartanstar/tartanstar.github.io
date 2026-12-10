"""Render a still of each scene of the landing page's 3D views.

The page shows a scene's still, with a button to load its 3D view, so that
no visitor downloads a map (~10 MB) without asking for it. The still is the
view as `docs/javascripts/trajectory.js` first shows it, so that the map
fills in where the still was: the same camera (its `home`), at the view's
16:9 and twice its pixels, with the points as its default sliders draw them
(squares of half a voxel, at least a pixel, blended at 0.8 in file order)
and the path over them. A narrower view (on phones) shows the middle of it,
as the view's vertical field of view is fixed.

Reads the scenes' `docs/trajectories/<k>.bin` (see `trajectory_examples.py`)
and writes `docs/trajectories/<k>/preview.webp`. Light enough to run
anywhere, from `assets/`:

    uv run python scripts/trajectory_previews.py
"""

import math
from pathlib import Path

import numpy as np
import tyro
from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent.parent

# As in `trajectory.js`.
FOV = math.radians(40)
AZIMUTH, ELEVATION = -2.2, 0.85
TURBO = [
    "30123b", "4145ab", "4675ed", "39a2fc", "1bcfd4", "24eca6", "61fc6c",
    "a4fc3c", "d1e834", "f3c63a", "fe9b2d", "f36315", "d93806", "ae1801",
    "7a0403"]
GROUND = "101720"
SIZE, ALPHA = 0.5, 0.8  # the sliders' defaults (`templates/trajectory.html`)
MAX_SIZE = 64  # CSS px
HEADER = 36


def rgb(hex: str) -> np.ndarray:
    return np.array([int(hex[i:i + 2], 16) for i in (0, 2, 4)], np.float64)


def ramp() -> np.ndarray:
    """The viewer's colormap texture, `[256, 3]` in 0-255."""
    stops = np.stack([rgb(h) for h in TURBO])
    at = np.arange(256) / 255 * (len(stops) - 1)
    j = np.minimum(len(stops) - 2, np.floor(at).astype(int))
    return np.round(stops[j] + (at - j)[:, None] * (stops[j + 1] - stops[j]))


def read(path: Path) -> dict:
    """A scene's header, path and points, in meters."""
    b = path.read_bytes()
    n, m = np.frombuffer(b, "<u4", 2)
    x, y, z, scale, low, high, voxel = np.frombuffer(b, "<f4", 7, 8)
    origin = np.array([x, y, z], np.float64)
    q = np.frombuffer(b, "<u2", 3 * m, HEADER).reshape(m, 3)
    rec = np.frombuffer(
        b, [("q", "<u2", 3), ("n", "i1", 2)], n, HEADER + 6 * m)
    return dict(
        origin=origin, scale=float(scale), low=float(low), high=float(high),
        voxel=float(voxel), extent=float(scale) * 65535, path_q=q,
        path=origin + scale * q.astype(np.float64),
        points=origin + scale * rec["q"].astype(np.float64))


def camera(scene: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """The view's starting camera: rows right, up, back; eye; distance."""
    q = scene["path_q"].astype(np.float64)
    lo, hi = q.min(axis=0), q.max(axis=0)
    center = scene["origin"] + scene["scale"] * (lo + hi) / 2
    radius = max(5.0, scene["scale"] * np.linalg.norm(hi - lo) / 2)
    distance = 1.05 * radius / math.tan(FOV / 2)
    back = np.array([
        math.cos(ELEVATION) * math.cos(AZIMUTH),
        math.cos(ELEVATION) * math.sin(AZIMUTH), math.sin(ELEVATION)])
    right = np.cross([0, 0, 1], back)
    right /= np.linalg.norm(right)
    up = np.cross(back, right)
    return np.stack([right, up, back]), center + distance * back, distance


def project(xyz, axes, eye, width, height):
    """Pixel coordinates and depth `w` of world points."""
    v = (xyz - eye) @ axes.T
    w = -v[:, 2]
    f = 1 / math.tan(FOV / 2)
    with np.errstate(divide="ignore", invalid="ignore"):
        px = (f * height / width * v[:, 0] / w + 1) / 2 * width
        py = (1 - f * v[:, 1] / w) / 2 * height
    return px, py, w


def render(scene: dict, width: int, height: int, ratio: float) -> Image.Image:
    axes, eye, distance = camera(scene)
    near, far = distance / 50, distance * 4 + 2 * scene["extent"]
    pts = scene["points"]
    px, py, w = project(pts, axes, eye, width, height)
    keep = np.flatnonzero((w > near) & (w < far))

    # Colors, by height, from the ramp as the texture samples it.
    span = max(scene["high"] - scene["low"], 1e-3)
    t = np.clip((pts[keep, 2] - scene["low"]) / span, 0, 1) * 255
    lut = ramp()
    i0 = np.minimum(np.floor(t).astype(int), 254)
    color = lut[i0] + (t - i0)[:, None] * (lut[i0 + 1] - lut[i0])

    # Squares covering the pixel centers within half their size.
    size = np.clip(
        SIZE * scene["voxel"] * height / (2 * math.tan(FOV / 2)) / w[keep],
        1, MAX_SIZE * ratio)
    x0 = np.ceil(px[keep] - size / 2 - 0.5).astype(int)
    x1 = np.floor(px[keep] + size / 2 - 0.5).astype(int)
    y0 = np.ceil(py[keep] - size / 2 - 0.5).astype(int)
    y1 = np.floor(py[keep] + size / 2 - 0.5).astype(int)
    # A square of one pixel or less covers at least the pixel it is in.
    one = x1 < x0
    x0[one] = x1[one] = np.floor(px[keep][one]).astype(int)
    one = y1 < y0
    y0[one] = y1[one] = np.floor(py[keep][one]).astype(int)

    pix, order, col = [], [], []
    for dx in range(int((x1 - x0).max()) + 1):
        for dy in range(int((y1 - y0).max()) + 1):
            on = (x0 + dx <= x1) & (y0 + dy <= y1)
            x, y = x0[on] + dx, y0[on] + dy
            inside = (x >= 0) & (x < width) & (y >= 0) & (y < height)
            idx = np.flatnonzero(on)[inside]
            pix.append(y[inside] * width + x[inside])
            order.append(idx)
            col.append(color[idx])
    pix, order = np.concatenate(pix), np.concatenate(order)
    col = np.concatenate(col)

    # Blended in file order: each covers what came before by ALPHA.
    s = np.lexsort((order, pix))
    pix, col = pix[s], col[s]
    count = np.bincount(pix, minlength=width * height)
    end = np.cumsum(count)[pix]
    after = end - 1 - np.arange(len(pix))
    weight = ALPHA * (1 - ALPHA) ** after
    out = np.empty((width * height, 3))
    for c in range(3):
        out[:, c] = np.bincount(pix, col[:, c] * weight, width * height)
    out += rgb(GROUND) * ((1 - ALPHA) ** count)[:, None]
    image = Image.fromarray(
        np.round(out).clip(0, 255).astype(np.uint8).reshape(height, width, 3))

    # The path, with its ends, drawn 4x larger and scaled down to smooth it.
    k = 4
    layer = Image.new("RGBA", (width * k, height * k))
    draw = ImageDraw.Draw(layer)
    px, py, w = project(scene["path"], axes, eye, width, height)
    runs, run = [], []
    for x, y, d in zip(px * k, py * k, w):
        if d < near:
            if len(run) > 1:
                runs.append(run)
            run = []
        else:
            run.append((x, y))
    if len(run) > 1:
        runs.append(run)
    for fill, lw in [((0, 0, 0, 191), 4.5), ((255, 255, 255, 255), 2)]:
        lw = round(lw * ratio * k)
        for run in runs:
            draw.line(run, fill=fill, width=lw, joint="curve")
            for x, y in (run[0], run[-1]):
                r = lw / 2
                draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)
    for i, fill in [(0, "#" + GROUND), (-1, "#ffffff")]:
        if w[i] < near:
            continue
        x, y, r = px[i] * k, py[i] * k, 4.5 * ratio * k
        draw.ellipse(
            (x - r, y - r, x + r, y + r), fill=fill, outline="#ffffff",
            width=round(2 * ratio * k))
    layer = layer.resize((width, height), Image.LANCZOS)
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def main(
    scenes: Path = ASSETS.parent / "docs" / "trajectories",
    width: int = 1600, ratio: float = 2.0, quality: int = 80,
) -> int:
    """Render every scene's still.

    Args:
        scenes: directory of the scenes' files.
        width: of the still, in pixels; it is 16:9.
        ratio: device pixels per CSS pixel the still is drawn for, which
            sizes the path and the largest points as the view does.
        quality: WebP quality.
    """
    height = round(width * 9 / 16)
    for src in sorted(scenes.glob("*.bin")):
        image = render(read(src), width, height, ratio)
        dst = scenes / src.stem / "preview.webp"
        dst.parent.mkdir(exist_ok=True)
        image.save(dst, quality=quality, method=6)
        print(f"{dst}: {dst.stat().st_size / 1e3:.0f} kB")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
