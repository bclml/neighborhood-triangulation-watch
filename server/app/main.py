"""
Application entry point.

Run locally:   uvicorn app.main:app --reload        (from the /server folder)
Run in Docker: docker compose up -d                 (from the repository root)

NOTE FOR CONTRIBUTORS
---------------------
`AppContext` bundles the long-lived services (database, engine, federation,
simulator, WebSocket hub). It is created once at startup and reached from
route handlers through `request.app.state.ctx`. Tests build their own
context with `create_app(data_dir=...)`, so nothing here may rely on global
state.

Static files:
    /         React dashboard (server/frontend, built by Vite)
    /flash    redirects to the Flash tab of the admin console (browser flasher)
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config
from .api import router
from .api_ext import router as ext_router
from .db import Database
from .engine import Engine
from .federation import FederationService
from .kits import KitService
from .simulator import Simulator
from .updater import Updater
from .vpn import VPNManager
from .ws import LiveHub

log = logging.getLogger("tracker")


@dataclass
class AppContext:
    db: Database
    hub: LiveHub
    engine: Engine
    federation: FederationService
    simulator: Simulator
    updater: Updater
    vpn: VPNManager
    kits: KitService
    secret: bytes


def _load_secret(data_dir: Path) -> bytes:
    """Per-server random secret used for privacy fuzzing.

    Kept in its own file, so that a copied/leaked database alone doesn't
    reveal how node positions were fuzzed. Never commit or share this file.
    """
    path = data_dir / "server.secret"
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(secrets.token_bytes(32))
        with contextlib.suppress(OSError):
            path.chmod(0o600)
    return path.read_bytes()


def _first_run(db: Database) -> None:
    if not db.get_setting("server_id"):
        db.set_setting("server_id", "srv-" + secrets.token_hex(4))
    if not db.get_setting("guest_key"):
        db.set_setting("guest_key", auth.new_token(18))
    if config.BOOTSTRAP_ADMIN_PASSWORD and not db.get_setting("admin_password_hash"):
        # Using the env var counts as accepting the Terms (documented in README).
        db.set_setting("admin_password_hash", auth.hash_password(config.BOOTSTRAP_ADMIN_PASSWORD))
        db.set_setting("terms_accepted", {"version": "env-bootstrap"})
        log.info("Admin password set from ADMIN_PASSWORD environment variable")


def build_context(data_dir: Path) -> AppContext:
    db = Database(data_dir / "tracker.db")
    _first_run(db)
    secret = _load_secret(data_dir)
    hub = LiveHub()
    engine = Engine(db, hub, secret)
    federation = FederationService(db, engine)
    simulator = Simulator(db, engine, hub, federation)
    vpn = VPNManager(db, data_dir)
    federation.vpn = vpn
    kits = KitService(db, engine, vpn)
    vpn.apply()   # make sure the sidecar has a current config after restarts
    return AppContext(db, hub, engine, federation, simulator, Updater(db), vpn, kits, secret)


def create_app(data_dir: Path | None = None, start_background: bool = True) -> FastAPI:
    data_dir = Path(data_dir or config.DATA_DIR)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        c = build_context(data_dir)
        app.state.ctx = c
        tasks = []
        if start_background:
            tasks = [asyncio.create_task(c.engine.run()), asyncio.create_task(c.federation.run()),
                     asyncio.create_task(c.updater.run())]
        try:
            yield
        finally:
            await c.simulator.stop()
            for t in tasks:
                t.cancel()

    app = FastAPI(title="Neighborhood Triangulation Watch", version="0.1.0", lifespan=lifespan)
    app.include_router(router)
    app.include_router(ext_router)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    # --- /flash: the browser flasher is the "Flash" tab of the admin console --
    @app.get("/flash", include_in_schema=False)
    @app.get("/flash/", include_in_schema=False)
    def flash_redirect():
        return RedirectResponse("/admin?tab=flash")

    # --- React dashboard (single-page app with client-side routing) ---------
    dist = config.FRONTEND_DIST
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            f = (dist / path).resolve()
            if path and f.is_file() and dist.resolve() in f.parents and f.name != "index.html":
                return FileResponse(f)
            # index.html must be re-checked on every load, or browsers keep running an
            # old dashboard after an update (the /assets files are content-hashed).
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
    return app


logging.basicConfig(level=config.LOG_LEVEL.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
