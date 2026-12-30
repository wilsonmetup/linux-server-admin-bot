"""
The HTTP application: private read-only API under /api, and the built frontend.
Errors say a code and nothing else; the details stay in the log.
"""
import asyncio
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security.utils import get_authorization_scheme_param
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from bot.services import AlertManager, DockerUnavailable, MetricsHistory
from bot.services.docker_manager import count_states
from bot.services.metrics_history import CONTAINER_COLUMNS, step_for
from bot.utils import rate_limit_wait
from bot.webapp import schemas
from bot.webapp.auth import Authenticator, NotAllowed, NotAuthenticated
from bot.webapp.live import LiveData, in_thread
from bot.webapp.security import SecurityMiddleware
from config import get_logger, settings
from silenzia import Silence

logger = get_logger(__name__)

CONTAINER_ID = r"^[0-9a-f]{12,64}$"
CONTAINER_NAME = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,254}$"
RATE_PERIOD_SECONDS = 60
CODES = {404: "not_found", 405: "method_not_allowed", 422: "invalid_request", 429: "too_many_requests"}


def _error(status: int, code: str, headers: Optional[dict] = None) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status, headers=headers)


def _add_error_handlers(app: FastAPI) -> None:
    def add(kind: Any, status: int, code: str) -> None:
        async def answer(_: Request, error: Exception) -> Response:
            if status >= 500:
                logger.warning(f"Mini App answered {code}: {type(error).__name__}")
            return _error(status, code)

        app.add_exception_handler(kind, answer)

    async def http_error(_: Request, error: Any) -> Response:
        return _error(error.status_code, CODES.get(error.status_code, "error"), error.headers)

    add(NotAuthenticated, 401, "not_authenticated")
    add(NotAllowed, 403, "not_allowed")
    add(RequestValidationError, 422, "invalid_request")
    add(DockerUnavailable, 503, "docker_unavailable")
    add(sqlite3.Error, 503, "history_unavailable")
    add(asyncio.TimeoutError, 504, "timeout")
    add(Exception, 500, "internal_error")
    app.add_exception_handler(HTTPException, http_error)


def _api(
    auth: Authenticator, live: LiveData, alerts: AlertManager, history: MetricsHistory, silence: Silence
) -> APIRouter:
    started_at = datetime.now(timezone.utc)

    async def allowed_user(request: Request) -> None:
        scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
        if scheme.lower() != "bearer":
            raise NotAuthenticated
        user_id = auth.check_session(token)
        wait = rate_limit_wait(("webapp", user_id), settings.webapp_rate_limit, RATE_PERIOD_SECONDS)
        if wait:
            raise HTTPException(429, headers={"Retry-After": str(wait)})

    public = APIRouter(prefix="/api")
    private = APIRouter(dependencies=[Depends(allowed_user)])

    @public.get("/health")
    async def health() -> schemas.HealthOut:
        return schemas.HealthOut()

    @public.post("/session")
    async def session(body: schemas.LoginIn) -> schemas.SessionOut:
        user_id = auth.login(body.init_data)
        token, expires = auth.open_session(user_id)
        logger.info(f"Mini App opened by user {user_id}")
        return schemas.SessionOut(token=token, expires_at=schemas.from_ts(expires))

    @private.get("/overview")
    async def overview() -> schemas.OverviewOut:
        system, counts = await live.system(), None
        try:
            containers = await live.containers()
            counts = schemas.CountsOut(**count_states(containers), total=len(containers))
        except (DockerUnavailable, asyncio.TimeoutError):
            pass
        working, last = live.sampler.working, None
        try:
            last = await in_thread(history.last_ts)
        except (sqlite3.Error, OSError) as e:
            logger.warning(f"History not readable: {type(e).__name__}")
            working = False
        return schemas.OverviewOut(
            collected_at=datetime.now(timezone.utc),
            system=schemas.SystemOut.build(system),
            docker=schemas.DockerOut(available=counts is not None, counts=counts),
            history=schemas.CollectorOut(working=working, last_sample_at=schemas.maybe_ts(last)),
        )

    @private.get("/system")
    async def system() -> schemas.SystemOut:
        return schemas.SystemOut.build(await live.system())

    @private.get("/containers")
    async def containers() -> schemas.ContainersOut:
        found = await live.containers()
        return schemas.ContainersOut(
            usage_at=schemas.maybe_ts(live.sampler.loads_at),
            containers=[schemas.ContainerOut(**schemas.ContainerOut.fields_of(c, live.loads.get(c.id))) for c in found],
        )

    @private.get("/containers/{container_id}")
    async def container(container_id: Annotated[str, PathParam(pattern=CONTAINER_ID)]) -> schemas.ContainerDetailOut:
        detail = await live.container(container_id)
        if detail is None:
            raise HTTPException(404)
        return schemas.ContainerDetailOut.build(detail, live.loads.get(detail.id))

    @private.get("/history")
    async def series(
        metric: schemas.Metric,
        range: schemas.Range = "24h",
        container: Annotated[Optional[str], Query(pattern=CONTAINER_NAME)] = None,
    ) -> schemas.HistoryOut:
        if (metric in CONTAINER_COLUMNS) != (container is not None):
            raise HTTPException(422)
        seconds, end = schemas.RANGE_SECONDS[range], int(time.time())
        step = step_for(seconds, settings.metrics_interval_seconds, settings.history_max_points)
        found = await in_thread(history.series, metric, end - seconds, end, step, container or "")
        return schemas.HistoryOut(
            metric=metric,
            container=container,
            range=range,
            start=schemas.from_ts(end - seconds),
            end=schemas.from_ts(end),
            step_seconds=step,
            points=[schemas.PointOut(at=schemas.from_ts(p.ts), avg=p.avg, min=p.min, max=p.max) for p in found.points],
        )

    @private.get("/alerts")
    async def alert_list() -> schemas.AlertsOut:
        return schemas.AlertsOut(
            active=[schemas.AlertOut.build(a) for a in alerts.active()],
            ended=[schemas.AlertOut.build(a) for a in alerts.ended()],
            ended_known_since=started_at,
            thresholds=[schemas.ThresholdOut(type=kind.value, percent=p) for kind, p in alerts.thresholds.items()],
            check_interval_seconds=settings.alert_check_interval,
            silenced_until=schemas.maybe_ts(silence.until()) if silence.active() else None,
        )

    public.include_router(private)
    return public


def _add_frontend(app: FastAPI, folder: Path) -> None:
    """The page is asked again every time; its files have the hash of their content in the name."""
    index = folder / "index.html"
    if not index.is_file():
        logger.warning(f"Mini App frontend not found in {folder}")
        return

    class Assets(StaticFiles):
        def file_response(self, *args: Any, **kwargs: Any) -> Response:
            response = super().file_response(*args, **kwargs)
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return response

    app.mount("/assets", Assets(directory=folder / "assets"))

    @app.get("/{path:path}")
    async def page(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        return FileResponse(index)


def create_app(live: LiveData, alerts: AlertManager, history: MetricsHistory, silence: Silence) -> SecurityMiddleware:
    auth = Authenticator(
        settings.telegram_bot_token,
        settings.allowed_user_ids,
        settings.webapp_auth_max_age_seconds,
        settings.webapp_session_minutes * 60,
    )
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    _add_error_handlers(app)
    app.include_router(_api(auth, live, alerts, history, silence))
    _add_frontend(app, Path(settings.webapp_static_dir))
    return SecurityMiddleware(app)
