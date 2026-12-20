# Quick Start

Run the server and watch simulated sirens and bangs in about two minutes. No hardware needed.

## 1. Install Docker

- **Windows / macOS:** Docker Desktop.
- **Linux / Raspberry Pi OS (64-bit):** `curl -fsSL https://get.docker.com | sh`

## 2. Start the server

```bash
git clone https://github.com/your-org/neighborhood-triangulation-watch.git
cd neighborhood-triangulation-watch
docker compose up -d
```

This starts two containers:

| Container | Purpose |
|---|---|
| `ntw` | The server, the API and the dashboard on port **8000** |
| `ntw-updater` | Watchtower, which installs new server versions nightly (see [[Automatic Updates]]) |

## 3. First-run setup

Open **http://localhost:8000/admin** (or `http://<pi-address>:8000/admin`).

1. Read the Terms of Use shown on screen.
2. Tick **I accept** and choose an admin password (at least 10 characters).

> The server won't finish setup until the Terms are accepted. They explain your legal responsibilities as a host. See [[Privacy and Legal]].

## 4. Run a simulation

1. Pan the map to your area, or click a point.
2. Open the **Simulator** tab, pick a scenario (for example *siren* or *street racing*) and press **Start**.
3. Watch the map. Yellow ✕ marks show where the sound really was, and the table shows each method's error.

![Simulator running a siren scenario](images/admin-simulator-siren.png)

## 5. Look at the public map

Open **http://localhost:8000/**. This is what neighbours see. Node positions are shifted for privacy, node names are hidden, and every screen shows the 911 notice.

## Next steps

- Register real nodes: [[Dashboard Guide#nodes]] and flash them from the browser: [[Flashing Nodes]]
- Pair the Android app: [[Dashboard Guide#app-pairing]]
- Connect with a neighbouring server: [[Federation]]
- Put it on the internet safely: [[Configuration#exposing-the-server]]
