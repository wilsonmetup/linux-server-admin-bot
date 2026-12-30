"""
Login of the Mini App: only data signed by Telegram, recent, and of a listed user opens a session.
"""
import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest

from bot.webapp.auth import Authenticator, NotAllowed, NotAuthenticated

TOKEN, USER, NOW = "123456:finto", 7, 1_800_000_000

# Published example of the telegram-mini-apps documentation, not made with our code
EXAMPLE_TOKEN = "5768337691:AAH5YkoiEuPk8-FZa32hStHTqXiLPtAEhx8"
EXAMPLE = (
    "query_id=AAHdF6IQAAAAAN0XohDhrOrc&user=%7B%22id%22%3A279058397%2C%22first_name%22%3A%22Vladislav%22%2C%22"
    "last_name%22%3A%22Kibenko%22%2C%22username%22%3A%22vdkfrost%22%2C%22language_code%22%3A%22ru%22%2C%22"
    "is_premium%22%3Atrue%7D&auth_date=1662771648&hash=c501b71e775f74ce10e377dea85a7ea24ecd640b223ea86dfe453e0eaed2e2b2"
)


def signed(user=USER, at=NOW, token=TOKEN, **more):
    fields = {"auth_date": str(at), "query_id": "AA", "signature": "x-y_z", "user": json.dumps({"id": user}), **more}
    lines = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return urlencode({**fields, "hash": hmac.new(key, lines.encode(), hashlib.sha256).hexdigest()})


@pytest.fixture
def auth():
    return Authenticator(TOKEN, [USER], max_age=300, session_seconds=3600)


def test_the_published_example_is_accepted():
    assert Authenticator(EXAMPLE_TOKEN, [279058397], 300, 60).login(EXAMPLE, now=1662771700) == 279058397


def test_signed_data_of_a_listed_user_is_accepted(auth):
    assert auth.login(signed(), now=NOW + 10) == USER


@pytest.mark.parametrize("data", [
    "", "ciao", "hash=00", "user=%7B%7D&hash=zz",
    signed(token="654321:altro"),
    signed().replace("%22id%22%3A+7", "%22id%22%3A+8"),
    signed() + "&user=%7B%22id%22%3A8%7D",
    signed(user="x"),
])
def test_forged_or_broken_data_is_refused(auth, data):
    with pytest.raises(NotAuthenticated):
        auth.login(data, now=NOW)


@pytest.mark.parametrize("age, good", [(0, True), (330, True), (331, False), (-30, True), (-31, False)])
def test_only_recent_data_is_accepted(auth, age, good):
    if good:
        assert auth.login(signed(), now=NOW + age) == USER
    else:
        with pytest.raises(NotAuthenticated):
            auth.login(signed(), now=NOW + age)


def test_a_user_out_of_the_list_is_refused(auth):
    with pytest.raises(NotAllowed):
        auth.login(signed(user=8), now=NOW)


def test_a_session_lasts_its_time_and_not_more(auth):
    token, expires = auth.open_session(USER, now=NOW)
    assert expires == NOW + 3600
    assert auth.check_session(token, now=expires - 1) == USER
    with pytest.raises(NotAuthenticated):
        auth.check_session(token, now=expires)


@pytest.mark.parametrize("change", [
    lambda t: t.replace("7.", "8.", 1), lambda t: t[:-2] + "00" if t[-2:] != "00" else t[:-2] + "11",
    lambda t: "", lambda t: "..", lambda t: "7.99999999999.é", lambda t: t.split(".")[0],
])
def test_a_changed_session_is_refused(auth, change):
    with pytest.raises(NotAuthenticated):
        auth.check_session(change(auth.open_session(USER, now=NOW)[0]), now=NOW)


def test_a_session_ends_when_the_user_leaves_the_list_or_the_bot_token_changes(auth):
    token = auth.open_session(USER, now=NOW)[0]
    with pytest.raises(NotAllowed):
        Authenticator(TOKEN, [9], 300, 3600).check_session(token, now=NOW)
    with pytest.raises(NotAuthenticated):
        Authenticator("654321:altro", [USER], 300, 3600).check_session(token, now=NOW)
