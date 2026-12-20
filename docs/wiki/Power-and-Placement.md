# Power and Placement

## Power draw (estimates from datasheets; measure with a USB power meter)

| Part | Typical (3.3 V) |
|---|---|
| ESP32-S3 running audio detection continuously | 40–60 mA |
| Wi-Fi with power saving | 20–40 mA average, ~350 mA short peaks when sending |
| NEO-6M GPS tracking | ~45 mA (+10 mA active antenna) |
| INMP441 microphone | ~1.4 mA |
| WireGuard | negligible |
| Bluetooth | only during setup |

| Mode | From USB (5 V) | Per year |
|---|---|---|
| Normal node | ~130–180 mA ≈ **0.65–0.9 W** | ~6–8 kWh, about $1 at 12¢/kWh |
| Relay node | ~200–250 mA ≈ **1–1.25 W** | ~9–11 kWh |

- Use a **5 V, 1 A** USB supply. Any phone charger covers the peaks.
- **Battery:** one 18650 cell (~11 Wh) lasts about half a day. Off-grid needs roughly a 6–10 W solar panel and 2–3 cells, more for northern winters. GPS can't be duty-cycled, because TDOA needs the PPS clock running.

## Placement

See [[Hardware and Wiring#placement-tips]]. For relays, put the node where it gets strong home Wi-Fi *and* faces the nodes it should serve (see [[Relay Mesh]]).
