# Firmware

The node firmware lives in `firmware/`: ESP-IDF 5.5 (no Arduino) built with PlatformIO for the ESP32-S3 (8 MB flash or more).

## Build and flash

```bash
cd firmware
pio run                         # build
python test/host/run.py         # detector tests on your PC (gcc, clang, or: pip install ziglang)
```

Build settings (8 MB flash, partition table, Bluetooth/NimBLE, provisioning security, OTA rollback, HTTPS certificate bundle) live in `firmware/sdkconfig.defaults`. ESP-IDF generates `sdkconfig.esp32s3` from it on the first build; that file is git-ignored, so delete it after editing the defaults. Use PlatformIO Core 6.1.19 (`pip install "platformio==6.1.19"`): 6.2 brings a newer SCons that the pinned pioarduino platform can't use.

To put it on a node, use the dashboard's **Flash** tab ([[Flashing Nodes]]). It writes the firmware and the node's identity. A plain `pio run -t upload` writes only the firmware: the node then logs *"No node identity"* until it has been through the Flash tab once.

Release builds come from CI: pushing a tag `vX.Y.Z` builds `firmware-X.Y.Z.bin` (OTA) and `firmware-X.Y.Z-factory.bin` (Flash tab), each with a `.sha256`, and attaches them to the GitHub Release. Servers pick them up automatically ([[Automatic Updates]]).

## What runs on the node

| Module | Job |
|---|---|
| `settings.c` | Identity from the flasher (`ntwcfg` partition) and the newest config from heartbeats (`nvs`) |
| `gps_clock.c` | NEO-6M position, and a microsecond UTC clock disciplined by the PPS pulse |
| `net.c` | Wi-Fi station; reconnects with a growing delay |
| `ble_setup.c` | Bluetooth: Wi-Fi setup from the app, owner password, reset |
| `audio.c` | INMP441 at 48 kHz, timestamps every 5 ms DMA buffer, feeds the detectors |
| `dsp/impulse.c` | Bang onsets to the sample (~21 µs) |
| `dsp/siren.c` | Pitch tracking over 2 s windows: wail / yelp / hi-lo, pitch landmarks |
| `classifier.c` | Hooks for a trained model (e.g. Edge Impulse) |
| `uplink.c` | Detections and the 60 s heartbeat ([[Node Telemetry Protocol]]) |
| `ota.c` | Daily update check, SHA-256 check, rollback |

Audio is processed in RAM and overwritten continuously. Only numbers leave the node.

## Timing

- **PPS clock:** every PPS edge is timestamped by an interrupt. The NMEA sentence that follows says which UTC second it was. Consecutive edges measure the crystal's true rate, so time between edges is corrected for drift. A node counts as *PPS-synced* with a fix, a pulse in the last 2 s and 3 good pulses in a row. Only synced nodes take part in TDOA.
- **Audio timestamps:** each I2S DMA buffer (240 samples) is stamped in its interrupt. A smoothed line through those stamps maps any sample number to local time, then to UTC.
- **No GPS:** the clock is set roughly from the server's time in each heartbeat reply, the node omits `lat`/`lon`, and the server uses its registered address (heatmap mode).

## Detectors

**Bangs.** A 1 ms block more than 15 dB above the running background triggers. The onset is the first sample above a threshold in the few milliseconds before, so it comes before any clipping. The next 50 ms give features (peak, rise and decay time, crest factor, spectral centroid). The detector then rests 150 ms so echoes aren't reported again. In the host tests, the same bang heard by two nodes gives onsets within ±3 samples (±63 µs) of the true delay.

**Sirens.** At 8 kHz, a 512-point FFT every 32 ms finds the strongest tone between 450 and 1900 Hz. A 2 s window is a siren when most frames are tonal and the pitch sweeps at least 100 Hz (steady tones like horns are rejected). The pattern comes from the sweep: two steady levels are *hi-lo*, turns faster than 0.8 s are *yelp*, slower is *wail*. Turning points of the pitch become **landmarks** (`peak`/`trough` with µs times); for hi-lo, the switches are landmarks (a switch down is `peak`, a switch up is `trough`).

**Classification.** Today every bang is sent as `impulsive_bang` (unclassified) with a confidence based on how far it stood out. Telling gunshots from fireworks needs a trained model: plug it into `classifier.c`. Vehicles and ambient sounds also wait for a model. Only types in the server's `enabled_types` are sent.

## Bluetooth

ESP-IDF unified provisioning over BLE, so Espressif's own "ESP BLE Provisioning" app can also set Wi-Fi from the sticker's QR code.

| When | Who can connect |
|---|---|
| First `window_s` s after power-on, mode `open` | Anyone (no password). Plugging the node in is the proof. |
| First `window_s` s, mode `master` | Holder of the master password. The session password is the **hex PBKDF2-SHA256 hash** of it; the app reads `salt:` and `iter:` from the provisioning version reply and derives it. |
| After the window | The owner's Bluetooth password (the sticker code until changed) |

Operator recovery: power-cycle the node and connect inside the window with the master password. Espressif's secure session takes one password at a time, so the master and owner passwords can't both work at once.

The extra `ntw-ctl` endpoint takes JSON commands in the encrypted session: `status`, `set_password` (8–20 characters, stays on the node) and `reset` (erases Wi-Fi, the owner password and runtime config, then reboots; the node keeps its identity).

## Flash layout

| Partition | Offset | Size | Content |
|---|---|---|---|
| `nvs` | 0x9000 | 24 KiB | Wi-Fi, owner password, newest config |
| `otadata` | 0xF000 | 8 KiB | Which app slot boots |
| `phy_init` | 0x11000 | 4 KiB | RF calibration |
| `ntwcfg` | 0x12000 | 24 KiB | Identity from the Flash tab (read-only) |
| `ota_0` / `ota_1` | 0x20000 / 0x3A0000 | 3.5 MiB each | App slots |

Must match `server/frontend/src/admin/flasher/layout.ts`.

## OTA

Every 24 h (first check 2 min after boot) the node asks `/api/firmware/latest`. It downloads into the idle slot while computing SHA-256 and switches only if the hash matches. A new app confirms itself after its first good heartbeat, or after 10 minutes of running; if it crashes before that, the bootloader goes back to the previous app.

## Not done yet

- **Relay mesh** (ESP-Mesh-Lite): nodes always report `uplink: "wifi"`.
- **WireGuard tunnel:** a node switched to VPN gets `403` on detections (heartbeats still work). Leave VPN off for nodes until this lands.
- **Trained classifier** for bang types, vehicles and ambient sounds.
- **Hardware verification:** the firmware builds and the detectors pass their PC tests, but it has not run on a real node yet. Power draw is still the estimate in [[Power and Placement]].
