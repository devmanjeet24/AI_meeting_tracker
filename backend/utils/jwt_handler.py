import jwt
from datetime import datetime, timedelta, timezone
from config import Config


def generate_token(user):

    now = datetime.now(timezone.utc)
    payload = {
        "email": user["email"],
        "iat": int(now.timestamp()),          # lets us reject tokens issued before a password change
        "exp": now + timedelta(days=1),
    }

    return jwt.encode(payload, Config.JWT_SECRET, algorithm="HS256")


def verify_token(token):

    try:
        return jwt.decode(token, Config.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
