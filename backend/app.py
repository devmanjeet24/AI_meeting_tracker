from flask import Flask
from flask_cors import CORS
from config import Config
import os
from pymongo.errors import ServerSelectionTimeoutError

from database.db import ensure_indexes
from services.migration import migrate_to_workspaces

from routes.meeting_routes import meeting_bp
from routes.action_routes import action_bp
from routes.auth_routes import auth_bp
from routes.upload_routes import upload_bp
from routes.stats_routes import stats_bp
from routes.workspace_routes import workspace_bp
from routes.notification_routes import notifications_bp, activity_bp, jobs_bp

app = Flask(__name__)

# Behind a reverse proxy (Render) the real client IP is in X-Forwarded-For.
# Only trust it when you actually run behind one: set TRUST_PROXY=1.
if os.environ.get("TRUST_PROXY") == "1":
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)

# CORS
# Comma separated list of allowed frontend origins, e.g. https://my-app.vercel.app
# When unset we only allow the local dev frontend (never "*").
allowed_origins = [
    o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()
] or ["http://localhost:5173", "http://127.0.0.1:5173"]

CORS(app, origins=allowed_origins)


# Blueprints
app.register_blueprint(meeting_bp, url_prefix="/meetings")
app.register_blueprint(action_bp, url_prefix="/actions")
app.register_blueprint(auth_bp, url_prefix="/auth")
app.register_blueprint(upload_bp, url_prefix="/upload")
app.register_blueprint(stats_bp, url_prefix="/stats")
app.register_blueprint(workspace_bp, url_prefix="/workspace")
app.register_blueprint(notifications_bp, url_prefix="/notifications")
app.register_blueprint(activity_bp, url_prefix="/activity")
app.register_blueprint(jobs_bp, url_prefix="/jobs")


@app.errorhandler(ServerSelectionTimeoutError)
def db_unreachable(_e):
    return {"error": "Database is unreachable. Check MongoDB Atlas Network Access (allow your IP) and try again."}, 503


@app.route("/")
def home():
    return {"message": "AI Meeting Tracker API Running..."}


# Startup tasks. Both are idempotent and must never stop the server from booting.
try:
    ensure_indexes()
    print("Workspace migration:", migrate_to_workspaces())
except Exception as e:
    print("Startup tasks skipped:", e)

# Local run only
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
