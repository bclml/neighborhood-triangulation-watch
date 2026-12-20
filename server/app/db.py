"""
SQLite storage layer.

NOTE FOR CONTRIBUTORS
---------------------
* One file (`DATA_DIR/tracker.db`) holds everything, so a neighbourhood host
  can back up the whole server by copying one file.
* We use the standard-library `sqlite3` module with a single shared
  connection guarded by a lock. Traffic is small (a few detections per second
  at most), so this is simpler and safer than a connection pool.
* Spatialite is loaded *if available* (the Docker image installs it). Nothing
  in the core depends on it yet: distance maths is done in NumPy because the
  grouping radius is tiny (1.5 km). Spatialite is there for future spatial
  queries (e.g. "events inside this polygon") without a schema change.
* Exact node coordinates are stored in `nodes.lat/lon` and must NEVER leave
  the server except through admin-only endpoints or federation to peers an
  admin has marked as trusted. Public views use `fuzz_lat/fuzz_lon`.
* Schema changes: add a new numbered entry to `MIGRATIONS`. Never edit an
  old one, because existing servers have already run it.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

log = logging.getLogger(__name__)

# Runtime settings and their defaults. Edited from the admin dashboard.
DEFAULT_SETTINGS: dict[str, Any] = {
    "server_name": "Neighbourhood Acoustic Tracker",
    # Privacy radius (metres) for public node positions. Clamped to 150-300.
    "fuzz_radius_m": 200,
    # Air temperature used for the speed of sound.
    "temperature_c": 15.0,
    # If true, anyone can open the live map without the guest key.
    "public_map_open": True,
    # Show the exact impulse class (firework / gunshot / impulsive_bang) on
    # public and guest views. If false, public views show "impulsive_bang".
    "public_show_impulse_class": True,
    # Optional default map / simulator centre [lat, lon]. None = admin picks.
    "demo_center": None,
    # Sound types this server recognizes and triangulates. Detections of any
    # other type are discarded at ingest. None = catalog defaults.
    "enabled_types": None,
    # Sound types hidden from public/guest views (admins always see all).
    # Default: ambient sounds and plain vehicle pass-bys. See catalog.py.
    "hidden_public_types": None,     # None = catalog defaults
    # Vehicles tracked faster than this get the "fast_vehicle" tag.
    "fast_vehicle_kmh": 70,
    "public_show_fast_vehicles": True,
    # Automatic updates (see updater.py).
    "update_check": True,            # check GitHub Releases daily
    "auto_update_firmware": True,    # download + publish new node firmware
    "update_channel": "stable",      # "stable" or "beta"
}

MIGRATIONS: list[str] = [
    # 1: initial schema
    """
    CREATE TABLE IF NOT EXISTS settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL              -- JSON-encoded
    );

    CREATE TABLE IF NOT EXISTS nodes (
        id            TEXT PRIMARY KEY,  -- e.g. "node-3f9a" or "peer:<server>:<node>"
        name          TEXT NOT NULL,
        token_hash    TEXT,              -- sha256 of device token (NULL for remote nodes)
        origin        TEXT NOT NULL DEFAULT 'local',  -- 'local' or peer server id
        lat           REAL,              -- EXACT last GPS position (private!)
        lon           REAL,
        fallback_lat  REAL,              -- manually registered address (indoor nodes)
        fallback_lon  REAL,
        fuzz_lat      REAL,              -- privacy-fuzzed position (public)
        fuzz_lon      REAL,
        precise       INTEGER NOT NULL DEFAULT 1,  -- 0 if coords already fuzzed by a peer
        gps_lock      INTEGER NOT NULL DEFAULT 0,
        pps_synced    INTEGER NOT NULL DEFAULT 0,
        simulated     INTEGER NOT NULL DEFAULT 0,
        firmware      TEXT,
        last_seen     REAL,
        created       REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS detections (
        id                   INTEGER PRIMARY KEY AUTOINCREMENT,
        node_id              TEXT NOT NULL,
        origin               TEXT NOT NULL DEFAULT 'local',
        origin_detection_id  TEXT,       -- id on the originating server (federation dedupe)
        event_type           TEXT NOT NULL,
        confidence           REAL NOT NULL,
        peak_db              REAL,
        onset_us             INTEGER NOT NULL,  -- UTC microseconds
        lat                  REAL NOT NULL,
        lon                  REAL NOT NULL,
        precise              INTEGER NOT NULL,  -- usable for TDOA?
        pps_synced           INTEGER NOT NULL,
        extra                TEXT,             -- JSON: siren landmarks, pattern...
        received             REAL NOT NULL,
        event_id             TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_det_received ON detections(received);

    CREATE TABLE IF NOT EXISTS events (
        id             TEXT PRIMARY KEY,
        kind           TEXT NOT NULL,    -- 'siren' | 'impulse'
        event_type     TEXT NOT NULL,    -- siren | firework | gunshot | impulsive_bang
        mode           TEXT NOT NULL,    -- tdoa | landmark_tdoa | loudness | heatmap
        lat            REAL,
        lon            REAL,
        uncertainty_m  REAL,
        confidence     REAL NOT NULL,
        node_count     INTEGER NOT NULL,
        synced_count   INTEGER NOT NULL,
        t_us           INTEGER NOT NULL, -- estimated emission time (UTC us)
        track_id       TEXT,
        created        REAL NOT NULL,
        data           TEXT NOT NULL     -- JSON: full event payload (admin view)
    );
    CREATE INDEX IF NOT EXISTS idx_events_created ON events(created);

    CREATE TABLE IF NOT EXISTS peers (
        id               TEXT PRIMARY KEY,
        name             TEXT NOT NULL,
        url              TEXT,            -- base URL for outbound forwarding (NULL = inbound only)
        role             TEXT NOT NULL,   -- 'peer' (bi-directional) | 'hub' (we send up) | 'spoke' (they send to us)
        inbound_key_hash TEXT,            -- sha256 of the key THEY use to call US
        outbound_key     TEXT,            -- key WE present to THEM (must be stored in clear)
        send_exact       INTEGER NOT NULL DEFAULT 0,  -- trusted peer: share exact coordinates
        enabled          INTEGER NOT NULL DEFAULT 1,
        last_ok          REAL,
        last_error       TEXT,
        created          REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS federation_seen (
        origin               TEXT NOT NULL,
        origin_detection_id  TEXT NOT NULL,
        seen                 REAL NOT NULL,
        PRIMARY KEY (origin, origin_detection_id)
    );

    CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY,
        expires    REAL NOT NULL
    );
    """,
]


class Database:
    """Thin thread-safe wrapper around one SQLite connection."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._try_load_spatialite()
        self._migrate()

    # -- setup ---------------------------------------------------------------

    def _try_load_spatialite(self) -> None:
        try:
            self.conn.enable_load_extension(True)
            self.conn.load_extension("mod_spatialite")
            log.info("Spatialite loaded")
        except Exception:  # noqa: BLE001 - optional dependency
            log.info("Spatialite not available; continuing without it")
        finally:
            try:
                self.conn.enable_load_extension(False)
            except Exception:  # noqa: BLE001
                pass

    def _migrate(self) -> None:
        with self._lock:
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            for i, sql in enumerate(MIGRATIONS[version:], start=version + 1):
                log.info("Applying DB migration %d", i)
                self.conn.executescript(sql)
                self.conn.execute(f"PRAGMA user_version={i}")

    # -- generic helpers -----------------------------------------------------

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.conn.execute(sql, tuple(params))

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        with self._lock:
            row = self.conn.execute(sql, tuple(params)).fetchone()
            return dict(row) if row else None

    def all(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    # -- settings ------------------------------------------------------------

    def get_settings(self) -> dict[str, Any]:
        out = dict(DEFAULT_SETTINGS)
        for row in self.all("SELECT key, value FROM settings"):
            out[row["key"]] = json.loads(row["value"])
        return out

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        if row is None:
            return DEFAULT_SETTINGS.get(key, default)
        return json.loads(row["value"])

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )

    # -- housekeeping --------------------------------------------------------

    def prune(self, older_than_s: float) -> None:
        """Delete old detections/events so the file doesn't grow forever."""
        cutoff = time.time() - older_than_s
        self.execute("DELETE FROM detections WHERE received < ?", (cutoff,))
        self.execute("DELETE FROM events WHERE created < ?", (cutoff,))
        self.execute("DELETE FROM federation_seen WHERE seen < ?", (cutoff,))
        self.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
