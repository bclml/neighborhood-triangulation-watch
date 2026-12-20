# Architecture

## The big picture

```mermaid
flowchart LR
    subgraph N["Sensor node (ESP32-S3)"]
        MIC[INMP441 mic] -->|I2S audio, RAM only| DET["Detectors<br/>siren 2 s window<br/>impulse 50 ms window<br/>vehicle / ambient"]
        GPS[NEO-6M GPS] -->|NMEA position| DET
        PPS[GPS PPS pulse] -->|GPIO 7 interrupt| CLK[µs UTC clock]
        CLK --> DET
    end
    DET -->|"HTTPS JSON<br/>type, confidence, dB,<br/>onset µs, position"| ING

    subgraph S["Neighbourhood server (Docker)"]
        ING[Ingest + auth] --> GRP["Grouper<br/>1.5 km / 4.5 s"]
        GRP --> SOLVE{"Solver<br/>by sound kind"}
        SOLVE -->|impulse| TDOA[TDOA + RANSAC]
        SOLVE -->|siren| SIR[Pitch landmarks + loudness]
        SOLVE -->|vehicle| VEH[Loudness + tracker]
        SOLVE -->|ambient| AMB[Loudness / heatmap]
        TDOA & SIR & VEH & AMB --> EV[(Events in SQLite)]
        EV --> PV["Public view<br/>(fuzz + filter)"]
        EV --> AV[Admin view]
        UPD[Updater] -.->|verified firmware| OTA[/OTA endpoint/]
    end
    PV --> WEB[Public map / PWA]
    PV --> APP[Android app]
    AV --> ADM[Admin console]
    OTA -.-> N
    ING <-->|federation| PEER[Neighbouring server]
```

## Life of a detection

```mermaid
sequenceDiagram
    participant Node as Node (ESP32)
    participant API as /api/detections
    participant Eng as Engine
    participant Grp as Grouper
    participant WS as WebSocket hub
    participant Map as Map / App

    Node->>API: POST {event_type, onset_us, lat, lon, ...}
    API->>API: check device token, check type is enabled
    API->>Eng: ingest()
    Eng->>Eng: save detection, update node, fuzz position
    Eng->>Grp: add to a cluster (time + distance + physics rules)
    Note over Grp: cluster stays open 4.5 s
    Eng->>Eng: tick() every 0.25 s closes expired clusters
    Eng->>Eng: solve (TDOA / landmarks / loudness / heatmap)
    Eng->>Eng: merge duplicates, drop echo leftovers
    Eng->>WS: broadcast(public view, admin view)
    WS-->>Map: {"type": "event", ...}
```

## Server modules (`server/app/`)

| Module | Role |
|---|---|
| `main.py` | App factory, startup, static files, background tasks |
| `api.py` | Every HTTP and WebSocket endpoint (see [[API Reference]]) |
| `engine.py` | Ingest → group → solve → store → broadcast. Builds the public view. |
| `grouping.py` | Clusters detections into candidate events |
| `tdoa.py` | TDOA least squares + RANSAC/MSAC (see [[How Location Works]]) |
| `siren.py` | Pitch-landmark TDOA, loudness fit, track filter (see [[Siren and Vehicle Tracking]]) |
| `heatmap.py` | Range-from-loudness circles and the weighted centroid |
| `catalog.py` | Every sound type and how it's handled (see [[Sound Types]]) |
| `federation.py` | Server-to-server forwarding (see [[Federation]]) |
| `simulator.py` | Virtual nodes and ground-truth scoring (see [[Simulator]]) |
| `updater.py` | Release checks and verified firmware publishing (see [[Automatic Updates]]) |
| `kits.py` | Neighbour kits, stickers, owner controls, Bluetooth rules, relay permissions (see [[Neighbour Node Setup]]) |
| `vpn.py` | WireGuard keys, addresses and config for the `vpn` sidecar (see [[VPN]]) |
| `api_ext.py` | Endpoints for kits, owners, relay and VPN |
| `geo.py` | Distances, local metric frame, privacy fuzzing |
| `auth.py` | Admin password, sessions, device tokens, guest key |
| `db.py` | SQLite schema, migrations and settings |
| `ws.py` | WebSocket fan-out to viewers and admins |

## Design choices

- **One process, one file database.** A neighbourhood host should be able to back up everything by copying one Docker volume.
- **The simulator uses the real code path.** Virtual detections go through `Engine.ingest()` and `FederationService.receive()`, so a passing simulation tests the real system.
- **Privacy is enforced in one place.** `Engine.public_view()` is the only thing that builds public data, so there's one function to review.
- **Comments for contributors.** Every module opens with a "NOTE FOR CONTRIBUTORS" block explaining why it works the way it does.
