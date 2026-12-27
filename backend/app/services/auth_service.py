
import json
import os
import sqlite3
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

import jwt


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DB_FILE = PROJECT_ROOT / "data" / "twiggy.db"

JWT_SECRET = os.getenv(
    "JWT_SECRET",
    "twiggy-genie-development-secret-change-before-deployment"
)
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRY_HOURS = 24

ALLOWED_DIETS = {"veg", "jain", "eggetarian", "nonveg"}


def get_connection():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_FILE)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                diet TEXT NOT NULL,
                allergens TEXT NOT NULL,
                city TEXT NOT NULL,
                budget REAL NOT NULL,
                address TEXT,
                created_at TEXT NOT NULL
            )
        """)


def normalize_allergens(allergens):
    if not isinstance(allergens, list):
        raise ValueError("Allergens must be a list.")

    if not all(
        isinstance(item, str) and item.strip()
        for item in allergens
    ):
        raise ValueError(
            "Every allergen must be a non-empty string."
        )

    return sorted({
        item.strip().lower()
        for item in allergens
    })


def create_user(diet, allergens, city, budget, address=None):
    diet = diet.strip().lower()
    city = city.strip()

    if diet not in ALLOWED_DIETS:
        raise ValueError("Invalid diet preference.")

    if not city:
        raise ValueError("City is required.")

    if isinstance(budget, bool) or not isinstance(
        budget, (int, float)
    ):
        raise ValueError("Budget must be a number.")

    if budget <= 0:
        raise ValueError("Budget must be greater than zero.")

    normalized_allergens = normalize_allergens(allergens)

    user_id = str(uuid.uuid4())

    profile = {
        "user_id": user_id,
        "diet": diet,
        "allergens": json.dumps(normalized_allergens),
        "city": city,
        "budget": float(budget),
        "address": address,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO users (
                user_id, diet, allergens, city,
                budget, address, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            profile["user_id"],
            profile["diet"],
            profile["allergens"],
            profile["city"],
            profile["budget"],
            profile["address"],
            profile["created_at"]
        ))

    return get_user_by_id(user_id)


def get_user_by_id(user_id):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,)
        ).fetchone()

    if row is None:
        return None

    user = dict(row)
    user["allergens"] = json.loads(user["allergens"])

    return user


def update_user_profile(user_id, updates):
    """Update only explicitly supplied profile fields."""

    if not isinstance(updates, dict):
        raise ValueError("Invalid profile update.")

    allowed_fields = {
        "diet", "allergens", "city", "budget", "address"
    }

    if not set(updates).issubset(allowed_fields):
        raise ValueError("Unsupported profile field.")

    if not updates:
        return get_user_by_id(user_id)

    validated = {}

    if "diet" in updates:
        diet = updates["diet"]

        if not isinstance(diet, str):
            raise ValueError("Diet must be a string.")

        diet = diet.strip().lower()

        if diet not in ALLOWED_DIETS:
            raise ValueError("Invalid diet preference.")

        validated["diet"] = diet

    if "allergens" in updates:
        validated["allergens"] = json.dumps(
            normalize_allergens(updates["allergens"])
        )

    if "city" in updates:
        city = updates["city"]

        if not isinstance(city, str) or not city.strip():
            raise ValueError("City is required.")

        validated["city"] = city.strip()

    if "budget" in updates:
        budget = updates["budget"]

        if (
            isinstance(budget, bool)
            or not isinstance(budget, (int, float))
            or budget <= 0
        ):
            raise ValueError("Budget must be greater than zero.")

        validated["budget"] = float(budget)

    if "address" in updates:
        address = updates["address"]

        if address is not None:
            if not isinstance(address, str) or len(address.strip()) < 5:
                raise ValueError("Address must contain at least 5 characters.")
            if len(address) > 300:
                raise ValueError("Address is too long.")
            address = address.strip()

        validated["address"] = address

    if not validated:
        return get_user_by_id(user_id)

    columns = list(validated.keys())
    assignments = ", ".join(
        f"{column} = ?" for column in columns
    )
    values = [validated[column] for column in columns]
    values.append(user_id)

    with get_connection() as connection:
        cursor = connection.execute(
            f"UPDATE users SET {assignments} WHERE user_id = ?",
            values
        )

        if cursor.rowcount == 0:
            raise ValueError("User profile not found.")

    return get_user_by_id(user_id)


def create_access_token(user_id):
    now = datetime.now(timezone.utc)

    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + timedelta(hours=TOKEN_EXPIRY_HOURS)
    }

    return jwt.encode(
        payload,
        JWT_SECRET,
        algorithm=JWT_ALGORITHM
    )


def get_user_from_token(token):
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM]
        )

        user_id = payload.get("sub")

        if not user_id:
            return None

        return get_user_by_id(user_id)

    except jwt.InvalidTokenError:
        return None


init_db()
