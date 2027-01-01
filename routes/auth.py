"""Authentication, profile, style preferences, and admin-free settings blueprint."""

from __future__ import annotations

import functools
import json
import logging
from urllib.parse import urlparse

from bson import ObjectId
from flask import (
    Blueprint,
    Response,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from pymongo.errors import ConfigurationError, DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

from models.db import (
    delete_user_account,
    ensure_indexes,
    get_db,
    serialize_user_export,
    to_object_id,
    utc_now,
)
from models.schemas import (
    COLOUR_NAMES,
    OCCASION_KEYS,
    OCCASIONS,
    PREFERRED_COLOURS,
    STYLE_KEYS,
    STYLE_TAGS,
    TEMP_UNITS,
    THEME_CHOICES,
    is_valid_email,
    normalize_email,
    sanitize_choices,
)

auth_bp = Blueprint("auth", __name__)
logger = logging.getLogger(__name__)

DB_ERROR_MESSAGE = (
    "We couldn't reach your wardrobe database right now. Please try again in a moment."
)


def _safe_next_url(target: str | None) -> str | None:
    """Allow only relative in-app redirects."""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        return None
    if not target.startswith("/") or target.startswith("//"):
        return None
    return target


def get_current_user() -> dict | None:
    """Fetch the authenticated user document (without password_hash) once per request."""
    if hasattr(g, "_current_user"):
        return g._current_user

    raw_id = session.get("user_id")
    oid = to_object_id(raw_id)
    if oid is None:
        g._current_user = None
        return None

    try:
        db = get_db()
        user = db.users.find_one({"_id": oid}, {"password_hash": 0})
    except (PyMongoError, ConfigurationError):
        g._current_user = None
        return None

    if user is None:
        session.clear()
    g._current_user = user
    return user


def login_required(view):
    """Protect HTML and JSON endpoints behind authenticated sessions."""

    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if user is None:
            if request.accept_mimetypes.best == "application/json" and not request.accept_mimetypes.accept_html:
                return jsonify({"error": "Authentication required."}), 401
            flash("Please log in to continue.", "info")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapped


def _db_ready_or_error():
    """Return active database handle, retrying index setup once if startup ping deferred."""
    db = get_db()
    if not current_app.config.get("DB_READY"):
        try:
            ensure_indexes(db)
            current_app.config["DB_READY"] = True
        except (PyMongoError, ConfigurationError) as exc:
            logger.warning("Deferred index setup failed during auth (%s).", exc.__class__.__name__)
            # Fail fast on unreachable DB instead of paying a second full timeout in the caller
            if exc.__class__.__name__ == "ServerSelectionTimeoutError":
                raise
    return db


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user() is not None:
        return redirect(url_for("dashboard.home"))

    form_data = {"name": "", "email": "", "city": ""}
    errors: dict[str, str] = {}

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = normalize_email(request.form.get("email") or "")
        city = (request.form.get("city") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        form_data = {"name": name, "email": email, "city": city}

        if len(name) < 2 or len(name) > 80:
            errors["name"] = "Please enter your name (2 to 80 characters)."
        if not is_valid_email(email):
            errors["email"] = "Please enter a valid email address."
        if len(password) < 8:
            errors["password"] = "Password must be at least 8 characters long."
        elif len(password) > 128:
            errors["password"] = "Password must be 128 characters or fewer."
        if confirm_password != password:
            errors["confirm_password"] = "Passwords do not match."
        if len(city) > 80:
            errors["city"] = "City name must be 80 characters or fewer."

        if not errors:
            try:
                db = _db_ready_or_error()
                now = utc_now()
                doc = {
                    "email": email,
                    "password_hash": generate_password_hash(password),
                    "name": name,
                    "city": city,
                    "lat": None,
                    "lon": None,
                    "temp_unit": "C",
                    "theme": "system",
                    "style_preferences": {
                        "occasions": [],
                        "colours": [],
                        "styles": [],
                        "notes": "",
                    },
                    "created_at": now,
                    "updated_at": now,
                }
                result = db.users.insert_one(doc)
                session.clear()
                session["user_id"] = str(result.inserted_id)
                session.permanent = True
                flash(f"Welcome to StyleNest, {name}!", "success")
                return redirect(url_for("dashboard.home"))
            except DuplicateKeyError:
                errors["email"] = "An account with this email already exists."
            except (PyMongoError, ConfigurationError) as exc:
                logger.warning("Registration database error (%s).", exc.__class__.__name__)
                errors["form"] = DB_ERROR_MESSAGE

    return render_template("auth/register.html", form_data=form_data, errors=errors)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user() is not None:
        return redirect(url_for("dashboard.home"))

    form_data = {"email": ""}
    errors: dict[str, str] = {}
    next_url = _safe_next_url(request.args.get("next") or request.form.get("next"))

    if request.method == "POST":
        email = normalize_email(request.form.get("email") or "")
        password = request.form.get("password") or ""
        form_data = {"email": email}

        if not is_valid_email(email):
            errors["email"] = "Please enter a valid email address."
        if not password:
            errors["password"] = "Please enter your password."

        if not errors:
            try:
                db = _db_ready_or_error()
                user = db.users.find_one({"email": email})
                if user is None or not check_password_hash(user.get("password_hash", ""), password):
                    errors["form"] = "Incorrect email or password. Please try again."
                else:
                    session.clear()
                    session["user_id"] = str(user["_id"])
                    session.permanent = True
                    flash(f"Welcome back, {user.get('name', 'there')}.", "success")
                    return redirect(next_url or url_for("dashboard.home"))
            except (PyMongoError, ConfigurationError) as exc:
                logger.warning("Login database error (%s).", exc.__class__.__name__)
                errors["form"] = DB_ERROR_MESSAGE

    return render_template(
        "auth/login.html",
        form_data=form_data,
        errors=errors,
        next_url=next_url or "",
    )


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out safely.", "info")
    return redirect(url_for("main.landing"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = get_current_user()
    errors: dict[str, str] = {}

    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        city = (request.form.get("city") or "").strip()
        notes = (request.form.get("notes") or "").strip()
        occasions = sanitize_choices(request.form.getlist("occasions"), OCCASION_KEYS)
        colours = sanitize_choices(request.form.getlist("colours"), COLOUR_NAMES)
        styles = sanitize_choices(request.form.getlist("styles"), STYLE_KEYS)

        if len(name) < 2 or len(name) > 80:
            errors["name"] = "Name must be between 2 and 80 characters."
        if len(city) > 80:
            errors["city"] = "City name must be 80 characters or fewer."
        if len(notes) > 400:
            errors["notes"] = "Style notes must be 400 characters or fewer."

        if not errors:
            try:
                db = _db_ready_or_error()
                db.users.update_one(
                    {"_id": user["_id"]},
                    {
                        "$set": {
                            "name": name,
                            "city": city,
                            "location_auto": not bool(city),
                            "style_preferences": {
                                "occasions": occasions,
                                "colours": colours,
                                "styles": styles,
                                "notes": notes,
                            },
                            "updated_at": utc_now(),
                        }
                    },
                )
                flash("Profile and style preferences saved.", "success")
                return redirect(url_for("auth.profile"))
            except (PyMongoError, ConfigurationError):
                errors["form"] = DB_ERROR_MESSAGE

    return render_template(
        "auth/profile.html",
        user=user,
        errors=errors,
        occasions=OCCASIONS,
        style_tags=STYLE_TAGS,
        preferred_colours=PREFERRED_COLOURS,
        active_nav="profile",
    )


@auth_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    user = get_current_user()
    errors: dict[str, str] = {}

    if request.method == "POST":
        action = request.form.get("action") or "preferences"

        if action == "preferences":
            theme = (request.form.get("theme") or "system").strip().lower()
            city = (request.form.get("city") or "").strip()
            temp_unit = (request.form.get("temp_unit") or "C").strip().upper()

            if theme not in THEME_CHOICES:
                theme = "system"
            if temp_unit not in TEMP_UNITS:
                temp_unit = "C"
            if len(city) > 80:
                errors["city"] = "City name must be 80 characters or fewer."

            if not errors:
                try:
                    db = _db_ready_or_error()
                    db.users.update_one(
                        {"_id": user["_id"]},
                        {
                            "$set": {
                                "theme": theme,
                                "city": city,
                                "location_auto": not bool(city),
                                "temp_unit": temp_unit,
                                "updated_at": utc_now(),
                            }
                        },
                    )
                    flash("Settings saved.", "success")
                    return redirect(url_for("auth.settings"))
                except (PyMongoError, ConfigurationError):
                    errors["form"] = DB_ERROR_MESSAGE

        elif action == "password":
            current_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            confirm_pw = request.form.get("confirm_password") or ""

            if not current_pw:
                errors["current_password"] = "Enter your current password."
            if len(new_pw) < 8:
                errors["new_password"] = "New password must be at least 8 characters."
            elif len(new_pw) > 128:
                errors["new_password"] = "New password must be 128 characters or fewer."
            if confirm_pw != new_pw:
                errors["confirm_password"] = "New passwords do not match."

            if not errors:
                try:
                    db = _db_ready_or_error()
                    fresh = db.users.find_one({"_id": user["_id"]}, {"password_hash": 1})
                    if fresh is None or not check_password_hash(fresh.get("password_hash", ""), current_pw):
                        errors["current_password"] = "Current password is incorrect."
                    else:
                        db.users.update_one(
                            {"_id": user["_id"]},
                            {
                                "$set": {
                                    "password_hash": generate_password_hash(new_pw),
                                    "updated_at": utc_now(),
                                }
                            },
                        )
                        flash("Password updated.", "success")
                        return redirect(url_for("auth.settings"))
                except (PyMongoError, ConfigurationError):
                    errors["form"] = DB_ERROR_MESSAGE

    return render_template(
        "auth/settings.html",
        user=user,
        errors=errors,
        active_nav="settings",
    )


@auth_bp.route("/settings/export", methods=["GET"])
@login_required
def export_data():
    user = get_current_user()
    try:
        db = _db_ready_or_error()
        payload = serialize_user_export(db, user["_id"])
    except (PyMongoError, ConfigurationError):
        flash(DB_ERROR_MESSAGE, "error")
        return redirect(url_for("auth.settings"))

    body = json.dumps(payload, indent=2, ensure_ascii=False)
    return Response(
        body,
        mimetype="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="stylenest-export.json"',
            "Cache-Control": "no-store",
        },
    )


@auth_bp.route("/settings/delete", methods=["POST"])
@login_required
def delete_account():
    user = get_current_user()
    confirm_text = (request.form.get("confirm_delete") or "").strip().upper()
    password = request.form.get("delete_password") or ""

    if confirm_text != "DELETE":
        flash("Type DELETE in uppercase to confirm permanent account deletion.", "error")
        return redirect(url_for("auth.settings"))

    try:
        db = _db_ready_or_error()
        fresh = db.users.find_one({"_id": user["_id"]}, {"password_hash": 1})
        if fresh is None or not password or not check_password_hash(fresh.get("password_hash", ""), password):
            flash("Incorrect password. Your account was not deleted.", "error")
            return redirect(url_for("auth.settings"))

        delete_user_account(
            db,
            ObjectId(user["_id"]),
            upload_folder=current_app.config.get("UPLOAD_FOLDER"),
        )
        session.clear()
        flash("Your StyleNest account and wardrobe data have been permanently deleted.", "info")
        return redirect(url_for("main.landing"))
    except (PyMongoError, ConfigurationError):
        flash(DB_ERROR_MESSAGE, "error")
        return redirect(url_for("auth.settings"))
