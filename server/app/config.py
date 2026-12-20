"""
Server configuration.

NOTE FOR CONTRIBUTORS
---------------------
Two kinds of settings live in this project:

1. *Deployment* settings (this file) come from environment variables and are
   fixed for the life of the process: where the database lives, an optional
   bootstrap admin password, log level. Change them in docker-compose.yml.

2. *Runtime* settings (privacy radius, temperature, public map access, demo
   centre...) are stored in the SQLite `settings` table and edited from the
   admin dashboard. See `db.DEFAULT_SETTINGS`.

Physical constants used by the localization engine are also defined here so
every module agrees on them.
"""
from __future__ import annotations

import os
from pathlib import Path

# --- Deployment settings (environment variables) ---------------------------

# Folder holding the SQLite file, firmware binaries, and the server secret.
# In Docker this is a named volume mounted at /data.
DATA_DIR = Path(os.environ.get("DATA_DIR", "./data")).resolve()

# Optional: set an admin password on first boot instead of using the web setup
# screen. Ignored once a password exists in the database.
BOOTSTRAP_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or None

# Public URL of this server (used in QR pairing codes and federation).
# If empty, the dashboard falls back to the URL the browser is using.
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")

# Built React dashboard. The Dockerfile copies the Vite build output here.
FRONTEND_DIST = Path(
    os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parent.parent / "frontend" / "dist")
)

LOG_LEVEL = os.environ.get("LOG_LEVEL", "info")

# --- Event grouping (from the project brief) -------------------------------

# Detections farther apart than this from a cluster's first node are never
# grouped into the same acoustic event.
GROUP_RADIUS_M = 1500.0

# Sound needs ~4.4 s to cross 1.5 km, so 4.5 s is the longest gap that can
# separate two nodes hearing the same bang. A cluster stays open this long.
GROUP_WINDOW_S = 4.5

# Extra slack (seconds) allowed on top of the physical travel-time limit when
# deciding if two impulse detections could be the same bang. Covers clock
# jitter and onset-picking error.
TIMING_SLACK_S = 0.05

# --- Privacy (from the project brief) -------------------------------------

FUZZ_RADIUS_MIN_M = 150
FUZZ_RADIUS_MAX_M = 300

# --- Federation ------------------------------------------------------------

# A forwarded detection is dropped after this many server-to-server hops.
# Prevents infinite loops in peer-to-peer meshes.
FEDERATION_MAX_HOPS = 2

# How long event history is kept for the 1-hour replay slider (plus margin).
HISTORY_SECONDS = 3600
RETENTION_SECONDS = 6 * 3600


def speed_of_sound(temp_c: float) -> float:
    """Speed of sound in dry air (m/s) for a given air temperature (°C).

    Standard linear approximation, accurate to ~0.1% between -20 and +40 °C.
    A 10 °C error shifts the speed by ~6 m/s (~1.8%), which scales TDOA
    position error by the same fraction, so admins should set a rough local
    temperature in Settings.
    """
    return 331.3 + 0.606 * temp_c
