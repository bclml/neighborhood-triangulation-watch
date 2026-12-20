"""
Neighbour node kits: Bluetooth setup, owner controls, and the relay mesh.

THE STORY THIS SUPPORTS
-----------------------
1. The *operator* (whoever runs the server) creates a batch of "kits" in the
   admin console, flashes each ESP32 with the browser flasher, and prints a
   QR **sticker** for each one.
2. They hand a node to a *neighbour* (the node's **owner**).
3. The neighbour plugs it in and scans the sticker with the Android app.
   The app connects over **Bluetooth (BLE)** and sends their home Wi-Fi name
   and password **directly to the node**. The Wi-Fi password never reaches
   the server.
4. The app then **claims** the node on the server with the sticker's claim
   code and receives an *owner token*. With it the owner can see the node's
   status, choose which sound types their node reports, let other nodes
   relay through it, and give the node back.

BLUETOOTH ACCESS RULES (enforced by the firmware, configured here)
------------------------------------------------------------------
* For `ble_window_s` seconds after power-on (default 10) there is a pairing
  window. In "open" mode no password is needed; in "master" mode the
  operator's master password is needed.
  `ble_window_policy`: "every_boot" opens the window on every power-on;
  "unclaimed_only" opens it only while the node has no owner.
* Outside the window the node accepts its current Bluetooth password. That
  is the sticker code until the owner changes it in the app. The new
  password stays on the node; the server never learns it.
* The operator's master password works at any time (recovery). The server
  stores only a salted PBKDF2 hash of it, and that hash is what nodes get.

RELAY MESH
----------
A node with good Wi-Fi can extend coverage for nodes that are out of range
of any home network (ESP-Mesh-Lite in the firmware). The mesh is hidden and
uses a server-wide key that only this server's nodes receive, so phones and
laptops can't use a neighbour's internet. A node relays only if the admin
allows it AND its owner opted in.

Device tokens, Bluetooth codes, claim codes and VPN keys are admin-only and
never appear in public data.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time

from . import auth, catalog
from .db import Database

# No 0/O/1/I/L: stickers get read by humans.
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
PBKDF2_ITER = 20_000   # light enough for an ESP32 to verify in well under a second


def human_code(n: int) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(n))


def hash_master_password(password: str) -> dict:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITER)
    return {"alg": "pbkdf2-sha256", "salt": salt.hex(), "iter": PBKDF2_ITER, "hash": dk.hex()}


class KitService:
    def __init__(self, db: Database, engine, vpn):
        self.db = db
        self.engine = engine
        self.vpn = vpn
        if not db.get_setting("relay_mesh_id"):
            db.set_setting("relay_mesh_id", "est-" + secrets.token_hex(3))
            db.set_setting("relay_mesh_key", secrets.token_urlsafe(18))

    # ------------------------------------------------------------- creation

    def create_kits(self, count: int, name_prefix: str) -> list[dict]:
        """Register `count` nodes ready to hand out. Device tokens are returned ONCE."""
        out = []
        for i in range(count):
            node_id = "node-" + secrets.token_hex(2) + secrets.choice("abcdefghjk")
            token = auth.new_token()
            ble_name = "EST-" + node_id[5:].upper()
            self.db.execute(
                "INSERT INTO nodes(id, name, token_hash, ble_name, ble_pop, claim_code, created) "
                "VALUES(?,?,?,?,?,?,?)",
                (node_id, f"{name_prefix} {i + 1}".strip(), auth.sha256(token), ble_name,
                 human_code(8), human_code(10), time.time()),
            )
            self.vpn.ensure_node_keys(node_id)
            out.append({"id": node_id, "token": token, "ble_name": ble_name})
        self.vpn.apply()
        return out

    def ensure_kit_fields(self, node_id: str) -> None:
        """Older/manual nodes get Bluetooth + claim codes on demand."""
        n = self.db.one("SELECT ble_name, ble_pop, claim_code FROM nodes WHERE id=?", (node_id,))
        if n and not n["ble_pop"]:
            self.db.execute("UPDATE nodes SET ble_name=?, ble_pop=?, claim_code=? WHERE id=?",
                            ("EST-" + node_id[5:].upper(), human_code(8), human_code(10), node_id))
        self.vpn.ensure_node_keys(node_id)

    # -------------------------------------------------------------- sticker

    def sticker(self, node: dict, server_url: str) -> dict:
        """QR sticker payload.

        The keys ver/name/pop/transport follow Espressif's provisioning QR
        format, so the official "ESP BLE Provisioning" app can also set up
        Wi-Fi in a pinch. Our app also reads node/server/claim to claim it.
        """
        payload = {
            "ver": "v1", "name": node["ble_name"], "pop": node["ble_pop"], "transport": "ble",
            "node": node["id"], "server": server_url, "claim": node["claim_code"],
        }
        return {"node_id": node["id"], "label": node["name"], "ble_name": node["ble_name"],
                "code": node["ble_pop"], "payload": payload,
                "qr_text": json.dumps(payload, separators=(",", ":"))}

    def rotate_codes(self, node_id: str) -> None:
        """New sticker code + claim code (reprint the sticker afterwards)."""
        self.db.execute("UPDATE nodes SET ble_pop=?, claim_code=? WHERE id=?",
                        (human_code(8), human_code(10), node_id))

    # ------------------------------------------------------- node settings

    def effective_types(self, node: dict) -> list[str]:
        """Server-enabled types, narrowed by the owner's choice (if any)."""
        server = self.engine.enabled_types()
        if node.get("owner_types"):
            return sorted(server & set(json.loads(node["owner_types"])))
        return sorted(server)

    def relay_allowed(self, node: dict) -> bool:
        if not self.db.get_setting("relay_enabled"):
            return False
        admin_ok = bool(self.db.get_setting("relay_default")) if node.get("relay_admin") is None else bool(node["relay_admin"])
        return admin_ok and bool(node.get("relay_owner"))

    def ble_config(self, node: dict) -> dict:
        claimed = bool(node.get("owner_token_hash"))
        policy = self.db.get_setting("ble_window_policy")
        window = int(self.db.get_setting("ble_window_s"))
        if policy == "unclaimed_only" and claimed:
            # Window still opens, but only the master or owner password works.
            mode = "master"
        else:
            mode = self.db.get_setting("ble_window_mode")
        return {
            "name": node.get("ble_name"),
            "window_s": window,
            "window_mode": mode,                  # "open" or "master"
            "master": self.db.get_setting("ble_master"),   # PBKDF2 hash or None
            "default_password": node.get("ble_pop"),       # used until the owner sets one
        }

    def relay_config(self, node: dict) -> dict:
        return {
            "enabled": bool(self.db.get_setting("relay_enabled")),
            "may_relay": self.relay_allowed(node),     # act as a parent for other nodes
            "mesh_id": self.db.get_setting("relay_mesh_id"),
            "mesh_key": self.db.get_setting("relay_mesh_key"),
            "max_hops": int(self.db.get_setting("relay_max_hops")),
        }

    def node_runtime_config(self, node: dict) -> dict:
        """Sent in every heartbeat reply so admin/owner changes reach the node."""
        cfg = {
            "enabled_types": self.effective_types(node),
            "ble": self.ble_config(node),
            "relay": self.relay_config(node),
            "vpn": {"enabled": self.vpn.node_uses_vpn(node)},
        }
        if cfg["vpn"]["enabled"]:
            cfg["vpn"].update(self.vpn.node_client_config(node))
        return cfg

    def flash_bundle(self, node_id: str, server_url: str) -> dict:
        """Everything the browser flasher writes to a node (Phase 2).

        Rotates the device token, so call it only right before flashing.
        """
        self.ensure_kit_fields(node_id)
        token = auth.new_token()
        self.db.execute("UPDATE nodes SET token_hash=? WHERE id=?", (auth.sha256(token), node_id))
        node = self.db.one("SELECT * FROM nodes WHERE id=?", (node_id,))
        return {"node_id": node_id, "auth_token": token, "server_url": server_url,
                **self.node_runtime_config(node), "sticker": self.sticker(node, server_url)}

    # ---------------------------------------------------------------- owner

    def claim(self, node_id: str, claim_code: str, label: str | None) -> str:
        node = self.db.one("SELECT * FROM nodes WHERE id=? AND origin='local'", (node_id,))
        if not node or not node["claim_code"] or not secrets.compare_digest(node["claim_code"], claim_code.upper()):
            raise PermissionError("Unknown node or wrong claim code")
        if node["owner_token_hash"]:
            raise FileExistsError("This node already has an owner. Ask them to give it back, or ask the operator.")
        token = auth.new_token()
        self.db.execute(
            "UPDATE nodes SET owner_token_hash=?, owner_claimed=?, owner_label=?, owner_types=NULL, relay_owner=0 "
            "WHERE id=?", (auth.sha256(token), time.time(), (label or "")[:40] or None, node_id))
        return token

    def owner_node(self, node_id: str, owner_token: str | None) -> dict:
        node = self.db.one("SELECT * FROM nodes WHERE id=?", (node_id,))
        if not node or not owner_token or not node["owner_token_hash"] or \
                not secrets.compare_digest(node["owner_token_hash"], auth.sha256(owner_token)):
            raise PermissionError("Not the owner of this node")
        return node

    def owner_status(self, node: dict) -> dict:
        since = time.time() - 6 * 3600
        counts = {r["event_type"]: r["n"] for r in self.db.all(
            "SELECT event_type, COUNT(*) AS n FROM detections WHERE node_id=? AND received>=? GROUP BY event_type",
            (node["id"], since))}
        last = self.db.one("SELECT MAX(received) AS t FROM detections WHERE node_id=?", (node["id"],))
        online = bool(node["last_seen"] and time.time() - node["last_seen"] < 180)
        return {
            "node_id": node["id"],
            "label": node["owner_label"],
            "online": online,
            "last_seen": node["last_seen"],
            "gps_lock": bool(node["gps_lock"]),
            "pps_synced": bool(node["pps_synced"]),
            "firmware": node["firmware"],
            # The owner may see their own node's exact position.
            "lat": node["lat"] if node["lat"] is not None else node["fallback_lat"],
            "lon": node["lon"] if node["lon"] is not None else node["fallback_lon"],
            "last_detection": last["t"] if last else None,
            "detections_6h": counts,
            "server_enabled_types": sorted(self.engine.enabled_types()),
            "my_types": json.loads(node["owner_types"]) if node["owner_types"] else None,
            "effective_types": self.effective_types(node),
            "uplink": node["uplink"], "hops": node["hops"], "parent_node": node["parent_node"],
            "relay_opt_in": bool(node["relay_owner"]),
            "relay_allowed_by_admin": bool(self.db.get_setting("relay_enabled")) and (
                bool(self.db.get_setting("relay_default")) if node["relay_admin"] is None else bool(node["relay_admin"])),
            "relay_children": node["relay_children"] or 0,
            "vpn": self.vpn.node_uses_vpn(node),
        }

    def owner_update(self, node: dict, label: str | None = None, types: list[str] | None = None,
                     relay_opt_in: bool | None = None, reset_types: bool = False) -> None:
        if types is not None:
            unknown = set(types) - set(catalog.CATALOG)
            if unknown:
                raise ValueError(f"Unknown sound types: {sorted(unknown)}")
            self.db.execute("UPDATE nodes SET owner_types=? WHERE id=?", (json.dumps(sorted(set(types))), node["id"]))
        if reset_types:
            self.db.execute("UPDATE nodes SET owner_types=NULL WHERE id=?", (node["id"],))
        if label is not None:
            self.db.execute("UPDATE nodes SET owner_label=? WHERE id=?", (label[:40] or None, node["id"]))
        if relay_opt_in is not None:
            self.db.execute("UPDATE nodes SET relay_owner=? WHERE id=?", (int(relay_opt_in), node["id"]))

    def release(self, node_id: str) -> None:
        """Owner gives the node back (or the operator forces it)."""
        self.db.execute(
            "UPDATE nodes SET owner_token_hash=NULL, owner_claimed=NULL, owner_label=NULL, owner_types=NULL, "
            "relay_owner=0 WHERE id=?", (node_id,))
