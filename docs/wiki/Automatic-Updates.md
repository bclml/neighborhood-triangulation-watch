# Automatic Updates

Everything updates itself by default, and each part can be switched off.

```mermaid
flowchart LR
    GH[GitHub Releases<br/>+ Container Registry] -->|nightly 03:30| WT[Watchtower] -->|pull + restart| SRV[Server + dashboard]
    GH -->|daily check| UPD[Server updater] -->|verify SHA-256| OTA[/api/firmware/latest/]
    OTA -->|every 24 h| NODES[ESP32 nodes]
    GH -->|on launch| APP[Android app]
    SRV -->|new version| PWA[Browser dashboard<br/>refreshes itself]
```

| Part | How | Turn off |
|---|---|---|
| Server + dashboard | `watchtower` service in `docker-compose.yml` pulls new images nightly at 03:30 | Remove the `watchtower` service |
| Web dashboard in browsers | Network-first service worker, so the new version loads on next visit | n/a |
| Node firmware | Server downloads the newest `firmware-*.bin` release, checks it against its `.sha256`, then publishes it. Nodes check every 24 h. | *Settings → Automatic updates* |
| Android app | Checks GitHub Releases on launch and offers the new APK (one tap to install) | In the app's settings (Phase 3) |
| Update notices | Admin banner when a newer release exists | *Settings → Check for new releases* |

## Channels

*Stable* (default) gets tagged releases. *Beta* also gets pre-releases (`v1.2.0-beta.1`).

## Setting the release source

Set `UPDATE_REPO=owner/repo` in `.env`. Forks should point it at their own releases. `IMAGE` sets which container image Watchtower follows.

## Safety

- A firmware file is published to nodes **only** if its SHA-256 matches the checksum file from the same release. The same applies to the optional `firmware-X.Y.Z-factory.bin` (full image for the [[Flashing Nodes|Flash tab]]); OTA always uses the plain `firmware-X.Y.Z.bin`. Downloads are written to a temporary file and swapped in atomically.
- Nodes verify the SHA-256 again before flashing and keep the previous firmware if the new one fails to boot (ESP32 dual OTA partitions, Phase 2).
- Watchtower only touches containers labelled for it, so other containers on the machine are left alone.

## Updating by hand

```bash
docker compose pull && docker compose up -d
```
