"""
Grouping raw node detections into candidate acoustic events.

NOTE FOR CONTRIBUTORS
---------------------
Detections arrive one by one, from many nodes, slightly out of order. A
`Cluster` collects detections that could be the same physical sound:

* within `GROUP_RADIUS_M` (1.5 km) of the cluster's first node, and
* onset within `GROUP_WINDOW_S` (4.5 s) of the cluster's first onset.

Impulse clusters (bangs) apply two extra rules, which are what keep a fast
fireworks barrage from merging into one blob:

1. **One detection per node.** If a node already contributed, its next bang
   must be a different event.
2. **Physical consistency.** Sound can't reach two nodes further apart in
   time than it takes to travel between them:
       |t_a - t_b| <= distance(a, b) / c + slack
   A detection must satisfy this against at least half of the members.
   (Half, not all, so that a member that heard only an echo can't split
   the cluster in two.)

Continuous kinds (siren, vehicle, ambient) skip both rules: nodes send a
report every ~2 s while the sound lasts, and all reports in the window are
merged (for sirens, so their pitch landmarks can be matched).

A cluster is *closed* (handed to the solver) once the window has passed in
wall-clock time since its first detection arrived.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .config import GROUP_RADIUS_M, GROUP_WINDOW_S, TIMING_SLACK_S
from .geo import haversine_m

from .catalog import kind_of, types_of

IMPULSE_TYPES = types_of("impulse")


@dataclass
class Det:
    """In-memory view of one detection, as the engine sees it."""

    db_id: int
    node_id: str
    event_type: str
    confidence: float
    peak_db: float | None
    onset_us: int
    lat: float
    lon: float
    precise: bool          # GPS lock + PPS sync + exact (unfuzzed) coordinates
    extra: dict


@dataclass
class Cluster:
    kind: str
    first: Det
    opened_wall: float = field(default_factory=time.time)
    dets: list[Det] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.dets.append(self.first)

    def node_ids(self) -> set[str]:
        return {d.node_id for d in self.dets}

    def accepts(self, d: Det, c: float) -> bool:
        if kind_of(d.event_type) != self.kind:
            return False
        if abs(d.onset_us - self.first.onset_us) > GROUP_WINDOW_S * 1e6:
            return False
        if haversine_m(d.lat, d.lon, self.first.lat, self.first.lon) > GROUP_RADIUS_M:
            return False
        if self.kind != "impulse":
            return True
        if d.node_id in self.node_ids():
            return False
        ok = 0
        for m in self.dets:
            dist = haversine_m(d.lat, d.lon, m.lat, m.lon)
            # Imprecise (fuzzed / fallback-address) positions get extra slack
            # equal to the max fuzz radius.
            pad = 0 if (d.precise and m.precise) else 300.0
            if abs(d.onset_us - m.onset_us) / 1e6 <= (dist + pad) / c + TIMING_SLACK_S:
                ok += 1
        # Majority rule, not unanimity: if one member is itself an echo (late),
        # it must not block every honest node from joining. RANSAC removes the
        # echo later. A different bang is inconsistent with most members.
        return ok * 2 >= len(self.dets)

    def expired(self, now: float | None = None) -> bool:
        return (now or time.time()) - self.opened_wall >= GROUP_WINDOW_S


class Grouper:
    """Holds open clusters and assigns each new detection to one."""

    def __init__(self) -> None:
        self.open: list[Cluster] = []

    def add(self, d: Det, c: float) -> Cluster:
        # Prefer the cluster whose first onset is closest in time.
        candidates = [cl for cl in self.open if cl.accepts(d, c)]
        if candidates:
            cl = min(candidates, key=lambda cl: abs(cl.first.onset_us - d.onset_us))
            cl.dets.append(d)
            return cl
        cl = Cluster(kind=kind_of(d.event_type), first=d)
        self.open.append(cl)
        return cl

    def pop_expired(self, now: float | None = None, force: bool = False) -> list[Cluster]:
        now = now or time.time()
        done = [cl for cl in self.open if force or cl.expired(now)]
        self.open = [cl for cl in self.open if cl not in done]
        return done


def vote_class(dets: list[Det], default: str = "impulsive_bang") -> tuple[str, float]:
    """Confidence-weighted vote over the nodes' classifications.

    Nodes can disagree (one hears "gunshot", another "backfire"). The class
    with the highest summed confidence wins, and the returned confidence is
    scaled by how much of the vote it got.
    """
    scores: dict[str, float] = {}
    for d in dets:
        scores[d.event_type] = scores.get(d.event_type, 0.0) + d.confidence
    if not scores:
        return default, 0.0
    winner = max(scores, key=scores.get)
    agreeing = [d.confidence for d in dets if d.event_type == winner]
    share = scores[winner] / sum(scores.values())
    return winner, float(share * sum(agreeing) / len(agreeing))


