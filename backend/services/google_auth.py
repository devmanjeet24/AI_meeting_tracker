"""Verify a Google ID token ("Sign in with Google"). No Google library: the signature is checked with
Google's published public keys through PyJWT.

What is checked: RS256 signature (the algorithm is fixed, so a forged HS256 / "none" token is refused),
audience = OUR client id, issuer = Google, expiry, and that Google says the email is verified."""
import json
import jwt
from jwt import PyJWKClient, PyJWKSet
from jwt.exceptions import PyJWKClientConnectionError
from config import Config

GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]


class GoogleAuthError(Exception):
    """The credential is not acceptable (message is safe to show)."""


class GoogleUnavailable(Exception):
    """We could not reach Google to fetch its keys."""


_client = None


def _signing_key(token):
    """The public key that must have signed this token."""
    if Config.GOOGLE_TEST_JWKS_FILE and Config.MONGO_URI == "mock":          # tests only, never a real database
        keys = PyJWKSet.from_dict(json.load(open(Config.GOOGLE_TEST_JWKS_FILE)))
        kid = jwt.get_unverified_header(token).get("kid")
        for k in keys.keys:
            if k.key_id == kid:
                return k.key
        raise GoogleAuthError("Unknown signing key")
    global _client
    if _client is None:
        _client = PyJWKClient(GOOGLE_JWKS_URL, cache_keys=True, lifespan=3600, timeout=10)
    return _client.get_signing_key_from_jwt(token).key


def verify_id_token(credential):
    """Returns {sub, email, name}. Raises GoogleAuthError (bad token) or GoogleUnavailable (network)."""
    if not Config.GOOGLE_CLIENT_ID:
        raise GoogleAuthError("Google sign-in is not set up")
    if not isinstance(credential, str) or credential.count(".") != 2 or len(credential) > 4096:
        raise GoogleAuthError("Invalid Google credential")
    try:
        key = _signing_key(credential)
        claims = jwt.decode(credential, key, algorithms=["RS256"], audience=Config.GOOGLE_CLIENT_ID,
                            issuer=ISSUERS, options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    except PyJWKClientConnectionError as e:
        raise GoogleUnavailable() from e
    except GoogleAuthError:
        raise
    except Exception as e:                       # bad signature / audience / issuer / expiry / unknown key / malformed
        raise GoogleAuthError("Invalid Google credential") from e

    email = str(claims.get("email") or "").strip().lower()
    verified = claims.get("email_verified")
    if not email or verified not in (True, "true"):      # Google sometimes sends the string "true"
        raise GoogleAuthError("Your Google email address is not verified")

    name = " ".join("".join(ch for ch in str(claims.get("name") or "") if ch.isprintable()).split())[:80]
    return {"sub": str(claims["sub"]), "email": email, "name": name or email.split("@")[0]}
