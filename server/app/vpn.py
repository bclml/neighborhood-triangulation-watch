"""
WireGuard VPN for nodes and server-to-server links.

WHY
---
Without the VPN, nodes talk to the server over the internet with HTTPS and a
device token. With it, each node gets its own encrypted WireGuard tunnel:
the server can stay off the public web (only one UDP port is exposed), and
a stolen device token alone can't be used from somewhere else, because the
server also checks that a VPN node's requests come from its tunnel address.

HOW IT FITS TOGETHER
--------------------
* This module (inside the `tracker` container) decides *what* the VPN looks
  like: keys, addresses and peers. It writes a standard WireGuard config to
  `DATA_DIR/wireguard/wg0.conf`.
* The small `vpn` sidecar container (folder /vpn, compose profile "vpn")
  shares the tracker's network namespace, watches that file, and applies it
  with `wg-quick` / `wg syncconf`. It writes `wg show` output to
  `DATA_DIR/wireguard/status.txt`, which this module reads to show
  handshakes in the dashboard.
  The split keeps the main server unprivileged: only the sidecar has
  NET_ADMIN.

ADDRESSES
---------
Each server picks a random private /20 on first run, e.g. 10.88.16.0/20,
so two federated servers almost never collide. The server is `.1`; nodes
get addresses from `.16` upward. Nodes can only reach the server: IP
forwarding is off, so nodes can't see each other or the operator's LAN.

ACROSS DIFFERENT ISPs
---------------------
WireGuard is plain UDP over the internet. Nodes dial out (with a 25 s
keep-alive, so home routers keep the path open). The server's UDP port must
be reachable: forward it on the router and use a DNS name if the IP
changes. Servers behind carrier-grade NAT (CGNAT) need a relay VPS or IPv6;
see the wiki page "VPN".

Private keys of nodes are generated here so the browser flasher can burn
them in. They are admin-only and never appear in public data.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import os
import random
import time
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from . import config
from .db import Database

KEEPALIVE_S = 25
FIRST_NODE_HOST = 16          # .1-.15 reserved for the server and future use
SHARE_PREFIX = "ntwvpn1:"     # prefix of the copy/paste string servers exchange


# --------------------------------------------------------------------- keys


def generate_keypair() -> tuple[str, str]:
    """Return (private, public) WireGuard keys, base64 like `wg genkey`."""
    priv = X25519PrivateKey.generate()
    raw_priv = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                  serialization.NoEncryption())
    raw_pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw_priv).decode(), base64.b64encode(raw_pub).decode()


def public_from_private(private_b64: str) -> str:
    priv = X25519PrivateKey.from_private_bytes(base64.b64decode(private_b64))
    raw = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def valid_public_key(key: str) -> bool:
    try:
        return len(base64.b64decode(key, validate=True)) == 32
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ manager


class VPNManager:
    def __init__(self, db: Database, data_dir: Path):
        self.db = db
        self.dir = Path(data_dir) / "wireguard"
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.db.get_setting("vpn_subnet"):
            # Random 10.x.y.0/20 so neighbouring servers don't overlap.
            self.db.set_setting("vpn_subnet", f"10.{random.randint(64, 250)}.{random.randrange(0, 256, 16)}.0/20")
        self._server_private = self._load_server_key()

    # -- identity -------------------------------------------------------------

    def _load_server_key(self) -> str:
        path = self.dir / "server.key"
        if not path.exists():
            priv, _ = generate_keypair()
            path.write_text(priv)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        return path.read_text().strip()

    @property
    def network(self) -> ipaddress.IPv4Network:
        return ipaddress.ip_network(self.db.get_setting("vpn_subnet"))

    @property
    def server_ip(self) -> str:
        return str(self.network.network_address + 1)

    @property
    def server_public_key(self) -> str:
        return public_from_private(self._server_private)

    @property
    def enabled(self) -> bool:
        return bool(self.db.get_setting("vpn_enabled"))

    def endpoint(self) -> str | None:
        host = (self.db.get_setting("vpn_endpoint") or "").strip()
        return f"{host}:{int(self.db.get_setting('vpn_port'))}" if host else None

    # -- nodes ---------------------------------------------------------------

    def node_uses_vpn(self, node: dict) -> bool:
        """Effective VPN state: master switch, then per-node override, then default."""
        if not self.enabled or not node.get("wg_public_key"):
            return False
        if node.get("vpn_enabled") is not None:
            return bool(node["vpn_enabled"])
        return bool(self.db.get_setting("vpn_nodes_default"))

    def allocate_ip(self) -> str:
        used = {r["vpn_ip"] for r in self.db.all("SELECT vpn_ip FROM nodes WHERE vpn_ip IS NOT NULL")}
        net = self.network
        for i in range(FIRST_NODE_HOST, net.num_addresses - 1):
            ip = str(net.network_address + i)
            if ip not in used:
                return ip
        raise RuntimeError("VPN subnet is full")

    def ensure_node_keys(self, node_id: str) -> None:
        """Give a node a keypair and tunnel address if it doesn't have one yet."""
        row = self.db.one("SELECT wg_public_key FROM nodes WHERE id=?", (node_id,))
        if row and row["wg_public_key"]:
            return
        priv, pub = generate_keypair()
        self.db.execute("UPDATE nodes SET wg_private_key=?, wg_public_key=?, vpn_ip=? WHERE id=?",
                        (priv, pub, self.allocate_ip(), node_id))

    def node_client_config(self, node: dict) -> dict:
        """Everything a node needs to bring up its tunnel (admin / flasher only)."""
        return {
            "address": f"{node['vpn_ip']}/32",
            "private_key": node["wg_private_key"],
            "server_public_key": self.server_public_key,
            "endpoint": self.endpoint(),
            "allowed_ips": f"{self.server_ip}/32",      # the node can reach only the server
            "persistent_keepalive": KEEPALIVE_S,
            "server_url": f"http://{self.server_ip}:8000",  # API address inside the tunnel
        }

    def node_client_config_text(self, node: dict) -> str:
        c = self.node_client_config(node)
        return (
            "[Interface]\n"
            f"PrivateKey = {c['private_key']}\nAddress = {c['address']}\n\n"
            "[Peer]\n"
            f"PublicKey = {c['server_public_key']}\nAllowedIPs = {c['allowed_ips']}\n"
            f"Endpoint = {c['endpoint'] or '<set VPN endpoint in Settings>'}\n"
            f"PersistentKeepalive = {c['persistent_keepalive']}\n"
        )

    # -- server-to-server ------------------------------------------------------

    def share_string(self) -> str:
        """Copy/paste string another server's admin needs to add us as a VPN peer."""
        info = {
            "server_id": self.db.get_setting("server_id"),
            "name": self.db.get_setting("server_name"),
            "public_key": self.server_public_key,
            "endpoint": self.endpoint(),
            "tunnel_ip": self.server_ip,
        }
        return SHARE_PREFIX + base64.urlsafe_b64encode(json.dumps(info).encode()).decode()

    @staticmethod
    def parse_share_string(s: str) -> dict:
        s = s.strip()
        if not s.startswith(SHARE_PREFIX):
            raise ValueError("Not a VPN share string (should start with ntwvpn1:)")
        info = json.loads(base64.urlsafe_b64decode(s[len(SHARE_PREFIX):]))
        if not valid_public_key(info.get("public_key", "")):
            raise ValueError("Invalid WireGuard public key")
        ipaddress.ip_address(info["tunnel_ip"])
        return info

    # -- config file for the sidecar -------------------------------------------

    def render(self) -> str:
        if not self.enabled:
            return "# disabled\n"
        lines = [
            "# Generated by the tracker (server/app/vpn.py). Do not edit; changes are overwritten.",
            "[Interface]",
            f"Address = {self.server_ip}/{self.network.prefixlen}",
            f"ListenPort = {int(self.db.get_setting('vpn_port'))}",
            f"PrivateKey = {self._server_private}",
            "",
        ]
        for n in self.db.all("SELECT * FROM nodes WHERE origin='local' AND wg_public_key IS NOT NULL ORDER BY id"):
            if self.node_uses_vpn(n):
                lines += [f"# node {n['id']}", "[Peer]", f"PublicKey = {n['wg_public_key']}",
                          f"AllowedIPs = {n['vpn_ip']}/32", ""]
        for p in self.db.all("SELECT * FROM peers WHERE enabled=1 AND vpn_enabled=1 AND wg_public_key IS NOT NULL"):
            lines += [f"# server {p['name']}", "[Peer]", f"PublicKey = {p['wg_public_key']}",
                      f"AllowedIPs = {p['tunnel_ip']}/32", f"PersistentKeepalive = {KEEPALIVE_S}"]
            if p["wg_endpoint"]:
                lines.append(f"Endpoint = {p['wg_endpoint']}")
            lines.append("")
        return "\n".join(lines)

    def apply(self) -> None:
        """Write wg0.conf atomically; the sidecar picks it up within seconds."""
        path = self.dir / "wg0.conf"
        new = self.render()
        if path.exists() and path.read_text() == new:
            return
        tmp = self.dir / "wg0.conf.part"
        tmp.write_text(new)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(path)

    # -- status --------------------------------------------------------------

    def status(self) -> dict:
        """Parse the sidecar's `wg show wg0 dump` output."""
        path = self.dir / "status.txt"
        out = {"enabled": self.enabled, "sidecar_running": False, "peers": {},
               "server_ip": self.server_ip, "subnet": str(self.network),
               "public_key": self.server_public_key, "endpoint": self.endpoint()}
        if not path.exists():
            return out
        out["sidecar_running"] = time.time() - path.stat().st_mtime < 30
        for i, line in enumerate(path.read_text().splitlines()):
            parts = line.split("\t")
            if i == 0 or len(parts) < 8:
                continue   # first line describes the interface itself
            pub, _psk, endpoint, _allowed, handshake, rx, tx = parts[:7]
            out["peers"][pub] = {"endpoint": None if endpoint == "(none)" else endpoint,
                                 "latest_handshake": int(handshake) or None,
                                 "rx_bytes": int(rx), "tx_bytes": int(tx)}
        return out

    def handshake_age(self, public_key: str | None, status: dict | None = None) -> float | None:
        status = status or self.status()
        p = status["peers"].get(public_key or "")
        if not p or not p["latest_handshake"]:
            return None
        return time.time() - p["latest_handshake"]


__all__ = ["VPNManager", "generate_keypair", "public_from_private", "valid_public_key", "config"]
