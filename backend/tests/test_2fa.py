import time
from datetime import datetime, timedelta, timezone
import jwt as pyjwt
import pytest
from config import Config
from database.db import users_collection, login_challenges_collection, twofa_failures_collection
from services import twofa

PW = "secret12"
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"      # base32 of the ASCII string 12345678901234567890 (from the RFCs)


# ============================ the maths: official test vectors ============================
@pytest.mark.parametrize("counter,expected", list(enumerate(["755224", "287082", "359152", "969429", "338314",
                                                         "254676", "287922", "162583", "399871", "520489"])))
def test_hotp_matches_rfc_4226(counter, expected):
    assert twofa.hotp(RFC_SECRET, counter) == expected


@pytest.mark.parametrize("at,expected", [(59, "287082"), (1111111109, "081804"), (1111111111, "050471"),
                                         (1234567890, "005924"), (2000000000, "279037"), (20000000000, "353130")])
def test_totp_matches_rfc_6238(at, expected):
    assert twofa.totp(RFC_SECRET, at=at) == expected


def test_codes_are_accepted_one_step_either_side_but_not_two():
    t = 1_700_000_000
    for off, ok in ((-60, False), (-30, True), (0, True), (30, True), (60, False)):
        assert (twofa.matching_step(RFC_SECRET, twofa.totp(RFC_SECRET, at=t + off), at=t) is not None) is ok, off


@pytest.mark.parametrize("bad", ["", "12345", "1234567", "abcdef", None, "12 34 5"])
def test_malformed_codes_never_match(bad):
    assert twofa.matching_step(RFC_SECRET, bad) is None


def test_secrets_are_random_encrypted_and_not_readable_with_another_key(monkeypatch):
    a, b = twofa.new_secret(), twofa.new_secret()
    assert a != b and len(a) == 32
    token = twofa.encrypt(a)
    assert a not in token and twofa.decrypt(token) == a
    monkeypatch.setattr(Config, "DATA_ENCRYPTION_KEY", "a different key")
    assert twofa.decrypt(token) is None            # tampered / wrong key never raises, just fails


# ============================ helpers ============================
def hdr(token):
    return {"Authorization": token}


def next_code(secret):
    return twofa.totp(secret, at=time.time() + 30)   # the step after the one used at setup (replay protection)


def enable(client, team, who="member"):
    h = team.h(who)
    setup = client.post("/auth/2fa/setup", headers=h, json={"password": PW}).get_json()
    secret = setup["secret"]
    r = client.post("/auth/2fa/enable", headers=h, json={"code": twofa.totp(secret)})
    assert r.status_code == 200, r.get_json()
    return secret, r.get_json()["recovery_codes"], r.get_json()["token"]


def password_login(client, who="member"):
    return client.post("/auth/login", json={"email": f"{who}@t.com", "password": PW}).get_json()


def forget_replay(who="member"):                      # pretend a new 30 s step began
    users_collection.update_one({"email": f"{who}@t.com"}, {"$set": {"totp_last_step": 0}})


# ============================ setting it up ============================
def test_setup_needs_the_password_and_returns_a_qr_uri(client, team):
    assert client.post("/auth/2fa/setup", headers=team.h("member"), json={"password": "wrong"}).status_code == 401
    assert client.post("/auth/2fa/setup", headers=team.h("member"), json={}).status_code == 401
    r = client.post("/auth/2fa/setup", headers=team.h("member"), json={"password": PW}).get_json()
    assert r["otpauth_uri"].startswith("otpauth://totp/") and f"secret={r['secret']}" in r["otpauth_uri"] and "member%40t.com" in r["otpauth_uri"]
    u = users_collection.find_one({"email": "member@t.com"})
    assert r["secret"] not in str(u) and not u.get("totp_enabled")          # stored encrypted, and not active yet


def test_enable_checks_the_code_and_only_then_turns_on(client, team):
    h = team.h("member")
    assert client.post("/auth/2fa/enable", headers=h, json={"code": "123456"}).status_code == 400    # no setup yet
    secret = client.post("/auth/2fa/setup", headers=h, json={"password": PW}).get_json()["secret"]
    bad = "000000" if twofa.totp(secret) != "000000" else "111111"
    assert client.post("/auth/2fa/enable", headers=h, json={"code": bad}).status_code == 400
    assert not users_collection.find_one({"email": "member@t.com"}).get("totp_enabled")
    assert client.post("/auth/2fa/enable", headers=h, json={"code": twofa.totp(secret)}).status_code == 200
    assert users_collection.find_one({"email": "member@t.com"})["totp_enabled"] is True


def test_enable_returns_ten_recovery_codes_stored_only_as_hashes(client, team):
    _, codes, tok = enable(client, team)
    assert len(codes) == len(set(codes)) == 10 and all(len(c) == 11 and c[5] == "-" for c in codes)
    u = users_collection.find_one({"email": "member@t.com"})
    assert all(c.replace("-", "") not in str(u["recovery_codes"]) for c in codes) and len(u["recovery_codes"]) == 10
    assert client.get("/auth/me", headers=hdr(tok)).get_json()["recovery_codes_left"] == 10


def test_cannot_set_up_twice(client, team):
    enable(client, team)
    assert client.post("/auth/2fa/setup", headers=team.h("member"), json={"password": PW}).status_code in (401, 409)


def test_turning_it_on_signs_out_other_devices_but_not_this_one(client, team):
    old = team.h("member")["Authorization"]
    time.sleep(1.1)
    _, _, fresh = enable(client, team)
    assert client.get("/auth/me", headers=hdr(old)).status_code == 401
    assert client.get("/auth/me", headers=hdr(fresh)).get_json()["totp_enabled"] is True


# ============================ signing in ============================
def test_a_normal_login_is_unchanged_without_2fa(client, team):
    assert "token" in password_login(client, "owner") and "requires_2fa" not in password_login(client, "owner")


def test_with_2fa_the_password_alone_gets_no_session(client, team):
    enable(client, team)
    r = password_login(client)
    assert r["requires_2fa"] is True and "token" not in r and len(r["challenge"]) > 30


def test_a_wrong_password_reveals_nothing_about_2fa(client, team):
    enable(client, team)
    wrong = client.post("/auth/login", json={"email": "member@t.com", "password": "nope-nope"})
    assert wrong.status_code == 401 and wrong.get_json() == {"error": "Invalid email or password"}


def test_the_challenge_cannot_be_used_as_a_session_token(client, team):
    enable(client, team)
    challenge = password_login(client)["challenge"]
    assert client.get("/auth/me", headers=hdr(challenge)).status_code == 401
    assert client.get("/meetings", headers=hdr(challenge)).status_code == 401
    # a fresh `iat` so that ONLY the purpose tag can be the reason this token is refused
    forged = pyjwt.encode({"email": "member@t.com", "purpose": "2fa", "iat": int(time.time()),
                           "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}, Config.JWT_SECRET, algorithm="HS256")
    untagged = pyjwt.encode({"email": "member@t.com", "iat": int(time.time()),
                             "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}, Config.JWT_SECRET, algorithm="HS256")
    assert client.get("/auth/me", headers=hdr(untagged)).status_code == 200    # control: the same token WITHOUT the tag is a valid session
    assert client.get("/auth/me", headers=hdr(forged)).status_code == 401      # tokens tagged with a purpose never open the app


def test_the_right_code_completes_the_login(client, team):
    secret, _, _ = enable(client, team)
    ch = password_login(client)["challenge"]
    r = client.post("/auth/login/2fa", json={"challenge": ch, "code": next_code(secret)})
    assert r.status_code == 200 and client.get("/auth/me", headers=hdr(r.get_json()["token"])).status_code == 200


def test_a_code_cannot_be_used_twice(client, team):
    secret, _, _ = enable(client, team)
    code = next_code(secret)
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": code}).status_code == 200
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": code}).status_code == 401
    older = twofa.totp(secret)                                                  # an earlier step than the one just used
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": older}).status_code == 401


def test_the_code_used_to_enable_cannot_be_replayed_at_login(client, team):
    secret, _, _ = enable(client, team)
    r = client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": twofa.totp(secret)})
    assert r.status_code == 401


def test_a_challenge_works_once(client, team):
    secret, _, _ = enable(client, team)
    ch = password_login(client)["challenge"]
    assert client.post("/auth/login/2fa", json={"challenge": ch, "code": next_code(secret)}).status_code == 200
    forget_replay()
    assert client.post("/auth/login/2fa", json={"challenge": ch, "code": next_code(secret)}).status_code == 401


def test_five_wrong_codes_kill_the_challenge_even_if_the_sixth_is_right(client, team):
    secret, _, _ = enable(client, team)
    ch = password_login(client)["challenge"]
    for _ in range(5):
        assert client.post("/auth/login/2fa", json={"challenge": ch, "code": "000000"}).status_code == 401
    r = client.post("/auth/login/2fa", json={"challenge": ch, "code": next_code(secret)})
    assert r.status_code == 401 and "sign in again" in r.get_json()["error"].lower()
    assert login_challenges_collection.count_documents({}) == 0


def test_new_challenges_cannot_be_used_to_keep_guessing(client, team):
    secret, _, _ = enable(client, team)
    for _ in range(3):                                           # 3 challenges x 4 wrong tries = 12 failures
        ch = password_login(client)["challenge"]
        for _ in range(4):
            client.post("/auth/login/2fa", json={"challenge": ch, "code": "000000"})
    assert twofa_failures_collection.count_documents({}) >= Config.TWOFA_MAX_FAILURES_PER_15_MIN
    r = client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": next_code(secret)})
    assert r.status_code == 429                                  # locked for 15 minutes, even with the correct code


def test_expired_and_made_up_challenges_are_refused(client, team):
    secret, _, _ = enable(client, team)
    assert client.post("/auth/login/2fa", json={"challenge": "made-up", "code": next_code(secret)}).status_code == 401
    assert client.post("/auth/login/2fa", json={"code": next_code(secret)}).status_code == 401
    ch = password_login(client)["challenge"]
    login_challenges_collection.update_many({}, {"$set": {"expires_at": "2000-01-01T00:00:00+00:00"}})
    assert client.post("/auth/login/2fa", json={"challenge": ch, "code": next_code(secret)}).status_code == 401


def test_the_second_step_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(Config, "RATE_LIMIT_ENABLED", True)
    codes = [client.post("/auth/login/2fa", json={"challenge": "x", "code": "000000"}).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and 429 in codes[10:]


# ============================ recovery codes ============================
def test_a_recovery_code_logs_you_in_exactly_once(client, team):
    _, codes, _ = enable(client, team)
    first = client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": codes[0]})
    assert first.status_code == 200
    assert client.get("/auth/me", headers=hdr(first.get_json()["token"])).get_json()["recovery_codes_left"] == 9
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": codes[0]}).status_code == 401


def test_recovery_codes_forgive_case_spaces_and_missing_dash(client, team):
    _, codes, _ = enable(client, team)
    sloppy = codes[1].upper().replace("-", " ")
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": sloppy}).status_code == 200
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": codes[2].replace("-", "")}).status_code == 200


def test_a_wrong_recovery_code_is_just_wrong(client, team):
    enable(client, team)
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": "zzzzz-zzzzz"}).status_code == 401


def test_regenerating_codes_needs_password_and_a_code_and_kills_the_old_ones(client, team):
    secret, old, tok = enable(client, team)
    h = hdr(tok)
    assert client.post("/auth/2fa/recovery-codes", headers=h, json={"password": "wrong", "code": next_code(secret)}).status_code == 401
    assert client.post("/auth/2fa/recovery-codes", headers=h, json={"password": PW, "code": "000000"}).status_code == 401
    new = client.post("/auth/2fa/recovery-codes", headers=h, json={"password": PW, "code": next_code(secret)}).get_json()["recovery_codes"]
    assert len(new) == 10 and not set(new) & set(old)
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": old[0]}).status_code == 401
    assert client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": new[0]}).status_code == 200


# ============================ turning it off ============================
def test_disable_needs_password_and_a_valid_code(client, team):
    secret, codes, tok = enable(client, team)
    h = hdr(tok)
    assert client.post("/auth/2fa/disable", headers=h, json={"password": "wrong", "code": next_code(secret)}).status_code == 401
    assert client.post("/auth/2fa/disable", headers=h, json={"password": PW, "code": "000000"}).status_code == 401
    assert users_collection.find_one({"email": "member@t.com"})["totp_enabled"] is True
    r = client.post("/auth/2fa/disable", headers=h, json={"password": PW, "code": codes[0]})      # a recovery code works too
    assert r.status_code == 200
    u = users_collection.find_one({"email": "member@t.com"})
    assert u["totp_enabled"] is False and not any(k in u for k in ("totp_secret_enc", "recovery_codes", "totp_last_step"))
    assert "token" in password_login(client)                                                    # back to a plain login


def test_disable_when_it_is_off_is_refused(client, team):
    assert client.post("/auth/2fa/disable", headers=team.h("member"), json={"password": PW, "code": "123456"}).status_code == 400


def test_turning_it_off_signs_out_other_devices(client, team):
    secret, _, tok = enable(client, team)
    other = client.post("/auth/login/2fa", json={"challenge": password_login(client)["challenge"], "code": next_code(secret)}).get_json()["token"]
    time.sleep(1.1)
    forget_replay()
    r = client.post("/auth/2fa/disable", headers=hdr(tok), json={"password": PW, "code": next_code(secret)})
    assert r.status_code == 200
    assert client.get("/auth/me", headers=hdr(other)).status_code == 401
    assert client.get("/auth/me", headers=hdr(r.get_json()["token"])).status_code == 200


# ============================ other flows keep their guarantees ============================
def test_a_password_reset_does_not_bypass_2fa(client, team, monkeypatch):
    from services import mailer
    sent = []
    monkeypatch.setattr(mailer, "ASYNC", False)
    monkeypatch.setattr(Config, "SMTP_USER", "me@gmail.com"); monkeypatch.setattr(Config, "SMTP_APP_PASSWORD", "x" * 16)
    monkeypatch.setattr(mailer, "_deliver", lambda to, subject, body, attachments=(): sent.append(body))
    enable(client, team)
    client.post("/auth/forgot", json={"email": "member@t.com"})
    token = sent[0].split("/reset?token=")[1].split()[0]
    client.post("/auth/reset", json={"token": token, "new_password": "brandnew1"})
    r = client.post("/auth/login", json={"email": "member@t.com", "password": "brandnew1"}).get_json()
    assert r["requires_2fa"] is True and "token" not in r


def test_all_new_routes_need_login(client):
    for path in ("/auth/2fa/setup", "/auth/2fa/enable", "/auth/2fa/disable", "/auth/2fa/recovery-codes"):
        assert client.post(path, json={}).status_code == 401


# ============================ owner/admin can clear a teammate's 2FA ============================
def test_an_admin_can_reset_a_members_2fa_when_the_phone_is_lost(client, team):
    enable(client, team)
    assert client.post(f"/workspace/members/{team.uid('member')}/reset-2fa", headers=team.h("manager")).status_code == 403
    assert client.post(f"/workspace/members/{team.uid('member')}/reset-2fa", headers=team.h("member2")).status_code == 403
    r = client.post(f"/workspace/members/{team.uid('member')}/reset-2fa", headers=team.h("admin"))
    assert r.status_code == 200
    assert "token" in password_login(client)
    assert client.post(f"/workspace/members/{team.uid('member')}/reset-2fa", headers=team.h("admin")).status_code == 400   # nothing left to reset


def test_reset_follows_the_same_hierarchy_as_removing_someone(client, team):
    enable(client, team, "admin")
    assert client.post(f"/workspace/members/{team.uid('admin')}/reset-2fa", headers=team.h("admin")).status_code == 403   # not your own
    assert client.post(f"/workspace/members/{team.uid('owner')}/reset-2fa", headers=team.h("admin")).status_code == 403
    assert client.post(f"/workspace/members/{team.uid('admin')}/reset-2fa", headers=team.h("owner")).status_code == 200
    assert client.post(f"/workspace/members/{str(team.outsider['_id'])}/reset-2fa", headers=team.h("owner")).status_code == 404   # other workspace


def test_only_people_who_manage_the_team_can_see_who_uses_2fa(client, team):
    enable(client, team)
    seen = {m["user_id"]: m.get("two_factor") for m in client.get("/workspace", headers=team.h("admin")).get_json()["members"]}
    assert seen[team.uid("member")] is True and seen[team.uid("owner")] is False
    assert all("two_factor" not in m for m in client.get("/workspace", headers=team.h("member2")).get_json()["members"])
    assert all("two_factor" not in m for m in client.get("/workspace", headers=team.h("manager")).get_json()["members"])
