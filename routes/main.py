"""Public pages, PWA manifest, and service worker."""

from __future__ import annotations

from flask import Blueprint, current_app, render_template, send_from_directory

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def landing():
    """Public editorial landing page."""
    return render_template("landing.html")


@main_bp.route("/manifest.json")
def manifest():
    return send_from_directory(
        current_app.static_folder,
        "manifest.json",
        mimetype="application/manifest+json",
    )


@main_bp.route("/sw.js")
def service_worker():
    response = send_from_directory(
        current_app.static_folder,
        "sw.js",
        mimetype="application/javascript",
    )
    response.headers["Cache-Control"] = "no-cache"
    return response


@main_bp.route("/offline")
def offline():
    return render_template("offline.html")


@main_bp.route("/design-system")
def design_system():
    return render_template("design_system.html", active_nav="design")
