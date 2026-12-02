"""The server must boot and stay up even when the database cannot be reached (DNS/Atlas hiccup)."""
import os
import subprocess
import sys
import pytest
from pymongo.errors import ConfigurationError, ServerSelectionTimeoutError
import app as app_module
from config import Config
from database import db as dbm

BACKEND = os.path.dirname(os.path.dirname(__file__))


def _run(code):
    env = {**os.environ, "MONGO_URI": "mongodb+srv://u:p@nonexistent-host.invalid/x", "GROQ_API_KEY": "k",
           "JWT_SECRET": "s" * 32, "SMTP_USER": "", "SMTP_APP_PASSWORD": "", "RATE_LIMIT_ENABLED": "0"}
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=90)


def test_importing_the_app_never_touches_the_network():
    """This is exactly what crashed gunicorn: an Atlas address resolved at import time."""
    r = _run("import app; print('IMPORT-OK')")
    assert r.returncode == 0 and "IMPORT-OK" in r.stdout, r.stderr[-800:]


def test_health_check_and_auth_errors_work_while_the_database_is_down():
    r = _run(
        "import app\n"
        "c = app.app.test_client()\n"
        "print('HEALTH', c.get('/').status_code)\n"
        "print('NOTOKEN', c.get('/meetings').status_code)\n"
        "r = c.post('/auth/login', json={'email': 'a@b.co', 'password': 'x'})\n"
        "print('LOGIN', r.status_code, r.get_json())\n"
    )
    out = r.stdout
    assert "HEALTH 200" in out and "NOTOKEN 401" in out, r.stderr[-800:]
    assert "LOGIN 503" in out and "Database is unreachable" in out


def test_database_recovers_by_itself_after_an_outage(client, monkeypatch):
    real = dbm._client
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        raise ConfigurationError("DNS operation timed out")

    monkeypatch.setattr(dbm, "_client", None)
    monkeypatch.setattr(Config, "MONGO_URI", "mongodb+srv://x/y")
    monkeypatch.setattr(dbm, "MongoClient", flaky)

    down = client.post("/auth/login", json={"email": "a@b.co", "password": "x"})
    assert down.status_code == 503 and "Database is unreachable" in down.get_json()["error"]
    assert client.get("/").status_code == 200                      # health check does not need the database

    monkeypatch.setattr(dbm, "MongoClient", lambda *a, **k: real)  # network is back
    back = client.post("/auth/login", json={"email": "a@b.co", "password": "x"})
    assert back.status_code == 401                                 # a normal answer again, no restart needed
    assert calls["n"] >= 1


def test_get_db_turns_any_connection_error_into_a_503_style_exception(monkeypatch):
    monkeypatch.setattr(dbm, "_client", None)
    monkeypatch.setattr(Config, "MONGO_URI", "mongodb+srv://x/y")
    monkeypatch.setattr(dbm, "MongoClient", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(ServerSelectionTimeoutError):
        dbm.get_db()


def test_startup_tasks_are_retried_until_the_database_answers(client, monkeypatch):
    state = {"calls": 0}

    def ensure():
        state["calls"] += 1
        if state["calls"] == 1:
            raise ServerSelectionTimeoutError("down")

    monkeypatch.setitem(app_module._startup, "done", False)
    monkeypatch.setattr(app_module, "ensure_indexes", ensure)
    monkeypatch.setattr(app_module, "migrate_to_workspaces", lambda: {"users": 0, "records_migrated": 0})

    client.get("/auth/me")                                         # first request: DB down -> not done yet
    assert app_module._startup["done"] is False
    client.get("/auth/me")                                         # next request: works -> done
    assert app_module._startup["done"] is True and state["calls"] == 2
    client.get("/auth/me")
    assert state["calls"] == 2                                     # and it does not run again


def test_health_check_skips_the_startup_tasks(client, monkeypatch):
    monkeypatch.setitem(app_module._startup, "done", False)
    monkeypatch.setattr(app_module, "ensure_indexes", lambda: (_ for _ in ()).throw(AssertionError("must not run for /")))
    assert client.get("/").status_code == 200
