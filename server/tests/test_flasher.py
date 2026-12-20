"""Browser flasher support: the Flash tab's defaults, the flash bundle, and factory images from releases."""
import asyncio
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import create_app
from app.updater import Updater


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    with TestClient(create_app(data_dir=tmp_path, start_background=False)) as c:
        yield c


def admin(client):
    r = client.post("/api/admin/setup", json={"password": "correct horse battery", "accept_terms": True})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_flash_redirects_to_admin_tab(client):
    r = client.get("/flash", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/admin?tab=flash"


def test_flasher_info_warns_about_localhost(client):
    h = admin(client)
    assert client.get("/api/admin/flasher").status_code == 401
    info = client.get("/api/admin/flasher", headers=h).json()
    # TestClient talks to http://testserver: fine. A browser on the server itself would see localhost.
    assert info["server_url"] == "http://testserver" and info["server_url_problem"] is None
    assert info["firmware"] is None
    info = client.get("/api/admin/flasher", headers={**h, "host": "localhost:8000"}).json()
    assert "localhost" in info["server_url_problem"]


def test_flash_bundle_server_url_override(client):
    h = admin(client)
    kit = client.post("/api/admin/kits", json={"count": 1, "name_prefix": "K"}, headers=h).json()["kits"][0]
    url = f"/api/admin/nodes/{kit['id']}/flash-bundle"

    # Loopback addresses are refused: the node would talk to itself.
    for bad in ("http://localhost:8000", "http://127.0.0.1:8000", "ftp://x.org"):
        assert client.post(url, json={"server_url": bad}, headers=h).status_code == 422

    b = client.post(url, json={"server_url": "http://192.168.1.50:8000/"}, headers=h).json()
    assert b["server_url"] == "http://192.168.1.50:8000"
    assert json.loads(b["sticker"]["qr_text"])["server"] == "http://192.168.1.50:8000"
    assert {"auth_token", "enabled_types", "ble", "relay", "vpn"} <= set(b)
    # The token was rotated: the kit's original token no longer works, the bundle's does.
    hb = {"node_id": kit["id"]}
    assert client.post("/api/nodes/heartbeat", json={**hb, "auth_token": kit["token"]}).status_code == 401
    assert client.post("/api/nodes/heartbeat", json={**hb, "auth_token": b["auth_token"]}).status_code == 200
    # No body still works (old callers).
    assert client.post(url, headers=h).status_code == 200


class _Resp:
    def __init__(self, data: bytes):
        self.content, self.text = data, data.decode("latin-1")


class _FakeGitHub:
    def __init__(self, files: dict[str, bytes]):
        self.files = files

    async def get(self, url):
        return _Resp(self.files[url])


def test_updater_publishes_factory_image(tmp_path, monkeypatch, client):
    app_bin, factory_bin = b"\xe9app" * 100, b"\xe9factory" * 100
    files = {
        "firmware-1.2.0.bin": app_bin,
        "firmware-1.2.0.bin.sha256": hashlib.sha256(app_bin).hexdigest().encode(),
        "firmware-1.2.0-factory.bin": factory_bin,
        "firmware-1.2.0-factory.bin.sha256": hashlib.sha256(factory_bin).hexdigest().encode() + b"  x.bin\n",
    }
    release = {"assets": [{"name": n, "browser_download_url": n} for n in files]}
    up = Updater(client.app.state.ctx.db)
    asyncio.run(up._sync_firmware(_FakeGitHub(files), release))

    m = json.loads((tmp_path / "firmware" / "manifest.json").read_text())
    assert m["version"] == "1.2.0" and m["file"] == "firmware-1.2.0.bin"   # OTA never picks the factory image
    assert m["factory"] == "firmware-1.2.0-factory.bin"

    h = admin(client)
    fw = client.get("/api/admin/flasher", headers=h).json()["firmware"]
    assert fw["version"] == "1.2.0" and fw["sha256"] == hashlib.sha256(factory_bin).hexdigest()
    assert client.get(fw["url"]).content == factory_bin
    # Nodes' OTA check still offers the app image.
    assert client.get("/api/firmware/latest?current=1.0.0").json()["url"].endswith("firmware-1.2.0.bin")


def test_updater_skips_factory_with_bad_checksum(tmp_path, client):
    app_bin = b"\xe9app" * 10
    files = {
        "firmware-1.3.0.bin": app_bin,
        "firmware-1.3.0.bin.sha256": hashlib.sha256(app_bin).hexdigest().encode(),
        "firmware-1.3.0-factory.bin": b"tampered",
        "firmware-1.3.0-factory.bin.sha256": b"0" * 64,
    }
    up = Updater(client.app.state.ctx.db)
    asyncio.run(up._sync_firmware(_FakeGitHub(files), {"assets": [{"name": n, "browser_download_url": n} for n in files]}))
    m = json.loads((tmp_path / "firmware" / "manifest.json").read_text())
    assert m["version"] == "1.3.0" and "factory" not in m
    assert not (tmp_path / "firmware" / "firmware-1.3.0-factory.bin").exists()
