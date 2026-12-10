"""Export the landing page's 3D views: a point map and trajectory per scene.

The scenes are listed in `SCENES`, by trace. Each trace's `_trajectory`
holds the baseline SLAM result: `map.ply` (the point map, 10 cm voxels, with
`x`, `y`, `z` and `intensity` as float32) and `odometry.npz` (`pos`, the
path of `base_link`), both in a gravity-aligned world frame at the initial
pose, z up.

Maps are up to hundreds of MB, so each is thinned for the web: one point per
voxel, in the smallest voxels that fit a point budget, skipping voxels with
too few points to be a surface (stray returns). The points are then
shuffled, so that any prefix of them covers the map and the page can draw
it while it downloads (as the odometry viewer's chunks do). The path keeps
one position per `step` of travel.

Each point also gets a surface normal, for the page's normal colors and
cut-away view. It is fit to the point's neighbours in the whole map (not the
thinned one, whose voxels are too coarse), and, since the map does not say
where each point was seen from, flipped toward the nearest position of the
path: the side the lidar most likely saw. A point with too few neighbours
gets none.

Writes `docs/trajectories/<k>.bin`, `k` = 1 to 4 in scene order, read by
`docs/javascripts/trajectory.js`. Little-endian:

- `uint32[2]`: the number of points `n` and of path positions `m`.
- `float32[7]`: `origin` (x, y, z) and `scale`, with which a stored
  coordinate `q` is `origin + scale * q` meters; the heights (m) at the
  ends of the colormap; and the voxel size (m) the points were thinned to.
- `uint16[m, 3]`: the path.
- `n` points, shuffled, of 8 bytes each: `uint16[3]`, the point, and
  `int8[2]`, its normal, octahedrally encoded (scaled by 127), or
  `(-128, -128)` for none.

Also prints each scene's path length and duration, and the size of its
file, for `data/trajectory.yaml`. The page shows a still of each scene until
a visitor loads it: rerun `trajectory_previews.py` after this.
It needs only numpy, scipy and tyro, but reads maps of up to ~25M points, so
run it as a Slurm job (see the cluster rules), e.g. from `assets/`:

    sbatch -p cpu --time=0:15:00 --cpus-per-task=4 --mem=8G \\
        --wrap "uv run --no-sync python scripts/trajectory_examples.py"
"""

import os
from pathlib import Path

import numpy as np
import tyro
from scipy.spatial import cKDTree

# `assets/`; the site's files are in `../docs/`.
ASSETS = Path(__file__).resolve().parent.parent

# Traces of the scenes, in the page's order: city streets (downtown); a park
# (Highland Park, from its entry); the floors of a building (Tepper, the
# sensor examples' lobby); and a construction site. Each recorded both event
# cameras throughout (by its `meta.yaml`), which `trajectory_frames.py`
# shows where the data is on disk.
SCENES = [
    "2026-10-01-16-31-14", "2026-10-04-15-19-39", "2026-05-08-15-27-23",
    "2026-10-20-15-09-44"]

# Voxel size of the maps (m), and the factor between the sizes tried.
MAP_VOXEL = 0.1
GROWTH = 1.15
# A voxel is kept if it holds this fraction of the points of a filled face.
MIN_FILL = 0.1
# Percentiles of the points' heights at the ends of the colormap.
HEIGHT_RANGE = (1.0, 99.0)
# Normals are fit to up to `NORMAL_KNN` points of the map within
# `NORMAL_RADIUS` (m), and only where there are at least `NORMAL_MIN`.
NORMAL_RADIUS = 0.4
NORMAL_KNN = 30
NORMAL_MIN = 6


def read_ply(path: Path) -> np.ndarray:
    """Read the vertices of a binary PLY of float32 properties as `[n, k]`,
    memory-mapped."""
    with open(path, "rb") as f:
        n, props = 0, 0
        for line in iter(f.readline, b"end_header\n"):
            words = line.split()
            if words[:2] == [b"element", b"vertex"]:
                n = int(words[2])
            elif words[0] == b"property":
                if words[1] != b"float":
                    raise ValueError(f"{path}: {line!r} is not float32")
                props += 1
            elif words[0] == b"format" and words[1] != b"binary_little_endian":
                raise ValueError(f"{path}: not binary little-endian")
        offset = f.tell()
    return np.memmap(path, dtype="<f4", mode="r", offset=offset,
                     shape=(n, props))


def thin(points: np.ndarray, voxel: float, spacing: float) -> np.ndarray:
    """Keep one point from each voxel that holds enough of them, given that
    `points` are `spacing` (m) apart on a filled surface."""
    cells = np.floor((points - points.min(axis=0)) / voxel).astype(np.int64)
    dims = cells.max(axis=0) + 1
    keys = (cells[:, 0] * dims[1] + cells[:, 1]) * dims[2] + cells[:, 2]
    _, index, counts = np.unique(keys, return_index=True, return_counts=True)
    least = MIN_FILL * (voxel / spacing) ** 2
    return points[np.sort(index[counts >= least])]


def fit(points: np.ndarray, budget: int) -> tuple[np.ndarray, float]:
    """Thin to at most `budget` points; also returns the voxel size."""
    # Later sizes are tried on the map at twice its voxel size, which is
    # several times smaller.
    voxel = 2 * MAP_VOXEL
    base = out = thin(points, voxel, MAP_VOXEL)
    while len(out) > budget:
        voxel *= GROWTH
        out = thin(base, voxel, 2 * MAP_VOXEL)
    return out, voxel


def normals(
    cloud: np.ndarray, points: np.ndarray, track: np.ndarray,
    chunk: int = 1 << 18,
) -> np.ndarray:
    """Unit normals at `points`, fit to their neighbours in `cloud` and
    flipped toward the nearest position of `track`; zero where there are too
    few neighbours."""
    workers = len(os.sched_getaffinity(0))
    tree = cKDTree(cloud)
    nearest = cKDTree(track).query(points, workers=workers)[1]
    out = np.zeros(points.shape, dtype=np.float64)
    for s in range(0, len(points), chunk):
        p = points[s:s + chunk]
        idx = tree.query(
            p, k=NORMAL_KNN, distance_upper_bound=NORMAL_RADIUS,
            workers=workers)[1]
        valid = idx < len(cloud)
        count = valid.sum(axis=1)
        # Offsets from the point; missing neighbours count as zero.
        near = cloud[np.where(valid, idx, 0)]
        d = np.where(valid[..., None], near - p[:, None], 0.0)
        k = np.maximum(count, 1)[:, None]
        mean = d.sum(axis=1) / k
        cov = (np.einsum("cki,ckj->cij", d, d) / k[..., None]
               - mean[:, :, None] * mean[:, None, :])
        n = np.linalg.eigh(cov)[1][:, :, 0]
        toward = track[nearest[s:s + chunk]] - p
        n[np.einsum("ci,ci->c", n, toward) < 0] *= -1
        n[count < NORMAL_MIN] = 0
        out[s:s + chunk] = n
    return out


def octahedral(n: np.ndarray) -> np.ndarray:
    """Encode unit vectors `[n, 3]` as `int8[n, 2]`, and zero ones as
    `(-128, -128)`."""
    l1 = np.abs(n).sum(axis=1)
    none = l1 == 0
    p = n[:, :2] / np.where(none, 1, l1)[:, None]
    under = n[:, 2] < 0
    sign = np.where(p >= 0, 1.0, -1.0)
    p[under] = (1 - np.abs(p[under][:, ::-1])) * sign[under]
    out = np.round(p * 127).astype(np.int8)
    out[none] = -128
    return out


def path(pos: np.ndarray, step: float) -> np.ndarray:
    """Keep a position after each `step` (m) of travel from the last."""
    keep = [0]
    for i in range(1, len(pos)):
        if np.linalg.norm(pos[i] - pos[keep[-1]]) >= step:
            keep.append(i)
    return pos[keep]


def main(
    data: Path = Path("/data1/projects/tartanstar/extracted"),
    budget: int = 2_000_000,
    step: float = 0.25,
    out: Path = ASSETS.parent / "docs" / "trajectories",
) -> int:
    """Thin and save every scene's map and path.

    Args:
        data: the extracted dataset, with a directory per trace.
        budget: the most points to keep of a map.
        step: travel between saved path positions (m).
        out: output directory.
    """
    out.mkdir(parents=True, exist_ok=True)
    for k, trace in enumerate(SCENES, start=1):
        src = data / trace / "_trajectory"
        odometry = np.load(src / "odometry.npz")
        ts = odometry["timestamps"]
        track = path(odometry["pos"].astype(np.float64), step)
        length = np.linalg.norm(np.diff(track, axis=0), axis=1).sum()

        cloud = np.asarray(read_ply(src / "map.ply")[:, :3], dtype=np.float64)
        points, voxel = fit(cloud, budget)
        points = np.random.default_rng(0).permutation(points)
        normal = normals(cloud, points, track)

        both = np.concatenate([points, track])
        origin = both.min(axis=0)
        scale = (both.max(axis=0) - origin).max() / 65535
        heights = np.percentile(points[:, 2], HEIGHT_RANGE)

        def quantize(xyz: np.ndarray) -> np.ndarray:
            return np.round((xyz - origin) / scale).astype("<u2")

        dst = out / f"{k}.bin"
        with open(dst, "wb") as f:
            f.write(np.array([len(points), len(track)], dtype="<u4").tobytes())
            f.write(np.array(
                [*origin, scale, *heights, voxel], dtype="<f4").tobytes())
            f.write(quantize(track).tobytes())
            record = np.empty(
                len(points), dtype=[("q", "<u2", 3), ("n", "i1", 2)])
            record["q"] = quantize(points)
            record["n"] = octahedral(normal)
            f.write(record.tobytes())
        print(
            f"Scene {k}: {trace}: {length / 1e3:.2f} km in "
            f"{(ts[-1] - ts[0]) / 60:.0f} min\n"
            f"  {dst.name}: {len(points)} of {len(cloud)} points "
            f"({voxel:.2f} m voxels, "
            f"{np.any(normal, axis=1).mean():.0%} with normals), "
            f"{len(track)} positions, "
            f"{dst.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(tyro.cli(main))
