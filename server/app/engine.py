"""
The detection engine: ingest -> group -> locate -> store -> broadcast.

DATA FLOW (start here if you're new)
------------------------------------
1. `ingest()` is called for every detection: from a real node (api.py), from
   a federated peer server (federation.py), or from the built-in simulator
   (simulator.py, which goes through the same path on purpose).
2. The detection is saved and handed to the `Grouper` (grouping.py), which
   puts it in an open cluster.
3. `run()` ticks 4x per second. When a cluster's 4.5 s window has passed it
   is "closed" and solved:
     * impulse  -> TDOA pinpoint if 3+ precise nodes, else heatmap fallback
     * siren    -> landmark TDOA + loudness fit (both reported), then tracker
     * vehicle  -> loudness fit + tracker (speed -> fast_vehicle / street_racing tags)
     * ambient  -> loudness fit or heatmap, stationary (mostly filters)
4. The event is stored, and the public and admin views are broadcast over
   WebSocket.

PRIVACY RULE: exact node coordinates are used for maths and appear in the
*admin* view only. `public_view()` swaps in fuzzed positions and strips node
ids. If you add a field that reveals where a node is, update `public_view()`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Callable

from . import catalog, config, siren, tdoa
from .db import Database
from .geo import LocalFrame, fuzz_point, haversine_m
from .grouping import IMPULSE_TYPES, Cluster, Det, Grouper, vote_class
from .heatmap import estimate_range_m, weighted_centroid
from .ws import LiveHub

log = logging.getLogger(__name__)


class Engine:
    def __init__(self, db: Database, hub: LiveHub, secret: bytes):
        self.db = db
        self.hub = hub
        self.secret = secret
        self.grouper = Grouper()
        self.tracker = siren.SirenTracker()           # sirens
        self.vehicle_tracker = siren.SirenTracker()   # same filter, separate tracks for vehicles
        self._track_types: dict[str, set[str]] = {}   # vehicle track id -> sound types heard on it
        # Called with each locally-originated detection payload (federation hook).
        self.on_local_detection: Callable[[dict], None] | None = None
        # Called with each solved event (admin view). The simulator uses this
        # to score results against ground truth.
        self.event_listeners: list[Callable[[dict], None]] = []
        self._last_prune = 0.0
        # Recently solved impulse events, used to absorb echo leftovers.
        self._recent_impulses: list[tuple[float, dict, Cluster]] = []

    # ------------------------------------------------------------------ utils

    @property
    def c(self) -> float:
        return config.speed_of_sound(float(self.db.get_setting("temperature_c")))

    def fuzz(self, node_id: str, lat: float, lon: float) -> tuple[float, float]:
        r = float(self.db.get_setting("fuzz_radius_m"))
        r = min(max(r, config.FUZZ_RADIUS_MIN_M), config.FUZZ_RADIUS_MAX_M)
        return fuzz_point(self.secret, node_id, lat, lon, r)

    def refuzz_all_nodes(self) -> None:
        """Recompute public positions (call after the privacy radius changes)."""
        for n in self.db.all("SELECT id, lat, lon, fallback_lat, fallback_lon, precise FROM nodes"):
            lat = n["lat"] if n["lat"] is not None else n["fallback_lat"]
            lon = n["lon"] if n["lon"] is not None else n["fallback_lon"]
            if lat is None:
                continue
            # Positions received already-fuzzed from an untrusted peer are not
            # fuzzed twice (that would only add error, not privacy).
            flat, flon = (lat, lon) if not n["precise"] else self.fuzz(n["id"], lat, lon)
            self.db.execute("UPDATE nodes SET fuzz_lat=?, fuzz_lon=? WHERE id=?", (flat, flon, n["id"]))

    # ----------------------------------------------------------------- ingest

    def ingest(
        self,
        p: dict,
        origin: str = "local",
        origin_detection_id: str | None = None,
        precise_coords: bool = True,
    ) -> int | None:
        """Store one detection and add it to a cluster.

        `p` follows the firmware telemetry schema (see api.DetectionIn):
        node_id, lat, lon, gps_lock, pps_synced, event_type, confidence,
        peak_db, onset_microsecond_timestamp, plus optional siren fields.
        Returns the detection id, or None if it had to be dropped.
        """
        # The admin decides which sound types this server recognizes. Anything
        # else is dropped before it is stored.
        if p["event_type"] not in self.enabled_types():
            return None
        node = self.db.one("SELECT * FROM nodes WHERE id=?", (p["node_id"],))
        if node is None:
            return None
        now = time.time()

        # Pick coordinates. GPS when locked; otherwise the manually registered
        # fallback address (indoor nodes). No position = can't use it.
        gps_ok = bool(p.get("gps_lock")) and p.get("lat") is not None and p.get("lon") is not None
        if gps_ok:
            lat, lon = float(p["lat"]), float(p["lon"])
        elif node["fallback_lat"] is not None:
            lat, lon = node["fallback_lat"], node["fallback_lon"]
        else:
            return None

        # Only GPS-locked, PPS-synced nodes with exact coordinates can join
        # TDOA. Everything else contributes to the heatmap fallback.
        precise = gps_ok and bool(p.get("pps_synced")) and precise_coords

        if precise_coords:
            flat, flon = self.fuzz(node["id"], lat, lon)
        else:
            flat, flon = lat, lon   # peer already fuzzed it
        self.db.execute(
            "UPDATE nodes SET lat=?, lon=?, fuzz_lat=?, fuzz_lon=?, gps_lock=?, pps_synced=?, "
            "precise=?, last_seen=? WHERE id=?",
            (
                lat if gps_ok else node["lat"],
                lon if gps_ok else node["lon"],
                flat, flon,
                int(gps_ok), int(bool(p.get("pps_synced"))), int(precise_coords), now, node["id"],
            ),
        )

        extra = {k: p[k] for k in ("landmarks", "siren_pattern") if p.get(k) is not None}
        cur = self.db.execute(
            "INSERT INTO detections(node_id, origin, origin_detection_id, event_type, confidence, "
            "peak_db, onset_us, lat, lon, precise, pps_synced, extra, received) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                node["id"], origin, origin_detection_id, p["event_type"], float(p["confidence"]),
                p.get("peak_db"), int(p["onset_microsecond_timestamp"]), lat, lon,
                int(precise), int(bool(p.get("pps_synced"))), json.dumps(extra), now,
            ),
        )
        det_id = int(cur.lastrowid)
        det = Det(
            db_id=det_id, node_id=node["id"], event_type=p["event_type"],
            confidence=float(p["confidence"]), peak_db=p.get("peak_db"),
            onset_us=int(p["onset_microsecond_timestamp"]), lat=lat, lon=lon,
            precise=precise, extra=extra,
        )
        self.grouper.add(det, self.c)

        # Forward real local detections to federated peers. Simulated nodes
        # stay on this server so tests never leak into a neighbour's map.
        if origin == "local" and self.on_local_detection and not node["simulated"]:
            fwd = dict(p)
            fwd.pop("auth_token", None)          # never forward device secrets
            fwd.update(lat=lat, lon=lon, fuzz_lat=flat, fuzz_lon=flon, precise=precise,
                       detection_id=str(det_id))
            self.on_local_detection(fwd)
        return det_id

    # ------------------------------------------------------------------ loop

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - keep the loop alive
                log.exception("engine tick failed")
            await asyncio.sleep(0.25)

    async def tick(self, force: bool = False) -> list[dict]:
        events = []
        # Solve big clusters first, so echo leftovers can be matched to them.
        for cl in sorted(self.grouper.pop_expired(force=force), key=lambda c: -len(c.dets)):
            if self._is_echo_leftover(cl):
                continue
            ev = self.solve_cluster(cl)
            if ev and ev["kind"] == "impulse" and ev["mode"] == "tdoa":
                merged = self._merge_duplicate(ev, cl)
                if merged is not None:
                    ev, cl = merged
                    self.db.execute("DELETE FROM events WHERE id=?", (ev["id"],))   # replaced below
                self._recent_impulses.append((time.time(), ev, cl))
            if ev:
                self._store(ev, cl)
                events.append(ev)
                pub = self.public_view(ev)
                await self.hub.broadcast(
                    {"type": "event", "event": pub} if pub else None,
                    {"type": "event", "event": ev},
                )
                for fn in self.event_listeners:
                    try:
                        fn(ev)
                    except Exception:  # noqa: BLE001
                        log.exception("event listener failed")
        if time.time() - self._last_prune > 600:
            self.db.prune(config.RETENTION_SECONDS)
            self._last_prune = time.time()
        return events

    def _is_echo_leftover(self, cl: Cluster) -> bool:
        """Drop tiny impulse clusters that are just echoes of a solved bang.

        A node that only heard a reflection reports a late onset. That breaks
        the timing-consistency rule in grouping.py, so it lands in a cluster
        of its own and would show up as a second, vague "bang". If a
        well-supported impulse was solved nearby within the 4.5 s window,
        this small cluster is almost certainly its echo, so we drop it.
        """
        now = time.time()
        self._recent_impulses = [r for r in self._recent_impulses if now - r[0] < 15]
        if cl.kind != "impulse" or len({d.node_id for d in cl.dets}) >= 3:
            return False
        for _, ev, _ in self._recent_impulses:
            if ev["node_count"] < 3:
                continue
            first = cl.first
            if 0 <= (first.onset_us - ev["t_us"]) / 1e6 <= config.GROUP_WINDOW_S and \
                    haversine_m(first.lat, first.lon, ev["lat"], ev["lon"]) <= config.GROUP_RADIUS_M:
                return True
        return False

    def _merge_duplicate(self, ev: dict, cl: Cluster) -> tuple[dict, Cluster] | None:
        """Merge a TDOA event with an earlier one if they are the same bang.

        Arrival order and echoes can split one bang's detections into two
        clusters, and each may have enough nodes to solve on its own. Two
        TDOA solutions with (almost) the same *emission time* and position
        are the same physical sound: separate fireworks are at least ~0.5 s
        apart. We pool the detections (keeping each node's EARLIEST onset,
        since an echo always arrives later), re-solve, and reuse the first
        event's id so the map updates in place.
        """
        for i, (t, old, old_cl) in enumerate(self._recent_impulses):
            if old["mode"] != "tdoa":
                continue
            same_time = abs(old["t_us"] - ev["t_us"]) < 300_000
            near = haversine_m(old["lat"], old["lon"], ev["lat"], ev["lon"]) < max(
                50.0, 3 * (old["uncertainty_m"] + ev["uncertainty_m"]))
            if not (same_time and near):
                continue
            earliest: dict[str, Det] = {}
            for d in old_cl.dets + cl.dets:
                if d.node_id not in earliest or d.onset_us < earliest[d.node_id].onset_us:
                    earliest[d.node_id] = d
            dets = sorted(earliest.values(), key=lambda d: d.onset_us)
            merged_cl = Cluster(kind="impulse", first=dets[0])
            merged_cl.dets = dets
            new_ev = self._solve_impulse(merged_cl)
            if new_ev is None:
                return None
            new_ev["id"] = old["id"]
            del self._recent_impulses[i]
            return new_ev, merged_cl
        return None

    # --------------------------------------------------------------- solving

    def solve_cluster(self, cl: Cluster) -> dict | None:
        return {
            "siren": self._solve_siren,
            "impulse": self._solve_impulse,
            "vehicle": self._solve_vehicle,
            "ambient": self._solve_ambient,
        }[cl.kind](cl)

    def _heat(self, dets: list[Det], event_type: str) -> list[dict]:
        """One coverage circle per node (strongest report per node)."""
        best: dict[str, Det] = {}
        for d in dets:
            if d.node_id not in best or (d.peak_db or 0) > (best[d.node_id].peak_db or 0):
                best[d.node_id] = d
        return [
            {
                "node_id": d.node_id, "lat": d.lat, "lon": d.lon,
                "radius_m": round(estimate_range_m(d.peak_db, event_type), 1),
                "peak_db": d.peak_db,
            }
            for d in best.values()
        ]

    def _base_event(self, kind: str, event_type: str, dets: list[Det]) -> dict:
        return {
            "id": "evt-" + uuid.uuid4().hex[:12],
            "kind": kind,
            "event_type": event_type,
            "created": time.time(),
            "node_count": len({d.node_id for d in dets}),
            "synced_count": len({d.node_id for d in dets if d.precise}),
            "node_ids": sorted({d.node_id for d in dets}),
        }

    def _solve_impulse(self, cl: Cluster) -> dict | None:
        dets = cl.dets
        event_type, cls_conf = vote_class(dets, "impulsive_bang")
        ev = self._base_event("impulse", event_type, dets)
        frame = LocalFrame.around([(d.lat, d.lon) for d in dets])
        ref_us = min(d.onset_us for d in dets)
        ev["heat"] = self._heat(dets, event_type)

        precise = [d for d in dets if d.precise]
        sol = None
        if len(precise) >= 3:
            obs = []
            for d in precise:
                x, y = frame.to_xy(d.lat, d.lon)
                obs.append(tdoa.Observation(d.node_id, x, y, (d.onset_us - ref_us) / 1e6))
            sol = tdoa.solve(obs, self.c)

        if sol is not None:
            lat, lon = frame.to_latlon(sol.x, sol.y)
            ev.update(
                mode="tdoa", lat=lat, lon=lon,
                uncertainty_m=round(sol.uncertainty_m, 1),
                confidence=round(cls_conf * (0.4 + 0.6 * sol.confidence), 3),
                t_us=int(ref_us + sol.t0 * 1e6),
                tdoa={"rms_m": round(sol.rms_m, 2), "hdop": round(sol.hdop, 2),
                      "inliers": sol.inliers, "outliers": sol.outliers},
            )
        else:
            pts = [(*frame.to_xy(d.lat, d.lon), d.peak_db or 0.0) for d in dets]
            x, y, spread = weighted_centroid(pts)
            lat, lon = frame.to_latlon(x, y)
            ev.update(
                mode="heatmap", lat=lat, lon=lon,
                uncertainty_m=round(max(spread, max(h["radius_m"] for h in ev["heat"]) * 0.5), 1),
                confidence=round(cls_conf * 0.35, 3),
                t_us=ref_us,
            )
        return ev

    def _solve_siren(self, cl: Cluster) -> dict | None:
        dets = cl.dets
        ev = self._base_event("siren", "siren", dets)
        frame = LocalFrame.around([(d.lat, d.lon) for d in dets])
        ref_us = min(d.onset_us for d in dets)
        ev["heat"] = self._heat(dets, "siren")
        patterns = [d.extra.get("siren_pattern") for d in dets if d.extra.get("siren_pattern")]
        ev["siren_pattern"] = max(set(patterns), key=patterns.count) if patterns else None

        # Merge every report per node: loudest level + all landmarks.
        per_node: dict[str, siren.SirenNode] = {}
        for d in dets:
            x, y = frame.to_xy(d.lat, d.lon)
            sn = per_node.setdefault(d.node_id, siren.SirenNode(d.node_id, x, y, d.precise, d.peak_db or 0.0, []))
            sn.peak_db = max(sn.peak_db, d.peak_db or 0.0)
            sn.synced = sn.synced and d.precise
            for lm in d.extra.get("landmarks") or []:
                sn.landmarks.append((lm["kind"], (int(lm["t_us"]) - ref_us) / 1e6))
        nodes = list(per_node.values())
        conf_cls = sum(d.confidence for d in dets) / len(dets)

        methods: dict[str, dict] = {}
        fix = siren.combine_fixes(siren.locate_by_landmarks(nodes, self.c))
        if fix:
            la, lo = frame.to_latlon(fix.x, fix.y)
            methods["landmark_tdoa"] = {"lat": la, "lon": lo, "uncertainty_m": round(fix.uncertainty_m, 1),
                                        "confidence": round(fix.confidence, 3), "nodes": fix.node_count}
        x, y, unc, lconf = siren.locate_by_loudness([(n.x, n.y, n.peak_db) for n in nodes])
        la, lo = frame.to_latlon(x, y)
        methods["loudness"] = {"lat": la, "lon": lo, "uncertainty_m": round(unc, 1), "confidence": round(lconf, 3),
                               "nodes": len(nodes)}
        ev["methods"] = methods

        if "landmark_tdoa" in methods and methods["landmark_tdoa"]["confidence"] >= 0.1:
            primary, mode = methods["landmark_tdoa"], "landmark_tdoa"
        elif len(nodes) >= 3:
            primary, mode = methods["loudness"], "loudness"
        else:
            primary, mode = methods["loudness"], "heatmap"
        ev.update(mode=mode, lat=primary["lat"], lon=primary["lon"],
                  uncertainty_m=primary["uncertainty_m"],
                  confidence=round(conf_cls * (0.3 + 0.7 * primary["confidence"]), 3),
                  t_us=ref_us)

        # Only track real fixes; heatmap guesses would make the trail jump around.
        if mode != "heatmap":
            tr = self.tracker.update(ev["lat"], ev["lon"])
            ev.update(track_id=tr.id, heading_deg=tr.heading, speed_mps=round(tr.speed, 1),
                      track_lat=tr.lat, track_lon=tr.lon,
                      trail=[[round(a, 6), round(b, 6)] for a, b, _ in tr.trail])
        return ev

    def _loudness_locate(self, dets: list[Det], event_type: str) -> tuple[dict, LocalFrame]:
        """Shared loudness fit for continuous sounds (vehicle, ambient)."""
        frame = LocalFrame.around([(d.lat, d.lon) for d in dets])
        best: dict[str, Det] = {}
        for d in dets:
            if d.node_id not in best or (d.peak_db or 0) > (best[d.node_id].peak_db or 0):
                best[d.node_id] = d
        pts = [(*frame.to_xy(d.lat, d.lon), d.peak_db or 0.0) for d in best.values()]
        x, y, unc, conf = siren.locate_by_loudness(pts)
        lat, lon = frame.to_latlon(x, y)
        mode = "loudness" if len(pts) >= 3 else "heatmap"
        return {"lat": lat, "lon": lon, "uncertainty_m": round(unc, 1), "loc_conf": conf, "mode": mode}, frame

    def _solve_vehicle(self, cl: Cluster) -> dict | None:
        dets = cl.dets
        event_type, cls_conf = vote_class(dets, "vehicle_passby")
        ev = self._base_event("vehicle", event_type, dets)
        ev["heat"] = self._heat(dets, event_type)
        loc, _ = self._loudness_locate(dets, event_type)
        ev.update(mode=loc["mode"], lat=loc["lat"], lon=loc["lon"], uncertainty_m=loc["uncertainty_m"],
                  confidence=round(cls_conf * (0.3 + 0.7 * loc["loc_conf"]), 3),
                  t_us=min(d.onset_us for d in dets), tags=[])
        if loc["mode"] == "heatmap":
            return ev   # too few nodes to track
        tr = self.vehicle_tracker.update(ev["lat"], ev["lon"])
        seen = self._track_types.setdefault(tr.id, set())
        seen.update(d.event_type for d in dets)
        # Speed is only meaningful once a track has a few fixes.
        speed_kmh = tr.speed * 3.6 if len(tr.trail) >= 3 else None
        ev.update(track_id=tr.id, heading_deg=tr.heading, track_lat=tr.lat, track_lon=tr.lon,
                  speed_mps=round(tr.speed, 1),
                  speed_kmh=round(speed_kmh) if speed_kmh is not None else None,
                  trail=[[round(a, 6), round(b, 6)] for a, b, _ in tr.trail])
        # Tags are *estimates* for display. The UI says "fast vehicle (~N km/h)",
        # never "speeding": acoustic speed is rough and is not evidence.
        if speed_kmh is not None and speed_kmh >= float(self.db.get_setting("fast_vehicle_kmh")):
            ev["tags"].append("fast_vehicle")
            if seen & {"loud_exhaust", "tire_squeal"}:
                ev["tags"].append("street_racing")
        # Forget type history of expired tracks.
        for tid in list(self._track_types):
            if tid not in self.vehicle_tracker.tracks:
                del self._track_types[tid]
        return ev

    def _solve_ambient(self, cl: Cluster) -> dict | None:
        dets = cl.dets
        event_type, cls_conf = vote_class(dets, "construction")
        ev = self._base_event("ambient", event_type, dets)
        ev["heat"] = self._heat(dets, event_type)
        loc, _ = self._loudness_locate(dets, event_type)
        ev.update(mode=loc["mode"], lat=loc["lat"], lon=loc["lon"], uncertainty_m=loc["uncertainty_m"],
                  confidence=round(cls_conf * (0.3 + 0.7 * loc["loc_conf"]), 3),
                  t_us=min(d.onset_us for d in dets))
        return ev

    # --------------------------------------------------------------- storage

    def _store(self, ev: dict, cl: Cluster) -> None:
        self.db.execute(
            "INSERT INTO events(id, kind, event_type, mode, lat, lon, uncertainty_m, confidence, "
            "node_count, synced_count, t_us, track_id, created, data) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ev["id"], ev["kind"], ev["event_type"], ev["mode"], ev.get("lat"), ev.get("lon"),
             ev.get("uncertainty_m"), ev["confidence"], ev["node_count"], ev["synced_count"],
             ev["t_us"], ev.get("track_id"), ev["created"], json.dumps(ev)),
        )
        ids = [d.db_id for d in cl.dets]
        self.db.execute(
            f"UPDATE detections SET event_id=? WHERE id IN ({','.join('?' * len(ids))})",
            [ev["id"], *ids],
        )

    # ----------------------------------------------------------- public view

    def enabled_types(self) -> set[str]:
        e = self.db.get_setting("enabled_types")
        return set(catalog.default_enabled() if e is None else e)

    def hidden_public_types(self) -> set[str]:
        h = self.db.get_setting("hidden_public_types")
        return set(catalog.default_hidden_public() if h is None else h)

    def public_view(self, ev: dict) -> dict | None:
        """Public/guest version of an event, or None if it must not be shown.

        Strips anything that reveals exact node locations or identities, and
        applies the admin's visibility settings.
        """
        tags = list(ev.get("tags") or [])
        if tags and not self.db.get_setting("public_show_fast_vehicles"):
            tags = [t for t in tags if t not in ("fast_vehicle", "street_racing")]
        hidden = ev["event_type"] in self.hidden_public_types()
        # A plain pass-by is hidden unless it was tagged fast (and that's allowed).
        if hidden and not (ev["event_type"] == "vehicle_passby" and "fast_vehicle" in tags):
            return None
        pub = {k: v for k, v in ev.items() if k not in ("node_ids", "tdoa")}
        pub["tags"] = tags
        if "fast_vehicle" not in tags:
            pub.pop("speed_kmh", None)
        fuzz = {n["id"]: (n["fuzz_lat"], n["fuzz_lon"])
                for n in self.db.all("SELECT id, fuzz_lat, fuzz_lon FROM nodes")}
        pub["heat"] = [
            {"lat": fuzz.get(h["node_id"], (None, None))[0], "lon": fuzz.get(h["node_id"], (None, None))[1],
             "radius_m": h["radius_m"]}
            for h in ev.get("heat", []) if fuzz.get(h["node_id"], (None,))[0] is not None
        ]
        # Events heard by fewer than 3 nodes are located from the nodes' own
        # exact positions (one node: the position IS the node's; two: their
        # midpoint). Publicly, place them at the centre of the fuzzed node
        # positions instead, and drop the per-method breakdown, which repeats
        # the exact coordinates.
        if ev.get("mode") == "heatmap" or ev.get("node_count", 0) < 3:
            if not pub["heat"]:
                return None
            pub["lat"] = sum(h["lat"] for h in pub["heat"]) / len(pub["heat"])
            pub["lon"] = sum(h["lon"] for h in pub["heat"]) / len(pub["heat"])
            pub["uncertainty_m"] = max(float(ev.get("uncertainty_m") or 0),
                                       float(self.db.get_setting("fuzz_radius_m")))
            pub.pop("methods", None)
        if not self.db.get_setting("public_show_impulse_class") and pub["event_type"] in IMPULSE_TYPES:
            pub["event_type"] = "impulsive_bang"
        return pub
