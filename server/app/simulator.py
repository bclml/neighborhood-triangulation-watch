"""
Built-in acoustic simulator.

PURPOSE
-------
Lets contributors test the whole pipeline without any hardware: TDOA maths,
RANSAC echo rejection, siren tracking (both methods), heatmap fallback,
federation handoff and the map animations.

HOW IT WORKS
------------
1. `start()` creates 4-20 *virtual nodes* (rows in `nodes` with
   `simulated=1`) scattered around a centre point.
2. A scenario generator computes, from simple physics, exactly when and how
   loud each virtual node would hear each sound:
       arrival = emission_time + distance / c + timing_jitter (+ echo delay)
       level   = source_dB - 20*log10(distance) + shadowing noise
3. A background task replays those detections in real time through
   `Engine.ingest()`, the same code path real nodes use. Optionally half
   the nodes are treated as belonging to a *neighbouring server* and enter
   through `FederationService.receive()` to exercise federation.
4. Ground truth goes to admins over WebSocket (`sim_truth`), and every
   solved event is scored against it, so you can see each method's real
   error in the admin Simulator panel.

Knobs (`SimParams`): timing jitter, echo probability (late arrivals that
RANSAC should reject), packet loss, fraction of nodes with PPS sync (the
rest fall back to heatmap), and federation split.
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
import statistics
import time
from dataclasses import asdict, dataclass, field

from pydantic import BaseModel, Field

from .catalog import CATALOG
from .geo import LocalFrame, haversine_m

log = logging.getLogger(__name__)

SIREN_SOURCE_DB = 120.0
IMPULSE_SOURCE_DB = {k: s.source_db for k, s in CATALOG.items() if s.kind == "impulse"}

# Scenario -> short description (shown in the admin panel via /status).
SCENARIOS = {
    "siren": "Emergency vehicle crossing the area",
    "gunshot": "Single gunshot",
    "fireworks": "Backyard fireworks show (6-12 bangs)",
    "backfire": "Car backfire",
    "flash_bang": "Flash bang",
    "explosion": "Explosion / transformer blast",
    "crash": "Tire squeal then crash impact",
    "street_racing": "Fast loud car: exhaust, squealing tires, backfires",
    "car_alarm": "Parked car alarm (30 s)",
    "construction": "Jackhammer (30 s)",
    "thunder": "Thunder (should be filtered, not shown as a bang)",
}
AUDIBLE_RANGE_M = 1400.0
SIREN_SPEED_MPS = 15.0      # ~54 km/h
WAIL_PERIOD_S = 5.0         # one full up+down pitch sweep
REPORT_EVERY_S = 2.0        # firmware's sliding siren window


class SimParams(BaseModel):
    scenario: str = Field("gunshot", pattern="^(" + "|".join(SCENARIOS) + ")$")
    node_count: int = Field(8, ge=4, le=20)
    center_lat: float
    center_lon: float
    spread_m: float = Field(700, ge=200, le=1400)
    synced_fraction: float = Field(1.0, ge=0, le=1)
    timing_jitter_ms: float = Field(0.5, ge=0, le=20)
    echo_probability: float = Field(0.1, ge=0, le=0.8)
    packet_loss: float = Field(0.03, ge=0, le=0.5)
    federation_split: bool = False
    seed: int | None = None


@dataclass
class VNode:
    id: str
    x: float
    y: float
    lat: float
    lon: float
    synced: bool
    neighbour: bool          # belongs to the simulated neighbouring server


@dataclass
class SimState:
    running: bool = False
    scenario: str | None = None
    started: float | None = None
    injected: int = 0
    dropped: int = 0
    truth: list[dict] = field(default_factory=list)
    scores: list[dict] = field(default_factory=list)


SIM_PEER = {"id": "sim-neighbour", "name": "Simulated neighbour server"}


class Simulator:
    def __init__(self, db, engine, hub, federation):
        self.db, self.engine, self.hub, self.fed = db, engine, hub, federation
        self.state = SimState()
        self.task: asyncio.Task | None = None
        self.params: SimParams | None = None
        self.nodes: list[VNode] = []
        engine.event_listeners.append(self._score)

    # ------------------------------------------------------------- lifecycle

    async def start(self, params: SimParams) -> dict:
        await self.stop()
        self.cleanup_nodes()
        self.params = params
        rng = random.Random(params.seed)
        frame = LocalFrame(params.center_lat, params.center_lon)
        self.nodes = []
        for i in range(params.node_count):
            # Uniform over a disc; keep nodes >= 120 m apart like real homes.
            for _ in range(50):
                r = params.spread_m * math.sqrt(rng.random())
                a = rng.random() * 2 * math.pi
                x, y = r * math.cos(a), r * math.sin(a)
                if all(math.hypot(x - n.x, y - n.y) > 120 for n in self.nodes):
                    break
            lat, lon = frame.to_latlon(x, y)
            neighbour = params.federation_split and i % 2 == 1
            vn = VNode(f"sim-{i:02d}", x, y, lat, lon, rng.random() < params.synced_fraction, neighbour)
            self.nodes.append(vn)
            if not neighbour:
                self.db.execute(
                    "INSERT INTO nodes(id, name, origin, simulated, created) VALUES(?,?,?,1,?)",
                    (vn.id, f"Virtual node {i:02d}", "local", time.time()),
                )
        self.state = SimState(running=True, scenario=params.scenario, started=time.time())
        schedule = self._build_schedule(params, frame, rng)
        self.task = asyncio.create_task(self._play(schedule))
        await self.hub.broadcast(None, {"type": "sim_status", "status": self.status()})
        return self.status()

    async def stop(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        self.state.running = False

    def cleanup_nodes(self) -> None:
        """Remove virtual nodes (and the simulated neighbour's nodes)."""
        self.db.execute("DELETE FROM nodes WHERE simulated=1 OR id LIKE 'peer:sim-neighbour:%'")
        self.db.execute("DELETE FROM federation_seen WHERE origin=?", (SIM_PEER["id"],))

    def status(self) -> dict:
        s = self.state
        out = {
            "running": s.running, "scenario": s.scenario, "started": s.started,
            "injected": s.injected, "dropped": s.dropped, "truth_count": len(s.truth),
            "events_scored": len(s.scores),
            "nodes": [asdict(n) for n in self.nodes],
            "errors": {},
        }
        by_method: dict[str, list[float]] = {}
        for sc in s.scores:
            for m, e in sc["errors"].items():
                by_method.setdefault(m, []).append(e)
        for m, errs in by_method.items():
            out["errors"][m] = {
                "n": len(errs),
                "median_m": round(statistics.median(errs), 1),
                "mean_m": round(statistics.fmean(errs), 1),
                "max_m": round(max(errs), 1),
            }
        out["recent_scores"] = s.scores[-20:]
        out["scenarios"] = SCENARIOS
        return out

    # ------------------------------------------------------------- scenarios

    def _build_schedule(self, p: SimParams, frame: LocalFrame, rng: random.Random) -> list[tuple[float, dict, dict | None]]:
        """Return a time-sorted list of (wall_time_to_inject, payload, truth_or_None)."""
        c = self.engine.c
        t_start = time.time() + 1.0
        sched: list[tuple[float, dict, dict | None]] = []

        def impulse(kind: str, sx: float, sy: float, t_emit: float) -> None:
            lat, lon = frame.to_latlon(sx, sy)
            truth = {"kind": "impulse", "event_type": kind, "lat": lat, "lon": lon, "t": t_emit}
            sched.append((t_emit, {}, truth))
            for n in self.nodes:
                d = math.hypot(n.x - sx, n.y - sy)
                if d > AUDIBLE_RANGE_M:
                    continue
                arrival = t_emit + d / c + rng.gauss(0, p.timing_jitter_ms / 1000)
                if not n.synced:
                    arrival += rng.gauss(0, 0.05)   # unsynced clock: ~50 ms of drift
                if rng.random() < p.echo_probability:
                    # Locked onto a reflection: arrives 20-300 ms late.
                    arrival += rng.uniform(0.02, 0.3)
                level = IMPULSE_SOURCE_DB[kind] - 20 * math.log10(max(d, 5)) + rng.gauss(0, 3)
                # Classifier isn't perfect: 15% of nodes call it a generic bang,
                # and some backfires get mistaken for gunshots (and vice versa).
                roll = rng.random()
                label = kind
                if roll < 0.15:
                    label = "impulsive_bang"
                elif roll < 0.22 and kind in ("gunshot", "backfire"):
                    label = "backfire" if kind == "gunshot" else "gunshot"
                sched.append((arrival + 0.05, self._payload(n, label, rng.uniform(0.6, 0.95), level, arrival), None))

        def random_point(frac: float) -> tuple[float, float]:
            r = p.spread_m * frac * math.sqrt(rng.random())
            a = rng.random() * 2 * math.pi
            return r * math.cos(a), r * math.sin(a)

        def continuous(kind: str, src_db: float, pos, t0: float, dur: float, truth_kind: str) -> None:
            """Reports every 2 s from every node that can hear a continuous sound.

            `pos(t)` gives the source position, so the same helper works for
            moving vehicles and stationary sources.
            """
            t = t0
            while t <= t0 + dur:
                lat, lon = frame.to_latlon(*pos(t))
                sched.append((t, {}, {"kind": truth_kind, "event_type": kind, "lat": lat, "lon": lon, "t": t}))
                t += 1.0
            for n in self.nodes:
                w = t0
                while w < t0 + dur:
                    cx, cy = pos(w + 1)
                    d = math.hypot(n.x - cx, n.y - cy)
                    level = src_db - 20 * math.log10(max(d, 5)) + rng.gauss(0, 4)
                    if d <= AUDIBLE_RANGE_M and level > 45:
                        sched.append((w + REPORT_EVERY_S + 0.05,
                                      self._payload(n, kind, rng.uniform(0.6, 0.9), level, w), None))
                    w += REPORT_EVERY_S

        def straight_path(speed: float):
            a = rng.random() * 2 * math.pi
            R = p.spread_m * 1.1
            x0, y0 = R * math.cos(a), R * math.sin(a)
            a2 = a + math.pi + rng.uniform(-0.6, 0.6)
            x1, y1 = R * math.cos(a2), R * math.sin(a2)
            dur = math.hypot(x1 - x0, y1 - y0) / speed

            def pos(t: float) -> tuple[float, float]:
                f = min(max((t - t_start) / dur, 0.0), 1.0)
                return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
            return pos, dur

        if p.scenario in ("gunshot", "backfire", "flash_bang", "explosion"):
            impulse(p.scenario, *random_point(0.6), t_start)

        elif p.scenario == "crash":
            pos, _ = straight_path(20.0)
            continuous("tire_squeal", CATALOG["tire_squeal"].source_db, pos, t_start, 4.0, "vehicle")
            impulse("crash", *pos(t_start + 4.0), t_start + 4.5)

        elif p.scenario == "street_racing":
            pos, dur = straight_path(33.0)   # ~120 km/h
            dur = min(dur, 60.0)
            continuous("loud_exhaust", CATALOG["loud_exhaust"].source_db, pos, t_start, dur, "vehicle")
            continuous("tire_squeal", CATALOG["tire_squeal"].source_db, pos, t_start, 4.0, "vehicle")
            for frac in (0.35, 0.7):
                impulse("backfire", *pos(t_start + dur * frac), t_start + dur * frac)

        elif p.scenario == "car_alarm":
            pt = random_point(0.6)
            continuous("car_alarm", CATALOG["car_alarm"].source_db, lambda t: pt, t_start, 30.0, "vehicle")

        elif p.scenario == "construction":
            pt = random_point(0.6)
            continuous("construction", CATALOG["construction"].source_db, lambda t: pt, t_start, 30.0, "ambient")

        elif p.scenario == "thunder":
            # Thunder is a long rumble heard over a huge area; modelled as a
            # loud distant source just outside the node area.
            a = rng.random() * 2 * math.pi
            pt = (p.spread_m * 1.3 * math.cos(a), p.spread_m * 1.3 * math.sin(a))
            continuous("thunder", CATALOG["thunder"].source_db, lambda t: pt, t_start, 6.0, "ambient")

        elif p.scenario == "fireworks":
            # A backyard show: bangs within ~150 m of one spot, 0.8-2.5 s apart.
            r = p.spread_m * 0.5 * math.sqrt(rng.random())
            a = rng.random() * 2 * math.pi
            cx, cy = r * math.cos(a), r * math.sin(a)
            t = t_start
            for _ in range(rng.randint(6, 12)):
                impulse("firework", cx + rng.uniform(-150, 150), cy + rng.uniform(-150, 150), t)
                t += rng.uniform(0.8, 2.5)

        else:  # siren: a vehicle drives straight across the area
            a = rng.random() * 2 * math.pi
            R = p.spread_m * 1.1
            x0, y0 = R * math.cos(a), R * math.sin(a)
            a2 = a + math.pi + rng.uniform(-0.6, 0.6)
            x1, y1 = R * math.cos(a2), R * math.sin(a2)
            length = math.hypot(x1 - x0, y1 - y0)
            duration = length / SIREN_SPEED_MPS

            def pos(t: float) -> tuple[float, float]:
                f = min(max((t - t_start) / duration, 0.0), 1.0)
                return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f

            # Pitch landmarks: alternating trough/peak every half sweep.
            emits = []
            k = 0
            while k * WAIL_PERIOD_S / 2 <= duration:
                te = t_start + k * WAIL_PERIOD_S / 2
                emits.append(("trough" if k % 2 == 0 else "peak", te, *pos(te)))
                k += 1
            # Ground truth every second for the map.
            t = t_start
            while t <= t_start + duration:
                lat, lon = frame.to_latlon(*pos(t))
                sched.append((t, {}, {"kind": "siren", "event_type": "siren", "lat": lat, "lon": lon, "t": t}))
                t += 1.0
            # Each node reports every 2 s while it can hear the siren.
            for n in self.nodes:
                arrivals = []
                for kind, te, ex, ey in emits:
                    d = math.hypot(n.x - ex, n.y - ey)
                    if d <= AUDIBLE_RANGE_M:
                        jitter = rng.gauss(0, p.timing_jitter_ms / 1000 * 4)  # landmarks are blurrier than bangs
                        arrivals.append((kind, te + d / c + jitter))
                w = t_start
                while w < t_start + duration + 5:
                    cx, cy = pos(w + 1)
                    d = math.hypot(n.x - cx, n.y - cy)
                    if d <= AUDIBLE_RANGE_M:
                        lms = [{"kind": k2, "t_us": int(ta * 1e6)} for k2, ta in arrivals if w <= ta < w + REPORT_EVERY_S]
                        level = SIREN_SOURCE_DB - 20 * math.log10(max(d, 5)) + rng.gauss(0, 4)
                        pl = self._payload(n, "siren", rng.uniform(0.7, 0.95), level, w)
                        pl.update(siren_pattern="wail", landmarks=lms if n.synced else [])
                        sched.append((w + REPORT_EVERY_S + 0.05, pl, None))
                    w += REPORT_EVERY_S
        sched.sort(key=lambda s: s[0])
        return sched

    def _payload(self, n: VNode, event_type: str, conf: float, level: float, onset_s: float) -> dict:
        """Build a detection exactly like the firmware will send it."""
        return {
            "node_id": n.id, "lat": n.lat, "lon": n.lon,
            "gps_lock": True, "pps_synced": n.synced,
            "event_type": event_type, "confidence": round(conf, 3),
            "peak_db": round(level, 1), "onset_microsecond_timestamp": int(onset_s * 1e6),
            "_neighbour": n.neighbour,
        }

    # -------------------------------------------------------------- playback

    async def _play(self, sched: list[tuple[float, dict, dict | None]]) -> None:
        rng = random.Random()
        seq = 0
        try:
            for t_inject, payload, truth in sched:
                delay = t_inject - time.time()
                if delay > 0:
                    await asyncio.sleep(delay)
                if truth:
                    self.state.truth.append(truth)
                    await self.hub.broadcast(None, {"type": "sim_truth", "truth": truth})
                    continue
                if rng.random() < self.params.packet_loss:
                    self.state.dropped += 1
                    continue
                neighbour = payload.pop("_neighbour", False)
                if neighbour:
                    seq += 1
                    body = {"origin_server_id": SIM_PEER["id"], "origin_name": SIM_PEER["name"], "hop": 0,
                            "detections": [payload | {"detection_id": f"sim-{seq}", "precise": True}]}
                    self.fed.receive(SIM_PEER, body)
                else:
                    self.engine.ingest(payload)
                self.state.injected += 1
            await asyncio.sleep(6)   # let the last clusters close
        finally:
            self.state.running = False
            await self.hub.broadcast(None, {"type": "sim_status", "status": self.status()})

    # --------------------------------------------------------------- scoring

    def _score(self, ev: dict) -> None:
        """Compare a solved event with ground truth and record the error."""
        if not self.state.truth or ev.get("lat") is None:
            return
        t_ev = ev["t_us"] / 1e6
        errors: dict[str, float] = {}
        if ev["kind"] in ("vehicle", "ambient"):
            path = [tr for tr in self.state.truth if tr["kind"] == ev["kind"] and t_ev - 2 <= tr["t"] <= t_ev + 7]
            if not path:
                return
            errors[ev["mode"]] = min(haversine_m(tr["lat"], tr["lon"], ev["lat"], ev["lon"]) for tr in path)
            if ev.get("track_lat") is not None:
                errors["tracker"] = min(haversine_m(tr["lat"], tr["lon"], ev["track_lat"], ev["track_lon"]) for tr in path)
        elif ev["kind"] == "impulse":
            cands = [tr for tr in self.state.truth if tr["kind"] == "impulse" and abs(tr["t"] - t_ev) < 3]
            if not cands:
                return
            tr = min(cands, key=lambda tr: haversine_m(tr["lat"], tr["lon"], ev["lat"], ev["lon"]))
            errors[ev["mode"]] = haversine_m(tr["lat"], tr["lon"], ev["lat"], ev["lon"])
        else:
            # A moving siren: compare against the closest point on the true
            # path during the cluster window (t_us .. t_us + ~6 s).
            path = [tr for tr in self.state.truth if tr["kind"] == "siren" and t_ev - 2 <= tr["t"] <= t_ev + 7]
            if not path:
                return
            for m, loc in (ev.get("methods") or {}).items():
                errors[m] = min(haversine_m(tr["lat"], tr["lon"], loc["lat"], loc["lon"]) for tr in path)
            if ev.get("track_lat") is not None:
                errors["tracker"] = min(haversine_m(tr["lat"], tr["lon"], ev["track_lat"], ev["track_lon"]) for tr in path)
        self.state.scores.append({"event_id": ev["id"], "kind": ev["kind"], "mode": ev["mode"],
                                  "errors": {k: round(v, 1) for k, v in errors.items()}})
