from conftest import make_user
from database.db import users_collection, memberships_collection, workspaces_collection


def test_register_creates_workspace_and_owner(client):
    r = client.post("/auth/register", json={"name": "Ann", "email": "ann@x.com", "password": "secret12"})
    assert r.status_code == 200
    user = users_collection.find_one({"email": "ann@x.com"})
    m = memberships_collection.find_one({"user_id": str(user["_id"])})
    assert m["role"] == "owner"
    assert workspaces_collection.count_documents({}) == 1


def test_register_validation_and_duplicates(client):
    assert client.post("/auth/register", json={"name": "A", "email": "bad", "password": "secret12"}).status_code == 400
    assert client.post("/auth/register", json={"name": "A", "email": "a@x.com", "password": "1"}).status_code == 400
    ok = {"name": "A", "email": "a@x.com", "password": "secret12"}
    assert client.post("/auth/register", json=ok).status_code == 200
    assert client.post("/auth/register", json=ok).status_code == 409


def test_login_error_is_identical_for_unknown_user_and_wrong_password(client):
    make_user("A", "a@x.com", "secret12")
    unknown = client.post("/auth/login", json={"email": "nobody@x.com", "password": "secret12"})
    wrong = client.post("/auth/login", json={"email": "a@x.com", "password": "nope-nope"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.get_json() == wrong.get_json()  # cannot discover registered emails


def test_login_and_me_returns_role_and_workspace(client):
    client.post("/auth/register", json={"name": "Ann", "email": "ann@x.com", "password": "secret12"})
    tok = client.post("/auth/login", json={"email": "ann@x.com", "password": "secret12"}).get_json()["token"]
    me = client.get("/auth/me", headers={"Authorization": tok}).get_json()
    assert me["role"] == "owner" and me["workspace"]["name"]
    # "Bearer <token>" also works
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 200


def test_missing_and_bad_token(client):
    assert client.get("/meetings").status_code == 401
    assert client.get("/meetings", headers={"Authorization": "garbage"}).status_code == 401


def test_rate_limit_blocks_login_bruteforce(client, monkeypatch):
    from config import Config
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [client.post("/auth/login", json={"email": "a@x.com", "password": "x"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and 429 in codes[10:]


def test_cors_is_not_wildcard(client):
    r = client.get("/", headers={"Origin": "https://evil.example"})
    assert r.headers.get("Access-Control-Allow-Origin") != "*"
    assert r.headers.get("Access-Control-Allow-Origin") is None
    r = client.get("/", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("Access-Control-Allow-Origin") == "http://localhost:5173"
