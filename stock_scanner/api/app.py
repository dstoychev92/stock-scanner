"""Puts the web application together: the API and the built screens."""

import json
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.routing import APIRoute
from starlette.middleware.trustedhost import TrustedHostMiddleware

from stock_scanner.about import APP_NAME, app_version
from stock_scanner.alerts.notify import NotifierFactory, make_notifier
from stock_scanner.api.routes import api_router
from stock_scanner.check.run import CheckSources
from stock_scanner.config import REPO_ROOT, Settings
from stock_scanner.explain.selection import ModelFactory, make_explanation_model
from stock_scanner.jobs import PipelineJob
from stock_scanner.pipeline import (
    CompanyProviderFactory,
    ProfileProviderFactory,
    make_company_provider,
    make_price_provider,
    make_profile_provider,
)
from stock_scanner.prices.provider import PriceProvider
from stock_scanner.universe import UNIVERSE_DIR

WEB_DIST = REPO_ROOT / "web" / "dist"
NOT_BUILT = """The screens are not built yet. In the folder web/ run:

  pnpm install
  pnpm build

Then start the app again. The API is already available under /api.
"""


def create_app(
    settings: Settings,
    *,
    make_provider: Callable[[Settings], PriceProvider] = make_price_provider,
    make_company: CompanyProviderFactory = make_company_provider,
    make_explanations: ModelFactory = make_explanation_model,
    make_profiles: ProfileProviderFactory = make_profile_provider,
    make_alert_notifier: NotifierFactory = make_notifier,
    universe_dir: Path = UNIVERSE_DIR,
    web_dist: Path = WEB_DIST,
) -> FastAPI:
    """Create the application.

    Args:
        settings: Application settings.
        make_provider: Creates the price source of scans and checks; Yahoo if omitted.
        make_company: Creates the source of company data; Finnhub if omitted.
        make_explanations: Creates the writer of the explanations and checks; the one that
            the settings name if omitted.
        make_profiles: Creates the source of company profiles; Yahoo if omitted.
        make_alert_notifier: Creates what tells the user about new alerts after a scan; the
            notification centre of macOS if omitted.
        universe_dir: Folder with the member lists.
        web_dist: Folder with the built web app. It is looked for only once, here.
    """
    app = FastAPI(
        title=APP_NAME,
        version=app_version(),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        generate_unique_id_function=_operation_id,
    )
    # Other names would let a web page reach the app through a name that it controls.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    job = PipelineJob(
        settings,
        make_provider,
        universe_dir,
        make_company,
        make_explanations,
        make_profiles,
        make_alert_notifier,
    )

    def check_sources() -> CheckSources:
        return CheckSources(make_provider(settings), make_company, make_explanations, make_profiles)

    app.include_router(api_router(settings, job, universe_dir, check_sources))
    app.state.job = job

    if (web_dist / "index.html").is_file():
        app.frontend("/", directory=web_dist, fallback="index.html", check_dir=True)
    else:

        @app.get("/", include_in_schema=False, response_class=PlainTextResponse)
        def not_built() -> str:
            """Say how to build the screens."""
            return NOT_BUILT

    return app


def openapi_document(settings: Settings) -> str:
    """Return the description of the API from which the web app's types are generated."""
    return json.dumps(create_app(settings).openapi(), indent=2, ensure_ascii=False) + "\n"


def _operation_id(route: APIRoute) -> str:
    return route.name
