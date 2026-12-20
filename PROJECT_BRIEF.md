# Project Brief: Neighborhood Triangulation Watch

An open-source, self-hosted kit for GitHub distribution. Any neighbourhood organizer can deploy the server on a PC or Raspberry Pi with one Docker command, flash ESP32-S3 sensor nodes from the server's built-in browser flasher (or hand ready-made nodes to neighbours who set them up from the Android app over Bluetooth), connect adjacent neighbourhood servers via federation, and see live sirens, bangs and vehicle noise on a web dashboard and the Android app.

## Core constraints
- **Conceptual planning first:** explain designs conceptually (no code snippets in chat) before generating files.
- **Privacy and legal by design:** audio is processed only in volatile RAM on the ESP32-S3 and is never saved, recorded or transmitted. No voice detection of any kind. Public views fuzz node coordinates with a fixed secret offset (150–300 m, default 200 m). Exact coordinates are used internally for TDOA and are visible only to admins and trusted federation peers.
- **Zero-install contributor setup:** flashing and provisioning run in Chromium browsers via ESP Web Tools.
- **Terms of Use** (`TERMS_OF_USE.md`) must be accepted at server setup. Every public screen shows "Not an emergency service. Call 911."
- **Notes in code** for contributors in every module.
- **No personal names, brands or usernames** of the repo owner anywhere in the project. MIT licence, credited to "Neighborhood Triangulation Watch project contributors".

## Tech stack (locked)
- **Server (`/server`):** Python 3.11, FastAPI, WebSockets, NumPy/SciPy (TDOA least squares + RANSAC/MSAC), SQLite (+ optional Spatialite), cryptography (WireGuard keys).
- **Dashboard (`/server/frontend`) and flasher (`/flasher`):** React + TypeScript + Vite + Tailwind + Leaflet (OpenStreetMap) + ESP Web Tools at `/flash`. PWA.
- **Firmware (`/firmware`):** PlatformIO, Arduino/ESP-IDF, `esp32-s3-devkitc-1`, Edge Impulse + FFT hooks, ESP-IDF BLE provisioning, ESP-Mesh-Lite, WireGuard.
- **Android (`/android-app`):** Kotlin + Jetpack Compose + MapLibre/OSMdroid. GitHub Actions builds the APK on release.
- **Deployment:** root `docker-compose.yml` (linux/amd64 + linux/arm64) with Watchtower auto-updates, plus an optional `vpn` profile (WireGuard sidecar).

## Verified wiring
**INMP441 → ESP32-S3:** VDD→3V3 (never 5 V), GND→GND, L/R→GND, WS→GPIO4, SCK→GPIO5, SD→GPIO6.
**NEO-6M/7M (5-pin with PPS) → ESP32-S3:** VCC→3V3, GND→GND, TX→GPIO18 (UART1 RX), RX→GPIO17 (UART1 TX), PPS→GPIO7 (interrupt).

## Server behaviour (implemented)
- **Grouping:** 1.5 km radius, 4.5 s window. One detection per node per bang, and the physical timing-consistency rule must hold against at least half the cluster.
- **TDOA (3+ PPS-synced nodes):** least squares over position + emission time, RANSAC/MSAC echo rejection, duplicate merging, echo-leftover removal.
- **Heatmap fallback** (fewer than 3 synced nodes, or indoor nodes on a registered address).
- **Sirens:** pitch-landmark TDOA *and* a loudness fit, both reported, then an alpha-beta tracker (heading, trail).
- **19 sound types** (`catalog.py`):
  - Bangs: gunshot, firework, car backfire, flash bang, explosion/transformer, crash impact, unclassified bang.
  - Sirens.
  - Vehicles: loud muffler/revving, squealing tires, car horn, car alarm, pass-by.
  - Background/filters: construction, dog barking (off by default), thunder, train, aircraft, helicopter.
- **Admin control of sound types:** per type, Recognize (server and nodes process it) and Public (shown publicly).
- **Vehicle tags:** `fast_vehicle` (default ≥ 70 km/h) and `street_racing` (fast + loud exhaust or tire squeal). Shown as "Fast vehicle (~N km/h)", never "speeding".
- **Federation:** peer / hub / spoke, with exact coordinates only to trusted peers, dedupe, a hop limit, and an optional VPN per peer.
- **Simulator:** 4–20 virtual nodes, 11 scenarios, scored against ground truth, with a federation split.
- **Automatic updates:** Watchtower (server + VPN sidecar), verified firmware OTA via the server, app update check.

## Neighbour kits (server side implemented; firmware and app pending)
- The operator creates kits and prints QR stickers. The QR holds the BLE name, sticker code, node id, server URL and claim code (Espressif-compatible keys).
- The neighbour scans the sticker in the app and sends Wi-Fi over BLE directly to the node, then claims the node to get an owner token.
- **Bluetooth rules:** a pairing window after power-on (default 10 s; "open" = no password, or "master" = operator master password). Applies on every boot (default) or only until the node has an owner. Afterwards the node accepts the owner's BLE password (sticker code until changed in the app). The master password always works and is stored only as a PBKDF2 hash.
- **Owner can:** see status, change Wi-Fi, change the BLE password, choose which sound types the node reports (narrowing the server's list), opt in to relaying, and give the node back (release + BLE reset).

## Relay mesh
Nodes extend Wi-Fi for other nodes (ESP-Mesh-Lite, hidden, server-wide key, max 3 hops by default). A node relays only with admin permission AND owner opt-in. Phones and laptops can't join it.

## WireGuard VPN
Optional, built in. Per-node switch (server default + override) and per-peer switch for server-to-server links. Nodes on VPN must send detections from their tunnel address. Works across ISPs: the server needs one reachable UDP port, and behind CGNAT you need a relay VPS or IPv6.

## Power (estimates)
~0.7–0.9 W per node (~$1 a year), ~1–1.3 W as a relay. 5 V / 1 A USB supply.

## Execution order
1. ✅ Phase 1: server, federation, simulator, dashboard, Docker, legal, wiki, auto-updates, kits/relay/VPN server side.
2. ⏳ Phase 2: `/flasher` at `/flash` + `/firmware`.
3. ⏳ Phase 3: `/android-app`, `/hardware-guides`, calibration schema, release workflows, final README/CONTRIBUTING polish.
