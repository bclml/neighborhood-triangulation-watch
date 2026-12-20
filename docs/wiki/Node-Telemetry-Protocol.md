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
| `422` | No GPS fix and no registered address, or a malformed message |

## Heartbeat: `POST /api/nodes/heartbeat`

Send every 60 s.

```json
{"node_id": "node-ab12", "auth_token": "…", "lat": 49.19, "lon": -122.84,
 "gps_lock": true, "pps_synced": true, "firmware": "1.0.0"}
```

The reply tells the node which types to classify:

```json
{"ok": true, "server_time_us": 1797773123000000, "enabled_types": ["backfire", "firework", "gunshot", "siren", "..."]}
```

## OTA: `GET /api/firmware/latest?current=1.0.0`

Check every 24 h.

```json
{"update": true, "version": "1.1.0", "sha256": "…", "url": "/api/firmware/download/firmware-1.1.0.bin"}
```

The node must verify the SHA-256 before flashing. See [[Automatic Updates]].

## Privacy rule

**Never** add audio, spectrograms or anything that could reconstruct audio to these messages.
