"""
API for neighbour kits, node owners, the relay mesh and the VPN.

ENDPOINT MAP (keep in sync with docs/wiki/API-Reference.md)
------------------------------------------------------------
Admin (Bearer session token)
    POST  /api/admin/kits                         create N nodes ready to hand out (tokens shown once)
    GET   /api/admin/stickers?ids=a,b             QR sticker data for printing
    PATCH /api/admin/nodes/{id}                   name, VPN override, relay override
    POST  /api/admin/nodes/{id}/release           force-release an owner
    POST  /api/admin/nodes/{id}/rotate-codes      new sticker + claim code (reprint)
    GET   /api/admin/flasher                      flasher defaults: server URL for nodes, published firmware
    POST  /api/admin/nodes/{id}/flash-bundle      everything the flasher burns in (rotates token)
    GET   /api/admin/nodes/{id}/vpn-config        WireGuard config text for the node
    GET   /api/admin/vpn                          VPN status, handshakes, share string
    GET   /api/admin/relay                        relay topology for the admin map

Owner (Android app, header X-Owner-Token, one token per node)
    POST   /api/owner/claim                       {node_id, claim_code, label?} -> owner_token
    GET    /api/owner/nodes/{id}                  status of my node
    PATCH  /api/owner/nodes/{id}                  label, my sound types, relay opt-in
    POST   /api/owner/nodes/{id}/release          give the node back

The owner API never exposes other nodes, device tokens or VPN keys, and
never receives the owner's Wi-Fi or Bluetooth passwords: those go from the
phone straight to the node over Bluetooth.
"""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

import ipaddress
import json
from urllib.parse import urlparse

from . import auth, config

router = APIRouter()


def ctx(request: Request):
    return request.app.state.ctx


def server_url(request: Request) -> str:
    return config.PUBLIC_URL or str(request.base_url).rstrip("/")


def _node(c, node_id: str) -> dict:
    n = c.db.one("SELECT * FROM nodes WHERE id=? AND origin='local'", (node_id,))
    if not n:
        raise HTTPException(status_code=404, detail="Unknown node")
    return n


# ============================================================ admin: kits


class KitsIn(BaseModel):
    count: int = Field(1, ge=1, le=50)
    name_prefix: str = Field("Kit", max_length=40)


@router.post("/api/admin/kits", dependencies=[auth.AdminDep])
def create_kits(request: Request, body: KitsIn):
    c = ctx(request)
    kits = c.kits.create_kits(body.count, body.name_prefix)
    return {"kits": kits, "stickers": [c.kits.sticker(_node(c, k["id"]), server_url(request)) for k in kits]}


@router.get("/api/admin/stickers", dependencies=[auth.AdminDep])
def stickers(request: Request, ids: str = ""):
    c = ctx(request)
    wanted = [i for i in ids.split(",") if i] or [
        r["id"] for r in c.db.all("SELECT id FROM nodes WHERE origin='local' AND simulated=0 ORDER BY created")]
    out = []
    for nid in wanted:
        c.kits.ensure_kit_fields(nid)
        out.append(c.kits.sticker(_node(c, nid), server_url(request)))
    return out


class NodePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    vpn_enabled: bool | None = None          # None in JSON = back to server default
    relay_admin: bool | None = None
    clear_vpn_override: bool = False
    clear_relay_override: bool = False


@router.patch("/api/admin/nodes/{node_id}", dependencies=[auth.AdminDep])
def patch_node(request: Request, node_id: str, body: NodePatch):
    c = ctx(request)
    _node(c, node_id)
    ch = body.model_dump(exclude_unset=True)
    if "name" in ch:
        c.db.execute("UPDATE nodes SET name=? WHERE id=?", (ch["name"], node_id))
    if "vpn_enabled" in ch:
        c.vpn.ensure_node_keys(node_id)
        c.db.execute("UPDATE nodes SET vpn_enabled=? WHERE id=?", (int(ch["vpn_enabled"]), node_id))
    if body.clear_vpn_override:
        c.db.execute("UPDATE nodes SET vpn_enabled=NULL WHERE id=?", (node_id,))
    if "relay_admin" in ch:
        c.db.execute("UPDATE nodes SET relay_admin=? WHERE id=?", (int(ch["relay_admin"]), node_id))
    if body.clear_relay_override:
        c.db.execute("UPDATE nodes SET relay_admin=NULL WHERE id=?", (node_id,))
    c.vpn.apply()
    return {"ok": True}


@router.post("/api/admin/nodes/{node_id}/release", dependencies=[auth.AdminDep])
def admin_release(request: Request, node_id: str):
    c = ctx(request)
    _node(c, node_id)
    c.kits.release(node_id)
    return {"ok": True}


@router.post("/api/admin/nodes/{node_id}/rotate-codes", dependencies=[auth.AdminDep])
def rotate_codes(request: Request, node_id: str):
    c = ctx(request)
    _node(c, node_id)
    c.kits.rotate_codes(node_id)
    return c.kits.sticker(_node(c, node_id), server_url(request))


def url_problem(url: str) -> str | None:
    """Why a node could NOT use this server URL (None if it looks fine).

    The flasher runs in the admin's browser, often on the server itself at
    http://localhost. Burning "localhost" into a node would point it at
    itself, so the flasher shows this warning and lets the admin type the
    address nodes should use (or set PUBLIC_URL).
    """
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return "Must start with http:// or https:// and include a host name."
    host = u.hostname
    if host == "localhost" or host.endswith(".localhost"):
        return "Nodes can't reach 'localhost'. Use this server's LAN address or public name."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_loopback or ip.is_unspecified:
            return "Nodes can't reach a loopback address. Use this server's LAN address or public name."
    except ValueError:
        pass
    return None


class FlashBundleIn(BaseModel):
    # Address the node will use to reach this server. Default: PUBLIC_URL or the address the browser used.
    server_url: str | None = Field(None, max_length=200)


@router.get("/api/admin/flasher", dependencies=[auth.AdminDep])
def flasher_info(request: Request):
    """Defaults for the Flash tab in the admin console."""
    url = server_url(request)
    mf = config.DATA_DIR / "firmware" / "manifest.json"
    firmware = None
    if mf.exists():
        m = json.loads(mf.read_text())
        if m.get("factory"):
            firmware = {"version": m["version"], "url": f"/api/firmware/download/{m['factory']}",
                        "sha256": m.get("factory_sha256")}
    return {"server_url": url, "server_url_problem": url_problem(url), "firmware": firmware}


@router.post("/api/admin/nodes/{node_id}/flash-bundle", dependencies=[auth.AdminDep])
def flash_bundle(request: Request, node_id: str, body: FlashBundleIn | None = None):
    c = ctx(request)
    _node(c, node_id)
    url = (body.server_url.strip().rstrip("/") if body and body.server_url else "") or server_url(request)
    if body and body.server_url and (problem := url_problem(url)):
        raise HTTPException(status_code=422, detail=problem)
    bundle = c.kits.flash_bundle(node_id, url)
    c.vpn.apply()
    return bundle


@router.get("/api/admin/nodes/{node_id}/vpn-config", dependencies=[auth.AdminDep], response_class=PlainTextResponse)
def node_vpn_config(request: Request, node_id: str):
    c = ctx(request)
    c.vpn.ensure_node_keys(node_id)
    return c.vpn.node_client_config_text(_node(c, node_id))


@router.get("/api/admin/vpn", dependencies=[auth.AdminDep])
def vpn_status(request: Request):
    c = ctx(request)
    st = c.vpn.status()
    st["peers"] = {k[:8] + "…": v for k, v in st["peers"].items()}   # don't spray full keys around
    st["share_string"] = c.vpn.share_string()
    return st


@router.get("/api/admin/relay", dependencies=[auth.AdminDep])
def relay_topology(request: Request):
    """Parent/child links for the admin map (exact positions: admin only)."""
    c = ctx(request)
    rows = c.db.all("SELECT id, lat, lon, fallback_lat, fallback_lon, uplink, parent_node, hops, relay_children "
                    "FROM nodes WHERE origin='local'")
    pos = {r["id"]: (r["lat"] if r["lat"] is not None else r["fallback_lat"],
                     r["lon"] if r["lon"] is not None else r["fallback_lon"]) for r in rows}
    links = []
    for r in rows:
        if r["uplink"] == "relay" and r["parent_node"] in pos and None not in pos[r["id"]] + pos[r["parent_node"]]:
            links.append({"child": r["id"], "parent": r["parent_node"], "hops": r["hops"],
                          "from": pos[r["id"]], "to": pos[r["parent_node"]]})
    return {"links": links}


# =================================================================== owner


class ClaimIn(BaseModel):
    node_id: str
    claim_code: str = Field(min_length=6, max_length=20)
    label: str | None = Field(None, max_length=40)


class OwnerPatch(BaseModel):
    label: str | None = Field(None, max_length=40)
    my_types: list[str] | None = None      # sound types MY node should report
    reset_types: bool = False               # back to "everything the server allows"
    relay_opt_in: bool | None = None        # let other nodes connect through mine


def _owner(c, node_id: str, token: str | None) -> dict:
    try:
        return c.kits.owner_node(node_id, token)
    except PermissionError as e:
        raise HTTPException(status_code=401, detail=str(e)) from e


@router.post("/api/owner/claim")
def owner_claim(request: Request, body: ClaimIn):
    c = ctx(request)
    try:
        token = c.kits.claim(body.node_id, body.claim_code, body.label)
    except PermissionError as e:
        raise HTTPException(status_code=401, detail=str(e)) from e
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    node = _node(c, body.node_id)
    return {"owner_token": token, "status": c.kits.owner_status(node)}


@router.get("/api/owner/nodes/{node_id}")
def owner_get(request: Request, node_id: str, x_owner_token: str | None = Header(default=None)):
    c = ctx(request)
    return c.kits.owner_status(_owner(c, node_id, x_owner_token))


@router.patch("/api/owner/nodes/{node_id}")
def owner_patch(request: Request, node_id: str, body: OwnerPatch, x_owner_token: str | None = Header(default=None)):
    c = ctx(request)
    node = _owner(c, node_id, x_owner_token)
    try:
        c.kits.owner_update(node, label=body.label, types=body.my_types,
                            relay_opt_in=body.relay_opt_in, reset_types=body.reset_types)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return c.kits.owner_status(_node(c, node_id))


@router.post("/api/owner/nodes/{node_id}/release")
def owner_release(request: Request, node_id: str, x_owner_token: str | None = Header(default=None)):
    c = ctx(request)
    _owner(c, node_id, x_owner_token)
    c.kits.release(node_id)
    return {"ok": True, "next_step": "In the app, tap 'Reset node' over Bluetooth to erase your Wi-Fi and Bluetooth password."}
