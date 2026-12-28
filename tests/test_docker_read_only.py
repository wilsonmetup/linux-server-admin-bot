"""
The bot must only read from Docker: checked against a fake Docker API that records every request.
"""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.handlers import CallbackHandlers
from bot.services import DockerManager
from bot.utils import decorators
from bot.utils import get_container_detail_keyboard, get_container_list_keyboard, get_main_menu_keyboard
from config import settings

API = "a" * 64
PUBLISH = "b" * 64
PORTAINER = "c" * 64

ALLOWED = re.compile(r"^(/v1\.\d+)?/(_ping|version|containers/json|containers/[0-9a-f]+/stats)$")


def _container(cid, name, state, status, service=None):
    labels = {"com.docker.compose.service": service} if service else {}
    return {
        "Id": cid,
        "Names": [f"/{name}"],
        "Image": "example:1",
        "State": state,
        "Status": status,
        "Created": 1798000000,
        "Labels": labels,
        "Ports": [{"PrivatePort": 80, "PublicPort": 8080, "Type": "tcp", "IP": "0.0.0.0"}],
        "NetworkSettings": {"Networks": {"net": {"IPAddress": "172.20.0.5"}}},
    }


CONTAINERS = [
    _container(PUBLISH, "shop-publish-worker-1", "exited", "Exited (137) 2 hours ago", "publish-worker"),
    _container(API, "shop-api-1", "running", "Up 9 minutes (unhealthy)", "api"),
    _container(PORTAINER, "portainer", "running", "Up 3 days"),
]

STATS = {
    "cpu_stats": {"cpu_usage": {"total_usage": 300}, "system_cpu_usage": 2000, "online_cpus": 2},
    "precpu_stats": {"cpu_usage": {"total_usage": 200}, "system_cpu_usage": 1000},
    "memory_stats": {
        "usage": 150 * 1024 * 1024,
        "limit": 400 * 1024 * 1024,
        "stats": {"inactive_file": 50 * 1024 * 1024},
    },
}


@pytest.fixture
def docker_api(monkeypatch):
    """Fake Docker API: answers the read-only calls, rejects the rest like the proxy does."""
    state = SimpleNamespace(requests=[], up=True, containers=CONTAINERS)

    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            path = self.path.split("?")[0]
            state.requests.append((self.command, path))
            code, body = 403, {"message": "forbidden"}
            if not state.up:
                code = 503
            elif self.command == "GET" and ALLOWED.match(path):
                code = 200
                if path.endswith("/version"):
                    body = {"ApiVersion": "1.44"}
                elif path.endswith("/containers/json"):
                    body = state.containers
                elif path.endswith("/stats"):
                    body = STATS
            data = b"OK" if path.endswith("/_ping") and code == 200 else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_DELETE = do_PUT = do_HEAD = _reply

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("DOCKER_HOST", f"tcp://127.0.0.1:{server.server_port}")
    yield state
    server.shutdown()


def _forbidden(state):
    return [r for r in state.requests if r[0] != "GET" or not ALLOWED.match(r[1])]


def _callbacks(markup):
    return [b.callback_data for row in markup.inline_keyboard for b in row]


def _press(data):
    query = SimpleNamespace(
        data=data,
        answer=AsyncMock(),
        edit_message_text=AsyncMock(),
        message=SimpleNamespace(photo=None),
    )
    update = SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=settings.allowed_user_ids[0], username="admin"),
        effective_chat=SimpleNamespace(type="private"),
    )
    return query, update


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    decorators._rate_limit_storage.clear()


def test_list_uses_only_allowed_calls(docker_api):
    containers = DockerManager().list_containers()

    assert _forbidden(docker_api) == []
    assert [(c.name, c.status, c.health) for c in containers] == [
        ("api", "running", "unhealthy"),
        ("portainer", "running", None),
        ("publish-worker", "exited", None),
    ]
    assert containers[0].ports == "8080→80/tcp"


def test_detail_uses_only_allowed_calls(docker_api):
    detail = DockerManager().get_container_by_id(API[:12])

    assert _forbidden(docker_api) == []
    assert detail.name == "shop-api-1"
    assert detail.uptime == "Up 9 minutes (unhealthy)"
    assert detail.ip_address == "172.20.0.5"
    assert detail.cpu_percent == 20.0
    assert (detail.memory_mb, detail.memory_limit_mb, detail.memory_percent) == (100.0, 400.0, 25.0)


@pytest.mark.parametrize("container_id", ["ffffffffffff", "", "a"])
def test_detail_of_unknown_container_is_none(docker_api, container_id):
    assert DockerManager().get_container_by_id(container_id) is None


def test_same_service_in_two_projects_shows_full_names(docker_api):
    docker_api.containers = [
        _container("d" * 64, "uno-postgres-1", "running", "Up 1 hour", "postgres"),
        _container("e" * 64, "due-postgres-1", "running", "Up 1 hour", "postgres"),
    ]

    names = [c.name for c in DockerManager().list_containers()]

    assert names == ["due-postgres-1", "uno-postgres-1"]


def test_docker_comes_back_after_a_failed_start(docker_api):
    manager = DockerManager()
    docker_api.up = False
    assert manager.is_available() is False

    docker_api.up = True
    assert manager.is_available() is True


def test_long_names_are_not_cut_in_the_list():
    long_name = "shop-analytics-worker-1"
    container = SimpleNamespace(name=long_name, status="running", short_id="abc")

    markup = get_container_list_keyboard([container], 0, 1, lambda s: "x")

    assert markup.inline_keyboard[0][0].text == f"x {long_name}"


def test_detail_keyboard_has_no_actions():
    data = _callbacks(get_container_detail_keyboard("abc"))

    assert data == ["docker_detail|abc", "docker_list|0", "cmd_docker", "menu_main"]


@pytest.mark.parametrize("action", ["start", "stop", "restart"])
async def test_action_from_an_old_message_does_nothing(docker_api, action):
    query, update = _press(f"docker_{action}|{API[:12]}")

    await CallbackHandlers(None, None, DockerManager()).handle_callback(update, None)

    assert _forbidden(docker_api) == []
    assert "Unknown action" in query.edit_message_text.call_args.args[0]


async def test_detail_page_shows_state_and_memory(docker_api):
    query, update = _press(f"docker_detail|{API[:12]}")

    await CallbackHandlers(None, None, DockerManager()).handle_callback(update, None)

    text = query.edit_message_text.call_args.args[0].replace("\\", "")
    assert "shop-api-1" in text
    assert "Up 9 minutes (unhealthy)" in text
    assert "100.0 / 400 MB (25.0%)" in text
    assert _forbidden(docker_api) == []


def test_menu_has_no_commands_that_need_host_access():
    data = _callbacks(get_main_menu_keyboard())

    assert "cmd_docker" in data
    assert not {"cmd_top", "cmd_network", "cmd_services"} & set(data)
