"""
WebSocket live stream hub.

NOTE FOR CONTRIBUTORS
---------------------
Two audiences connect to `/ws/live`:

* **viewers** (public map, Android app with guest key) get the *public view*
  of every message: fuzzed node positions and no node ids.
* **admins** get the full view, including exact node positions, per-node
  inlier/outlier info and simulator ground truth.

Producers call `broadcast(public_msg, admin_msg)`. Pass `public_msg=None`
for admin-only messages (e.g. simulator truth). Every message is a JSON
object with a `type` field: "event", "nodes", "sim_truth", "sim_status".
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket

log = logging.getLogger(__name__)


class LiveHub:
    def __init__(self) -> None:
        self.viewers: set[WebSocket] = set()
        self.admins: set[WebSocket] = set()

    def add(self, ws: WebSocket, admin: bool) -> None:
        (self.admins if admin else self.viewers).add(ws)

    def remove(self, ws: WebSocket) -> None:
        self.viewers.discard(ws)
        self.admins.discard(ws)

    async def broadcast(self, public_msg: dict | None, admin_msg: dict | None = None) -> None:
        admin_msg = admin_msg if admin_msg is not None else public_msg
        jobs = []
        if public_msg is not None:
            text = json.dumps(public_msg)
            jobs += [self._send(ws, text) for ws in list(self.viewers)]
        if admin_msg is not None:
            text = json.dumps(admin_msg)
            jobs += [self._send(ws, text) for ws in list(self.admins)]
        if jobs:
            await asyncio.gather(*jobs)

    async def _send(self, ws: WebSocket, text: str) -> None:
        try:
            await asyncio.wait_for(ws.send_text(text), timeout=5)
        except Exception:  # noqa: BLE001 - client went away; drop it
            self.remove(ws)
