"""
The bot must only read from Docker: checked against a fake Docker API that records every request.
"""
import asyncio
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.handlers import CallbackHandlers
from bot.screens import Screens
from bot.services import DockerManager, DockerUnavailable
from bot.utils import decorators
from bot.utils import get_container_detail_keyboard, get_container_list_keyboard, get_main_menu_keyboard
from config import settings

API = "a" * 64
PUBLISH = "b" * 64
PORTAINER = "c" * 64

ALLOWED = re.compile(r"^(/v1\.\d+)?/(_ping|version|containers/json|events|containers/[0-9a-f]+/(stats|logs))$")


def _container(cid, name, state, status, service=None, project="shop"):
    labels = {"com.docker.compose.service": service, "com.docker.compose.project": project} if service else {}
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
    "networks": {"eth0": {"rx_bytes": 1024**2, "tx_bytes": 2048}, "eth1": {"rx_bytes": 1024**2, "tx_bytes": 0}},
    "blkio_stats": {"io_service_bytes_recursive": [
        {"op": "read", "value": 5 * 1024**2}, {"op": "write", "value": 1024**3}, {"op": "Read", "value": 1024**2},
    ]},
    "pids_stats": {"current": 12},
}


@pytest.fixture
def docker_api(monkeypatch):
    """Fake Docker API: answers the read-only calls, rejects the rest like the proxy does."""
    state = SimpleNamespace(requests=[], up=True, slow=0, containers=CONTAINERS)

    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            path = self.path.split("?")[0]
            state.requests.append((self.command, path))
            code, body = 403, {"message": "forbidden"}
            time.sleep(state.slow)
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


def _handlers():
    return CallbackHandlers(Screens(None, None, DockerManager(), None))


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


def test_a_repeated_service_shows_the_full_names_only_inside_its_project(docker_api):
    docker_api.containers = [
        _container("d" * 64, "uno-postgres-1", "running", "Up 1 hour", "postgres", "uno"),
        _container("e" * 64, "due-worker-1", "running", "Up 1 hour", "worker", "due"),
        _container("f" * 64, "due-worker-2", "running", "Up 1 hour", "worker", "due"),
    ]

    assert {c.name for c in DockerManager().list_containers()} == {"postgres", "due-worker-1", "due-worker-2"}


def test_docker_comes_back_after_a_failed_start(docker_api):
    manager = DockerManager()
    docker_api.up = False
    with pytest.raises(DockerUnavailable):
        manager.list_containers()

    docker_api.up = True
    assert len(manager.list_containers()) == 3


def test_long_names_are_not_cut_in_the_list():
    long_name = "shop-analytics-worker-1"
    container = SimpleNamespace(name=long_name, status="running", short_id="abc")

    markup = get_container_list_keyboard([container], "k", 0, 1)

    assert markup.inline_keyboard[0][0].text == f"🟢 {long_name}"


def test_detail_keyboard_has_no_actions():
    data = _callbacks(get_container_detail_keyboard("abc", "k"))

    assert data == ["docker_detail|abc", "docker_project|k|0", "cmd_docker", "menu_main"]


@pytest.mark.parametrize("action", ["start", "stop", "restart"])
async def test_action_from_an_old_message_does_nothing(docker_api, action):
    query, update = _press(f"docker_{action}|{API[:12]}")

    await _handlers().handle_callback(update, None)

    assert _forbidden(docker_api) == []
    assert "Comando non riconosciuto" in query.edit_message_text.call_args.args[0]


async def test_detail_page_shows_state_and_memory(docker_api):
    query, update = _press(f"docker_detail|{API[:12]}")

    await _handlers().handle_callback(update, None)

    text = query.edit_message_text.call_args.args[0]
    assert "shop-api-1" in text
    assert "Up 9 minutes (unhealthy)" in text
    assert "100.0 / 400 MB (25.0%)" in text
    assert "ricevuti 2.0 MB, inviati 2.0 KB" in text
    assert "letti 6.0 MB, scritti 1.0 GB" in text
    assert "<b>Processi:</b> 12" in text
    assert _forbidden(docker_api) == []


def test_menu_has_no_commands_that_need_host_access():
    data = _callbacks(get_main_menu_keyboard())

    assert "cmd_docker" in data
    assert not {"cmd_top", "cmd_network", "cmd_services"} & set(data)


async def _text_and_buttons(data):
    query, update = _press(data)
    await _handlers().handle_callback(update, None)
    call = query.edit_message_text.call_args
    return call.args[0], call.kwargs["reply_markup"]


async def test_docker_menu_groups_by_project(docker_api):
    text, markup = await _text_and_buttons("cmd_docker")

    assert [b.text for row in markup.inline_keyboard for b in row][:2] == ["📁 shop (1 su 2)", "📁 Altri container (1 su 1)"]
    assert "2 accesi" in text and "1 fermi" in text


async def test_a_project_shows_only_its_containers_and_the_detail_goes_back_to_it(docker_api):
    _, menu = await _text_and_buttons("cmd_docker")
    shop = _callbacks(menu)[0]
    _, project = await _text_and_buttons(shop)

    assert [b.text for row in project.inline_keyboard for b in row][:2] == ["🟢 api", "🔴 publish-worker"]
    assert "portainer" not in str(project)
    _, detail = await _text_and_buttons(_callbacks(project)[0])
    assert shop in _callbacks(detail)


async def test_long_project_names_fit_in_a_button(docker_api):
    docker_api.containers = [_container("d" * 64, "x-api-1", "running", "Up 1 hour", "api", "progetto-" * 20)]
    _, menu = await _text_and_buttons("cmd_docker")
    _, project = await _text_and_buttons(_callbacks(menu)[0])

    assert all(len(d.encode()) <= 64 for d in _callbacks(menu) + _callbacks(project))


async def test_pages_of_a_big_project(docker_api):
    docker_api.containers = [
        _container(f"{i:064x}", f"shop-s{i:02}-1", "running", "Up 1 hour", f"s{i:02}") for i in range(23)
    ]
    _, menu = await _text_and_buttons("cmd_docker")
    first = _callbacks(menu)[0]
    seen = []
    for page in range(3):
        _, markup = await _text_and_buttons(first.rsplit("|", 1)[0] + f"|{page}")
        seen += [b.text for row in markup.inline_keyboard for b in row if b.callback_data.startswith("docker_detail")]

    assert seen == [f"🟢 s{i:02}" for i in range(23)]


@pytest.mark.parametrize("data", ["docker_list", "docker_list|0", "docker_page|2"])
async def test_buttons_of_the_old_version_open_the_docker_menu(docker_api, data):
    text, _ = await _text_and_buttons(data)

    assert "Scegli un progetto" in text


async def test_a_screen_asks_docker_for_the_list_once(docker_api):
    await _text_and_buttons("cmd_docker")

    assert [p for _, p in docker_api.requests if p.endswith("/containers/json")] != []
    assert len([p for _, p in docker_api.requests if p.endswith("/containers/json")]) == 1


@pytest.mark.parametrize("data", ["cmd_docker", "docker_project|0|0", f"docker_detail|{API[:12]}"])
async def test_docker_not_answering_is_said_and_not_shown_as_an_empty_list(docker_api, data):
    docker_api.up = False

    text, markup = await _text_and_buttons(data)

    assert "Docker non risponde" in text
    assert data in _callbacks(markup)


async def test_the_bot_answers_while_docker_is_slow(docker_api):
    docker_api.slow = 0.5
    _, update = _press("cmd_docker")
    slow = asyncio.create_task(_handlers().handle_callback(update, None))
    await asyncio.sleep(0.05)
    query, other = _press("menu_main")
    began = time.monotonic()
    await _handlers().handle_callback(other, None)

    assert time.monotonic() - began < 0.2
    query.edit_message_text.assert_awaited_once()
    assert not slow.done()
    await slow
