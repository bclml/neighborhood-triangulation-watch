# Roadmap

## ✅ Phase 1: Server, federation and simulator
- FastAPI server, SQLite, Docker (amd64 + arm64), Watchtower auto-update
- TDOA + RANSAC/MSAC, duplicate merge, echo-leftover removal
- Siren pitch-landmark TDOA vs loudness fit, tracking with heading and trail
- 19 sound types with admin Recognize and Public switches, fast-vehicle and street-racing tags
- Federation (peer, hub, spoke) with trusted exact or fuzzed sharing
- Simulator with 11 scenarios and ground-truth scoring
- React/Leaflet dashboard, 1-hour replay, QR pairing, PWA
- Terms of Use with setup acceptance, 911 notice everywhere
- Release checks and verified firmware publishing
- Neighbour kits: QR stickers, owner claim, owner sound-type choice, Bluetooth pairing-window rules, master password
- Relay mesh controls (admin + owner consent, topology view)
- WireGuard VPN for nodes and servers (sidecar container), per-node and per-peer switches

## ⏳ Phase 2: Browser flasher and firmware
- ✅ Browser flasher: **Flash** tab in the admin console (`/flash` redirects there). Pick or create a node → connect → new token → firmware + per-node NVS settings in one pass. Wi-Fi is set over Bluetooth, never here. See [[Flashing Nodes]].
- ✅ Firmware ([[Firmware]]): ESP-IDF 5.5, PPS-disciplined µs clock, I2S capture with per-buffer timestamps, impulse detector (sample-accurate onsets) and siren detector (wail/yelp/hi-lo, pitch landmarks), classifier hooks, heartbeat + detections, OTA with SHA-256 check and rollback. Detectors are tested on a PC.
- ✅ BLE provisioning: pairing window (open / master hash), owner password, reset, `ntw-ctl` commands
- ✅ Firmware release workflow (`.bin`, `-factory.bin`, `.sha256`)
- ⏳ ESP-Mesh-Lite relay, on-device WireGuard tunnel
- ⏳ Trained classifier (bang types, vehicles, ambient)
- ⏳ Test on real hardware, measure power

## ⏳ Phase 3: Android app, hardware guides, docs
- Kotlin/Compose app: node setup over Bluetooth (Wi-Fi, Bluetooth password, reset), owner controls (status, sound types, relay opt-in, give back)
- Kotlin/Compose app: QR pairing, several servers, live map, replay, phone-side proximity alerts, update check
- Print-ready wiring and assembly guide
- Calibration-sample schema, full README, contributor docs

## Ideas
- Full Kalman tracker with per-fix uncertainty
- Automatic temperature from a weather service
- Translations
