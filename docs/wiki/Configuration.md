# Configuration

## Environment variables (`.env` next to `docker-compose.yml`)

| Variable | Default | Purpose |
|---|---|---|
| `IMAGE` | `ghcr.io/your-org/neighborhood-triangulation-watch:latest` | Server image to run and auto-update |
| `PORT` | `8000` | Host port |
| `ADMIN_PASSWORD` | empty | Skip the web setup. **Setting it means you accept the Terms of Use.** |
| `PUBLIC_URL` | empty | Public address, used in QR codes |
| `UPDATE_REPO` | empty | `owner/repo` for release checks |
| `TZ` | `UTC` | Watchtower schedule time zone |
| `LOG_LEVEL` | `info` | `debug` / `info` / `warning` |
| `COMPOSE_PROFILES` | empty | `vpn` to run the WireGuard sidecar |
| `VPN_PORT` | `51820` | Published UDP port (must match *Settings → VPN port*) |
| `VPN_IMAGE` | `ghcr.io/your-org/…-vpn:latest` | Sidecar image |

## Runtime settings (Admin → Settings)

| Setting | Default | Notes |
|---|---|---|
| Server name | "Neighborhood Triangulation Watch" | |
| Privacy radius | 200 m | 150–300 m |
| Air temperature | 15 °C | Speed of sound. 10 °C off is about a 1.8 % position error. |
| Public map open | on | Off = viewers need the guest key |
| Show exact bang type publicly | on | Off = every bang shows as "Bang" |
| Sound types | all except dog barking | Recognize and Public per type, see [[Sound Types]] |
| Fast vehicle threshold | 70 km/h | |
| Show fast-vehicle tags publicly | on | |
| Default map centre | none | Click the map, then *Use clicked point* |
| Bluetooth pairing window | 10 s, no password, every power-on | See [[Neighbour Node Setup]] |
| Master Bluetooth password | not set | Operator recovery, stored hashed |
| Relay mesh | on, allowed by default, 3 hops | Owners must also opt in. See [[Relay Mesh]]. |
| VPN | off | Public address, port, nodes default. See [[VPN]]. |
| Automatic updates | on, stable | See [[Automatic Updates]] |

## Fixed constants (`server/app/config.py`)

| Constant | Value |
|---|---|
| Grouping radius | 1.5 km |
| Grouping window | 4.5 s |
| Federation max hops | 2 |
| Replay history | 1 hour |
| Data retention | 6 hours |

## Exposing the server

To make the map reachable from the internet:

- Put it behind **HTTPS**: a reverse proxy such as Caddy or Nginx, or a tunnel such as Cloudflare Tunnel.
- Set `PUBLIC_URL` to the HTTPS address.
- Use a strong admin password, and consider turning *Public map open* off and sharing the guest key instead.
- Back up the `tracker-data` volume, which includes `server.secret`.
