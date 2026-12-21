# CLAUDE.md: hand-off notes for Claude Code

You are picking up **Neighborhood Triangulation Watch**, an open-source, self-hosted network of ESP32-S3 sound sensors with a FastAPI server that triangulates sirens, bangs and vehicle noise **without ever recording audio**. Read `PROJECT_BRIEF.md` (the full spec, including every decision made so far) before changing anything.

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Server, TDOA engine, federation, simulator, dashboard, Docker, auto-updates, legal, wiki | ✅ done, 26 server tests passing |
| 1+ | Neighbour kits (Bluetooth setup, owners), relay mesh, WireGuard VPN, 19 sound types | ✅ server side done |
| 2a | Browser flasher: **Flash** tab in the admin console (`/flash` redirects there) | ✅ done, NVS image byte-checked vs Espressif's tool |
| 2b | `/firmware` (PlatformIO, pure ESP-IDF 5.5, ESP32-S3) | ✅ builds; detectors host-tested. ⏳ relay mesh, WireGuard, real-hardware test, power measurement |
| 3 | `/android-app` (Kotlin + Compose), `/hardware-guides`, calibration schema, final docs | ⏳ |

**Releases:** the repo and its wiki are on GitHub (public). Pushing a `vX.Y.Z` tag makes CI run the server tests, build and push the multi-arch server and VPN images to GHCR, and attach `firmware-X.Y.Z.bin`, `-factory.bin` and `.sha256` files to a GitHub Release. v0.2.0 has no release (its firmware build failed before PlatformIO was pinned); v0.2.1 is the first full release.

**Not yet verified:** CI builds the Docker images, but `docker compose up` has never been run end to end (no Docker on the dev machine so far). The firmware detector host tests need gcc, clang or ziglang locally; CI runs them.

## How to run things

```bash
cd server && pip install -r requirements-dev.txt
uvicorn app.main:app --reload                 # API + dashboard on :8000
pytest -q                                     # 26 tests, incl. a ~10 s real-time simulator run
cd frontend && npm install && npm run dev     # hot-reload dashboard on :5173
npm test                                      # NVS image vs Espressif's nvs_partition_gen (golden file)
cd firmware && pio run                        # firmware build (ESP-IDF 5.5 via pioarduino 55.03.39)
python firmware/test/host/run.py              # detector tests on a PC (gcc/clang, or pip install ziglang)
docker compose up -d                          # full stack; add --profile vpn for WireGuard
```

First run: open `/admin`, accept the Terms, set a password, then use the **Simulator** tab.

## Where things are

- `server/app/engine.py`: start here. Its header explains the data flow (ingest → group → solve → store → broadcast).
- `server/app/catalog.py`: every sound type.
- `server/app/kits.py`, `vpn.py`, `api_ext.py`: neighbour kits, owners, Bluetooth rules, relay, VPN.
- `firmware/src/main.c`: firmware entry; its note lists every module. `docs/wiki/Firmware.md` explains the design.
- `server/frontend/src/admin/flasher/`: the Flash tab. `layout.ts` holds the flash offsets that must match `firmware/partitions.csv`.
- `docs/wiki/`: GitHub Wiki source (19+ pages). **The firmware contract is `docs/wiki/Node-Telemetry-Protocol.md`.** Phase 2 must implement it exactly.
- Every module opens with a **NOTE FOR CONTRIBUTORS** block. Keep these accurate, and add one to every new file (the owner asked for notes in code for coders).

## Rules that must never break

1. **No raw audio** is ever stored or transmitted, and there's no speech, scream or voice detection. Nodes send only numbers.
2. Only `Engine.public_view()` builds public data. Exact node positions, node ids, tokens and keys stay admin-only.
3. Wi-Fi passwords go phone → node over BLE only, never to the server. Owners' Bluetooth passwords stay on the node.
4. Never show "speeding"; use "Fast vehicle (~N km/h)". Gunshot labels are classifications, not facts.
5. Every public screen keeps the "Not an emergency service. Call 911." notice.
6. **Keep the repo owner's personal name, brand and GitHub username out of all files.** Use `your-org` placeholders, and commit under the author name "Neighborhood Triangulation Watch" (owner decision 2026-12-20; earlier commits say "... contributors"). The licence is MIT, credited to "Neighborhood Triangulation Watch project contributors".
7. Simulated nodes are never forwarded to federation peers.

## Working style the owner prefers

- Be direct and concise; skip filler.
- Explain designs **conceptually** (no code snippets in chat) when planning or asking questions, then write the files.
- Ask before big, hard-to-undo choices; otherwise make sensible defaults and say what you assumed.
- After each feature: run the tests, use the simulator, and update the matching wiki page in `docs/wiki/`.

## Phase 2 plan (next)

### Flasher (done): see `docs/wiki/Flashing-Nodes.md`
- Owner decisions (2026-12-20): the flasher lives **in the dashboard** (same GUI and login, not a separate app); settings are written as an **NVS partition image** built in the browser, not over a serial protocol.
- Uses esptool-js directly (ESP Web Tools' library) so the token is rotated only after an ESP32-S3 is connected.
- Flash map: factory image at `0x0`, `ntwcfg` NVS (namespace `ntw`: `ver`, `node_id`, `token`, `server_url`, `cfg` JSON, `flashed_at`) at `0x12000`, size `0x6000`. Chip is erased first.
- Needs `firmware-X.Y.Z-factory.bin` (+ `.sha256`) in releases; the updater publishes it next to the OTA `.bin`.

### `/firmware`: PlatformIO, `esp32-s3-devkitc-1`, **pure ESP-IDF 5.x** (owner decision 2026-12-20: no Arduino)
- **Partitions (must match `layout.ts`):** `nvs` 0x9000/0x6000 (runtime: Wi-Fi, owner BLE password, latest cfg), `otadata` 0xF000/0x2000, `phy_init` 0x11000/0x1000, `ntwcfg` 0x12000/0x6000 (read-only factory settings), `ota_0` 0x20000/0x380000, `ota_1` 0x3A0000/0x380000. 8 MB flash minimum.
- Read `ntwcfg` at boot; a heartbeat reply's config overrides it (store in `nvs`). BLE "Reset" wipes `nvs` only.
- **Pins (verified):** INMP441 WS=4, SCK=5, SD=6, L/R→GND, VDD→3V3 only. NEO-6M TX→GPIO18 (UART1 RX), RX→GPIO17 (UART1 TX), PPS→GPIO7 (interrupt).
- **Clock:** PPS interrupt disciplines a µs counter to UTC. Timestamp I2S DMA buffers against it. If there's no fix, fall back to the registered address (presence/heatmap mode).
- **Detectors (RAM only):** 2 s sliding siren window (FFT + pitch tracking; emit peak/trough **landmarks** with µs times), 50 ms impulse window (onset before clipping), vehicle/ambient classifier hooks (Edge Impulse). Report only types in `enabled_types` from the heartbeat.
- **Heartbeat every 60 s** (`/api/nodes/heartbeat`). Apply `ble`, `relay` and `vpn` from the reply.
- **As built (2026-12-20):** master-window sessions use the hex PBKDF2 hash as the security-1 password (app derives it from salt/iter in the proto-ver caps); master recovery = power-cycle and connect inside the window, because a security-1 session takes one password. Bangs are all sent as `impulsive_bang` until a trained model is added. See `docs/wiki/Firmware.md`.
- **BLE provisioning** (ESP-IDF unified provisioning, Espressif-compatible QR): pairing window `window_s` after boot (`open` = no password, `master` = PBKDF2-check the master hash). Afterwards accept the owner password, which defaults to `default_password` (the sticker code). Owner can change the BLE password and **Reset** (wipe Wi-Fi + BLE password).
- **Relay mesh:** ESP-Mesh-Lite with `mesh_id`/`mesh_key`. Act as parent only if `may_relay`, respect `max_hops`, and report `uplink/parent_node/hops/relay_children` in the heartbeat.
- **VPN:** on-device WireGuard (e.g. `esp_wireguard`). When `vpn.enabled`, send detections to `vpn.server_url` through the tunnel.
- **OTA:** check `/api/firmware/latest` every 24 h, verify SHA-256, dual OTA partitions with rollback.
- **CI:** a workflow that builds `firmware-X.Y.Z.bin` + `.sha256` and attaches them to GitHub Releases (the server's updater picks them up).
- Measure real power draw (estimates: ~0.7–0.9 W normal, ~1–1.3 W relay) and update `docs/wiki/Power-and-Placement.md`.

## Phase 3 plan
- **Android app** (Kotlin + Compose + MapLibre/OSMdroid): QR pairing to servers (`ntw://pair?{json}`), multi-server switcher, live map with siren and vehicle trails and bang ripples, 1-hour replay, phone-side proximity alerts (**the phone's location must never be sent to the server**; the Terms promise this), update check against GitHub Releases. **Node owner screens:** scan sticker → BLE Wi-Fi setup → `POST /api/owner/claim` → status, "my sound types", relay opt-in, change BLE password, give back + BLE reset. GitHub Actions builds the APK on release.
- `/hardware-guides`: print-ready HTML/CSS wiring and assembly guide (reuse `docs/wiki/images/wiring.svg`).
- `/calibration-samples`: schema; samples must contain no speech or identifiable people.

## Open items for the owner
- Set `IMAGE`, `VPN_IMAGE` and `UPDATE_REPO` in your own `.env` to the real GHCR paths and `owner/repo` (the repo keeps `your-org` placeholders on purpose).
- `docs/wiki/` is the source of the GitHub Wiki: after changing a page, copy it to the wiki repo and push (see `docs/README.md`).
- Get the Terms of Use reviewed by someone qualified before a wide release.
