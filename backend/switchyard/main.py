"""Application factory. Run with: uvicorn switchyard.main:app"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from switchyard import __version__
from switchyard.api.routes import router
from switchyard.auth.ldap import LdapAuthenticator
from switchyard.auth.service import ensure_bootstrap_admin
from switchyard.core.config import Settings, get_settings
from switchyard.core.db import Database
from switchyard.core.metrics import Metrics, MetricsMiddleware

log = logging.getLogger("switchyard")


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
        yield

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
    app.state.ldap = ldap or (LdapAuthenticator(settings) if settings.ldap_enabled else None)

    app.add_middleware(MetricsMiddleware, metrics=app.state.metrics)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(router)
    app.add_api_route("/metrics", lambda: app.state.metrics.render(), include_in_schema=False)
    return app


def app() -> FastAPI:  # uvicorn --factory switchyard.main:app
    return create_app()
