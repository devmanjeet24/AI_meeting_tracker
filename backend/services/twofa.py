"""Two-factor login with an authenticator app (TOTP, RFC 6238), plus one-time recovery codes.

Security notes:
  * the shared secret is stored ENCRYPTED (Fernet); it is shown to the user only once, during setup;
  * a code is accepted for the current 30 s step or one step either side (clock drift), and a step can
    be used only once (replay protection);
  * the half-finished login ("challenge") is a random id kept in the database, NOT a token, so it can
    never be mistaken for a session; it allows 5 tries and expires after 5 minutes;
  * there is also a per-account cap on wrong codes, so 6 digits cannot be brute-forced by starting
    new challenges;
  * recovery codes are stored as keyed hashes and each works once.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from cryptography.fernet import Fernet, InvalidToken
from config import Config
from database.db import users_collection, login_challenges_collection, twofa_failures_collection

PERIOD = 30
DIGITS = 6
ISSUER = "AI Meeting Tracker"
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"      # no 0/o/1/l/i to avoid misreading
RECOVERY_COUNT = 10


# ---------------------------------------------------------------- crypto helpers
def _fernet():
    seed = (Config.DATA_ENCRYPTION_KEY or Config.JWT_SECRET) + "|2fa"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed.encode()).digest()))


def encrypt(text):
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def _mac(value):
    return hmac.new(Config.JWT_SECRET.encode(), value.encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- TOTP (RFC 4226 / 6238)
def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def hotp(secret, counter, digits=DIGITS):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def current_step(at=None):
    return int((time.time() if at is None else at) // PERIOD)


def totp(secret, at=None):
    return hotp(secret, current_step(at))


def otpauth_uri(secret, email):
    label = quote(f"{ISSUER}:{email}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&algorithm=SHA1&digits={DIGITS}&period={PERIOD}"


def matching_step(secret, code, at=None):
    """The time step this code belongs to (within +-1 step), or None."""
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != DIGITS:
        return None
    now = current_step(at)
    for step in (now - 1, now, now + 1):
        if hmac.compare_digest(hotp(secret, step), code):
            return step
    return None


def accept_totp(user, code, secret=None, at=None):
    """True if the code is valid AND its step was not used before (stores the step atomically)."""
    secret = secret or decrypt(user.get("totp_secret_enc", ""))
    if not secret:
        return False
    step = matching_step(secret, code, at)
    if step is None:
        return False
    res = users_collection.update_one(
        {"_id": user["_id"], "$or": [{"totp_last_step": {"$exists": False}}, {"totp_last_step": {"$lt": step}}]},
        {"$set": {"totp_last_step": step}},
    )
    return res.modified_count == 1


# ---------------------------------------------------------------- recovery codes
def new_recovery_codes():
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def _normalise_recovery(code):
    return "".join(ch for ch in str(code).lower() if ch.isalnum())


def store_recovery_codes(user_id, codes):
    users_collection.update_one({"_id": user_id}, {"$set": {
        "recovery_codes": [{"h": _mac(_normalise_recovery(c)), "used": False} for c in codes]}})


def accept_recovery(user, code):
    h = _mac(_normalise_recovery(code))
    res = users_collection.update_one(
        {"_id": user["_id"], "recovery_codes": {"$elemMatch": {"h": h, "used": False}}},
        {"$set": {"recovery_codes.$.used": True}},
    )
    return res.modified_count == 1


def recovery_left(user):
    return sum(1 for c in user.get("recovery_codes", []) if not c.get("used"))


# ---------------------------------------------------------------- failure limiting
def _since(minutes=15):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def too_many_failures(user):
    return twofa_failures_collection.count_documents(
        {"user_id": str(user["_id"]), "at": {"$gt": _since()}}) >= Config.TWOFA_MAX_FAILURES_PER_15_MIN


def record_failure(user):
    twofa_failures_collection.insert_one({"user_id": str(user["_id"]), "at": datetime.now(timezone.utc).isoformat()})


def check_code(user, code):
    """TOTP or recovery code. Records a failure when wrong. Returns True/False."""
    code = str(code or "").strip()
    digits = "".join(ch for ch in code if ch.isdigit())
    ok = accept_totp(user, code) if (len(digits) == DIGITS and len(code.replace(" ", "")) == DIGITS) else accept_recovery(user, code)
    if not ok:
        record_failure(user)
    return ok


# ---------------------------------------------------------------- login challenge
def start_challenge(user):
    raw = secrets.token_urlsafe(32)
    login_challenges_collection.insert_one({
        "challenge_hash": hashlib.sha256(raw.encode()).hexdigest(), "user_id": str(user["_id"]), "attempts": 0,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=Config.TWOFA_CHALLENGE_MINUTES)).isoformat(),
    })
    return raw


def finish_challenge(raw, code):
    """Returns (user, error_code). error_code: expired | locked | too_many | wrong."""
    from bson.objectid import ObjectId
    row = login_challenges_collection.find_one({"challenge_hash": hashlib.sha256(str(raw or "").encode()).hexdigest()})
    if not row or row["expires_at"] < datetime.now(timezone.utc).isoformat():
        return None, "expired"
    user = users_collection.find_one({"_id": ObjectId(row["user_id"])})
    if not user or not user.get("totp_enabled"):
        return None, "expired"
    if too_many_failures(user):
        return None, "locked"

    claimed = login_challenges_collection.find_one_and_update(
        {"_id": row["_id"], "attempts": {"$lt": Config.TWOFA_MAX_ATTEMPTS_PER_CHALLENGE}}, {"$inc": {"attempts": 1}})
    if not claimed:
        login_challenges_collection.delete_one({"_id": row["_id"]})
        return None, "too_many"

    if check_code(user, code):
        login_challenges_collection.delete_one({"_id": row["_id"]})
        return user, None
    return None, "wrong"
