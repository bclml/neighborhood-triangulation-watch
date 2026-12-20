"""Neighbour kits (sticker, claim, owner controls), relay mesh and WireGuard VPN."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.vpn import VPNManager, public_from_private, valid_public_key

CENTER = (49.10, -122.70)


@pytest.fixture()
def app(tmp_path):
    return create_app(data_dir=tmp_path, start_background=False)


@pytest.fixture()
def client(app):
    with TestClient(app) as c:
        yield c


def admin(client):
    r = client.post("/api/admin/setup", json={"password": "correct horse battery", "accept_terms": True})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def make_kit(client, h):
    r = client.post("/api/admin/kits", json={"count": 1, "name_prefix": "Block A"}, headers=h).json()
    return r["kits"][0], r["stickers"][0]


def test_kit_sticker_claim_and_owner_controls(client):
    h = admin(client)
    kit, sticker = make_kit(client, h)
    qr = json.loads(sticker["qr_text"])
    # Espressif-compatible keys plus ours.
    assert {"ver", "name", "pop", "transport", "node", "server", "claim"} <= set(qr)
    assert qr["transport"] == "ble" and qr["name"].startswith("NTW-")

    # Wrong claim code is refused; right one returns an owner token.
    assert client.post("/api/owner/claim", json={"node_id": kit["id"], "claim_code": "WRONGCODE1"}).status_code == 401
    r = client.post("/api/owner/claim", json={"node_id": kit["id"], "claim_code": qr["claim"], "label": "Porch"})
    assert r.status_code == 200
    tok = {"X-Owner-Token": r.json()["owner_token"]}
    # A second claim is blocked while it has an owner.
    assert client.post("/api/owner/claim", json={"node_id": kit["id"], "claim_code": qr["claim"]}).status_code == 409

    # Owner narrows which sound types the node reports.
    st = client.patch(f"/api/owner/nodes/{kit['id']}", json={"my_types": ["siren", "gunshot"]}, headers=tok).json()
    assert st["effective_types"] == ["gunshot", "siren"]
    # ...and the node learns it from its heartbeat reply.
    hb = client.post("/api/nodes/heartbeat", json={"node_id": kit["id"], "auth_token": kit["token"]}).json()
    assert hb["enabled_types"] == ["gunshot", "siren"]
    # A firework from this node is now ignored.
    det = {"node_id": kit["id"], "auth_token": kit["token"], "event_type": "firework", "confidence": 0.9,
           "peak_db": 80, "onset_microsecond_timestamp": int(time.time() * 1e6)}
    assert client.post("/api/detections", json=det).json().get("ignored")

    # The owner API refuses other tokens.
    assert client.get(f"/api/owner/nodes/{kit['id']}", headers={"X-Owner-Token": "nope"}).status_code == 401

    # Give it back: claim works again for the next neighbour.
    assert client.post(f"/api/owner/nodes/{kit['id']}/release", headers=tok).status_code == 200
    assert client.post("/api/owner/claim", json={"node_id": kit["id"], "claim_code": qr["claim"]}).status_code == 200


def test_bluetooth_rules_in_heartbeat(client):
    h = admin(client)
    kit, sticker = make_kit(client, h)
    hb = client.post("/api/nodes/heartbeat", json={"node_id": kit["id"], "auth_token": kit["token"]}).json()
    assert hb["ble"]["window_s"] == 10 and hb["ble"]["window_mode"] == "open"
    assert hb["ble"]["default_password"] == sticker["code"]
    # Master password is stored and shipped only as a salted hash.
    client.put("/api/admin/settings", json={"ble_master_password": "operator-secret-1",
                                            "ble_window_policy": "unclaimed_only"}, headers=h)
    s = client.get("/api/admin/settings", headers=h).json()
    assert s["ble_master_set"] is True and "ble_master" not in s
    hb = client.post("/api/nodes/heartbeat", json={"node_id": kit["id"], "auth_token": kit["token"]}).json()
    assert hb["ble"]["master"]["alg"] == "pbkdf2-sha256" and "operator-secret-1" not in json.dumps(hb)
    # unclaimed_only: once claimed, the window needs the master/owner password.
    qr = json.loads(sticker["qr_text"])
    client.post("/api/owner/claim", json={"node_id": kit["id"], "claim_code": qr["claim"]})
    hb = client.post("/api/nodes/heartbeat", json={"node_id": kit["id"], "auth_token": kit["token"]}).json()
    assert hb["ble"]["window_mode"] == "master"


def test_relay_needs_admin_and_owner_consent(client):
    h = admin(client)
    kit, sticker = make_kit(client, h)
    qr = json.loads(sticker["qr_text"])
    tok = {"X-Owner-Token": client.post("/api/owner/claim", json={"node_id": kit["id"],
                                                                  "claim_code": qr["claim"]}).json()["owner_token"]}
    hb = lambda: client.post("/api/nodes/heartbeat", json={"node_id": kit["id"], "auth_token": kit["token"],  # noqa: E731
                                                           "uplink": "wifi", "hops": 0, "relay_children": 0}).json()
    assert hb()["relay"]["may_relay"] is False                # owner hasn't opted in
    client.patch(f"/api/owner/nodes/{kit['id']}", json={"relay_opt_in": True}, headers=tok)
    assert hb()["relay"]["may_relay"] is True
    client.patch(f"/api/admin/nodes/{kit['id']}", json={"relay_admin": False}, headers=h)
    assert hb()["relay"]["may_relay"] is False                # admin override wins
    assert hb()["relay"]["mesh_key"]                           # nodes get the mesh key...
    assert "relay_mesh_key" not in client.get("/api/admin/settings", headers=h).json()   # ...the UI doesn't


def test_vpn_config_and_tunnel_enforcement(app, client, tmp_path):
    h = admin(client)
    kit, _ = make_kit(client, h)
    client.put("/api/admin/settings", json={"vpn_enabled": True, "vpn_endpoint": "sirens.example.org"}, headers=h)
    conf = (tmp_path / "wireguard" / "wg0.conf").read_text()
    assert "[Interface]" in conf and "ListenPort = 51820" in conf and f"# node {kit['id']}" in conf

    hb = client.post("/api/nodes/heartbeat", json={"node_id": kit["id"], "auth_token": kit["token"]}).json()
    v = hb["vpn"]
    assert v["enabled"] and v["endpoint"] == "sirens.example.org:51820"
    assert valid_public_key(v["server_public_key"]) and v["allowed_ips"].endswith("/32")

    det = {"node_id": kit["id"], "auth_token": kit["token"], "event_type": "gunshot", "confidence": 0.9,
           "peak_db": 80, "onset_microsecond_timestamp": int(time.time() * 1e6),
           "lat": CENTER[0], "lon": CENTER[1], "gps_lock": True}
    # From outside the tunnel: refused.
    assert client.post("/api/detections", json=det).status_code == 403
    # From the node's tunnel address: accepted.
    with TestClient(app, client=(v["address"].split("/")[0], 40000)) as tunnel:
        assert tunnel.post("/api/detections", json=det).status_code == 200

    # Admin turns VPN off for this node: plain HTTPS works again, peer removed from config.
    client.patch(f"/api/admin/nodes/{kit['id']}", json={"vpn_enabled": False}, headers=h)
    assert client.post("/api/detections", json=det).status_code == 200
    assert f"# node {kit['id']}" not in (tmp_path / "wireguard" / "wg0.conf").read_text()


def test_server_to_server_vpn_share_string(client, tmp_path):
    h = admin(client)
    client.put("/api/admin/settings", json={"vpn_enabled": True, "vpn_endpoint": "a.example.org"}, headers=h)
    # Simulate the other server's share string.
    from app.db import Database
    other = VPNManager(Database(tmp_path / "other.db"), tmp_path / "other")
    other.db.set_setting("server_id", "srv-other")
    other.db.set_setting("vpn_endpoint", "b.example.org")
    share = other.share_string()
    r = client.post("/api/admin/federation/peers", json={"name": "B", "role": "peer", "outbound_key": "k",
                                                         "vpn_enabled": True, "vpn_share": share}, headers=h).json()
    conf = (tmp_path / "wireguard" / "wg0.conf").read_text()
    assert "# server B" in conf and "Endpoint = b.example.org:51820" in conf and other.server_ip in conf
    peers = client.get("/api/admin/federation/peers", headers=h).json()
    assert peers["vpn_share"].startswith("ntwvpn1:")
    peer = [p for p in peers["peers"] if p["id"] == r["id"]][0]
    assert peer["vpn_enabled"] is True
    # Federation forwards through the tunnel address when the VPN is on.
    ctx = client.app.state.ctx
    row = ctx.db.one("SELECT * FROM peers WHERE id=?", (r["id"],))
    assert ctx.federation.peer_base_url(row) == f"http://{other.server_ip}:8000"
    # Bad share strings are rejected.
    bad = client.patch(f"/api/admin/federation/peers/{r['id']}", json={"vpn_share": "nonsense"}, headers=h)
    assert bad.status_code == 400


def test_keys_roundtrip():
    from app.vpn import generate_keypair
    priv, pub = generate_keypair()
    assert public_from_private(priv) == pub and valid_public_key(pub)
