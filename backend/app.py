"""AI Road Health Monitoring - Flask application.

One process serves everything:
  * the REST API under /api/...  (React calls it exactly like the Vite dev proxy does)
  * the built React single-page app (frontend/dist copied to backend/static_dist)
  * the SQLite database through database/database.py
"""

import os
import secrets
from urllib.parse import urlparse

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.utils import safe_join

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

from database.database import init_db, report_belongs_to_image
from routes.upload_routes import upload_bp
from routes.report_routes import report_bp
from routes.dashboard_routes import dashboard_bp
from routes.worker_routes import worker_bp
from routes.complaint_routes import complaint_bp
from auth import auth_bp, current_user
from security import audit_api_activity

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
RESULT_FOLDER = os.path.join(BASE_DIR, "results")
FRONTEND_DIST = os.environ.get("FRONTEND_DIST", os.path.join(BASE_DIR, "static_dist"))

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(RESULT_FOLDER, exist_ok=True)

# Extra browser origins allowed to call the API (only needed when the React app is
# hosted on a different domain than this server). Comma separated.
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}
EXTRA_ORIGINS = {
    o.strip().rstrip("/")
    for o in os.environ.get("ALLOWED_ORIGINS", "").split(",")
    if o.strip()
}
ALLOWED_ORIGINS = DEV_ORIGINS | EXTRA_ORIGINS

IS_PRODUCTION = os.environ.get("APP_ENV", "development").lower() == "production"

app = Flask(__name__)

CORS(app, supports_credentials=True, origins=sorted(ALLOWED_ORIGINS))
app.config.update(
    SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=os.environ.get(
        "SESSION_COOKIE_SECURE", "true" if IS_PRODUCTION else "false"
    ).lower() == "true",
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=8 * 60 * 60,
    MAX_CONTENT_LENGTH=16 * 1024 * 1024,
)


# ---------------------------------------------------------------------------
# /api prefix handling
# The React app calls /api/<route>. In development Vite strips "/api"; here a tiny
# WSGI wrapper does the same so the Flask routes stay unchanged.
# ---------------------------------------------------------------------------
class ApiPrefixMiddleware:
    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path == "/api" or path.startswith("/api/"):
            environ["PATH_INFO"] = path[4:] or "/"
            environ["road.is_api"] = True
        return self.wsgi_app(environ, start_response)


app.wsgi_app = ApiPrefixMiddleware(app.wsgi_app)


SERVE_SPA = os.path.isfile(os.path.join(FRONTEND_DIST, "index.html"))


def _is_same_origin(origin):
    """True when the browser Origin header points at this very server."""
    try:
        return urlparse(origin).netloc == request.host
    except ValueError:
        return False


@app.before_request
def route_spa_or_api():
    """With a React build present, only /api/* reaches the API. Everything else
    (/reports, /workers, /map ... on refresh) must return the React app, otherwise the
    browser URL would collide with the API route of the same name."""
    if not SERVE_SPA or request.environ.get("road.is_api") or request.path == "/health":
        return None
    return serve_frontend(request.path.lstrip("/"))


@app.before_request
def protect_session_routes():
    """Deny cross-site state changes (CSRF guard) - same-origin and listed origins pass."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("Origin")
        if origin and origin.rstrip("/") not in ALLOWED_ORIGINS and not _is_same_origin(origin):
            return jsonify({"success": False, "message": "Request origin is not allowed."}), 403


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return audit_api_activity(response)


# ---------------------------------------------------------------------------
# Database + blueprints
# ---------------------------------------------------------------------------
init_db()

app.register_blueprint(upload_bp)
app.register_blueprint(report_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(worker_bp)
app.register_blueprint(complaint_bp)
app.register_blueprint(auth_bp)


@app.route("/health")
def health():
    return {"success": True, "message": "AI Road Health Monitoring Backend Running"}


def _protected_image(folder, filename):
    user = current_user()
    if not user:
        return jsonify({"success": False, "message": "Please sign in to continue."}), 401
    if user["role"] == "Reporter" and not report_belongs_to_image(filename, user["username"]):
        return jsonify({"success": False, "message": "You do not have access to this image."}), 403
    return send_from_directory(folder, filename)


@app.route("/results/<path:filename>")
def result_image(filename):
    return _protected_image(RESULT_FOLDER, filename)


@app.route("/uploads/<path:filename>")
def uploaded_image(filename):
    return _protected_image(UPLOAD_FOLDER, filename)


# ---------------------------------------------------------------------------
# React single-page app (production build)
# ---------------------------------------------------------------------------
@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path):
    if request.environ.get("road.is_api"):
        return jsonify({"success": False, "message": "API route not found."}), 404

    if not SERVE_SPA:
        return jsonify({
            "success": True,
            "message": "API is running. The React build was not found - run 'npm run build' "
                       "in /frontend or use the Vite dev server on http://localhost:5173.",
        })

    full_path = safe_join(FRONTEND_DIST, path) if path else None
    if full_path and os.path.isfile(full_path):
        return send_from_directory(FRONTEND_DIST, path)
    return send_from_directory(FRONTEND_DIST, "index.html")  # client-side routing


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", 5000)),
        debug=not IS_PRODUCTION and os.environ.get("FLASK_DEBUG", "1") == "1",
    )
