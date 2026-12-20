# Neighborhood Triangulation Watch Wiki

**Neighborhood Triangulation Watch** is a self-hosted, open-source network that triangulates neighbourhood sounds. Small ESP32-S3 sensor nodes hear sirens, bangs and vehicle noise. A neighbourhood server locates each sound with GPS-timed triangulation and shows it live on a map. **No audio is ever recorded or sent.**

![How it works: sensors at neighbours' homes hear a bang, GPS-timed arrival times locate it where the timing curves cross, and a siren is tracked along the street. Sensors send only numbers, never audio.](images/overview.png)

> ⚠️ **Not an emergency service.** In an emergency, call 911. Detections can be wrong. Read the [[Privacy and Legal]] page before deploying.

## What it looks like

The live public map: a siren tracked through the neighbourhood (simulator, real street map).

![Live public map with a siren track](images/public-map-siren.png)

## Start here

| I want to… | Read |
|---|---|
| Try it in 2 minutes without hardware | [[Quick Start]] |
| Understand how the pieces fit | [[Architecture]] |
| Know how a bang is pinpointed | [[How Location Works]] |
| Know how sirens and vehicles are tracked | [[Siren and Vehicle Tracking]] |
| See every sound the system knows | [[Sound Types]] |
| Use the map and admin console | [[Dashboard Guide]] |
| Test with virtual nodes | [[Simulator]] |
| Connect neighbouring servers | [[Federation]] |
| Build a sensor node | [[Hardware and Wiring]], [[Power and Placement]] |
| Hand nodes to neighbours (Bluetooth Wi-Fi setup) | [[Neighbour Node Setup]] |
| Extend Wi-Fi between nodes | [[Relay Mesh]] |
| Use a VPN for nodes and servers | [[VPN]] |
| Keep everything up to date | [[Automatic Updates]] |
| Understand privacy and the law | [[Privacy and Legal]] |
| Write firmware or an app against the server | [[Node Telemetry Protocol]], [[API Reference]] |
| Change settings | [[Configuration]] |
| Contribute code | [[Developer Guide]] |
| See what's coming | [[Roadmap]] |
| Get quick answers | [[FAQ]] |

## At a glance

- **Server:** Python 3.11, FastAPI, NumPy/SciPy, SQLite, one Docker command, amd64 and Raspberry Pi arm64.
- **Dashboard:** React, TypeScript, Tailwind and Leaflet with OpenStreetMap. Installable as a PWA.
- **Nodes:** ESP32-S3, INMP441 I2S microphone, NEO-6M GPS with PPS (Phase 2).
- **App:** Kotlin and Jetpack Compose (Phase 3).
- **Licence:** MIT, so it's free to use and modify.
