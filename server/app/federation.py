"""
Server-to-server federation.

WHY
---
A siren crossing the boundary between two neighbourhoods is heard by nodes
belonging to two different servers. Neither server alone has 3 nodes around
it, but together they do. Federation forwards raw, PPS-timestamped
*detections* (never audio) between servers, so each server can triangulate
boundary events with its neighbours' nodes too.

VPN (optional, per peer)
------------------------
With `vpn_enabled`, batches travel through a WireGuard tunnel between the
two servers (see vpn.py) instead of the public URL, and inbound batches
must come from the peer's tunnel address. Admins exchange "estvpn1:..."
strings in the Federation panel to set it up. With it off, HTTPS to the
peer's public URL is used, as before.

TOPOLOGIES
----------
Each entry in the `peers` table has a role, seen from THIS server:

* ``peer``  : bi-directional sync. We forward to them, they forward to us.
* ``hub``   : a master area server. We forward up to it; it doesn't send back.
* ``spoke`` : a smaller server reporting to us (we are its hub). We accept
              its detections and don't send ours.

KEYS
----
* *Inbound key*: generated HERE, given to the other admin. They present it as
  `X-Federation-Key` when calling our `/api/federation/ingest`. We store only
  its sha256.
* *Outbound key*: generated THERE, pasted here. We must keep it in clear to
  send it, so the database file itself must be protected (it is: Docker volume).

PRIVACY
-------
For each peer, `send_exact` says whether the peer is trusted with exact node
coordinates. Without exact coordinates a peer can't do joint TDOA (300 m of
fuzz is ~0.9 s of timing error), so it uses our detections for the heatmap
only. Untrusted peers get fuzzed coordinates and `precise=false`.

LOOPS & DUPLICATES
------------------
Every forwarded detection carries `(origin_server_id, detection_id)` and a
hop count. Receivers drop anything already seen (`federation_seen` table) or
past `FEDERATION_MAX_HOPS`, and never send a detection back to the server it
came from.
"""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from . import config
from .auth import new_token, sha256
from .db import Database

log = logging.getLogger(__name__)

FORWARD_FIELDS = (
    "node_id", "gps_lock", "pps_synced", "event_type", "confidence", "peak_db",
    "onset_microsecond_timestamp", "landmarks", "siren_pattern",
)


class FederationService:
    def __init__(self, db: Database, engine):
        self.db = db
        self.engine = engine
        self.queue: asyncio.Queue[tuple[dict, str, int]] = asyncio.Queue(maxsize=5000)
        self.vpn = None   # set by main.build_context (VPNManager)
        engine.on_local_detection = lambda p: self.enqueue(p, origin=self.server_id, hop=0)

    @property
    def server_id(self) -> str:
        return self.db.get_setting("server_id")

    # ---------------------------------------------------------- admin helpers

    def create_peer(self, name: str, role: str, url: str | None, send_exact: bool,
                    outbound_key: str | None) -> dict:
        """Create a peer entry. Returns the new inbound key ONCE (if any)."""
        if role not in ("peer", "hub", "spoke"):
            raise ValueError("role must be peer, hub or spoke")
        pid = "peer-" + new_token(6)
        inbound_key = new_token() if role in ("peer", "spoke") else None
        self.db.execute(
            "INSERT INTO peers(id, name, url, role, inbound_key_hash, outbound_key, send_exact, created) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (pid, name, (url or "").rstrip("/") or None, role,
             sha256(inbound_key) if inbound_key else None, outbound_key or None,
             int(send_exact), time.time()),
        )
        return {"id": pid, "inbound_key": inbound_key}

    def list_peers(self) -> list[dict]:
        rows = self.db.all("SELECT * FROM peers ORDER BY created")
        for r in rows:
            r.pop("inbound_key_hash", None)
            r["has_outbound_key"] = bool(r.pop("outbound_key"))
            r["send_exact"] = bool(r["send_exact"])
            r["vpn_enabled"] = bool(r["vpn_enabled"])
            r["enabled"] = bool(r["enabled"])
        return rows

    def peer_for_key(self, key: str | None) -> dict | None:
        if not key:
            return None
        return self.db.one("SELECT * FROM peers WHERE inbound_key_hash=? AND enabled=1", (sha256(key),))

    # --------------------------------------------------------------- inbound

    def receive(self, peer: dict, body: dict) -> dict:
        """Handle a batch POSTed by another server. Returns counters."""
        origin = str(body.get("origin_server_id") or peer["id"])
        hop = int(body.get("hop", 0))
        accepted = dupes = 0
        if origin == self.server_id:
            return {"accepted": 0, "duplicates": len(body.get("detections", []))}  # our own echo
        for d in body.get("detections", []):
            did = str(d.get("detection_id"))
            seen = self.db.one(
                "SELECT 1 FROM federation_seen WHERE origin=? AND origin_detection_id=?", (origin, did)
            )
            if seen:
                dupes += 1
                continue
            self.db.execute(
                "INSERT INTO federation_seen(origin, origin_detection_id, seen) VALUES(?,?,?)",
                (origin, did, time.time()),
            )
            # Remote nodes get a namespaced id so they never collide with ours.
            remote_id = f"peer:{origin}:{d['node_id']}"
            if not self.db.one("SELECT 1 FROM nodes WHERE id=?", (remote_id,)):
                self.db.execute(
                    "INSERT INTO nodes(id, name, origin, precise, created) VALUES(?,?,?,?,?)",
                    (remote_id, f"{body.get('origin_name') or peer['name']} / {d['node_id']}",
                     origin, int(bool(d.get("precise"))), time.time()),
                )
            p = {k: d.get(k) for k in FORWARD_FIELDS}
            p.update(node_id=remote_id, lat=d["lat"], lon=d["lon"])
            self.engine.ingest(p, origin=origin, origin_detection_id=did,
                               precise_coords=bool(d.get("precise")))
            accepted += 1
            # Re-forward through a peer-to-peer mesh, within the hop limit.
            if hop + 1 < config.FEDERATION_MAX_HOPS:
                fwd = dict(d)
                if not d.get("precise"):
                    fwd["fuzz_lat"], fwd["fuzz_lon"] = d["lat"], d["lon"]
                self.enqueue(fwd, origin=origin, hop=hop + 1, exclude=peer["id"])
        self.db.execute("UPDATE peers SET last_ok=?, last_error=NULL WHERE id=?", (time.time(), peer["id"]))
        return {"accepted": accepted, "duplicates": dupes}

    # -------------------------------------------------------------- outbound

    def enqueue(self, det: dict, origin: str, hop: int, exclude: str | None = None) -> None:
        try:
            self.queue.put_nowait((det | {"_exclude": exclude}, origin, hop))
        except asyncio.QueueFull:
            log.warning("federation queue full; dropping detection")

    def _targets(self) -> list[dict]:
        rows = self.db.all(
            "SELECT * FROM peers WHERE enabled=1 AND outbound_key IS NOT NULL AND role IN ('peer','hub')"
        )
        return [r for r in rows if self.peer_base_url(r)]

    def peer_base_url(self, peer: dict) -> str | None:
        """Where to POST: through the VPN tunnel when it is on, else the public URL."""
        vpn = getattr(self, "vpn", None)
        if peer.get("vpn_enabled") and peer.get("tunnel_ip") and vpn and vpn.enabled:
            return f"http://{peer['tunnel_ip']}:8000"
        return peer.get("url")

    def build_payload(self, peer: dict, batch: list[tuple[dict, str, int]]) -> list[dict]:
        """Group a batch by (origin, hop) and apply this peer's privacy setting."""
        out: dict[tuple[str, int], list[dict]] = {}
        for det, origin, hop in batch:
            if det.get("_exclude") == peer["id"]:
                continue
            d = {k: det.get(k) for k in FORWARD_FIELDS}
            d["detection_id"] = det["detection_id"]
            # Exact coordinates go only to trusted peers, and only if they were
            # exact to begin with (a peer's fuzzed data stays fuzzed).
            if peer["send_exact"] and det.get("precise"):
                d.update(lat=det["lat"], lon=det["lon"], precise=True)
            else:
                d.update(lat=det.get("fuzz_lat", det["lat"]), lon=det.get("fuzz_lon", det["lon"]), precise=False)
            out.setdefault((origin, hop), []).append(d)
        return [
            {"origin_server_id": o, "origin_name": self.db.get_setting("server_name"), "hop": h, "detections": ds}
            for (o, h), ds in out.items()
        ]

    async def run(self) -> None:
        """Background worker: batch the queue every 0.5 s and POST to each target."""
        async with httpx.AsyncClient(timeout=5) as client:
            while True:
                batch = [await self.queue.get()]
                await asyncio.sleep(0.5)
                while not self.queue.empty() and len(batch) < 500:
                    batch.append(self.queue.get_nowait())
                for peer in self._targets():
                    for body in self.build_payload(peer, batch):
                        await self._post(client, peer, body)

    async def _post(self, client: httpx.AsyncClient, peer: dict, body: dict) -> None:
        try:
            r = await client.post(
                f"{self.peer_base_url(peer)}/api/federation/ingest", json=body,
                headers={"X-Federation-Key": peer["outbound_key"]},
            )
            r.raise_for_status()
            self.db.execute("UPDATE peers SET last_ok=?, last_error=NULL WHERE id=?", (time.time(), peer["id"]))
        except Exception as e:  # noqa: BLE001
            self.db.execute("UPDATE peers SET last_error=? WHERE id=?", (str(e)[:200], peer["id"]))
