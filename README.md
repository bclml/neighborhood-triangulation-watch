# Neighborhood Triangulation Watch

**A self-hosted, open-source network that triangulates neighbourhood sounds.** Cheap ESP32-S3 sensor nodes listen for emergency sirens, fireworks and gunshots, *without ever recording audio*. A small server on a PC or Raspberry Pi locates each sound with GPS-timed triangulation (TDOA) and shows it live on a map, a web dashboard and an Android app. Neighbouring servers can connect to each other to cover a whole area.

![How it works: sensors hear a bang, GPS-timed arrival times locate it, a siren is tracked along the street. Sensors send only numbers, never audio.](docs/wiki/images/overview.png)

> ⚠️ **Not an emergency service.** In an emergency, call 911. Detections can be wrong. See [TERMS_OF_USE.md](TERMS_OF_USE.md).

📖 **Full documentation lives in the [project Wiki](../../wiki)**.

```mermaid
flowchart LR
    subgraph Nodes["ESP32-S3 sensor nodes"]
        M[INMP441 mic] --> A["Edge detection in RAM<br/>(siren + 50 ms impulse)"]
        G[NEO-6M GPS + PPS] --> A
    end
    A -- "JSON: type, dB, µs timestamp<br/>(never audio)" --> S
    subgraph S["Neighbourhood server (Docker)"]
        I[Ingest] --> C[Group 1.5 km / 4.5 s] --> L["Locate<br/>TDOA + RANSAC · siren landmarks · heatmap"]
        L --> DB[(SQLite)]
        L --> WS[WebSocket]
    end
    WS --> D[Web dashboard / PWA]
    WS --> P[Android app]
    S <-- "federation<br/>(detections only)" --> S2[Neighbouring server]
```

## 2-minute quick start (no hardware needed)

```bash
git clone https://github.com/your-org/neighborhood-triangulation-watch.git
cd neighborhood-triangulation-watch
docker compose up -d
```

1. Open **http://localhost:8000/admin**, read and accept the Terms of Use, and choose an admin password.
2. Pan the map to your neighbourhood (or click a spot).
3. In the **Simulator** tab pick *Siren*, *Fireworks* or *Gunshot* and press **Start**.

Virtual GPS-synced nodes appear, the sound is located live, and a table shows each method's real error against the simulated ground truth (yellow ✕).

Developing without Docker:

```bash
cd server && pip install -r requirements-dev.txt && uvicorn app.main:app --reload   # API on :8000
cd server/frontend && npm install && npm run dev                                    # dashboard on :5173
cd server && pytest -q                                                              # tests
```

## Repository layout

| Folder | What's inside | Status |
|---|---|---|
| `server/` | FastAPI backend, TDOA engine, federation, simulator, auto-updater | ✅ Phase 1 |
| `server/frontend/` | React + TypeScript + Tailwind + Leaflet dashboard (PWA) | ✅ Phase 1 |
| `vpn/` | WireGuard sidecar container (compose profile `vpn`) | ✅ Phase 1 |
| `server/frontend/src/admin/flasher/` | Browser flasher: the admin console's **Flash** tab (`/flash`) | ✅ Phase 2 |
| `firmware/` | ESP-IDF 5.5 ESP32-S3 firmware (PlatformIO) | ✅ Phase 2 (relay mesh + WireGuard pending) |
| `android-app/` | Kotlin + Jetpack Compose companion app | Phase 3 |
| `hardware-guides/` | Print-ready wiring and assembly guides | Phase 3 |
| `calibration-samples/` | Schema for community calibration submissions | Phase 3 |
| `docs/wiki/` | Source of the GitHub Wiki | ✅ |

## Neighbour kits, relay mesh and VPN

- **Hand nodes to neighbours:** print QR stickers, and neighbours set their own Wi-Fi from the app over Bluetooth. Their Wi-Fi password never reaches the server. Owners choose which sounds their node reports. See [Neighbour Node Setup](../../wiki/Neighbour-Node-Setup).
- **Relay mesh:** nodes can extend Wi-Fi for other nodes, with the owner's consent. See [Relay Mesh](../../wiki/Relay-Mesh).
- **WireGuard VPN:** optional encrypted tunnels for every node and between servers, across any ISPs. See [VPN](../../wiki/VPN).

## Automatic updates

- **Server + dashboard:** the `watchtower` service in `docker-compose.yml` installs new images nightly.
- **Node firmware:** the server downloads verified releases and nodes update over the air every 24 h.
- **Android app:** checks GitHub Releases on launch.

Each can be switched off. See [Automatic Updates](../../wiki/Automatic-Updates).

## Licence

[MIT](LICENSE): free to use, copy, modify and share. Running a server also means accepting the [Terms of Use](TERMS_OF_USE.md).
