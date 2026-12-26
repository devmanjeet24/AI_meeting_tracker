import threading
from flask import Flask, request
from flask_cors import CORS
from config import Config
import os
from pymongo.errors import ServerSelectionTimeoutError
from werkzeug.exceptions import HTTPException

from database.db import ensure_indexes
from services.migration import migrate_to_workspaces

from routes.meeting_routes import meeting_bp
from routes.action_routes import action_bp
from routes.auth_routes import auth_bp
from routes.upload_routes import upload_bp
from routes.stats_routes import stats_bp
from routes.workspace_routes import workspace_bp
from routes.notification_routes import notifications_bp, activity_bp, jobs_bp
from routes.comment_routes import comment_bp
from routes.workspace_ai_routes import ai_bp
from routes.google_calendar_routes import google_calendar_bp

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = Config.MAX_REQUEST_BYTES   # bigger bodies get a clean 413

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
app.register_blueprint(comment_bp, url_prefix="/comments")
app.register_blueprint(ai_bp, url_prefix="/ai")
app.register_blueprint(google_calendar_bp, url_prefix="/google")


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Cache-Control", "no-store")    # API answers are per-user: never cache them
    return resp


@app.before_request
def per_route_body_limit():
    # Normal requests are capped at 3 MB; only the audio upload may carry up to the audio limit (plus form overhead).
    if request.path == "/upload/audio":
        request.max_content_length = Config.MAX_AUDIO_BYTES + 1024 * 1024


@app.errorhandler(HTTPException)
def http_error(e):
    names = {404: "Not found", 405: "Method not allowed", 413: "Request is too large"}
    if e.code == 413 and request.path == "/upload/audio":
        return {"error": f"Audio file too large (max {Config.MAX_AUDIO_BYTES // (1024 * 1024)} MB)"}, 413
    return {"error": names.get(e.code, e.name)}, e.code


@app.errorhandler(Exception)
def unexpected_error(e):
    # never leak a stack trace or internals to the client; the real error goes to the server log
    app.logger.exception("Unhandled error")
    return {"error": "Something went wrong on the server. Please try again."}, 500


@app.errorhandler(ServerSelectionTimeoutError)
def db_unreachable(_e):
    return {"error": "Database is unreachable. Check MongoDB Atlas Network Access (allow your IP) and try again."}, 503


@app.route("/")
def home():
    return {"message": "AI Meeting Tracker API Running..."}


# Startup tasks (indexes + migrating old single-user data). Both are idempotent. They run on the first
# request that needs the database, and are retried on later requests if the database was unreachable,
# so a database hiccup at boot can never stop the server from starting.
_startup = {"done": False}
_startup_lock = threading.Lock()


@app.before_request
def run_startup_tasks():
    if _startup["done"] or request.method == "OPTIONS" or request.path == "/":   # "/" is the health check
        return
    with _startup_lock:
        if _startup["done"]:
            return
        try:
            ensure_indexes()
            print("Workspace migration:", migrate_to_workspaces())
            _startup["done"] = True
        except Exception as e:
            print("Startup tasks will retry on the next request:", type(e).__name__)

# Local run only
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    # 127.0.0.1 by default so the dev server is not exposed on your network; set HOST=0.0.0.0 to share it
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=port)
