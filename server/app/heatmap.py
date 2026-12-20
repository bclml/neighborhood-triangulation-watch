"""
Heatmap fallback: decibel-weighted coverage circles.

Used when an event can't be pinpointed by TDOA because fewer than 3
PPS-synced nodes heard it, or some nodes are indoor units on a manually
registered address with no GPS timing.

NOTE FOR CONTRIBUTORS
---------------------
We estimate a rough range from each node to the source with the inverse
square law: sound level drops ~6 dB each time distance doubles. That needs a
guess of how loud the source is at 1 m (`SOURCE_LEVEL_DB`). Real levels vary
a lot (a siren 100 m away vs. one behind three buildings), so treat the
circles as "probably somewhere in here", never as a position. The UI draws
them as soft translucent discs.

If you calibrate better source levels from community samples
(/calibration-samples), update `source_db` in catalog.py.
"""
from __future__ import annotations

import math

from .catalog import CATALOG

# Approximate sound pressure level at 1 m (dB SPL), from the catalogue.
SOURCE_LEVEL_DB = {k: s.source_db for k, s in CATALOG.items()}

MIN_RANGE_M = 30.0
MAX_RANGE_M = 1500.0


def estimate_range_m(peak_db: float | None, event_type: str) -> float:
    """Inverse-square-law range estimate, clamped to a sensible band.

    Ignores air absorption and ground effects, which only make real ranges
    shorter than this estimate, so the estimate errs on the side of a
    bigger circle.
    """
    if peak_db is None:
        return 500.0
    src = SOURCE_LEVEL_DB.get(event_type, 130.0)
    r = 10 ** ((src - peak_db) / 20.0)
    return float(min(MAX_RANGE_M, max(MIN_RANGE_M, r)))


def weighted_centroid(points: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    """Loudness-weighted centre of (x, y, peak_db) points in a local frame.

    Weight = sound *power* (10^(dB/10)). Louder nodes are much closer, so
    power weighting pulls hard toward them. Returns (x, y, spread_m), where
    spread is the weighted RMS distance of nodes from the centre, used as a
    crude uncertainty.
    """
    if not points:
        raise ValueError("no points")
    ref = max(p[2] for p in points)
    w = [10 ** ((p[2] - ref) / 10.0) for p in points]   # normalised to avoid overflow
    sw = sum(w)
    x = sum(wi * p[0] for wi, p in zip(w, points)) / sw
    y = sum(wi * p[1] for wi, p in zip(w, points)) / sw
    spread = math.sqrt(sum(wi * ((p[0] - x) ** 2 + (p[1] - y) ** 2) for wi, p in zip(w, points)) / sw)
    return x, y, spread
