"""Emergency tool for the person who runs the server: turn off two-factor login for one account.
Use it only when somebody lost their phone AND their recovery codes AND there is no owner/admin who can
reset it from the Team page (for example the only owner).

    cd backend && python scripts/reset_2fa.py someone@example.com
"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.db import users_collection  # noqa: E402


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/reset_2fa.py <email>")
    email = sys.argv[1].strip().lower()
    res = users_collection.update_one({"email": email}, {
        "$set": {"totp_enabled": False, "pwd_changed_at": int(datetime.now(timezone.utc).timestamp())},
        "$unset": {"totp_secret_enc": "", "totp_pending_enc": "", "totp_last_step": "", "recovery_codes": ""}})
    print("Two-factor login turned off for", email if res.matched_count else "(no such account)")


if __name__ == "__main__":
    main()
