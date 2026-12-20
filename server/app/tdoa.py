"""
TDOA (Time-Difference-of-Arrival) solver with RANSAC outlier rejection.

HOW IT WORKS (read this before changing the maths)
--------------------------------------------------
Each GPS/PPS-synced node reports the UTC time `t_i` at which it heard the
sound's onset. A sound emitted at an unknown point `p = (x, y)` at an unknown
time `t0` reaches node `i` (position `n_i`) at

        t_i = t0 + |p - n_i| / c

The classic description is "intersecting hyperbolas": each *pair* of nodes
fixes a hyperbola of points with constant range difference. Solving for the
emission time `t0` as a third unknown is mathematically equivalent and much
easier to code. We minimise, over (x, y, s0) with s0 = c * t0:

        r_i = |p - n_i| - (c * t_i - s0)          (metres)

using SciPy's `least_squares` with a robust `soft_l1` loss. Three nodes give
three equations for three unknowns (an exact fit, sometimes with two mirror
solutions). Four or more nodes over-determine the problem, so errors can be
seen and rejected.

Why RANSAC?
    In a city, a node can lock onto an *echo* off a building instead of the
    direct sound. That gives a late arrival time, off by tens to hundreds of
    metres of range. One bad node can drag a plain least-squares fit far
    away. RANSAC repeatedly fits small random subsets, counts how many nodes
    agree with each fit ("inliers"), keeps the fit with the most support,
    and refits on those inliers only.

Accuracy reality check
    GPS PPS disciplines the clock to about a microsecond (0.3 mm of sound
    travel), so the clock is *not* the limit. The limit is how precisely the
    firmware picks the onset in noisy, echoey audio: typically 0.1-2 ms,
    which is 3-70 cm of range per node, multiplied by geometry (GDOP). Real
    deployments should expect metres to tens of metres, not centimetres.

Units: positions in metres (local frame from geo.LocalFrame), times in
seconds *relative to the earliest arrival* (absolute UTC microseconds as
float64 would lose precision).
"""
from __future__ import annotations

import itertools
import math
import random
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares


@dataclass
class Observation:
    node_id: str
    x: float          # metres east in the local frame
    y: float          # metres north
    t: float          # arrival time, seconds relative to the earliest arrival


@dataclass
class Solution:
    x: float
    y: float
    t0: float                      # emission time, same relative scale as Observation.t
    rms_m: float                   # RMS range residual of inliers (metres)
    hdop: float                    # horizontal dilution of precision (geometry quality)
    uncertainty_m: float           # ~1-sigma horizontal error estimate
    confidence: float              # 0..1 heuristic for the UI
    inliers: list[str] = field(default_factory=list)
    outliers: list[str] = field(default_factory=list)


# Range residual (metres) above which a node counts as an outlier. Echo
# detours are usually > 15 m; honest onset errors are usually < 1 m
# (2 ms of onset error is ~0.7 m of range).
DEFAULT_INLIER_THRESHOLD_M = 8.0

# Minimum per-node range error assumed when estimating uncertainty, so a
# lucky perfect fit doesn't claim centimetre accuracy.
RANGE_ERROR_FLOOR_M = 3.0

# Solutions farther than this from the node centroid are rejected as
# nonsense (the source must be roughly within the grouping radius).
MAX_SOLUTION_RADIUS_M = 4000.0

RANSAC_MAX_SUBSETS = 60


def _residuals(params: np.ndarray, pos: np.ndarray, t: np.ndarray, c: float) -> np.ndarray:
    x, y, s0 = params
    dist = np.hypot(pos[:, 0] - x, pos[:, 1] - y)
    return dist - (c * t - s0)


def _seeds(pos: np.ndarray, t: np.ndarray) -> list[np.ndarray]:
    """Starting points for the optimiser.

    Least squares can fall into the wrong local minimum (mirror solution), so
    we try a few: the centroid, a centroid weighted toward early nodes, the
    earliest node, and points pushed outward from the centroid.
    """
    centroid = pos.mean(axis=0)
    w = np.exp(-(t - t.min()) * 5.0)            # earlier arrival = closer = heavier
    weighted = (pos * w[:, None]).sum(axis=0) / w.sum()
    earliest = pos[np.argmin(t)]
    seeds = [weighted, centroid, earliest + 1.0]
    spread = max(float(np.ptp(pos[:, 0]) + np.ptp(pos[:, 1])), 100.0)
    for ang in (0, math.pi / 2, math.pi, 3 * math.pi / 2):
        seeds.append(centroid + spread * np.array([math.cos(ang), math.sin(ang)]))
    return seeds


def _fit(pos: np.ndarray, t: np.ndarray, c: float, robust: bool = True, max_seeds: int = 99) -> list[np.ndarray]:
    """Run least squares from each seed; return the distinct solutions found.

    `max_seeds` lets RANSAC use only the cheapest few seeds (speed matters on
    a Raspberry Pi), while the final refit tries all of them.
    """
    sols: list[tuple[float, np.ndarray]] = []
    i0 = int(np.argmin(t))
    for seed in _seeds(pos, t)[:max_seeds]:
        # Initial emission time: earliest arrival minus travel time from seed.
        s0 = c * t[i0] - float(np.hypot(*(pos[i0] - seed)))
        try:
            res = least_squares(
                _residuals,
                x0=np.array([seed[0], seed[1], s0]),
                args=(pos, t, c),
                loss="soft_l1" if robust else "linear",
                f_scale=5.0,
                max_nfev=200,
            )
        except Exception:  # noqa: BLE001 - degenerate geometry
            continue
        if not res.success:
            continue
        if any(np.hypot(*(res.x[:2] - s[:2])) < 1.0 for _, s in sols):
            continue  # duplicate of a solution we already have
        sols.append((float(res.cost), res.x))
    sols.sort(key=lambda s: s[0])
    return [s for _, s in sols]


def _hdop(x: float, y: float, pos: np.ndarray) -> float:
    """Horizontal dilution of precision for this geometry.

    Rows of H are d(range residual)/d(x, y, s0). A big HDOP means the nodes
    are badly placed relative to the source (e.g. all in a line, or the source
    far outside the node polygon), so small timing errors give big errors.
    """
    d = np.hypot(pos[:, 0] - x, pos[:, 1] - y)
    d[d < 1e-6] = 1e-6
    H = np.column_stack([(x - pos[:, 0]) / d, (y - pos[:, 1]) / d, np.ones(len(pos))])
    try:
        cov = np.linalg.inv(H.T @ H)
    except np.linalg.LinAlgError:
        return 99.0
    return float(min(math.sqrt(max(cov[0, 0] + cov[1, 1], 0.0)), 99.0))


def solve(
    obs: list[Observation],
    c: float,
    inlier_threshold_m: float = DEFAULT_INLIER_THRESHOLD_M,
    rng: random.Random | None = None,
) -> Solution | None:
    """Locate a sound source from 3+ synced observations. Returns None if impossible."""
    if len(obs) < 3:
        return None
    rng = rng or random.Random(0)  # deterministic by default, which helps tests
    pos = np.array([[o.x, o.y] for o in obs], dtype=float)
    t = np.array([o.t for o in obs], dtype=float)
    centroid = pos.mean(axis=0)
    n = len(obs)

    def inlier_mask(params: np.ndarray) -> np.ndarray:
        return np.abs(_residuals(params, pos, t, c)) < inlier_threshold_m

    # --- RANSAC: find the largest set of nodes that agree --------------------
    best_mask: np.ndarray | None = None
    best_cost = float("inf")
    if n >= 4:
        k = 4 if n >= 5 else 3          # subset size: over-determined when we can afford it
        combos = list(itertools.combinations(range(n), k))
        if len(combos) > RANSAC_MAX_SUBSETS:
            combos = rng.sample(combos, RANSAC_MAX_SUBSETS)
        # Few subsets -> afford every seed per subset; many -> cheapest 3.
        seeds_per_subset = 99 if len(combos) <= 30 else 3
        T2 = inlier_threshold_m**2
        for idx in combos:
            idx = list(idx)
            for params in _fit(pos[idx], t[idx], c, robust=False, max_seeds=seeds_per_subset)[:3]:
                if np.hypot(*(params[:2] - centroid)) > MAX_SOLUTION_RADIUS_M:
                    continue
                # MSAC scoring: inliers cost their squared residual, outliers
                # a flat T^2. Unlike plain inlier *counting*, this prefers a
                # tight fit on 4 nodes over a sloppy fit that barely squeezes
                # 5 nodes under the threshold.
                r2 = _residuals(params, pos, t, c) ** 2
                cost = float(np.minimum(r2, T2).sum())
                if cost < best_cost:
                    best_cost, best_mask = cost, r2 < T2
        if best_mask is None or best_mask.sum() < 3:
            best_mask = np.ones(n, dtype=bool)   # no consensus; fall back to all nodes
    else:
        best_mask = np.ones(n, dtype=bool)

    # --- Final refit on inliers only -----------------------------------------
    sols = _fit(pos[best_mask], t[best_mask], c, robust=True)
    sols = [s for s in sols if np.hypot(*(s[:2] - centroid)) <= MAX_SOLUTION_RADIUS_M]
    if not sols:
        return None
    params = sols[0]
    # With exactly 3 nodes there may be two exact (mirror) solutions. Prefer
    # the one inside or nearest the node polygon; the far one is usually wrong.
    if best_mask.sum() == 3 and len(sols) > 1:
        params = min(sols[:2], key=lambda s: float(np.hypot(*(s[:2] - centroid))))

    # Re-evaluate the inlier set against the final fit. Then prune: while
    # the worst inlier still misses by more than the threshold and we keep at
    # least 4 nodes, drop it and refit. This catches small echoes that
    # slipped into the RANSAC consensus set.
    final_mask = inlier_mask(params) & best_mask if (inlier_mask(params) & best_mask).sum() >= 3 else best_mask.copy()
    while final_mask.sum() > 4:
        r = np.abs(_residuals(params, pos, t, c))
        r[~final_mask] = -1
        worst = int(np.argmax(r))
        if r[worst] < inlier_threshold_m / 4:
            break
        trial = final_mask.copy()
        trial[worst] = False
        # Warm-start from the current solution: restarting from scratch could
        # jump to a different (mirror) minimum.
        res = least_squares(_residuals, x0=params, args=(pos[trial], t[trial], c),
                            loss="soft_l1", f_scale=5.0, max_nfev=200)
        if not res.success:
            break
        final_mask, params = trial, res.x
    resid = _residuals(params, pos, t, c)[final_mask]
    rms = float(np.sqrt(np.mean(resid**2)))
    hdop = _hdop(params[0], params[1], pos[final_mask])
    n_in = int(final_mask.sum())
    sigma = max(rms, RANGE_ERROR_FLOOR_M)
    uncertainty = hdop * sigma

    # Confidence heuristic shown in the UI. It is NOT a calibrated probability.
    # Penalise: few nodes, many outliers, poor geometry.
    conf = (n_in / n) * math.exp(-uncertainty / 150.0)
    if n_in == 3:
        conf *= 0.6   # exact fit: errors can't be detected at all
    conf = float(max(0.0, min(1.0, conf)))

    ids = [o.node_id for o in obs]
    return Solution(
        x=float(params[0]),
        y=float(params[1]),
        t0=float(params[2] / c),
        rms_m=rms,
        hdop=hdop,
        uncertainty_m=float(uncertainty),
        confidence=conf,
        inliers=[ids[i] for i in range(n) if final_mask[i]],
        outliers=[ids[i] for i in range(n) if not final_mask[i]],
    )
