# Firmware (Phase 2)

PlatformIO project for `esp32-s3-devkitc-1`: INMP441 I2S mic, NEO-6M GPS with a PPS interrupt on GPIO 7, a dual-pipeline detector (2 s siren window + 50 ms impulse window) and a 24 h OTA check against `/api/firmware/latest`.

The telemetry format it must send is already defined by the server: see `DetectionIn` in `server/app/api.py` and the wiki page *Node Telemetry Protocol*.
