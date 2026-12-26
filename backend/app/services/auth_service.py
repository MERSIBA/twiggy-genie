
import json
import os
import sqlite3
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

import jwt


# Project database location
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DB_FILE = PROJECT_ROOT / "data" / "twiggy.db"

# JWT configuration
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
    """Create the users table if it does not exist."""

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


def create_user(diet, allergens, city, budget, address=None):
    """Create and persist a new user profile."""

    diet = diet.strip().lower()
    city = city.strip()

    if diet not in ALLOWED_DIETS:
        raise ValueError("Invalid diet preference.")

    if not city:
        raise ValueError("City is required.")

    if isinstance(budget, bool) or not isinstance(budget, (int, float)):
        raise ValueError("Budget must be a number.")

    if budget <= 0:
        raise ValueError("Budget must be greater than zero.")

    if not isinstance(allergens, list):
        raise ValueError("Allergens must be a list.")

    if not all(isinstance(item, str) and item.strip() for item in allergens):
        raise ValueError("Every allergen must be a non-empty string.")

    user_id = str(uuid.uuid4())

    profile = {
        "user_id": user_id,
        "diet": diet,
        "allergens": json.dumps(
            sorted({item.strip().lower() for item in allergens})
        ),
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
    """Retrieve a user profile from SQLite."""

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


def create_access_token(user_id):
    """Generate a signed JWT access token."""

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
    """Verify a JWT and retrieve its associated user."""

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


# Initialize the database when this module loads
init_db()
