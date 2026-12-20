# Node Telemetry Protocol

What a node (or anything pretending to be one) sends to the server. The server's source of truth is `DetectionIn` / `HeartbeatIn` in `server/app/api.py`.

## Detection: `POST /api/detections`

```json
{
  "node_id": "node-ab12",
  "auth_token": "…device token…",
  "lat": 49.19123, "lon": -122.84567,
  "gps_lock": true,
  "pps_synced": true,
  "event_type": "gunshot",
  "confidence": 0.87,
  "peak_db": 92.5,
  "onset_microsecond_timestamp": 1797773123412518
}
```

| Field | Type | Notes |
|---|---|---|
| `node_id`, `auth_token` | string | Issued when the node is registered |
| `lat`, `lon` | float | Current GPS fix. Omit if no fix (the registered address is used). |
| `gps_lock` | bool | Has a valid fix |
| `pps_synced` | bool | Clock disciplined by PPS. Required for TDOA. |
| `event_type` | string | One of the keys in [[Sound Types]] |
| `confidence` | 0–1 | Classifier confidence |
| `peak_db` | float | Peak level (dB SPL, approximate) |
| `onset_microsecond_timestamp` | int | UTC microseconds. Bangs: the onset. Continuous sounds: the start of the 2 s report window. |
| `siren_pattern` | string | Sirens only: `wail`, `yelp`, `hilo`, `unknown` |
| `landmarks` | list | Sirens only: `[{"kind": "peak"|"trough", "t_us": int, "freq_hz": float?}]`, max 64 |

**Continuous sounds** (sirens, vehicles, ambient) send one report every ~2 s while the sound lasts.

### Replies

| Reply | Meaning |
|---|---|
| `200 {"ok": true, "detection_id": 123}` | Stored |
| `200 {"ok": true, "ignored": "type disabled on this server"}` | Admin switched that type off |
| `401` | Unknown node or wrong token |
| `403` | Node is switched to VPN but didn't send through its tunnel |
| `422` | No GPS fix and no registered address, or a malformed message |

## Heartbeat: `POST /api/nodes/heartbeat`

Send every 60 s. It is accepted **with or without** the VPN, so a node can always fetch its tunnel config.

```json
{"node_id": "node-ab12", "auth_token": "…", "lat": 49.19, "lon": -122.84,
 "gps_lock": true, "pps_synced": true, "firmware": "1.0.0",
 "uplink": "relay", "parent_node": "node-9f2a", "hops": 1, "relay_children": 0}
```

The reply carries everything the admin or owner may have changed:

```json
{
  "ok": true,
  "server_time_us": 1797773123000000,
  "enabled_types": ["firework", "gunshot", "siren"],
  "ble": {"name": "EST-AB12", "window_s": 10, "window_mode": "open",
          "master": {"alg": "pbkdf2-sha256", "salt": "…", "iter": 20000, "hash": "…"},
          "default_password": "WPJK2672"},
  "relay": {"enabled": true, "may_relay": false, "mesh_id": "est-3fa9c1", "mesh_key": "…", "max_hops": 3},
  "vpn": {"enabled": true, "address": "10.88.176.16/32", "private_key": "…",
          "server_public_key": "…", "endpoint": "sirens.example.org:51820",
          "allowed_ips": "10.88.176.1/32", "persistent_keepalive": 25,
          "server_url": "http://10.88.176.1:8000"}
}
```

| Reply block | Firmware must |
|---|---|
| `enabled_types` | Classify and report only these (the server's list narrowed by the owner's choice) |
| `ble` | Apply the pairing-window rules. Accept the master password by PBKDF2-checking it against `master`. |
| `relay` | Join the hidden mesh `mesh_id` with `mesh_key`. Act as a parent only if `may_relay`. |
| `vpn` | Bring up WireGuard and use `server_url` for detections. With `enabled: false`, use the normal URL. |

## OTA: `GET /api/firmware/latest?current=1.0.0`

Check every 24 h.

```json
{"update": true, "version": "1.1.0", "sha256": "…", "url": "/api/firmware/download/firmware-1.1.0.bin"}
```

The node must verify the SHA-256 before flashing. See [[Automatic Updates]].

## Privacy rule

**Never** add audio, spectrograms or anything that could reconstruct audio to these messages.
