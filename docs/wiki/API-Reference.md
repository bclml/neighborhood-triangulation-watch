# API Reference

Interactive docs are built in: **`http://<server>:8000/docs`** (Swagger UI) and `/redoc`.

## Auth

| Caller | How |
|---|---|
| Public viewer | Nothing, if the map is public. Otherwise `?key=<guest key>`. |
| Admin | `Authorization: Bearer <session token>` from `/api/admin/login` |
| Node | `node_id` + `auth_token` in the body (plus its tunnel address when on VPN) |
| Node owner (app) | `X-Owner-Token` header, from `/api/owner/claim` |
| Federated server | `X-Federation-Key` header |

## Public

| Method | Path | Returns |
|---|---|---|
| GET | `/api/public/info` | Server name, setup state, privacy radius, version |
| GET | `/api/public/catalog` | All sound types |
| GET | `/api/public/terms` | Terms of Use (markdown) |
| GET | `/api/public/nodes` | Nodes with **fuzzed** positions |
| GET | `/api/public/events?since=` | Last hour of events (public view) |
| WS | `/ws/live?key=` | Live `event` messages |

## Nodes

| Method | Path |
|---|---|
| POST | `/api/detections` |
| POST | `/api/nodes/heartbeat` |
| GET | `/api/firmware/latest?current=` |
| GET | `/api/firmware/download/{file}` |

See [[Node Telemetry Protocol]].

## Federation

| Method | Path |
|---|---|
| POST | `/api/federation/ingest` |

See [[Federation]].

## Admin

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/admin/setup` | First run: `{password, accept_terms: true}` |
| POST | `/api/admin/login` / `logout` | Sessions |
| GET/PUT | `/api/admin/settings` | All runtime settings |
| GET/POST | `/api/admin/nodes` | List / register (returns the token once) |
| POST | `/api/admin/nodes/{id}/rotate-token` | New device token |
| DELETE | `/api/admin/nodes/{id}` | Remove a node |
| GET | `/api/admin/events` | Full event data incl. node ids |
| GET | `/api/admin/pairing` | QR payload for the app |
| POST | `/api/admin/guest-key/rotate` | New guest key |
| GET/POST | `/api/admin/federation/peers` | List / add peers |
| PATCH/DELETE | `/api/admin/federation/peers/{id}` | Edit / remove |
| POST | `/api/admin/simulator/start` / `stop` | Run the [[Simulator]] |
| GET | `/api/admin/simulator/status` | Progress and error table |
| DELETE | `/api/admin/simulator/nodes` | Remove virtual nodes |
| GET | `/api/admin/updates` | Update status |
| POST | `/api/admin/updates/check` | Check now |

## Neighbour kits, relay and VPN (admin)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/admin/kits` | `{count, name_prefix}` → nodes + tokens (once) + stickers |
| GET | `/api/admin/stickers?ids=` | Sticker QR data |
| PATCH | `/api/admin/nodes/{id}` | Name, `vpn_enabled`, `relay_admin`, clear overrides |
| POST | `/api/admin/nodes/{id}/release` | Remove the owner |
| POST | `/api/admin/nodes/{id}/rotate-codes` | New sticker + claim code |
| GET | `/api/admin/flasher` | Flash tab defaults: `server_url` for nodes, `server_url_problem` (e.g. localhost), published factory `firmware` |
| POST | `/api/admin/nodes/{id}/flash-bundle` | Optional `{server_url}`. Everything the flasher writes (rotates the token). Loopback URLs → 422 |
| GET | `/api/admin/nodes/{id}/vpn-config` | WireGuard config text |
| GET | `/api/admin/vpn` | Tunnel status and share string |
| GET | `/api/admin/relay` | Relay links for the map |

## Owner (Android app)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/owner/claim` | `{node_id, claim_code, label?}` → `owner_token` |
| GET | `/api/owner/nodes/{id}` | Status of my node |
| PATCH | `/api/owner/nodes/{id}` | `label`, `my_types`, `reset_types`, `relay_opt_in` |
| POST | `/api/owner/nodes/{id}/release` | Give it back |

## Event object

```json
{
  "id": "evt-3f9a1c2b7d10",
  "kind": "impulse | siren | vehicle | ambient",
  "event_type": "gunshot",
  "mode": "tdoa | landmark_tdoa | loudness | heatmap",
  "lat": 49.19, "lon": -122.85, "uncertainty_m": 2.1,
  "confidence": 0.71, "node_count": 9, "synced_count": 9,
  "t_us": 1797773123412518, "created": 1797773128.1,
  "heat": [{"lat": 49.19, "lon": -122.85, "radius_m": 210}],
  "track_id": "trk-1a2b3c4d", "heading_deg": 41, "speed_kmh": 96,
  "trail": [[49.19, -122.85]], "tags": ["fast_vehicle", "street_racing"],
  "methods": {"landmark_tdoa": {"lat": 49.19, "lon": -122.85, "uncertainty_m": 3.0}, "loudness": {"lat": 49.19, "lon": -122.85, "uncertainty_m": 45.0}}
}
```

Admin-only fields: `node_ids`, `tdoa` (rms, hdop, inliers, outliers) and exact `heat` centres.
