from datetime import datetime, timedelta, timezone
import pytest
from config import Config
from conftest import make_user
from database.db import users_collection, email_verifications_collection, notifications_collection, invites_collection
from services import mailer
from services.digest import run_digest
from database.db import actions_collection


@pytest.fixture()
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com")
    monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, attachments=(): sent.append((to, subject, body)))
    return sent


def register(client, email="new@x.com", name="New"):
    return client.post("/auth/register", json={"name": name, "email": email, "password": "secret12"})


def token_from(body):
    return body.split("/verify?token=")[1].split()[0]


def login_token(client, email="new@x.com"):
    return client.post("/auth/login", json={"email": email, "password": "secret12"}).get_json()["token"]


# ============================ registration ============================
def test_without_email_configured_everyone_is_verified_and_nothing_is_sent(client):
    r = register(client)
    assert r.get_json()["verification_sent"] is False
    assert users_collection.find_one({"email": "new@x.com"})["email_verified"] is True
    assert email_verifications_collection.count_documents({}) == 0


def test_with_email_configured_a_new_account_starts_unverified_and_gets_a_link(client, outbox):
    r = register(client)
    assert r.get_json()["verification_sent"] is True
    u = users_collection.find_one({"email": "new@x.com"})
    assert u["email_verified"] is False
    to, subject, body = outbox[0]
    assert to == "new@x.com" and "Confirm your email" in subject
    token = token_from(body)
    row = email_verifications_collection.find_one({})
    assert token not in str(row) and len(row["token_hash"]) == 64          # only a hash is stored
    left = datetime.fromisoformat(row["expires_at"]) - datetime.now(timezone.utc)
    assert timedelta(hours=23) < left <= timedelta(hours=24)


def test_the_requirement_can_be_switched_off(client, outbox, monkeypatch):
    monkeypatch.setattr(Config, "REQUIRE_EMAIL_VERIFICATION", False)
    assert register(client).get_json()["verification_sent"] is False
    assert users_collection.find_one({"email": "new@x.com"})["email_verified"] is True and outbox == []


def test_dev_log_mode_requires_verification_and_prints_the_link(client, monkeypatch, capsys):
    monkeypatch.setattr(Config, "DEV_LOG_EMAILS", True)
    register(client)
    assert users_collection.find_one({"email": "new@x.com"})["email_verified"] is False
    assert "/verify?token=" in capsys.readouterr().out


def test_an_invite_link_already_proves_the_address(client, team, outbox):
    inv = client.post("/workspace/invites", headers=team.h("owner"), json={"email": "friend@x.com", "role": "member"}).get_json()
    outbox.clear()
    token = inv["invite_url"].split("invite=")[1]
    r = client.post("/auth/register", json={"name": "F", "email": "friend@x.com", "password": "secret12", "invite_token": token})
    assert r.get_json()["verification_sent"] is False and outbox == []
    assert users_collection.find_one({"email": "friend@x.com"})["email_verified"] is True


def test_accounts_from_before_this_feature_count_as_verified(client, team):
    assert "email_verified" not in users_collection.find_one({"email": "owner@t.com"})
    assert client.get("/auth/me", headers=team.h("owner")).get_json()["email_verified"] is True


def test_unverified_users_can_still_use_the_app(client, outbox):
    register(client)
    h = {"Authorization": login_token(client)}
    assert client.get("/auth/me", headers=h).get_json()["email_verified"] is False
    assert client.get("/meetings", headers=h).status_code == 200
    assert client.post("/meetings/schedule", headers=h, json={"title": "x", "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}).status_code == 201


# ============================ confirming ============================
def test_the_link_verifies_the_account_once(client, outbox):
    register(client)
    token = token_from(outbox[0][2])
    assert client.post("/auth/verify", json={"token": token}).status_code == 200
    assert users_collection.find_one({"email": "new@x.com"})["email_verified"] is True
    assert client.get("/auth/me", headers={"Authorization": login_token(client)}).get_json()["email_verified"] is True
    assert client.post("/auth/verify", json={"token": token}).status_code == 400          # single use


@pytest.mark.parametrize("token", ["", None, "garbage", "a" * 80])
def test_bad_links_are_refused(client, token):
    assert client.post("/auth/verify", json={"token": token}).status_code == 400


def test_an_expired_link_is_refused(client, outbox):
    register(client)
    token = token_from(outbox[0][2])
    email_verifications_collection.update_many({}, {"$set": {"expires_at": "2000-01-01T00:00:00+00:00"}})
    assert client.post("/auth/verify", json={"token": token}).status_code == 400
    assert users_collection.find_one({"email": "new@x.com"})["email_verified"] is False


def test_a_link_only_verifies_its_own_account(client, outbox):
    register(client, "a@x.com"); register(client, "b@x.com")
    client.post("/auth/verify", json={"token": token_from(outbox[0][2])})
    assert users_collection.find_one({"email": "a@x.com"})["email_verified"] is True
    assert users_collection.find_one({"email": "b@x.com"})["email_verified"] is False


def test_verifying_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [client.post("/auth/verify", json={"token": f"t{i}"}).status_code for i in range(12)]
    assert codes[:10] == [400] * 10 and 429 in codes[10:]


# ============================ resend ============================
def test_resend_needs_login(client):
    assert client.post("/auth/verify/resend").status_code == 401


def test_resend_has_a_one_minute_cooldown_then_replaces_the_old_link(client, outbox):
    register(client)
    h = {"Authorization": login_token(client)}
    first = token_from(outbox[0][2])
    assert client.post("/auth/verify/resend", headers=h).status_code == 429       # a link was just sent at sign-up
    email_verifications_collection.update_many({}, {"$set": {"created_at": (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()}})
    assert client.post("/auth/verify/resend", headers=h).status_code == 200
    second = token_from(outbox[1][2])
    assert client.post("/auth/verify", json={"token": first}).status_code == 400   # the older link is dead
    assert client.post("/auth/verify", json={"token": second}).status_code == 200


def test_resend_for_a_verified_account_sends_nothing(client, team, outbox):
    r = client.post("/auth/verify/resend", headers=team.h("owner"))
    assert r.get_json()["already_verified"] is True and outbox == []


# ============================ the rule: no mail to unverified addresses ============================
def _unverify(email):
    users_collection.update_one({"email": email}, {"$set": {"email_verified": False}})


def test_unverified_people_get_the_in_app_notification_but_no_email(client, team, outbox):
    _unverify("member@t.com")
    client.post("/actions", headers=team.h("manager"), json={"task": "Fix it", "assignee_id": team.uid("member")})
    assert notifications_collection.count_documents({"user_id": team.uid("member")}) == 1
    assert outbox == []


def test_mail_resumes_once_the_address_is_confirmed(client, team, outbox):
    _unverify("member@t.com")
    client.post("/actions", headers=team.h("manager"), json={"task": "One", "assignee_id": team.uid("member")})
    users_collection.update_one({"email": "member@t.com"}, {"$set": {"email_verified": True}})
    client.post("/actions", headers=team.h("manager"), json={"task": "Two", "assignee_id": team.uid("member")})
    assert [m[0] for m in outbox] == ["member@t.com"] and "Two" in outbox[0][2]


def test_the_weekly_digest_skips_unverified_addresses(client, team, outbox):
    for who in ("member", "member2"):
        actions_collection.insert_one({"task": "T", "assignee_id": team.uid(who), "status": "Pending", "deadline": "", "workspace_id": team.ws})
    _unverify("member2@t.com")
    run_digest()
    assert [m[0] for m in outbox] == ["member@t.com"]


def test_an_unverified_account_cannot_send_invitation_emails(client, team, outbox):
    _unverify("owner@t.com")
    r = client.post("/workspace/invites", headers=team.h("owner"), json={"email": "victim@x.com", "role": "member"})
    assert r.status_code == 403 and "Confirm your own email" in r.get_json()["error"]
    assert invites_collection.count_documents({}) == 0 and outbox == []
    users_collection.update_one({"email": "owner@t.com"}, {"$set": {"email_verified": True}})
    assert client.post("/workspace/invites", headers=team.h("owner"), json={"email": "victim@x.com", "role": "member"}).status_code == 201


def test_password_reset_proves_the_address_too(client, outbox):
    register(client)
    outbox.clear()
    client.post("/auth/forgot", json={"email": "new@x.com"})
    token = outbox[0][2].split("/reset?token=")[1].split()[0]
    client.post("/auth/reset", json={"token": token, "new_password": "brandnew1"})
    assert users_collection.find_one({"email": "new@x.com"})["email_verified"] is True
