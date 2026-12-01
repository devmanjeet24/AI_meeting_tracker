import os
import sys

# Must be set BEFORE the app is imported: in-memory DB, fake keys, no real AI/network.
os.environ["MONGO_URI"] = "mock"
os.environ["GROQ_API_KEY"] = "test-key"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret"
os.environ["RATE_LIMIT_ENABLED"] = "0"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
# SAFETY: tests must never use the real email credentials from backend/.env.
# (load_dotenv does not override variables that are already set, even to "".)
for _k in ("SMTP_USER", "SMTP_APP_PASSWORD", "BREVO_API_KEY", "MAIL_FROM", "CRON_SECRET"):
    os.environ[_k] = ""

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import bcrypt
import pytest

import app as app_module
app_module._startup["done"] = True   # tests run migration/index tasks explicitly where they matter
from database import db as dbm
from routes import meeting_routes
from services.workspace_service import create_personal_workspace, add_member
from utils import ratelimit
from utils.jwt_handler import generate_token

COLLECTIONS = [
    dbm.users_collection, dbm.workspaces_collection, dbm.memberships_collection,
    dbm.invites_collection, dbm.meetings_collection, dbm.actions_collection,
    dbm.activity_collection, dbm.notifications_collection, dbm.comments_collection, dbm.password_resets_collection, dbm.email_verifications_collection, dbm.login_challenges_collection, dbm.audio_usage_collection, dbm.oauth_states_collection, dbm.twofa_failures_collection,
]

FAKE_AI = {
    "summary": "Team agreed to launch.",
    "decisions": ["Launch on 15 Dec"],
    "topics": ["launch"],
    "sentiment": "Positive",
    "risks": [],
    "follow_up_email": "Hi team",
    "action_items": [
        {"task": "Finish onboarding", "owner": "Mia Member", "priority": "High", "deadline": "2026-12-10"},
        {"task": "Fix payment bug", "owner": "Someone Unknown", "priority": "Medium", "deadline": ""},
    ],
}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    # second safety net: even if email got enabled, nothing can leave the process
    from services import mailer
    monkeypatch.setattr(mailer, "_deliver", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test tried to send a real email")))
    for c in COLLECTIONS:
        c.delete_many({})
    ratelimit.reset()
    monkeypatch.setattr(meeting_routes, "process_meeting_notes", lambda notes: dict(FAKE_AI))
    monkeypatch.setattr(meeting_routes, "ask_about_meeting", lambda *a, **k: "Mia will do it.")
    yield


@pytest.fixture()
def client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def make_user(name, email, password="secret12"):
    r = dbm.users_collection.insert_one({
        "name": name, "email": email,
        "password": bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)),
    })
    return dbm.users_collection.find_one({"_id": r.inserted_id})


class Team:
    """One workspace with a user in every role + a second, unrelated workspace."""

    def __init__(self):
        self.owner = make_user("Olivia Owner", "owner@t.com")
        ws = create_personal_workspace(self.owner)["workspace_id"]
        self.ws = ws
        self.users = {"owner": self.owner}
        for role, name in [("admin", "Adam Admin"), ("manager", "Maya Manager"), ("member", "Mia Member"),
                           ("member2", "Max Member")]:
            u = make_user(name, f"{role}@t.com")
            add_member(ws, u["_id"], "member" if role == "member2" else role)
            self.users[role] = u
        self.outsider = make_user("Eve Outsider", "eve@o.com")
        create_personal_workspace(self.outsider)

    def uid(self, role):
        return str(self.users[role]["_id"])

    def h(self, who):
        user = self.outsider if who == "outsider" else self.users[who]
        return {"Authorization": generate_token(user)}


@pytest.fixture()
def team():
    return Team()
