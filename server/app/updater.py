"""
Automatic updates.

WHAT GETS UPDATED, AND HOW
--------------------------
* **Server + dashboard**: shipped as one Docker image on GitHub Container
  Registry. The optional `watchtower` service in docker-compose.yml pulls
  new images nightly and restarts the container. This module only *checks*
  GitHub Releases so the dashboard can show "update available" (and works
  for hosts who prefer updating by hand).
* **ESP32 firmware**: this module downloads the newest `firmware-*.bin`
  release asset once a day, verifies its SHA-256 against the `.sha256`
  asset published by CI, and writes `DATA_DIR/firmware/manifest.json`.
  Nodes poll `/api/firmware/latest` every 24 h and update from *this
  server*, so nodes never need general internet access.
* **Android app**: the app checks GitHub Releases itself (Phase 3).

SAFETY
------
* Every part can be switched off in Settings (`auto_update_firmware`,
  `update_check`), and a "beta" channel opts into pre-releases.
* A firmware binary is published to nodes ONLY if its SHA-256 matches the
  checksum file from the same release. A failed or partial download never
  replaces the current firmware.
* The repository is set with the UPDATE_REPO environment variable
  ("owner/name"). Forks should point it at their own releases.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time

import httpx

from . import config
from .db import Database

log = logging.getLogger(__name__)

UPDATE_REPO = os.environ.get("UPDATE_REPO", "")          # e.g. "your-org/neighborhood-triangulation-watch"
SERVER_VERSION = os.environ.get("APP_VERSION", "0.1.0-dev")
CHECK_EVERY_S = 24 * 3600
# OTA app image, e.g. firmware-1.2.0.bin (never the -factory image).
FIRMWARE_ASSET = re.compile(r"^firmware-(?P<ver>[\w.\-]+?)(?<!-factory)\.bin$")
# Full image for the browser flasher (bootloader + partition table + app).
FACTORY_ASSET = "firmware-{ver}-factory.bin"


def _version_key(v: str) -> tuple:
    """Sort key for versions like '1.2.10' or 'v1.3.0-beta.2'. Pre-releases sort lower."""
    v = v.lstrip("v")
    main, _, pre = v.partition("-")
    nums = tuple(int(x) if x.isdigit() else 0 for x in main.split("."))
    return nums + ((1,) if not pre else (0, pre))


class Updater:
    def __init__(self, db: Database):
        self.db = db
        self.status: dict = {"server_version": SERVER_VERSION, "repo": UPDATE_REPO or None,
                             "last_check": None, "latest": None, "server_update": False,
                             "firmware_version": self._current_firmware(), "error": None}

    def _current_firmware(self) -> str | None:
        mf = config.DATA_DIR / "firmware" / "manifest.json"
        if mf.exists():
            try:
                return json.loads(mf.read_text())["version"]
            except Exception:  # noqa: BLE001
                return None
        return None

    async def run(self) -> None:
        await asyncio.sleep(30)   # let the server finish starting
        while True:
            if self.db.get_setting("update_check", True) and UPDATE_REPO:
                await self.check()
            await asyncio.sleep(CHECK_EVERY_S)

    async def check(self) -> dict:
        beta = self.db.get_setting("update_channel", "stable") == "beta"
        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
                r = await client.get(f"https://api.github.com/repos/{UPDATE_REPO}/releases?per_page=20",
                                     headers={"Accept": "application/vnd.github+json"})
                r.raise_for_status()
                releases = [x for x in r.json() if not x.get("draft") and (beta or not x.get("prerelease"))]
                if not releases:
                    raise RuntimeError("no releases found")
                latest = max(releases, key=lambda x: _version_key(x["tag_name"]))
                self.status.update(
                    last_check=time.time(), error=None, latest=latest["tag_name"],
                    latest_url=latest.get("html_url"),
                    server_update=_version_key(latest["tag_name"]) > _version_key(SERVER_VERSION),
                )
                if self.db.get_setting("auto_update_firmware", True):
                    await self._sync_firmware(client, latest)
        except Exception as e:  # noqa: BLE001
            self.status.update(last_check=time.time(), error=str(e)[:200])
            log.warning("update check failed: %s", e)
        return self.status

    async def _sync_firmware(self, client: httpx.AsyncClient, release: dict) -> None:
        assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
        bins = [(m.group("ver"), n) for n in assets if (m := FIRMWARE_ASSET.match(n))]
        if not bins:
            return
        ver, name = max(bins, key=lambda b: _version_key(b[0]))
        if ver == self._current_firmware():
            return
        folder = config.DATA_DIR / "firmware"
        folder.mkdir(parents=True, exist_ok=True)
        actual = await self._fetch_verified(client, assets, name, folder)
        if not actual:
            return
        manifest = {"version": ver, "file": name, "sha256": actual}
        # The factory image is optional: without it OTA still works, only the Flash tab needs a local file.
        factory = FACTORY_ASSET.format(ver=ver)
        if factory in assets and (fsha := await self._fetch_verified(client, assets, factory, folder)):
            manifest.update(factory=factory, factory_sha256=fsha)
        mtmp = folder / "manifest.json.part"
        mtmp.write_text(json.dumps(manifest))
        mtmp.replace(folder / "manifest.json")
        self.status["firmware_version"] = ver
        log.info("published firmware %s to nodes", ver)

    @staticmethod
    async def _fetch_verified(client: httpx.AsyncClient, assets: dict, name: str, folder) -> str | None:
        """Download one release asset, check it against its .sha256 file, store it atomically."""
        sha_name = name + ".sha256"
        if sha_name not in assets:
            log.warning("firmware %s has no checksum file; not publishing", name)
            return None
        expected = (await client.get(assets[sha_name])).text.split()[0].lower()
        blob = (await client.get(assets[name])).content
        actual = hashlib.sha256(blob).hexdigest()
        if actual != expected:
            log.error("firmware %s checksum mismatch; NOT publishing", name)
            return None
        tmp = folder / (name + ".part")
        tmp.write_bytes(blob)
        tmp.replace(folder / name)                     # atomic: nodes never see a half file
        return actual
