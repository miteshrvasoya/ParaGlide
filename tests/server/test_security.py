"""Sign-in tokens, limits and what reaches the log."""

import base64
import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).parent))

from test_session import HELLO, FakeLLM, FakeTranscriber, until  # noqa: E402

from airhail_server import session as session_module  # noqa: E402
from airhail_server.app import create_app  # noqa: E402
from airhail_server.auth import TokenError, check_token, make_token  # noqa: E402
from airhail_server.config import Settings, parse_keys, parse_secrets  # noqa: E402
from airhail_server.limits import Bucket, Limits  # noqa: E402

KEY, SECRET = "pk_acme", "s" * 40
ORIGIN = {"origin": "https://acme.example"}


def make(llm=None, transcriber=None, log=lambda m: None, **settings):
    s = Settings(stt=False, llm=False, demo=False, keys={KEY: ["https://acme.example"]},
                 secrets={KEY: SECRET}, **settings)
    return TestClient(create_app(s, llm=llm, transcriber=transcriber, log=log))


def connect(c, key=KEY, headers=ORIGIN):
    return c.websocket_connect(f"/v1/session?key={key}", headers=headers)


def token(user="u1", **kw):
    return make_token(SECRET, KEY, user, **kw)


def closed_with(ws) -> int:
    with pytest.raises(WebSocketDisconnect) as e:
        for _ in range(1000):
            ws.receive_json()
    return e.value.code


def forge(header, claims, signature=b"x"):
    enc = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return ".".join([enc(json.dumps(header).encode()), enc(json.dumps(claims).encode()), enc(signature)])


# -- tokens ------------------------------------------------------------------------

def test_valid_token():
    user, exp = check_token(token("मोहन", seconds=60), SECRET, KEY)
    assert user == "मोहन" and exp > time.time()


@pytest.mark.parametrize("bad", [
    None, "", 5, {}, "abc", "a.b.c", "....", "ü.ü.ü", "x" * 5000,
    forge({"alg": "none"}, {"aud": KEY, "sub": "u", "exp": 9e9}, b""),
    forge({"alg": "HS256"}, {"aud": KEY, "sub": "u", "exp": 9e9}),
    make_token("t" * 40, KEY, "u1"),                       # another secret
    make_token(SECRET, "pk_other", "u1"),                  # another app
    make_token(SECRET, KEY, "u1", seconds=-60),            # expired
    make_token(SECRET, KEY, "u1", seconds=86400),          # valid for far too long
    make_token(SECRET, KEY, ""),                           # nobody
])
def test_bad_tokens_are_refused(bad):
    with pytest.raises(TokenError):
        check_token(bad, SECRET, KEY)
    with make() as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": bad})
        assert closed_with(ws) == 4403


def test_changed_token_is_refused():
    head, claims, sig = token("u1").split(".")
    other = token("admin").split(".")[1]
    with pytest.raises(TokenError):
        check_token(f"{head}.{other}.{sig}", SECRET, KEY)


def test_nan_and_true_are_not_expiry_times():
    from airhail_server.auth import _b64, _sign
    for exp in ("NaN", "Infinity", "true", '"9999999999"', "null"):
        body = _b64(b'{"alg":"HS256"}') + "." + _b64(
            f'{{"aud":"{KEY}","sub":"u","exp":{exp}}}'.encode())
        with pytest.raises(TokenError):
            check_token(f"{body}.{_b64(_sign(SECRET, body))}", SECRET, KEY)


def test_nothing_works_before_signing_in():
    with make() as c, connect(c) as ws:
        ws.send_json({"type": "text", "text": "open sales invoices"})
        assert ws.receive_json()["type"] == "error"
        ws.send_bytes(bytes(100))
        assert closed_with(ws) == 4403


def test_one_user_cannot_continue_anothers_conversation():
    with make() as c:
        with connect(c) as ws:
            ws.send_json({**HELLO, "token": token("alice")})
            resume = until(ws, "ready")[0]["resume"]
        with connect(c) as ws:
            ws.send_json({**HELLO, "token": token("mallory"), "resume": resume})
            assert until(ws, "ready")[0]["resumed"] is False
        with connect(c) as ws:
            ws.send_json({**HELLO, "token": token("alice"), "resume": resume})
            assert until(ws, "ready")[0]["resumed"] is True


def test_renewing_the_token_keeps_the_session_but_not_for_someone_else():
    with make() as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": token("alice", seconds=60)})
        a = until(ws, "ready")[0]
        ws.send_json({**HELLO, "token": token("alice", seconds=900)})
        b = until(ws, "ready")[0]
        assert a["resume"] == b["resume"] and b["expires_in"] > a["expires_in"]
        ws.send_json({**HELLO, "token": token("mallory")})
        assert closed_with(ws) == 4403


def test_expired_session_stops_working(monkeypatch):
    with make() as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": token(seconds=60)})
        until(ws, "ready")
        later = time.time() + 120
        monkeypatch.setattr(session_module.time, "time", lambda: later)
        ws.send_json({"type": "text", "text": "open sales invoices"})
        assert closed_with(ws) == 4403


# -- keys and settings -------------------------------------------------------------

def test_origin_rules():
    s = Settings(keys={"pk_a": ["https://*.example.org"], "pk_s": ["https://a.example"]},
                 secrets={"pk_s": SECRET})
    assert s.key_allows("pk_a", "https://app.example.org")
    assert not s.key_allows("pk_a", "https://example.org.evil.com")
    assert not s.key_allows("pk_a", None)            # a bare public key from a script
    assert s.key_allows("pk_s", None)                # a script must still bring a token
    assert not s.key_allows("", "https://app.example.org")


def test_unsafe_settings_do_not_start():
    assert Settings().problems() == []
    assert Settings(host="0.0.0.0").problems()                                   # dev key
    assert Settings(host="0.0.0.0", keys={"pk_a": ["https://a.example"]}).problems()
    assert not Settings(host="0.0.0.0", keys={"pk_a": ["https://a.example"]},
                        secrets={"pk_a": SECRET}).problems()
    assert Settings(keys={"pk_a": ["*"]}, secrets={"pk_a": "short"}).problems()
    assert Settings(keys={"pk_a": ["*"]}, secrets={"pk_b": SECRET}).problems()   # a typo


def test_new_key_output_can_be_pasted_into_env(capsys):
    from airhail_server.__main__ import main
    assert main(["--new-key", "Acme Books"]) == 0
    lines = dict(x.split("=", 1) for x in capsys.readouterr().out.splitlines()
                 if x.startswith("AIRHAIL_"))
    keys = parse_keys(lines["AIRHAIL_SERVER_KEYS"])
    secrets = parse_secrets(lines["AIRHAIL_SERVER_SECRETS"])
    assert keys.keys() == secrets.keys() and next(iter(keys)).startswith("pk_acme_books_")
    assert not Settings(host="0.0.0.0", keys=keys, secrets=secrets).problems()


# -- limits ------------------------------------------------------------------------

def test_command_limit_survives_reconnecting_and_is_per_user():
    with make(commands_per_minute=2) as c:
        def ask(user):
            with connect(c) as ws:
                ws.send_json({**HELLO, "token": token(user)})
                until(ws, "ready")
                ws.send_json({"type": "text", "text": "gibberish words"})
                return until(ws, "done")[0]["say"]
        assert "lot of commands" not in ask("a") + ask("a")
        assert "lot of commands" in ask("a")
        assert "lot of commands" not in ask("b")


def test_connection_limit_and_slots_are_given_back():
    with make(connections_per_user=1) as c:
        for _ in range(3):
            with connect(c) as ws:                   # a rejected manifest must not leak a slot
                ws.send_json({"type": "hello", "token": token(),
                              "manifest": {"app": {"name": "x"}, "screens": [{"id": "a b"}]}})
                assert ws.receive_json()["type"] == "error"
        with connect(c) as ws:
            ws.send_json({**HELLO, "token": token()})
            until(ws, "ready")
            with connect(c) as second:
                second.send_json({**HELLO, "token": token()})
                assert closed_with(second) == 4429


def test_floods_are_cut_off():
    with make() as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": token()})
        until(ws, "ready")
        for _ in range(400):
            ws.send_text("[]")
        assert closed_with(ws) == 4429
    with make(transcriber=FakeTranscriber("x")) as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": token()})
        until(ws, "ready")
        for _ in range(5):
            ws.send_bytes(bytes(500_000))
        assert closed_with(ws) == 4429


def test_long_command_and_silent_visitor(monkeypatch):
    with make() as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": token()})
        until(ws, "ready")
        ws.send_json({"type": "text", "text": "x" * 1001})
        assert "too long" in until(ws, "done")[0]["say"]
    monkeypatch.setattr(session_module, "HELLO_TIMEOUT", 0.05)
    with make() as c, connect(c) as ws:
        assert closed_with(ws) == 4408


def test_bucket_and_cleanup():
    now = [0.0]
    b = Bucket(1, 2, lambda: now[0])
    assert b.take() and b.take() and not b.take()
    now[0] = 1
    assert b.take() and not b.take()
    lim = Limits(clock=lambda: now[0])
    for i in range(1500):
        lim.command(str(i))
    now[0] = 1000
    lim.command("new")
    assert len(lim._commands) < 10


# -- privacy and waiting -----------------------------------------------------------

def test_log_leaves_out_what_people_say():
    for on in (False, True):
        lines = []
        with make(log=lines.append, log_speech=on) as c, connect(c) as ws:
            ws.send_json({**HELLO, "token": token("user-77")})
            until(ws, "ready")
            ws.send_json({"type": "text", "text": "show customer Ravi Shah"})
            call = until(ws, "call")[0]
            ws.send_json({"type": "result", "id": call["id"], "ok": True, "data": []})
            until(ws, "done")
        assert ("Ravi" in "\n".join(lines)) is on
        assert "user-77" not in "\n".join(lines)


def test_people_deciding_do_not_use_up_threads():
    """More people than there are threads, all looking at a "yes / no" question."""
    n = session_module.MODELS._max_workers + 6
    reply = {"say": "", "done": True, "calls": [{"tool": "action", "args": {
        "name": "createPurchaseOrder",
        "params": {"supplier": "A", "product": "B", "quantity": 1}}}]}
    with make(FakeLLM([reply] * (n + 1)), connections_per_user=500) as c:
        open_ws, asked = [], []
        for i in range(n):
            cm = connect(c)
            ws = cm.__enter__()
            open_ws.append((cm, ws))
            ws.send_json({**HELLO, "token": token(f"u{i}")})
            until(ws, "ready")
            ws.send_json({"type": "text", "text": "create a purchase order for 1 B from A"})
            asked.append(until(ws, "call")[0])
        assert all(a["confirm"] for a in asked)
        for (cm, ws), a in zip(open_ws, asked):
            ws.send_json({"type": "result", "id": a["id"], "ok": False, "declined": True})
            until(ws, "done")
            cm.__exit__(None, None, None)


def test_stop_does_not_wait_for_a_slow_model():
    import threading
    release = threading.Event()

    class Slow:
        def chat(self, messages):
            release.wait(10)
            return "{}"
    with make(Slow()) as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": token()})
        until(ws, "ready")
        ws.send_json({"type": "text", "text": "create something for me"})
        until(ws, "thinking")
        t = time.perf_counter()
        ws.send_json({"type": "cancel"})
        assert until(ws, "done")[0]["say"] == "Stopped."
        assert time.perf_counter() - t < 2
        release.set()


def test_always_listening_throws_quiet_away(monkeypatch):
    monkeypatch.setattr(session_module, "WAKE_CHUNK", 1.0)
    seen = []
    real = session_module.Utterance

    class Spy(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            seen.append(self)
    monkeypatch.setattr(session_module, "Utterance", Spy)
    with make(transcriber=FakeTranscriber("x")) as c, connect(c) as ws:
        ws.send_json({**HELLO, "token": token(), "wake": ["Acme"]})
        until(ws, "ready")
        ws.send_json({"type": "audio_start", "wake": True})
        until(ws, "listening")
        for _ in range(100):
            ws.send_bytes(bytes(3200))
            time.sleep(0.002)
        ws.send_json({"type": "text", "text": "gibberish words"})
        until(ws, "done")
    assert len(seen) >= 5 and max(len(u.chunks) for u in seen) < 60
