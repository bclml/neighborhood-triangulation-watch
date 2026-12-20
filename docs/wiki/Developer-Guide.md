# Developer Guide

## Run from source

```bash
# API (port 8000)
cd server
pip install -r requirements-dev.txt
uvicorn app.main:app --reload

# Dashboard with hot reload (port 5173, proxies /api and /ws to 8000)
cd server/frontend
npm install
npm run dev
```

## Tests

```bash
cd server && pytest -q
```

| Test file | Covers |
|---|---|
| `test_tdoa.py` | Solver accuracy, echo rejection (also a benchmark) |
| `test_kits_vpn.py` | Stickers, owner claim and controls, Bluetooth rules, relay consent, VPN config, tunnel enforcement, server-to-server VPN |
| `test_engine.py` | API → engine → events, privacy of public views, indoor fallback, federation round trip and dedupe, sound-type switches, a real-time simulator run |

CI (`.github/workflows/server-tests.yml`) runs these and builds the dashboard on every push.

## Code tour

Start at the top of `server/app/engine.py`: its header explains the data flow. Then read [[Architecture]]. Every module begins with a **NOTE FOR CONTRIBUTORS** block, so please keep those up to date.

## Rules that must not break

1. No raw audio is stored or transmitted, ever.
2. Only `Engine.public_view()` builds public data. If you add a field that reveals a node's location or identity, strip it there.
3. Simulated nodes are never forwarded to federation peers.
4. Shown speeds are estimates. Never label anything "speeding".

## Common tasks

| Task | Where |
|---|---|
| New sound type | `catalog.py` + `frontend/src/api.ts` (see [[Sound Types]]) |
| New simulator scenario | `simulator.py` → `SCENARIOS` and `_build_schedule` |
| New setting | `db.DEFAULT_SETTINGS`, `api.SettingsIn`, `admin/Panels.tsx` |
| DB schema change | Append to `db.MIGRATIONS`. Never edit old entries. |
| New endpoint | `api.py` and the header map at its top, plus [[API Reference]] |

## Releasing

1. Tag `vX.Y.Z` on `main`.
2. `server-image.yml` builds and pushes the multi-arch image, and Watchtower installs it on servers.
3. (Phase 2) the firmware workflow attaches `firmware-X.Y.Z.bin` and `.sha256` to the release, and servers push it to nodes.
4. (Phase 3) the Android workflow attaches the APK.
