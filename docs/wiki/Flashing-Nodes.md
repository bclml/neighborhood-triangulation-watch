# Flashing Nodes

The browser flasher is the **Flash** tab of the admin console (`/admin`, or go to `/flash`). It writes the firmware and the node's identity to an ESP32-S3 over USB. There's nothing to install.

## What you need

- **Chrome or Edge on a desktop** (Web Serial). Firefox and Safari can't reach USB devices.
- A **secure page**: `https://…`, or `http://localhost` on the server itself. Browsers block Web Serial on plain `http://192.168.x.x`.
- An **ESP32-S3 with at least 8 MB of flash** (e.g. ESP32-S3-DevKitC-1 N8R2/N8R8/N16R8) and a USB data cable.

## Steps

1. Open **Flash**. Pick a node, or *New kit* to create one.
2. Check **Server address the node will use**. It defaults to `PUBLIC_URL` (see [[Configuration]]) or the address in your browser. If you're on the server at `localhost`, type its LAN address or public name instead, since a node can't reach "localhost". The same address goes on the sticker.
3. Choose the firmware: the version this server downloaded from GitHub Releases (checksum verified), or a `firmware-X.Y.Z-factory.bin` file from your computer.
4. Click **Connect & flash** and choose the board's port. If it hangs on *Connecting*, hold **BOOT**, tap **RESET**, then let go of BOOT.
5. When it's done, print the sticker. The neighbour scans it with the app and sends Wi-Fi over Bluetooth ([[Neighbour Node Setup]]).

You can also start from **Nodes** → a node → **Flash**.

## What gets written

| Flash address | Content |
|---|---|
| `0x000000` | Factory image: bootloader, partition table, OTA data and the app (`firmware-X.Y.Z-factory.bin`) |
| `0x012000` | `ntwcfg` settings partition, built in your browser for this node |

The chip is **erased first**, so any old Wi-Fi settings and owner Bluetooth password are gone.

The `ntwcfg` partition is a standard ESP-IDF NVS image (namespace `ntw`):

| Key | Type | Content |
|---|---|---|
| `ver` | u8 | Bundle format, currently `1` |
| `node_id` | string | Node id |
| `token` | string | Device token (freshly issued) |
| `server_url` | string | Address the node posts to |
| `cfg` | string | JSON with the same shape as a heartbeat reply: `enabled_types`, `ble`, `relay`, `vpn` ([[Node Telemetry Protocol]]) |
| `flashed_at` | u32 | Unix time of flashing |

**Wi-Fi passwords are never part of it.** They go from the neighbour's phone to the node over Bluetooth and never reach the server.

## Tokens

Flashing **issues a new device token** for the node (only once the board is connected and confirmed to be an ESP32-S3). The old token stops working at that moment. If writing then fails, flash again. Re-flashing a node that's already out with a neighbour also erases its Wi-Fi, so they'll set it up again from the app.

## Troubleshooting

| Problem | Fix |
|---|---|
| "This browser can't reach USB devices" | Use Chrome/Edge, over https or on `localhost` |
| No port in the list | Try another cable (some are charge-only). On Windows, boards with a CP210x/CH340 chip need its driver. |
| Hangs on *Connecting* | Hold BOOT, tap RESET, release BOOT, try again |
| "Nodes need an ESP32-S3" | Wrong board |
| "Not a factory image" | Use `firmware-X.Y.Z-factory.bin`, not the OTA `firmware-X.Y.Z.bin` |

## For developers

- UI: `server/frontend/src/admin/flasher/FlasherPanel.tsx`, built on `esptool-js` (the library ESP Web Tools uses).
- NVS image: `nvs.ts`, byte-identical to Espressif's `nvs_partition_gen.py`. `nvs.test.ts` checks it against a golden image (`npm test`).
- Offsets: `layout.ts`. They **must** match `firmware/partitions.csv`.
- Server: `GET /api/admin/flasher` and `POST /api/admin/nodes/{id}/flash-bundle` ([[API Reference]]).
