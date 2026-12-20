# Node firmware

ESP-IDF 5.5 firmware for the ESP32-S3 sensor node (INMP441 microphone, NEO-6M GPS with PPS). Built with PlatformIO.

```bash
pio run                      # build
python test/host/run.py      # detector tests on your PC
```

Flash nodes from the dashboard's **Flash** tab, which also writes each node's identity. Full documentation: the wiki page **Firmware** (`docs/wiki/Firmware.md`). The server contract: **Node Telemetry Protocol**.

Start reading at `src/main.c`; every file opens with a note for contributors.
