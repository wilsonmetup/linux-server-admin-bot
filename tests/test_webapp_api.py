"""
API of the Mini App: nothing without a session, clear answers when Docker or the history are missing.
"""
import asyncio
import sqlite3
import time
from types import SimpleNamespace

import httpx
import pytest

from bot.services import AlertManager, DockerUnavailable, MetricsHistory, SystemMonitor
from bot.services.container_monitor import ContainerLoad
from bot.services.docker_manager import ContainerDetail
from bot.utils import decorators
from bot.webapp import create_app, live
from bot.webapp.live import LiveData
from config import settings
from config.constants import AlertType
from silenzia import Silence
from tests.test_metrics_history import host
from tests.test_webapp_auth import signed

API, STOPPED = "a" * 64, "b" * 64
USER = settings.allowed_user_ids[0]
PRIVATE = ["/api/overview", "/api/system", "/api/containers", f"/api/containers/{API[:12]}", "/api/history?metric=cpu", "/api/alerts"]


def _container(cid, name, status, text, health=None):
    return ContainerDetail(
        id=cid, short_id=cid[:12], name=name, full_name=f"shop-{name}-1", image="img", status=status, project="shop",
        health=health, service=name, status_text=text, network=(10, 20), processes=4, ip_address="172.20.0.5",
    )


class _Docker:
    def __init__(self):
        self.error, self.calls = None, 0
        self.all = [_container(API, "api", "running", "Up 2 hours (unhealthy)", "unhealthy"),
                    _container(STOPPED, "job", "exited", "Exited (137) 3 hours ago")]

    def list_containers(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.all

    def get_container_by_id(self, cid):
        return next((c for c in self.list_containers() if c.id.startswith(cid)), None)


@pytest.fixture
def world(tmp_path, monkeypatch):
    decorators._rate_limit_storage.clear()
    page = tmp_path / "web"
    (page / "assets").mkdir(parents=True)
    (page / "index.html").write_text("<html>app</html>")
    (page / "assets" / "app-1.js").write_text("1")
    monkeypatch.setattr(settings, "webapp_static_dir", str(page))
    load = ContainerLoad("shop-api-1", 12.34, 2, True, 512, 1024, True, API)
    sampler = SimpleNamespace(loads={API: load}, loads_at=time.time(), working=True)
    docker, alerts = _Docker(), AlertManager(80, 80, 90, confirm_checks=1)
    history = MetricsHistory(str(tmp_path / "h.sqlite3"), 30)
    app = create_app(LiveData(SystemMonitor(), docker, sampler), alerts, history, Silence(tmp_path))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://x")
    return SimpleNamespace(client=client, docker=docker, alerts=alerts, history=history, silence=Silence(tmp_path))


async def _login(world, user=USER, at=None):
    data = signed(user=user, at=int(at or time.time()), token=settings.telegram_bot_token)
    return await world.client.post("/api/session", json={"init_data": data})


@pytest.fixture
async def get(world):
    token = (await _login(world)).json()["token"]

    async def call(path):
        return await world.client.get(path, headers={"Authorization": f"Bearer {token}"})

    return call


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer 1.9999999999.00"}, {"Authorization": "Basic YTpi"}])
@pytest.mark.parametrize("path", PRIVATE)
async def test_nothing_is_told_without_a_session(world, path, headers):
    answer = await world.client.get(path, headers=headers)
    assert (answer.status_code, answer.json()) == (401, {"error": "not_authenticated"})


async def test_login_refuses_strangers_old_data_and_rubbish(world):
    assert (await _login(world, user=999)).status_code == 403
    assert (await _login(world, at=time.time() - 900)).status_code == 401
    rubbish = await world.client.post("/api/session", json={"init_data": 5, "secret": "abc"})
    assert (rubbish.status_code, rubbish.json()) == (422, {"error": "invalid_request"})


async def test_health_tells_nothing_else(world):
    assert (await world.client.get("/api/health")).json() == {"status": "ok"}


async def test_overview_has_the_server_the_counts_and_the_last_sample(world, get):
    world.history.add(1_800_000_000, host(), [])
    data = (await get("/api/overview")).json()
    assert data["docker"] == {
        "available": True, "counts": {"running": 1, "stopped": 1, "restarting": 0, "unhealthy": 1, "total": 2}
    }
    system = data["system"]
    assert system["memory"]["total_bytes"] > 0 and system["disk"]["free_bytes"] > 0 and system["cpu"]["cores"] > 0
    assert data["history"] == {"working": True, "last_sample_at": "2027-01-15T08:00:00Z"}
    assert data["collected_at"].endswith("Z")


async def test_docker_not_answering_is_said_and_the_server_is_still_shown(world, get):
    world.docker.error = DockerUnavailable()
    data = (await get("/api/overview")).json()
    assert data["docker"] == {"available": False, "counts": None} and data["system"]["cpu"]["cores"] > 0
    for path in ("/api/containers", f"/api/containers/{API}"):
        answer = await get(path)
        assert (answer.status_code, answer.json()) == (503, {"error": "docker_unavailable"})


async def test_containers_show_usage_against_their_limits(get):
    up, stopped = (await get("/api/containers")).json()["containers"]
    assert (up["cpu_percent"], up["memory_percent"], up["memory_limit_bytes"]) == (12.3, 50.0, 1024)
    assert (up["name"], up["full_name"], up["health"], up["exit_code"]) == ("api", "shop-api-1", "unhealthy", None)
    assert (stopped["state"], stopped["exit_code"], stopped["memory_percent"]) == ("exited", 137, None)


async def test_detail_adds_network_and_hides_the_address(get):
    answer = await get(f"/api/containers/{API[:12]}")
    assert (answer.json()["network_received_bytes"], answer.json()["processes"]) == (10, 4)
    assert "172.20.0.5" not in answer.text


@pytest.mark.parametrize("cid, status", [("c" * 12, 404), ("abc", 422), ("..%2f..%2fjson", 404), ("a" * 65, 422)])
async def test_unknown_and_invalid_containers(get, cid, status):
    assert (await get(f"/api/containers/{cid}")).status_code == status


async def test_history_gives_points_with_their_unit(world, get):
    now = int(time.time()) // 60 * 60
    world.history.add(now - 60, host(cpu=42), [("shop-api-1", 1.0, 75.0)])
    data = (await get("/api/history?metric=cpu&range=1h")).json()
    assert (data["unit"], data["step_seconds"]) == ("percent", 60) and len(data["points"]) <= 61
    assert [p["avg"] for p in data["points"] if p["avg"] is not None] == [42]
    data = (await get("/api/history?metric=container_memory&container=shop-api-1&range=30d")).json()
    assert [p["avg"] for p in data["points"] if p["avg"] is not None] == [75] and len(data["points"]) <= 301


async def test_new_history_is_empty_and_not_an_error(get):
    answer = await get("/api/history?metric=disk")
    assert (answer.status_code, answer.json()["points"]) == (200, [])


@pytest.mark.parametrize("query", [
    "", "metric=ts", "metric=cpu&range=99d", "metric=cpu&range=5y", "metric=container_cpu", "metric=cpu&container=a",
    "metric=container_cpu&container=a'--", "metric=container_cpu&container=../a",
])
async def test_wrong_history_requests_are_refused(get, query):
    answer = await get(f"/api/history?{query}")
    assert (answer.status_code, answer.json()) == (422, {"error": "invalid_request"})


async def test_errors_of_the_database_are_not_explained_to_the_client(world, get, monkeypatch):
    def broken(*_):
        raise sqlite3.OperationalError("disk I/O error in /data/secret")

    monkeypatch.setattr(world.history, "series", broken)
    monkeypatch.setattr(world.history, "last_ts", broken)
    answer = await get("/api/history?metric=cpu")
    assert (answer.status_code, answer.json()) == (503, {"error": "history_unavailable"})
    assert (await get("/api/overview")).json()["history"] == {"working": False, "last_sample_at": None}


async def test_unexpected_errors_are_not_explained_either(world, get):
    world.docker.error = RuntimeError("token 123")
    answer = await get("/api/containers")
    assert (answer.status_code, answer.json()) == (500, {"error": "internal_error"})
    assert "Content-Security-Policy" in answer.headers


async def test_a_reading_that_hangs_ends_with_a_timeout(world, get, monkeypatch):
    monkeypatch.setattr(live, "TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(world.docker, "get_container_by_id", lambda _: time.sleep(0.3))
    assert (await get(f"/api/containers/{API}")).status_code == 504


async def test_many_pages_ask_docker_once(world, get):
    await asyncio.gather(*(get("/api/containers") for _ in range(5)))
    assert world.docker.calls == 1


async def test_alerts_open_ended_and_thresholds(world, get):
    world.alerts.check(AlertType.CONTAINER_MEMORY, 97.0, "detail", "shop-api-1")
    world.alerts.check(AlertType.CPU, 91.0)
    world.alerts.check(AlertType.CPU, 10.0)
    world.silence.start(60)
    data = (await get("/api/alerts")).json()
    assert [(a["type"], a["subject"], a["ended_at"]) for a in data["active"]] == [("container_memory", "shop-api-1", None)]
    assert [a["type"] for a in data["ended"]] == ["cpu"] and data["ended"][0]["ended_at"]
    assert {"type": "container_memory", "percent": 95.0} in data["thresholds"] and data["silenced_until"]


async def test_too_many_calls_must_wait_and_the_commands_of_the_bot_do_not(world, get, monkeypatch):
    monkeypatch.setattr(settings, "webapp_rate_limit", 2)
    codes = [(await get("/api/alerts")).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert int((await get("/api/alerts")).headers["Retry-After"]) > 0
    assert decorators.rate_limit_wait(USER, 1, 60) == 0


async def test_there_are_only_reading_calls_and_no_description_of_the_api(world, get):
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert (await get(path)).text == "<html>app</html>"
    assert (await get("/api/nothing")).status_code == 404
    for method in ("POST", "DELETE", "PUT"):
        answer = await world.client.request(method, "/api/containers", content=b"")
        assert answer.status_code == 405


async def test_a_big_or_endless_body_is_refused(world):
    async def pieces():
        yield b"x"

    for content in (b"x" * 20_000, pieces()):
        assert (await world.client.post("/api/session", content=content)).status_code == 413


async def test_page_and_files_have_the_right_cache_and_headers(world, get):
    page, script, data = [await get(p) for p in ("/docker", "/assets/app-1.js", "/api/alerts")]
    assert page.text == "<html>app</html>"
    assert (page.headers["Cache-Control"], data.headers["Cache-Control"]) == ("no-store", "no-store")
    assert "immutable" in script.headers["Cache-Control"]
    assert "frame-ancestors https://web.telegram.org" in page.headers["Content-Security-Policy"]
    assert (await get("/assets/..%2f..%2fh.sqlite3")).status_code == 404
    assert "SQLite" not in (await get("/h.sqlite3")).text
