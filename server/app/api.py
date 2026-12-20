"""
HTTP + WebSocket API.

ENDPOINT MAP (keep in sync with docs/wiki/API-Reference.md)
------------------------------------------------------------
Public (viewer: open map, guest key, or admin)
    GET  /api/public/info            server name, setup state, settings the UI needs
    GET  /api/public/terms           Terms of Use (markdown)
    GET  /api/public/nodes           nodes with FUZZED positions
    GET  /api/public/events          last hour of events (public view)
    WS   /ws/live                    live stream (?key=guest or ?token=admin)

Nodes (ESP32 firmware, authenticated by device token)
    POST /api/detections             one detection (see DetectionIn)
    POST /api/nodes/heartbeat        status ping (GPS/PPS state, firmware version)
    GET  /api/firmware/latest        OTA check (24 h interval on the device)
    GET  /api/firmware/download/{f}  OTA binary

Federation (other servers, X-Federation-Key header)
    POST /api/federation/ingest

Admin (Bearer session token)
    POST /api/admin/setup | /login | /logout
    GET/PUT /api/admin/settings
    GET/POST /api/admin/nodes, DELETE /api/admin/nodes/{id}, POST .../rotate-token
    GET  /api/admin/events           full view incl. exact positions
    GET  /api/admin/pairing          QR payload for the Android app
    POST /api/admin/guest-key/rotate
    GET/POST /api/admin/federation/peers, PATCH/DELETE /api/admin/federation/peers/{id}
    POST /api/admin/simulator/start | /stop, GET /status, DELETE /nodes
    GET  /api/admin/updates, POST /api/admin/updates/check
"""
from __future__ import annotations

import hmac
import json
import time
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import auth, catalog, config
from .simulator import SimParams

router = APIRouter()

TERMS_VERSION = "2026-12-20"
ONLINE_AFTER_S = 180   # a node not heard from in 3 minutes shows as offline

# Detection labels the firmware may send (see catalog.py).
EVENT_TYPES = catalog.EVENT_TYPE_PATTERN


def ctx(request: Request):
    return request.app.state.ctx


# ======================================================================
# Models
# ======================================================================


class Landmark(BaseModel):
    kind: str = Field(pattern="^(peak|trough)$")
    t_us: int
    freq_hz: float | None = None


class DetectionIn(BaseModel):
    """Firmware telemetry schema (from the project brief).

    Raw audio is NEVER part of this message; only derived numbers are sent.
    """

    node_id: str
    auth_token: str
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    gps_lock: bool = False
    pps_synced: bool = False
    event_type: str = Field(pattern=EVENT_TYPES)
    confidence: float = Field(ge=0, le=1)
    peak_db: float | None = Field(None, ge=0, le=200)
    onset_microsecond_timestamp: int
    # Siren-only extras (pitch landmarks for landmark TDOA).
    siren_pattern: str | None = Field(None, pattern="^(wail|yelp|hilo|unknown)$")
    landmarks: list[Landmark] | None = Field(None, max_length=64)


class HeartbeatIn(BaseModel):
    node_id: str
    auth_token: str
    lat: float | None = None
    lon: float | None = None
    gps_lock: bool = False
    pps_synced: bool = False
    firmware: str | None = None


class SetupIn(BaseModel):
    password: str = Field(min_length=10, max_length=200)
    accept_terms: bool


class LoginIn(BaseModel):
    password: str


class SettingsIn(BaseModel):
    server_name: str | None = Field(None, max_length=80)
    fuzz_radius_m: int | None = Field(None, ge=config.FUZZ_RADIUS_MIN_M, le=config.FUZZ_RADIUS_MAX_M)
    temperature_c: float | None = Field(None, ge=-40, le=50)
    public_map_open: bool | None = None
    public_show_impulse_class: bool | None = None
    demo_center: list[float] | None = None
    update_check: bool | None = None
    auto_update_firmware: bool | None = None
    update_channel: str | None = Field(None, pattern="^(stable|beta)$")
    enabled_types: list[str] | None = None
    hidden_public_types: list[str] | None = None
    fast_vehicle_kmh: int | None = Field(None, ge=20, le=200)
    public_show_fast_vehicles: bool | None = None


class NodeIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    fallback_lat: float | None = Field(None, ge=-90, le=90)
    fallback_lon: float | None = Field(None, ge=-180, le=180)


class PeerIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(pattern="^(peer|hub|spoke)$")
    url: str | None = None
    send_exact: bool = False
    outbound_key: str | None = None


class PeerPatch(BaseModel):
    name: str | None = None
    url: str | None = None
    send_exact: bool | None = None
    enabled: bool | None = None
    outbound_key: str | None = None


# ======================================================================
# Public
# ======================================================================


@router.get("/api/public/info")
def public_info(request: Request):
    c = ctx(request)
    s = c.db.get_settings()
    return {
        "server_name": s["server_name"],
        "server_id": s["server_id"],
        "needs_setup": not s.get("admin_password_hash"),
        "public_map_open": s["public_map_open"],
        "demo_center": s["demo_center"],
        "fuzz_radius_m": s["fuzz_radius_m"],
        "terms_version": TERMS_VERSION,
        "history_seconds": config.HISTORY_SECONDS,
        "version": c.updater.status["server_version"],
    }


@router.get("/api/public/catalog")
def public_catalog():
    """All sound types with labels and kinds (the UI builds its legend from this)."""
    return [{"key": s.key, "kind": s.kind, "label": s.label, "public_default": s.public}
            for s in catalog.CATALOG.values()]


@router.get("/api/public/terms", response_class=PlainTextResponse)
def public_terms():
    # The Dockerfile copies TERMS_OF_USE.md next to the app; in a source
    # checkout it sits at the repository root.
    here = Path(__file__).resolve()
    for p in (here.parent.parent / "TERMS_OF_USE.md", here.parent.parent.parent / "TERMS_OF_USE.md"):
        if p.exists():
            return p.read_text(encoding="utf-8")
    return "Terms of Use file missing from this installation."


@router.get("/api/public/nodes", dependencies=[auth.ViewerDep])
def public_nodes(request: Request):
    now = time.time()
    rows = ctx(request).db.all(
        "SELECT id, name, origin, fuzz_lat, fuzz_lon, gps_lock, pps_synced, simulated, last_seen "
        "FROM nodes WHERE fuzz_lat IS NOT NULL"
    )
    # Public: no ids or names (names often contain street names).
    return [
        {"lat": r["fuzz_lat"], "lon": r["fuzz_lon"], "synced": bool(r["gps_lock"] and r["pps_synced"]),
         "online": bool(r["last_seen"] and now - r["last_seen"] < ONLINE_AFTER_S),
         "remote": r["origin"] != "local", "simulated": bool(r["simulated"])}
        for r in rows
    ]


@router.get("/api/public/events", dependencies=[auth.ViewerDep])
def public_events(request: Request, since: float | None = None):
    c = ctx(request)
    since = max(since or 0, time.time() - config.HISTORY_SECONDS)
    rows = c.db.all("SELECT data FROM events WHERE created >= ? ORDER BY created", (since,))
    views = (c.engine.public_view(json.loads(r["data"])) for r in rows)
    return [v for v in views if v is not None]


@router.websocket("/ws/live")
async def ws_live(ws: WebSocket, key: str | None = None, token: str | None = None):
    c = ws.app.state.ctx
    admin = auth.session_valid(c.db, token)
    guest = c.db.get_setting("guest_key")
    allowed = admin or c.db.get_setting("public_map_open") or (key and guest and hmac.compare_digest(key, guest))
    await ws.accept()
    if not allowed:
        await ws.close(code=4401)
        return
    c.hub.add(ws, admin=admin)
    try:
        while True:
            await ws.receive_text()   # clients don't send anything meaningful; keep-alive only
    except WebSocketDisconnect:
        pass
    finally:
        c.hub.remove(ws)


# ======================================================================
# Nodes (firmware)
# ======================================================================


def _check_device(c, node_id: str, token: str) -> dict:
    node = c.db.one("SELECT * FROM nodes WHERE id=? AND origin='local'", (node_id,))
    if not node or not node["token_hash"] or not hmac.compare_digest(node["token_hash"], auth.sha256(token)):
        raise HTTPException(status_code=401, detail="Unknown node or bad token")
    return node


# `async def` on purpose: it keeps ingest on the event-loop thread, the same
# thread as the engine tick, so the in-memory Grouper needs no locking.
@router.post("/api/detections")
async def post_detection(request: Request, d: DetectionIn):
    c = ctx(request)
    _check_device(c, d.node_id, d.auth_token)
    payload = d.model_dump()
    if d.event_type not in c.engine.enabled_types():
        # Not an error: the admin switched this type off. Nodes learn the
        # current list from the heartbeat reply and stop sending it.
        return {"ok": True, "ignored": "type disabled on this server"}
    det_id = c.engine.ingest(payload)
    if det_id is None:
        raise HTTPException(status_code=422, detail="No GPS fix and no fallback address registered")
    return {"ok": True, "detection_id": det_id}


@router.post("/api/nodes/heartbeat")
def heartbeat(request: Request, h: HeartbeatIn):
    c = ctx(request)
    node = _check_device(c, h.node_id, h.auth_token)
    gps_ok = h.gps_lock and h.lat is not None and h.lon is not None
    lat, lon = (h.lat, h.lon) if gps_ok else (node["lat"], node["lon"])
    flat, flon = (c.engine.fuzz(node["id"], lat, lon) if lat is not None else (None, None))
    if lat is None and node["fallback_lat"] is not None:
        flat, flon = c.engine.fuzz(node["id"], node["fallback_lat"], node["fallback_lon"])
    c.db.execute(
        "UPDATE nodes SET lat=?, lon=?, fuzz_lat=?, fuzz_lon=?, gps_lock=?, pps_synced=?, firmware=?, last_seen=? "
        "WHERE id=?",
        (lat, lon, flat, flon, int(gps_ok), int(h.pps_synced), h.firmware, time.time(), node["id"]),
    )
    # The reply tells the node which sound types to classify and report.
    return {"ok": True, "server_time_us": int(time.time() * 1e6),
            "enabled_types": sorted(c.engine.enabled_types())}


@router.get("/api/firmware/latest")
def firmware_latest(current: str | None = None):
    """OTA check. Reads DATA_DIR/firmware/manifest.json.

    Manifest format: {"version": "1.2.0", "file": "firmware-1.2.0.bin", "sha256": "..."}
    The Phase 2 release workflow writes this file; admins can also drop it in.
    """
    mf = config.DATA_DIR / "firmware" / "manifest.json"
    if not mf.exists():
        return {"update": False, "reason": "no firmware published on this server"}
    m = json.loads(mf.read_text())
    return {
        "update": current != m["version"],
        "version": m["version"],
        "sha256": m.get("sha256"),
        "url": f"/api/firmware/download/{m['file']}",
    }


@router.get("/api/firmware/download/{name}")
def firmware_download(name: str):
    folder = (config.DATA_DIR / "firmware").resolve()
    path = (folder / name).resolve()
    if path.parent != folder or not path.exists() or path.suffix != ".bin":
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type="application/octet-stream")


# ======================================================================
# Federation
# ======================================================================


@router.post("/api/federation/ingest")
async def federation_ingest(request: Request, x_federation_key: str | None = Header(default=None)):
    c = ctx(request)
    peer = c.federation.peer_for_key(x_federation_key)
    if not peer:
        raise HTTPException(status_code=401, detail="Unknown federation key")
    body = await request.json()
    if not isinstance(body, dict) or len(body.get("detections", [])) > 1000:
        raise HTTPException(status_code=400, detail="Bad batch")
    return c.federation.receive(peer, body)


# ======================================================================
# Admin
# ======================================================================


@router.post("/api/admin/setup")
def admin_setup(request: Request, body: SetupIn):
    c = ctx(request)
    if c.db.get_setting("admin_password_hash"):
        raise HTTPException(status_code=409, detail="Already set up")
    if not body.accept_terms:
        raise HTTPException(status_code=400, detail="You must accept the Terms of Use to run a server")
    c.db.set_setting("admin_password_hash", auth.hash_password(body.password))
    c.db.set_setting("terms_accepted", {"version": TERMS_VERSION, "at": time.time()})
    return {"token": auth.create_session(c.db)}


@router.post("/api/admin/login")
def admin_login(request: Request, body: LoginIn):
    c = ctx(request)
    stored = c.db.get_setting("admin_password_hash")
    if not stored or not auth.verify_password(body.password, stored):
        time.sleep(0.5)   # slow down guessing
        raise HTTPException(status_code=401, detail="Wrong password")
    return {"token": auth.create_session(c.db)}


@router.post("/api/admin/logout", dependencies=[auth.AdminDep])
def admin_logout(request: Request, authorization: str = Header()):
    ctx(request).db.execute("DELETE FROM sessions WHERE token_hash=?", (auth.sha256(authorization[7:].strip()),))
    return {"ok": True}


@router.get("/api/admin/settings", dependencies=[auth.AdminDep])
def get_settings(request: Request):
    c = ctx(request)
    s = c.db.get_settings()
    for secret in ("admin_password_hash", "guest_key"):
        s.pop(secret, None)
    # Resolve "None = catalog default" so the UI always gets real lists.
    s["enabled_types"] = sorted(c.engine.enabled_types())
    s["hidden_public_types"] = sorted(c.engine.hidden_public_types())
    return s


@router.put("/api/admin/settings", dependencies=[auth.AdminDep])
def put_settings(request: Request, body: SettingsIn):
    c = ctx(request)
    changes = body.model_dump(exclude_unset=True)
    for key in ("enabled_types", "hidden_public_types"):
        if changes.get(key) is not None:
            unknown = set(changes[key]) - set(catalog.CATALOG)
            if unknown:
                raise HTTPException(status_code=400, detail=f"Unknown sound types: {sorted(unknown)}")
    for k, v in changes.items():
        c.db.set_setting(k, v)
    if "fuzz_radius_m" in changes:
        c.engine.refuzz_all_nodes()
    return get_settings(request)


@router.get("/api/admin/nodes", dependencies=[auth.AdminDep])
def admin_nodes(request: Request):
    now = time.time()
    rows = ctx(request).db.all("SELECT * FROM nodes ORDER BY origin, id")
    for r in rows:
        r.pop("token_hash", None)
        r["online"] = bool(r["last_seen"] and now - r["last_seen"] < ONLINE_AFTER_S)
    return rows


@router.post("/api/admin/nodes", dependencies=[auth.AdminDep])
def admin_create_node(request: Request, body: NodeIn):
    """Register a node. Returns its device token ONCE; the flasher burns it in."""
    c = ctx(request)
    node_id = "node-" + auth.new_token(4).lower().replace("_", "x").replace("-", "y")
    token = auth.new_token()
    flat = flon = None
    if body.fallback_lat is not None and body.fallback_lon is not None:
        flat, flon = c.engine.fuzz(node_id, body.fallback_lat, body.fallback_lon)
    c.db.execute(
        "INSERT INTO nodes(id, name, token_hash, fallback_lat, fallback_lon, fuzz_lat, fuzz_lon, created) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (node_id, body.name, auth.sha256(token), body.fallback_lat, body.fallback_lon, flat, flon, time.time()),
    )
    return {"id": node_id, "token": token}


@router.post("/api/admin/nodes/{node_id}/rotate-token", dependencies=[auth.AdminDep])
def admin_rotate_node(request: Request, node_id: str):
    token = auth.new_token()
    cur = ctx(request).db.execute(
        "UPDATE nodes SET token_hash=? WHERE id=? AND origin='local'", (auth.sha256(token), node_id)
    )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404)
    return {"id": node_id, "token": token}


@router.delete("/api/admin/nodes/{node_id}", dependencies=[auth.AdminDep])
def admin_delete_node(request: Request, node_id: str):
    ctx(request).db.execute("DELETE FROM nodes WHERE id=?", (node_id,))
    return {"ok": True}


@router.get("/api/admin/events", dependencies=[auth.AdminDep])
def admin_events(request: Request, since: float | None = None):
    since = max(since or 0, time.time() - config.HISTORY_SECONDS)
    rows = ctx(request).db.all("SELECT data FROM events WHERE created >= ? ORDER BY created", (since,))
    return [json.loads(r["data"]) for r in rows]


@router.get("/api/admin/pairing", dependencies=[auth.AdminDep])
def admin_pairing(request: Request):
    """QR payload for the Android app: server URL + guest key."""
    c = ctx(request)
    url = config.PUBLIC_URL or str(request.base_url).rstrip("/")
    payload = {"v": 1, "url": url, "key": c.db.get_setting("guest_key"), "name": c.db.get_setting("server_name")}
    return {"payload": payload, "qr_text": "nast://pair?" + json.dumps(payload, separators=(",", ":"))}


@router.post("/api/admin/guest-key/rotate", dependencies=[auth.AdminDep])
def admin_rotate_guest(request: Request):
    c = ctx(request)
    c.db.set_setting("guest_key", auth.new_token(18))
    return admin_pairing(request)


# --- federation admin -------------------------------------------------------


@router.get("/api/admin/federation/peers", dependencies=[auth.AdminDep])
def list_peers(request: Request):
    c = ctx(request)
    return {"server_id": c.db.get_setting("server_id"), "peers": c.federation.list_peers()}


@router.post("/api/admin/federation/peers", dependencies=[auth.AdminDep])
def create_peer(request: Request, body: PeerIn):
    return ctx(request).federation.create_peer(body.name, body.role, body.url, body.send_exact, body.outbound_key)


@router.patch("/api/admin/federation/peers/{peer_id}", dependencies=[auth.AdminDep])
def patch_peer(request: Request, peer_id: str, body: PeerPatch):
    c = ctx(request)
    changes = body.model_dump(exclude_unset=True)
    cols = {"name": "name", "url": "url", "send_exact": "send_exact", "enabled": "enabled", "outbound_key": "outbound_key"}
    for k, v in changes.items():
        if isinstance(v, bool):
            v = int(v)
        if k == "url" and v:
            v = v.rstrip("/")
        c.db.execute(f"UPDATE peers SET {cols[k]}=? WHERE id=?", (v, peer_id))
    return {"ok": True}


@router.delete("/api/admin/federation/peers/{peer_id}", dependencies=[auth.AdminDep])
def delete_peer(request: Request, peer_id: str):
    ctx(request).db.execute("DELETE FROM peers WHERE id=?", (peer_id,))
    return {"ok": True}


# --- simulator --------------------------------------------------------------


@router.post("/api/admin/simulator/start", dependencies=[auth.AdminDep])
async def sim_start(request: Request, params: SimParams):
    return await ctx(request).simulator.start(params)


@router.post("/api/admin/simulator/stop", dependencies=[auth.AdminDep])
async def sim_stop(request: Request):
    s = ctx(request).simulator
    await s.stop()
    return s.status()


@router.get("/api/admin/simulator/status", dependencies=[auth.AdminDep])
def sim_status(request: Request):
    return ctx(request).simulator.status()


@router.delete("/api/admin/simulator/nodes", dependencies=[auth.AdminDep])
async def sim_clear(request: Request):
    s = ctx(request).simulator
    await s.stop()
    s.cleanup_nodes()
    s.nodes = []
    return {"ok": True}


# --- updates ----------------------------------------------------------------


@router.get("/api/admin/updates", dependencies=[auth.AdminDep])
def update_status(request: Request):
    return ctx(request).updater.status


@router.post("/api/admin/updates/check", dependencies=[auth.AdminDep])
async def update_check_now(request: Request):
    return await ctx(request).updater.check()
