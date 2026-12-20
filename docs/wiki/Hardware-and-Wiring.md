# Hardware and Wiring

> The print-ready step-by-step guide arrives in Phase 3 (`/hardware-guides`). The pinout below is final and is what the Phase 2 firmware uses.

## Parts list (per node)

| Part | Notes |
|---|---|
| ESP32-S3-DevKitC-1 | Target board `esp32-s3-devkitc-1` |
| INMP441 I2S MEMS microphone | Digital, so no analogue noise |
| u-blox NEO-6M or NEO-7M GPS module, **5-pin with PPS** | e.g. GY-NEO6MV2 with the PPS pin exposed |
| Wind foam for the mic | Cuts wind noise a lot |
| USB-C 5 V supply | Enough for a node |
| Weather-resistant enclosure | Leave the mic port open behind the foam |

## Wiring

![Wiring diagram](images/wiring.svg)

### INMP441 → ESP32-S3

| INMP441 | ESP32-S3 | Note |
|---|---|---|
| VDD | **3V3** | **3.3 V only. Never 5 V.** |
| GND | GND | |
| L/R | GND | Selects the left I2S channel |
| WS (LRCLK) | GPIO 4 | |
| SCK (BCLK) | GPIO 5 | |
| SD (DOUT) | GPIO 6 | |

### NEO-6M / 7M → ESP32-S3

| GPS | ESP32-S3 | Note |
|---|---|---|
| VCC | 3V3 | 3V3 is safe for standard GY-NEO6MV2 boards. Check your board's regulator. |
| GND | GND | |
| TX | GPIO 18 | ESP32 UART1 RX |
| RX | GPIO 17 | ESP32 UART1 TX |
| PPS | GPIO 7 | Hardware interrupt for the µs clock |

## Placement tips

- **GPS needs sky.** Indoors, put the antenna against a window. Without a fix the node falls back to its registered address and helps only the heatmap.
- **Mic outside or behind a vent**, foam on, pointing down to shed rain.
- **Spread nodes out.** TDOA works best when nodes surround the area, 200–600 m apart. Nodes in a straight line give poor geometry.
- **Ask permission** before mounting on any property that isn't yours (see [[Privacy and Legal]]).
