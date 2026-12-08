"""Render the landing page's IMU example: a short trace from the GQ7.

Plots raw acceleration and angular velocity from `imu_gq7.npz` (all three
sensor-frame axes) as two stacked panels sharing a time axis, over `window`
seconds centered on `t`; by default, the hero figure's construction site
scene (`sensor_examples.py`'s first scene). Samples are averaged in groups of
`decimate` to keep the page small.

Writes an SVG partial for the landing page template, which inlines it. Its
colors are left to the site's CSS (`.ts-imu*` in `landing.css`), so it
follows the light and dark color schemes. Usage, from `assets/`:

    uv run python scripts/imu_trace.py
"""

from pathlib import Path

import numpy as np
import tyro

# `assets/`; the partial goes in `../overrides/partials/home/`.
ASSETS = Path(__file__).resolve().parent.parent

# Layout, in SVG user units (about CSS px at the usual displayed width).
WIDTH = 440
LEFT, RIGHT = 34, 6  # plot margins, for the tick labels
TOP = 0  # above the first panel
TITLE = 18  # above each panel, for its title
PANEL = 112  # height of each panel's plot area
GAP = 14  # between a panel and the next one's title
BOTTOM = 20  # below the last panel, for the time ticks
AXES = ("x", "y", "z")


def _ticks(lo: float, hi: float, n: int = 4) -> np.ndarray:
    """At most about `n` round tick values spanning `[lo, hi]`."""
    raw = (hi - lo) / n
    mag = 10 ** np.floor(np.log10(raw))
    step = mag * min(s for s in (1, 2, 2.5, 5, 10) if s * mag >= raw)
    return np.arange(np.ceil(lo / step), np.floor(hi / step) + 1) * step


def _fmt(v: float) -> str:
    return f"{v:g}".replace("-", "−")


def _panel(
    t: np.ndarray, data: np.ndarray, top: float, title: str,
    duration: float, last: bool,
) -> list[str]:
    """One panel: title, grid, tick labels, then a line per axis."""
    lo, hi = float(data.min()), float(data.max())
    pad = 0.06 * (hi - lo)
    lo, hi = lo - pad, hi + pad
    y0 = top + TITLE
    inner = WIDTH - LEFT - RIGHT

    def x_of(v: np.ndarray) -> np.ndarray:
        return LEFT + v / duration * inner

    def y_of(v: np.ndarray) -> np.ndarray:
        return y0 + (hi - v) / (hi - lo) * PANEL

    out = [f'<text class="ts-imu__title" x="{LEFT}" y="{top + 12}">'
           f'{title}</text>']
    for v in _ticks(lo, hi):
        y = float(y_of(np.array(v)))
        cls = "ts-imu__zero" if v == 0 else "ts-imu__grid"
        out.append(f'<line class="{cls}" x1="{LEFT}" x2="{WIDTH - RIGHT}" '
                   f'y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="ts-imu__tick" x="{LEFT - 5}" '
                   f'y="{y + 3.5:.1f}" text-anchor="end">{_fmt(v)}</text>')
    if last:
        for s in _ticks(0, duration, n=5):
            x = float(x_of(np.array(s)))
            label = f"{s:g} s"
            out.append(f'<text class="ts-imu__tick" x="{x:.1f}" '
                       f'y="{y0 + PANEL + 14}" text-anchor="middle">'
                       f'{label}</text>')
    xs = x_of(t)
    for k, axis in enumerate(AXES):
        ys = y_of(data[:, k])
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
        out.append(f'<polyline class="ts-imu__line ts-imu__line--{axis}" '
                   f'points="{pts}"/>')
    return out


def main(
    trace: str = "2026-10-20-15-09-44", t: float = 1792523490.0,
    window: float = 5.0, decimate: int = 2,
    data: Path = Path("/data1/projects/tartanstar/extracted"),
    out: Path = ASSETS.parent / "overrides" / "partials" / "home"
    / "imu-trace.svg",
) -> int:
    """Load, decimate and draw the trace.

    Args:
        trace: trace to plot from.
        t: center of the window, in unix epoch seconds.
        window: duration of the window, in seconds.
        decimate: number of samples averaged into each plotted point.
        data: directory containing the extracted traces.
        out: output SVG partial.
    """
    npz = np.load(data / trace / "imu_gq7.npz")
    ts = npz["ts"]
    m = (ts >= t - window / 2) & (ts < t + window / 2)
    n = m.sum() // decimate * decimate

    def _avg(x: np.ndarray) -> np.ndarray:
        x = x[m][:n]
        return x.reshape(n // decimate, decimate, *x.shape[1:]).mean(axis=1)

    time = _avg(ts) - (t - window / 2)
    accel, avel = _avg(npz["accel"]), _avg(npz["avel"])

    height = TOP + 2 * (TITLE + PANEL) + GAP + BOTTOM
    second = TOP + TITLE + PANEL + GAP
    label = (
        f"Raw MicroStrain GQ7 IMU measurements over {window:g} seconds of "
        "walking: acceleration and angular velocity on the sensor's x, y "
        "and z axes.")
    body = [
        f'<svg class="ts-imu" viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-labelledby="ts-imu-title">',
        f'<title id="ts-imu-title">{label}</title>',
        *_panel(time, accel, TOP, "Acceleration (m/s²)", window,
                last=False),
        *_panel(time, avel, second, "Angular velocity (rad/s)", window,
                last=True),
        "</svg>",
    ]
    out.write_text(
        f"{{#- Generated by assets/scripts/imu_trace.py from {trace}. -#}}\n"
        + "\n".join(body) + "\n")
    print(f"Wrote {out}: {n // decimate} points per line, "
          f"{out.stat().st_size / 1e3:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
