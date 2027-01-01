"""StyleNest — Flask application entry point."""

from __future__ import annotations

import logging
import os
import secrets
from datetime import timedelta
from pathlib import Path
from threading import Lock

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, flash
from flask_wtf.csrf import CSRFError, CSRFProtect

load_dotenv(Path(__file__).resolve().parent / ".env")

csrf = CSRFProtect()

APP_NAME = "StyleNest"
APP_TAGLINE = "Where every outfit finds its way home."


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the StyleNest Flask application."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    is_vercel = os.getenv("VERCEL") == "1"
    is_prod = os.getenv("FLASK_ENV", "development").lower() == "production" or is_vercel
    secret_key = os.getenv("SECRET_KEY")
    if not secret_key:
        if is_prod:
            raise RuntimeError("SECRET_KEY must be configured for production deployments.")
        secret_key = secrets.token_hex(32)

    max_upload_mb = int(os.getenv("MAX_CONTENT_LENGTH_MB", "8"))
    if is_vercel:
        max_upload_mb = min(max_upload_mb, 4)
    upload_folder = os.getenv(
        "UPLOAD_FOLDER",
        "/tmp/stylenest" if is_vercel else "uploads",
    )

    app.config.from_mapping(
        APP_NAME=APP_NAME,
        APP_TAGLINE=APP_TAGLINE,
        SECRET_KEY=secret_key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=is_prod,
        PERMANENT_SESSION_LIFETIME=timedelta(days=14),
        WTF_CSRF_TIME_LIMIT=86400,
        MAX_CONTENT_LENGTH=max_upload_mb * 1024 * 1024,
        UPLOAD_FOLDER=str(Path(upload_folder).resolve()),
        USE_BLOB_STORAGE=is_vercel or os.getenv("USE_BLOB_STORAGE", "").lower() == "true",
        MONGODB_URI=os.getenv("MONGODB_URI", ""),
        MONGODB_DB=os.getenv("MONGODB_DB", "stylenest"),
        DB_READY=False,
        DB_INIT_ATTEMPTED=False,
    )

    if test_config:
        app.config.update(test_config)

    csrf.init_app(app)

    # Initialize MongoDB on the first request, not while importing this module.
    logging.basicConfig(level=logging.INFO)
    from models.db import init_db

    db_init_lock = Lock()

    @app.before_request
    def initialize_database():
        if app.config["DB_INIT_ATTEMPTED"]:
            return None
        with db_init_lock:
            if app.config["DB_INIT_ATTEMPTED"]:
                return None
            init_db(app)
            app.config["DB_INIT_ATTEMPTED"] = True
        return None

    # Global template context
    @app.context_processor
    def inject_globals():
        from routes.auth import get_current_user

        css_path = Path(app.static_folder) / "css" / "app.css"
        asset_v = int(css_path.stat().st_mtime) if css_path.exists() else 1
        return {
            "app_name": app.config["APP_NAME"],
            "app_tagline": app.config["APP_TAGLINE"],
            "asset_v": asset_v,
            "current_user": get_current_user(),
        }

    # Ensure private upload folder exists outside static/
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    # Register blueprints
    from routes.auth import auth_bp
    from routes.dashboard import dashboard_bp
    from routes.extras import extras_bp
    from routes.main import main_bp
    from routes.outfits import outfits_bp
    from routes.planner import planner_bp
    from routes.wardrobe import wardrobe_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(wardrobe_bp)
    app.register_blueprint(outfits_bp)
    app.register_blueprint(planner_bp)
    app.register_blueprint(extras_bp)

    # Security headers & fast static caching (assets carry ?v=asset_v cache-busting)
    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        if request.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "public, max-age=86400")
        return response

    # Error handlers
    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        wants_json = (
            bool(request.headers.get("X-CSRFToken"))
            or request.path.startswith("/upload/")
            or request.path.endswith("/ai-tag")
            or request.is_json
            or (
                request.accept_mimetypes.best == "application/json"
                and not request.accept_mimetypes.accept_html
            )
        )
        if wants_json:
            return (
                jsonify(
                    {
                        "ok": False,
                        "csrf_expired": True,
                        "error": "Session refreshed. Please reload this page and try again.",
                    }
                ),
                400,
            )
        return error.get_response()

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def payload_too_large(error):
        max_upload_mb = max(1, app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024))
        return render_template("errors/413.html", max_upload_mb=max_upload_mb), 413

    @app.errorhandler(500)
    def internal_error(error):
        return render_template("errors/500.html"), 500

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_ENV", "development").lower() != "production",
    )
