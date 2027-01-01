"""MongoDB (PyMongo) connection management, index setup, and account data helpers.

IMPORTANT: Never log, print, or expose MONGODB_URI or credentials in error messages.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import certifi
from bson import ObjectId
from flask import current_app
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import ConfigurationError, PyMongoError

from services.image_service import delete_item_files

logger = logging.getLogger(__name__)

COLLECTIONS = (
    "users",
    "wardrobe_items",
    "outfits",
    "history",
    "planner",
    "feedback",
)

_clients: dict[int, MongoClient] = {}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def get_mongo_client(app=None) -> MongoClient:
    """Return a cached PyMongo client configured safely for MongoDB Atlas TLS."""
    target_app = app or current_app
    key = id(target_app)
    existing = _clients.get(key)
    if existing is not None:
        return existing

    # Support injected mock client/db in automated tests
    if target_app.config.get("TEST_DB") is not None:
        raise RuntimeError("TEST_DB is configured; call get_db() instead.")

    uri = (target_app.config.get("MONGODB_URI") or "").strip()
    if not uri:
        raise ConfigurationError(
            "MONGODB_URI is not configured in the environment (.env)."
        )

    kwargs: dict[str, Any] = {
        "serverSelectionTimeoutMS": 4500,
        "connectTimeoutMS": 4500,
        "tz_aware": True,
    }
    if uri.startswith("mongodb+srv://") or "tls=true" in uri.lower() or "ssl=true" in uri.lower():
        kwargs["tlsCAFile"] = certifi.where()

    client = MongoClient(uri, **kwargs)
    _clients[key] = client
    return client


def get_db(app=None) -> Database:
    """Return the active MongoDB database instance."""
    target_app = app or current_app
    test_db = target_app.config.get("TEST_DB")
    if test_db is not None:
        return test_db

    db_name = (target_app.config.get("MONGODB_DB") or "stylenest").strip() or "stylenest"
    return get_mongo_client(target_app)[db_name]


def ensure_indexes(db: Database) -> None:
    """Create required indexes across all 6 StyleNest collections."""
    # users
    db.users.create_index([("email", ASCENDING)], unique=True, name="idx_users_email_unique")

    # wardrobe_items
    db.wardrobe_items.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_wardrobe_user_created",
    )
    db.wardrobe_items.create_index(
        [("user_id", ASCENDING), ("category", ASCENDING)],
        name="idx_wardrobe_user_category",
    )
    db.wardrobe_items.create_index(
        [("user_id", ASCENDING), ("status", ASCENDING)],
        name="idx_wardrobe_user_status",
    )
    db.wardrobe_items.create_index(
        [("user_id", ASCENDING), ("color_name", ASCENDING)],
        name="idx_wardrobe_user_color",
    )

    # outfits
    db.outfits.create_index(
        [("user_id", ASCENDING), ("is_favourite", ASCENDING)],
        name="idx_outfits_user_fav",
    )
    db.outfits.create_index(
        [("user_id", ASCENDING), ("lookbook_name", ASCENDING)],
        name="idx_outfits_user_lookbook",
    )
    db.outfits.create_index(
        [("user_id", ASCENDING), ("created_at", DESCENDING)],
        name="idx_outfits_user_created",
    )

    # history
    db.history.create_index(
        [("user_id", ASCENDING), ("worn_date", DESCENDING)],
        name="idx_history_user_date",
    )
    db.history.create_index(
        [("user_id", ASCENDING), ("item_ids", ASCENDING)],
        name="idx_history_user_items",
    )

    # planner
    db.planner.create_index(
        [("user_id", ASCENDING), ("date", ASCENDING)],
        name="idx_planner_user_date",
    )

    # feedback
    db.feedback.create_index(
        [("user_id", ASCENDING), ("rating", ASCENDING)],
        name="idx_feedback_user_rating",
    )
    db.feedback.create_index(
        [("user_id", ASCENDING), ("item_ids", ASCENDING)],
        name="idx_feedback_user_items",
    )


def init_db(app) -> bool:
    """Attempt connection ping + index creation on startup without exposing secrets."""
    try:
        db = get_db(app)
        if app.config.get("TEST_DB") is None:
            db.command("ping")
        ensure_indexes(db)
        app.config["DB_READY"] = True
        logger.info("MongoDB connected and indexes ensured for database '%s'.", db.name)
        return True
    except (PyMongoError, ConfigurationError, RuntimeError) as exc:
        app.config["DB_READY"] = False
        # Log only exception class — never include URI/credentials
        logger.warning("MongoDB initialization deferred (%s).", exc.__class__.__name__)
        return False


def to_object_id(value: str | ObjectId | None) -> ObjectId | None:
    if isinstance(value, ObjectId):
        return value
    if isinstance(value, str) and ObjectId.is_valid(value):
        return ObjectId(value)
    return None


def _json_safe(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items() if k != "password_hash"}
    return value


def serialize_user_export(db: Database, user_id: ObjectId) -> dict[str, Any]:
    """Export all data owned by a single user (excluding password hash)."""
    user_doc = db.users.find_one({"_id": user_id}, {"password_hash": 0})
    export: dict[str, Any] = {
        "app": "StyleNest",
        "exported_at": utc_now().isoformat(),
        "account": _json_safe(user_doc) if user_doc else None,
        "wardrobe_items": [_json_safe(d) for d in db.wardrobe_items.find({"user_id": user_id})],
        "outfits": [_json_safe(d) for d in db.outfits.find({"user_id": user_id})],
        "history": [_json_safe(d) for d in db.history.find({"user_id": user_id})],
        "planner": [_json_safe(d) for d in db.planner.find({"user_id": user_id})],
        "feedback": [_json_safe(d) for d in db.feedback.find({"user_id": user_id})],
    }
    return export


def delete_user_account(db: Database, user_id: ObjectId, upload_folder: str | None = None) -> None:
    """Permanently delete a user's records across all 6 collections and their uploads."""
    if upload_folder:
        for item in db.wardrobe_items.find({"user_id": user_id}, {"image_file": 1, "thumb_file": 1}):
            delete_item_files(upload_folder, item)

    for col_name in ("wardrobe_items", "outfits", "history", "planner", "feedback"):
        db[col_name].delete_many({"user_id": user_id})
    db.users.delete_one({"_id": user_id})
