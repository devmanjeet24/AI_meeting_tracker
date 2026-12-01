import time
from datetime import datetime, timedelta, timezone
import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.exceptions import PyJWKClientConnectionError
from config import Config
from conftest import make_user
from database.db import (
    users_collection, memberships_collection, workspaces_collection, password_resets_collection,
    invites_collection, email_verifications_collection,
)
from services import google_auth, twofa

CLIENT_ID = "test-client-123.apps.googleusercontent.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def google(monkeypatch):
    monkeypatch.setattr(Config, "GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(google_auth, "_signing_key", lambda token: KEY.public_key())     # "Google's published key"


def id_token(sub="g-1", email="gina@gmail.com", key=KEY, alg="RS256", **over):
    now = int(time.time())
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": sub, "email": email,
              "email_verified": True, "name": "Gina Google", "iat": now, "exp": now + 3600}
    claims.update(over)
    return pyjwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=alg, headers={"kid": "k1"})


def sign_in(client, token=None, **kw):
    body = {"credential": token if token is not None else id_token(), **kw}
    return client.post("/auth/google", json=body)


# ============================ the feature switch ============================
def test_it_is_off_until_a_client_id_is_configured(client, monkeypatch):
    monkeypatch.setattr(Config, "GOOGLE_CLIENT_ID", None)
    r = sign_in(client)
    assert r.status_code == 404 and users_collection.count_documents({}) == 0


# ============================ a new person ============================
def test_a_new_google_user_gets_an_account_a_workspace_and_a_session(client):
    r = sign_in(client)
    assert r.status_code == 200 and r.get_json()["new_account"] is True
    u = users_collection.find_one({"email": "gina@gmail.com"})
    assert u["google_sub"] == "g-1" and u["email_verified"] is True and u["password"] is None and u["name"] == "Gina Google"
    assert memberships_collection.find_one({"user_id": str(u["_id"])})["role"] == "owner"
    me = client.get("/auth/me", headers={"Authorization": r.get_json()["token"]}).get_json()
    assert me["email"] == "gina@gmail.com" and me["has_password"] is False and me["google_linked"] is True and me["email_verified"] is True


def test_signing_in_again_reuses_the_same_account(client):
    first = sign_in(client).get_json()
    second = sign_in(client).get_json()
    assert second["new_account"] is False
    assert users_collection.count_documents({}) == 1 and workspaces_collection.count_documents({}) == 1


def test_the_stable_google_id_wins_over_the_email(client):
    sign_in(client)
    r = sign_in(client, id_token(sub="g-1", email="renamed@gmail.com"))      # same person, new address at Google
    assert r.status_code == 200 and users_collection.count_documents({}) == 1
    assert users_collection.find_one({})["email"] == "gina@gmail.com"


def test_the_name_comes_from_google_and_is_cleaned(client):
    sign_in(client, id_token(sub="a", email="a@gmail.com", name="  Ann\u0000 \n  Lee  "))
    sign_in(client, id_token(sub="b", email="bob.smith@gmail.com", name=""))
    sign_in(client, id_token(sub="c", email="c@gmail.com", name="x" * 300))
    names = {u["email"]: u["name"] for u in users_collection.find({})}
    assert names["a@gmail.com"] == "Ann Lee" and names["bob.smith@gmail.com"] == "bob.smith" and len(names["c@gmail.com"]) == 80


# ============================ bad credentials are refused ============================
def _expired():
    return id_token(iat=int(time.time()) - 7200, exp=int(time.time()) - 3600)


@pytest.mark.parametrize("make,why", [
    (lambda: id_token(aud="someone-elses-app.apps.googleusercontent.com"), "token made for a different app"),
    (lambda: id_token(iss="https://evil.example"), "wrong issuer"),
    (_expired, "expired"),
    (lambda: id_token(key=OTHER_KEY), "signed by a different key"),
    (lambda: id_token(email_verified=False), "google says the email is not verified"),
    (lambda: id_token(email_verified="false"), "string false"),
    (lambda: id_token(email=None), "no email"),
    (lambda: id_token(sub=None), "no subject"),
    (lambda: "garbage", "not a token"),
    (lambda: "a.b.c", "malformed"),
    (lambda: "x" * 5000, "oversized"),
])
def test_bad_credentials_never_create_or_open_an_account(client, make, why):
    r = sign_in(client, make())
    assert r.status_code == 401, why
    assert users_collection.count_documents({}) == 0 and "token" not in r.get_json()


def _b64(data):
    import base64
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _hand_made(header, claims, secret=None):
    """Build a JWT by hand, the way an attacker's own tool would (PyJWT refuses to build the dangerous ones)."""
    import hashlib, hmac, json
    signing_input = _b64(json.dumps(header).encode()) + "." + _b64(json.dumps(claims).encode())
    sig = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest() if secret is not None else b""
    return signing_input + "." + _b64(sig)


def test_a_symmetric_algorithm_confusion_attack_is_refused(client):
    """Classic trick: sign with HS256 using Google's PUBLIC key as the secret. The algorithm is pinned to RS256."""
    from cryptography.hazmat.primitives import serialization
    pub = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "x", "email": "victim@gmail.com",
              "email_verified": True, "iat": int(time.time()), "exp": int(time.time()) + 3600}
    hs256 = _hand_made({"alg": "HS256", "typ": "JWT", "kid": "k1"}, claims, secret=pub)
    none = _hand_made({"alg": "none", "typ": "JWT", "kid": "k1"}, claims)
    assert sign_in(client, hs256).status_code == 401
    assert sign_in(client, none).status_code == 401
    assert users_collection.count_documents({}) == 0


def test_google_saying_the_string_true_is_accepted(client):
    assert sign_in(client, id_token(email_verified="true")).status_code == 200


def test_missing_credential_and_non_string_values(client):
    for body in ({}, {"credential": None}, {"credential": 123}, {"credential": ["a.b.c"]}):
        assert client.post("/auth/google", json=body).status_code == 401


def test_a_network_failure_fetching_googles_keys_is_a_503_not_a_crash(client, monkeypatch):
    def down(token): raise PyJWKClientConnectionError("cannot reach google")
    monkeypatch.setattr(google_auth, "_signing_key", down)
    r = sign_in(client)
    assert r.status_code == 503 and "Could not reach Google" in r.get_json()["error"]


def test_it_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [sign_in(client, "garbage").status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and 429 in codes[10:]


# ============================ linking to an existing account ============================
def test_a_confirmed_password_account_is_linked_and_keeps_its_password(client, team):
    before = users_collection.find_one({"email": "owner@t.com"})
    r = sign_in(client, id_token(sub="g-owner", email="owner@t.com"))
    assert r.status_code == 200 and r.get_json()["new_account"] is False
    after = users_collection.find_one({"email": "owner@t.com"})
    assert after["_id"] == before["_id"] and after["google_sub"] == "g-owner" and after["password"] == before["password"]
    assert client.post("/auth/login", json={"email": "owner@t.com", "password": "secret12"}).status_code == 200      # password still works
    assert client.get("/auth/me", headers={"Authorization": r.get_json()["token"]}).get_json()["role"] == "owner"     # same workspace and role
    assert users_collection.count_documents({}) == 6 and workspaces_collection.count_documents({}) == 2


def test_an_unconfirmed_account_is_taken_back_from_a_possible_impostor(client):
    """Someone registers the victim's address (never confirmed). The real owner then signs in with Google."""
    victim = make_user("Imposter Made", "gina@gmail.com", "attacker-pw")
    users_collection.update_one({"_id": victim["_id"]}, {"$set": {"email_verified": False, "totp_enabled": True,
                                "totp_secret_enc": twofa.encrypt(twofa.new_secret()), "recovery_codes": [{"h": "x", "used": False}]}})
    from services.workspace_service import create_personal_workspace
    create_personal_workspace(users_collection.find_one({"_id": victim["_id"]}))
    from utils.jwt_handler import generate_token
    attacker_session = generate_token(users_collection.find_one({"_id": victim["_id"]}))
    password_resets_collection.insert_one({"user_id": str(victim["_id"]), "token_hash": "h", "status": "pending", "expires_at": "2999-01-01T00:00:00+00:00"})
    time.sleep(1.1)

    r = sign_in(client)
    assert r.status_code == 200 and "token" in r.get_json()                       # 2FA the attacker set up does not apply
    u = users_collection.find_one({"email": "gina@gmail.com"})
    assert u["password"] is None and u["email_verified"] is True and u["google_sub"] == "g-1"
    assert u["totp_enabled"] is False and "totp_secret_enc" not in u and "recovery_codes" not in u
    assert client.post("/auth/login", json={"email": "gina@gmail.com", "password": "attacker-pw"}).status_code == 401   # attacker's password is gone
    assert client.get("/auth/me", headers={"Authorization": attacker_session}).status_code == 401                       # and so is their session
    assert password_resets_collection.find_one({})["status"] == "revoked"


def test_one_email_cannot_be_claimed_by_two_google_accounts(client):
    sign_in(client, id_token(sub="g-1"))
    r = sign_in(client, id_token(sub="g-2"))                                       # same address, different Google account id
    assert r.status_code == 409 and users_collection.count_documents({}) == 1


def test_app_2fa_is_still_required_when_the_user_turned_it_on(client, team):
    secret = twofa.new_secret()
    users_collection.update_one({"email": "member@t.com"}, {"$set": {"totp_enabled": True, "totp_secret_enc": twofa.encrypt(secret)}})
    r = sign_in(client, id_token(sub="g-m", email="member@t.com"))
    assert r.status_code == 200 and r.get_json()["requires_2fa"] is True and "token" not in r.get_json()
    done = client.post("/auth/login/2fa", json={"challenge": r.get_json()["challenge"], "code": twofa.totp(secret)})
    assert done.status_code == 200 and "token" in done.get_json()


# ============================ invitations ============================
def _invite(client, team, email="newbie@gmail.com", role="member"):
    inv = client.post("/workspace/invites", headers=team.h("owner"), json={"email": email, "role": role}).get_json()
    return inv["invite_url"].split("invite=")[1]


def test_a_new_google_user_with_a_matching_invite_joins_the_team_directly(client, team):
    token = _invite(client, team)
    r = sign_in(client, id_token(sub="g-n", email="newbie@gmail.com"), invite_token=token)
    assert r.status_code == 200 and r.get_json()["new_account"] is True
    u = users_collection.find_one({"email": "newbie@gmail.com"})
    m = memberships_collection.find_one({"user_id": str(u["_id"])})
    assert m["workspace_id"] == team.ws and m["role"] == "member"
    assert memberships_collection.count_documents({"user_id": str(u["_id"])}) == 1       # no stray personal workspace
    assert invites_collection.find_one({"email": "newbie@gmail.com"})["status"] == "accepted"
    assert sign_in(client, id_token(sub="g-n", email="newbie@gmail.com"), invite_token=token).get_json()["new_account"] is False   # link is spent


def test_an_invite_for_another_address_creates_nothing(client, team):
    token = _invite(client, team, "invited@gmail.com")
    r = sign_in(client, id_token(sub="g-x", email="someoneelse@gmail.com"), invite_token=token)
    assert r.status_code == 400 and users_collection.find_one({"email": "someoneelse@gmail.com"}) is None


def test_an_expired_or_bogus_invite_creates_nothing(client, team):
    token = _invite(client, team)
    invites_collection.update_many({}, {"$set": {"expires_at": "2000-01-01T00:00:00+00:00"}})
    assert sign_in(client, id_token(sub="g-n", email="newbie@gmail.com"), invite_token=token).status_code == 400
    assert sign_in(client, id_token(sub="g-n", email="newbie@gmail.com"), invite_token="bogus").status_code == 400
    assert users_collection.find_one({"email": "newbie@gmail.com"}) is None


# ============================ accounts that have no password ============================
def _google_session(client):
    return {"Authorization": sign_in(client).get_json()["token"]}


def test_password_login_for_a_google_only_account_is_a_clean_401_not_a_crash(client):
    sign_in(client)
    r = client.post("/auth/login", json={"email": "gina@gmail.com", "password": "anything"})
    assert r.status_code == 401 and r.get_json() == {"error": "Invalid email or password"}
    assert client.post("/auth/login", json={"email": "gina@gmail.com", "password": ""}).status_code == 401


def test_such_an_account_can_create_a_password_and_then_use_it(client):
    h = _google_session(client)
    assert client.post("/auth/password", headers=h, json={"new_password": "123"}).status_code == 400
    r = client.post("/auth/password", headers=h, json={"new_password": "brand-new-1"})
    assert r.status_code == 200
    assert client.post("/auth/login", json={"email": "gina@gmail.com", "password": "brand-new-1"}).status_code == 200
    assert client.get("/auth/me", headers={"Authorization": r.get_json()["token"]}).get_json()["has_password"] is True
    # from now on the current password IS required
    assert client.post("/auth/password", headers={"Authorization": r.get_json()["token"]}, json={"new_password": "another-pw-2"}).status_code == 401


def test_forgot_password_gives_a_google_only_account_a_password(client, monkeypatch):
    from services import mailer
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False); monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com"); monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, attachments=(): sent.append(body))
    sign_in(client)
    client.post("/auth/forgot", json={"email": "gina@gmail.com"})
    token = sent[0].split("/reset?token=")[1].split()[0]
    assert client.post("/auth/reset", json={"token": token, "new_password": "brand-new-1"}).status_code == 200
    assert client.post("/auth/login", json={"email": "gina@gmail.com", "password": "brand-new-1"}).status_code == 200


def test_2fa_and_account_deletion_ask_a_google_only_account_to_create_a_password_first(client):
    h = _google_session(client)
    r = client.post("/auth/2fa/setup", headers=h, json={"password": "x"})
    assert r.status_code == 400 and "Create a password first" in r.get_json()["error"]
    r = client.delete("/auth/me", headers=h, json={"password": "x"})
    assert r.status_code == 400 and "Create a password first" in r.get_json()["error"]
    assert client.post("/auth/2fa/disable", headers=h, json={"password": "x", "code": "123456"}).status_code in (400, 401)
    assert users_collection.count_documents({}) == 1


def test_a_google_only_account_can_export_its_data(client):
    assert client.get("/auth/export", headers=_google_session(client)).status_code == 200
