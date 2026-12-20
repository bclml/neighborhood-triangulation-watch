"""
Siren localization and tracking.

WHY SIRENS ARE SPECIAL (read first)
-----------------------------------
A bang has a sharp onset that every node can timestamp, which is perfect for
TDOA. A siren is a *continuous* tone, so there is no single onset. Normal
TDOA on continuous sound needs cross-correlation of the raw audio from each
node, and our privacy rule forbids raw audio ever leaving the device.

So we run TWO methods side by side and report both. The simulator shows the
error of each, so contributors can compare them on equal terms:

1. **Pitch-landmark TDOA** (`locate_by_landmarks`)
   Wail and hi-lo sirens sweep their pitch up and down on a regular cycle.
   The firmware timestamps the *top* (peak) and *bottom* (trough) of each
   sweep using PPS time, and sends only those few numbers, never audio.
   Each landmark is a mini "onset" that every node hears at a slightly
   different time, so we match landmarks across nodes and run normal TDOA
   on each matched set.
   Weakness: matching is ambiguous when the sweep period is shorter than the
   travel time between two nodes (e.g. fast "yelp" sirens), and Doppler from
   a moving vehicle shifts landmark timing slightly. RANSAC inside the TDOA
   solver absorbs most mismatches.

2. **Loudness fit** (`locate_by_loudness`)
   Fit a source position and source level so that each node's measured dB
   matches the inverse square law. Needs no clock sync at all, so it works
   for indoor nodes too, but buildings and vehicles shadow the sound, so it
   is typically tens to hundreds of metres off.

`SirenTracker` then chains successive fixes into tracks, with a smoothed
position, heading and speed for the moving-icon-with-trail on the map.
"""
from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import least_squares

from . import tdoa
from .heatmap import weighted_centroid


# --------------------------------------------------------------------------
# Method 1: pitch-landmark TDOA
# --------------------------------------------------------------------------


@dataclass
class SirenNode:
    node_id: str
    x: float
    y: float
    synced: bool              # GPS lock + PPS + precise coordinates
    peak_db: float
    landmarks: list[tuple[str, float]]   # (kind 'peak'|'trough', t seconds relative)


@dataclass
class Fix:
    x: float
    y: float
    t0: float                 # emission time (relative seconds)
    uncertainty_m: float
    confidence: float
    node_count: int


def locate_by_landmarks(nodes: list[SirenNode], c: float) -> list[Fix]:
    """Match sweep landmarks across synced nodes and solve TDOA for each set.

    Matching rule: take the loudest synced node as the reference (it is
    nearest the siren, so its landmarks are the cleanest). For each of its
    landmarks, find on every other node the same-kind landmark nearest in
    time, accepting it only if the time gap is physically possible:
    |dt| <= distance_between_nodes / c (+ small slack).
    """
    synced = [n for n in nodes if n.synced and n.landmarks]
    if len(synced) < 3:
        return []
    ref = max(synced, key=lambda n: n.peak_db)
    others = [n for n in synced if n is not ref]
    fixes: list[Fix] = []
    for kind, t_ref in ref.landmarks:
        obs = [tdoa.Observation(ref.node_id, ref.x, ref.y, t_ref)]
        for n in others:
            max_dt = math.hypot(n.x - ref.x, n.y - ref.y) / c + 0.02
            best = None
            for k2, t2 in n.landmarks:
                if k2 != kind:
                    continue
                dt = abs(t2 - t_ref)
                if dt <= max_dt and (best is None or dt < abs(best - t_ref)):
                    best = t2
            if best is not None:
                obs.append(tdoa.Observation(n.node_id, n.x, n.y, best))
        if len(obs) < 3:
            continue
        sol = tdoa.solve(obs, c)
        if sol is None:
            continue
        fixes.append(Fix(sol.x, sol.y, sol.t0, sol.uncertainty_m, sol.confidence, len(sol.inliers)))
    return fixes


def combine_fixes(fixes: list[Fix]) -> Fix | None:
    """Collapse several landmark fixes from one time window into one position.

    The siren moves ~15 m/s, so fixes within a 4.5 s window spread ~70 m
    along the road. We report the *latest* well-supported part: an
    uncertainty-weighted mean of the most recent half of the fixes.
    """
    good = [f for f in fixes if f.confidence > 0.05]
    if not good:
        return None
    good.sort(key=lambda f: f.t0)
    recent = good[len(good) // 2:]
    w = np.array([1.0 / max(f.uncertainty_m, 1.0) ** 2 for f in recent])
    x = float(np.dot(w, [f.x for f in recent]) / w.sum())
    y = float(np.dot(w, [f.y for f in recent]) / w.sum())
    spread = float(np.sqrt(np.mean([(f.x - x) ** 2 + (f.y - y) ** 2 for f in recent])))
    unc = max(spread, float(np.median([f.uncertainty_m for f in recent])))
    conf = float(np.mean([f.confidence for f in recent]))
    return Fix(x, y, recent[-1].t0, unc, conf, max(f.node_count for f in recent))


# --------------------------------------------------------------------------
# Method 2: loudness fit
# --------------------------------------------------------------------------


def locate_by_loudness(points: list[tuple[float, float, float]]) -> tuple[float, float, float, float]:
    """Fit (x, y, source_level) to node levels with the inverse square law.

    points: (x, y, peak_db) per node. Returns (x, y, uncertainty_m, confidence).

    Model: measured_dB_i = L - 20 * log10(distance_i). With fewer than 3
    nodes the fit is under-determined, so we return the loudness-weighted
    centroid with a big uncertainty.
    """
    cx, cy, spread = weighted_centroid(points)
    if len(points) < 3:
        return cx, cy, max(spread, 300.0), 0.15
    P = np.array(points, dtype=float)

    def resid(p):
        d = np.hypot(P[:, 0] - p[0], P[:, 1] - p[1])
        d = np.maximum(d, 5.0)     # source can't be inside the mic
        return P[:, 2] - (p[2] - 20 * np.log10(d))

    seed_L = float(P[:, 2].max() + 20 * math.log10(100.0))
    try:
        res = least_squares(resid, x0=[cx, cy, seed_L], loss="soft_l1", f_scale=3.0, max_nfev=300)
        x, y = float(res.x[0]), float(res.x[1])
        rms_db = float(np.sqrt(np.mean(res.fun**2)))
    except Exception:  # noqa: BLE001
        return cx, cy, max(spread, 300.0), 0.15
    # Don't let a bad fit wander off to infinity: stay near the nodes.
    if math.hypot(x - cx, y - cy) > 1500:
        return cx, cy, max(spread, 300.0), 0.15
    mean_d = float(np.mean(np.hypot(P[:, 0] - x, P[:, 1] - y)))
    # A dB error of e changes the implied distance by a factor 10^(e/20).
    unc = max(40.0, mean_d * (10 ** (rms_db / 20) - 1) * 2)
    conf = float(max(0.05, min(0.6, math.exp(-unc / 300.0))))
    return x, y, unc, conf


# --------------------------------------------------------------------------
# Tracking
# --------------------------------------------------------------------------


@dataclass
class Track:
    id: str
    lat: float
    lon: float
    vx: float = 0.0          # metres/second east
    vy: float = 0.0          # metres/second north
    last_update: float = field(default_factory=time.time)
    trail: list[tuple[float, float, float]] = field(default_factory=list)  # (lat, lon, unix time)

    @property
    def speed(self) -> float:
        return math.hypot(self.vx, self.vy)

    @property
    def heading(self) -> float | None:
        if self.speed < 1.0:
            return None       # basically stationary: don't show a misleading arrow
        return (math.degrees(math.atan2(self.vx, self.vy)) + 360) % 360


class SirenTracker:
    """Alpha-beta filter tracker for moving sirens.

    An alpha-beta filter is a simplified, constant-gain Kalman filter:
    predict where the siren should be from its last velocity, then nudge
    position by ALPHA and velocity by BETA toward the new measurement.
    It's easy to read and tune; swap in a full Kalman filter if you need
    per-fix uncertainty weighting.
    """

    ALPHA = 0.55
    BETA = 0.15
    ASSOCIATE_RADIUS_M = 450.0   # fix farther than this from prediction = new track
    TRACK_TIMEOUT_S = 25.0
    TRAIL_LEN = 40

    def __init__(self) -> None:
        self.tracks: dict[str, Track] = {}

    def update(self, lat: float, lon: float, now: float | None = None) -> Track:
        from .geo import LocalFrame  # local import avoids a cycle at import time

        now = now or time.time()
        self._expire(now)
        best: tuple[float, Track] | None = None
        for tr in self.tracks.values():
            dt = now - tr.last_update
            f = LocalFrame(tr.lat, tr.lon)
            px, py = tr.vx * dt, tr.vy * dt            # predicted offset from last position
            mx, my = f.to_xy(lat, lon)
            d = math.hypot(mx - px, my - py)
            if d < self.ASSOCIATE_RADIUS_M and (best is None or d < best[0]):
                best = (d, tr)
        if best is None:
            tr = Track(id="trk-" + uuid.uuid4().hex[:8], lat=lat, lon=lon, last_update=now)
            tr.trail.append((lat, lon, now))
            self.tracks[tr.id] = tr
            return tr
        tr = best[1]
        dt = max(now - tr.last_update, 0.5)
        f = LocalFrame(tr.lat, tr.lon)
        px, py = tr.vx * dt, tr.vy * dt
        mx, my = f.to_xy(lat, lon)
        rx, ry = mx - px, my - py                     # innovation (measurement - prediction)
        nx, ny = px + self.ALPHA * rx, py + self.ALPHA * ry
        tr.vx += self.BETA * rx / dt
        tr.vy += self.BETA * ry / dt
        # Clamp to a plausible top speed for an emergency vehicle (~50 m/s).
        sp = tr.speed
        if sp > 50:
            tr.vx, tr.vy = tr.vx * 50 / sp, tr.vy * 50 / sp
        tr.lat, tr.lon = f.to_latlon(nx, ny)
        tr.last_update = now
        tr.trail.append((tr.lat, tr.lon, now))
        tr.trail = tr.trail[-self.TRAIL_LEN:]
        return tr

    def _expire(self, now: float) -> None:
        for tid in [t.id for t in self.tracks.values() if now - t.last_update > self.TRACK_TIMEOUT_S]:
            del self.tracks[tid]
