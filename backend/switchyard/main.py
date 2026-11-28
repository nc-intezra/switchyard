"""Application factory. Run with: uvicorn switchyard.main:app"""

import asyncio
import contextlib
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from switchyard import __version__
from switchyard.api.change_routes import router as change_router
from switchyard.api.datacenter_routes import router as datacenter_router
from switchyard.api.deps import metrics_user
from switchyard.api.inventory_routes import router as inventory_router
from switchyard.api.routes import router
from switchyard.auth.ldap import LdapAuthenticator
from switchyard.auth.service import ensure_bootstrap_admin
from switchyard.changes.service import recover_interrupted
from switchyard.core.config import Settings, get_settings
from switchyard.core.db import Database
from switchyard.core.metrics import Metrics, MetricsMiddleware
from switchyard.core.secrets import SecretBox
from switchyard.inventory.netbox import NetBoxClient
from switchyard.inventory.sync import SyncBusy, run_sync

log = logging.getLogger("switchyard")


async def _sync_loop(app: FastAPI, settings: Settings) -> None:
    """Sync from NetBox on start and then every netbox_sync_interval_minutes."""
    interval = settings.netbox_sync_interval_minutes * 60

    def once() -> None:
        transport = getattr(app.state, "netbox_transport", None)  # set by tests
        client = NetBoxClient.from_settings(settings, transport=transport)
        try:
            with app.state.db.sessionmaker() as db, contextlib.suppress(SyncBusy):
                run_sync(db, settings, trigger="schedule", actor="scheduler", client=client)
        finally:
            client.close()

    while True:
        try:
            await asyncio.to_thread(once)
        except Exception:
            log.exception("Scheduled NetBox sync crashed")
        await asyncio.sleep(interval)


def create_app(
    settings: Settings | None = None,
    ldap: LdapAuthenticator | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    if settings.secret_key.get_secret_value() == "change-me":
        log.warning("SWITCHYARD_SECRET_KEY is not set; using an insecure default")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with app.state.db.sessionmaker() as db:
            ensure_bootstrap_admin(db, settings)
            if recover_interrupted(db):
                log.warning("Marked changes interrupted by the last shutdown as failed")
        task = None
        if (
            settings.netbox_url
            and settings.netbox_token
            and settings.netbox_sync_interval_minutes > 0
        ):
            task = asyncio.create_task(_sync_loop(app, settings))
        yield
        app.state.jobs.shutdown(wait=False, cancel_futures=True)
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="Switchyard",
        version=__version__,
        description="Configure enterprise switches and routers, one at a time or as groups.",
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = Database(settings.database_url)
    app.state.metrics = Metrics()
    key = settings.credential_key.get_secret_value() if settings.credential_key else None
    app.state.secrets = SecretBox(key)
    if not app.state.secrets.available:
        log.warning("SWITCHYARD_CREDENTIAL_KEY is not set; device credentials can't be stored")
    # Background change jobs (dry-run, apply, rollback). Each job fans out to devices itself.
    app.state.jobs = ThreadPoolExecutor(max_workers=4, thread_name_prefix="change")
    app.state.ldap = ldap or (LdapAuthenticator(settings) if settings.ldap_enabled else None)

    app.add_middleware(MetricsMiddleware, metrics=app.state.metrics)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(router)
    app.include_router(inventory_router)
    app.include_router(change_router)
    app.include_router(datacenter_router)
    app.add_api_route(
        "/metrics",
        lambda: app.state.metrics.render(),
        dependencies=[Depends(metrics_user)],
        include_in_schema=False,
    )
    return app


def app() -> FastAPI:  # uvicorn --factory switchyard.main:app
    return create_app()
