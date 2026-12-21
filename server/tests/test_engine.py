"""End-to-end tests: API -> engine -> events, privacy, federation, simulator."""
import asyncio
import math
import time

import pytest
from fastapi.testclient import TestClient

from app.geo import LocalFrame, haversine_m
from app.main import build_context, create_app

CENTER = (49.10, -122.70)   # arbitrary test location


@pytest.fixture()
def client(tmp_path):
    app = create_app(data_dir=tmp_path, start_background=False)
    with TestClient(app) as c:
        yield c


def admin(client):
    r = client.post("/api/admin/setup", json={"password": "correct horse battery", "accept_terms": True})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_setup_requires_terms(client):
    r = client.post("/api/admin/setup", json={"password": "correct horse battery", "accept_terms": False})
    assert r.status_code == 400
    assert client.get("/api/public/info").json()["needs_setup"] is True


def test_gunshot_tdoa_and_privacy(client):
    h = admin(client)
    frame = LocalFrame(*CENTER)
    c = 331.3 + 0.606 * 15
    nodes = []
    for i, (x, y) in enumerate([(-600, -500), (650, -450), (0, 700), (500, 500), (-550, 400)]):
        r = client.post("/api/admin/nodes", json={"name": f"n{i}"}, headers=h).json()
        nodes.append((r["id"], r["token"], *frame.to_latlon(x, y), x, y))
    sx, sy = 120, -80
    t0 = int(time.time() * 1e6)
    for nid, tok, lat, lon, x, y in nodes:
        r = client.post("/api/detections", json={
            "node_id": nid, "auth_token": tok, "lat": lat, "lon": lon, "gps_lock": True, "pps_synced": True,
            "event_type": "gunshot", "confidence": 0.9, "peak_db": 90,
            "onset_microsecond_timestamp": t0 + int(math.hypot(x - sx, y - sy) / c * 1e6),
        })
        assert r.status_code == 200, r.text

    ctx = client.app.state.ctx
    events = asyncio.run(ctx.engine.tick(force=True))
    assert len(events) == 1
    ev = events[0]
    assert ev["mode"] == "tdoa"
    slat, slon = frame.to_latlon(sx, sy)
    assert haversine_m(ev["lat"], ev["lon"], slat, slon) < 2.0

    # Public node list must show fuzzed positions inside the privacy ring.
    pub = client.get("/api/public/nodes").json()
    radius = ctx.db.get_setting("fuzz_radius_m")
    for p in pub:
        d = min(haversine_m(p["lat"], p["lon"], n[2], n[3]) for n in nodes)
        assert 0.3 * radius < d <= radius + 1
        assert "id" not in p

    # Public event view must not leak node ids or exact node coordinates.
    pe = client.get("/api/public/events").json()[0]
    assert "node_ids" not in pe and "tdoa" not in pe
    exact = {(round(n[2], 6), round(n[3], 6)) for n in nodes}
    assert not any((round(hh["lat"], 6), round(hh["lon"], 6)) in exact for hh in pe["heat"])


def test_bad_token_rejected(client):
    h = admin(client)
    r = client.post("/api/admin/nodes", json={"name": "n"}, headers=h).json()
    bad = client.post("/api/detections", json={
        "node_id": r["id"], "auth_token": "nope", "event_type": "gunshot", "confidence": 0.5,
        "onset_microsecond_timestamp": 1})
    assert bad.status_code == 401


def test_indoor_node_uses_fallback_and_heatmap(client):
    h = admin(client)
    r = client.post("/api/admin/nodes", json={"name": "indoor", "fallback_lat": CENTER[0],
                                             "fallback_lon": CENTER[1]}, headers=h).json()
    ok = client.post("/api/detections", json={
        "node_id": r["id"], "auth_token": r["token"], "gps_lock": False, "event_type": "firework",
        "confidence": 0.8, "peak_db": 85, "onset_microsecond_timestamp": int(time.time() * 1e6)})
    assert ok.status_code == 200
    ev = asyncio.run(client.app.state.ctx.engine.tick(force=True))[0]
    assert ev["mode"] == "heatmap"


def test_federation_roundtrip(tmp_path):
    """Server A forwards to trusted server B; B ingests with exact coordinates."""
    a = build_context(tmp_path / "a")
    b = build_context(tmp_path / "b")
    pb = b.federation.create_peer("A", "peer", None, send_exact=True, outbound_key=None)
    a.federation.create_peer("B", "peer", "http://b", send_exact=True, outbound_key=pb["inbound_key"])
    a.db.execute("INSERT INTO nodes(id, name, token_hash, created) VALUES('n1','n1','x',0)")
    a.engine.ingest({"node_id": "n1", "lat": 49.1, "lon": -122.7, "gps_lock": True, "pps_synced": True,
                     "event_type": "gunshot", "confidence": 0.9, "peak_db": 80,
                     "onset_microsecond_timestamp": 1_000_000})
    item = a.federation.queue.get_nowait()
    peer_row = a.db.one("SELECT * FROM peers")
    body = a.federation.build_payload(peer_row, [item])[0]
    assert body["detections"][0]["precise"] is True
    b_peer = b.federation.peer_for_key(pb["inbound_key"])
    assert b.federation.receive(b_peer, body)["accepted"] == 1
    assert b.federation.receive(b_peer, body)["duplicates"] == 1      # dedupe
    node = b.db.one("SELECT * FROM nodes WHERE id LIKE 'peer:%'")
    assert node and node["precise"] == 1

    # Untrusted peer: coordinates must be fuzzed and flagged imprecise.
    a.db.execute("UPDATE peers SET send_exact=0")
    body2 = a.federation.build_payload(a.db.one("SELECT * FROM peers"), [item])[0]
    d = body2["detections"][0]
    assert d["precise"] is False and haversine_m(d["lat"], d["lon"], 49.1, -122.7) > 50


@pytest.mark.slow
def test_simulator_gunshot_scenario(tmp_path):
    ctx = build_context(tmp_path)
    from app.simulator import SimParams

    async def go():
        runner = asyncio.create_task(ctx.engine.run())
        await ctx.simulator.start(SimParams(scenario="gunshot", node_count=10, center_lat=CENTER[0],
                                            center_lon=CENTER[1], echo_probability=0.1, packet_loss=0, seed=3))
        while ctx.simulator.state.running:
            await asyncio.sleep(0.2)
        runner.cancel()

    asyncio.run(go())
    st = ctx.simulator.status()
    assert st["events_scored"] >= 1
    assert st["errors"]["tdoa"]["median_m"] < 10


def test_sound_type_selection_and_visibility(client):
    h = admin(client)
    ctx = client.app.state.ctx
    # Dog barking is off by default and is dropped at ingest.
    s = client.get("/api/admin/settings", headers=h).json()
    assert "dog_bark" not in s["enabled_types"] and "gunshot" in s["enabled_types"]
    r = client.post("/api/admin/nodes", json={"name": "n", "fallback_lat": CENTER[0], "fallback_lon": CENTER[1]},
                    headers=h).json()
    det = {"node_id": r["id"], "auth_token": r["token"], "event_type": "dog_bark", "confidence": 0.9,
           "peak_db": 70, "onset_microsecond_timestamp": int(time.time() * 1e6)}
    assert client.post("/api/detections", json=det).json().get("ignored")
    # Admin turns gunshots off: they are ignored too.
    client.put("/api/admin/settings", json={"enabled_types": ["siren", "firework"]}, headers=h)
    det["event_type"] = "gunshot"
    assert client.post("/api/detections", json=det).json().get("ignored")
    # Heartbeat reply carries the list for the firmware.
    hb = client.post("/api/nodes/heartbeat", json={"node_id": r["id"], "auth_token": r["token"]}).json()
    assert hb["enabled_types"] == ["firework", "siren"]
    # Unknown types are rejected.
    assert client.put("/api/admin/settings", json={"enabled_types": ["laser"]}, headers=h).status_code == 400
    # Construction is recognised but hidden from the public view by default.
    client.put("/api/admin/settings", json={"enabled_types": ["construction"]}, headers=h)
    det["event_type"] = "construction"
    client.post("/api/detections", json=det)
    ev = asyncio.run(ctx.engine.tick(force=True))[0]
    assert ev["event_type"] == "construction" and ctx.engine.public_view(ev) is None


@pytest.mark.parametrize("event_type,n_nodes", [("gunshot", 1), ("siren", 1), ("gunshot", 2), ("siren", 2)])
def test_few_node_events_hide_exact_positions(client, event_type, n_nodes):
    """Rule 2: an event heard by 1-2 nodes is located at those nodes, so the
    public view must not publish that spot (or the per-method breakdown)."""
    h = admin(client)
    client.put("/api/admin/settings", json={"public_map_open": True}, headers=h)
    frame = LocalFrame(*CENTER)
    exact = []
    t0 = int(time.time() * 1e6)
    for i in range(n_nodes):
        n = client.post("/api/admin/nodes", json={"name": f"n{i}"}, headers=h).json()
        lat, lon = frame.to_latlon(300 * i, 0)
        exact.append((lat, lon))
        r = client.post("/api/detections", json={
            "node_id": n["id"], "auth_token": n["token"], "lat": lat, "lon": lon, "gps_lock": True,
            "pps_synced": True, "event_type": event_type, "confidence": 0.9, "peak_db": 90,
            "onset_microsecond_timestamp": t0 + i * 1000,
        })
        assert r.status_code == 200, r.text
    asyncio.run(client.app.state.ctx.engine.tick(force=True))

    admin_ev = client.get("/api/admin/events", headers=h).json()
    pub = client.get("/api/public/events").json()
    assert len(admin_ev) == 1 and len(pub) == 1
    ev = pub[0]
    assert "methods" not in ev
    # Not on a node, and not on the admin-only (exact-derived) location.
    for lat, lon in exact + [(admin_ev[0]["lat"], admin_ev[0]["lon"])]:
        assert haversine_m(ev["lat"], ev["lon"], lat, lon) > 1.0
    assert ev["uncertainty_m"] >= 150
