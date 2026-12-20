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

## ⏳ Phase 2: Browser flasher and firmware
- `/flash` wizard (ESP Web Tools): register node → flash → write Wi-Fi, server URL and token
- PlatformIO firmware: PPS-disciplined µs clock, I2S capture, FFT siren detector with pitch landmarks, 50 ms impulse detector, vehicle/ambient classifier hooks (Edge Impulse), heartbeat, OTA with dual partitions
- Firmware release workflow (`.bin` + `.sha256`)

## ⏳ Phase 3: Android app, hardware guides, docs
- Kotlin/Compose app: QR pairing, several servers, live map, replay, phone-side proximity alerts, update check
- Print-ready wiring and assembly guide
- Calibration-sample schema, full README, contributor docs

## Ideas
- Full Kalman tracker with per-fix uncertainty
- Automatic temperature from a weather service
- Translations
