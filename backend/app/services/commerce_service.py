
import json
import math
import sqlite3
import uuid

from pathlib import Path
from datetime import datetime, timedelta, timezone


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DB_FILE = PROJECT_ROOT / "data" / "twiggy.db"

ORDER_STATUSES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED"
]

ORDER_STAGE_SECONDS = 300


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_connection():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_FILE)
    connection.row_factory = sqlite3.Row
    return connection


def init_commerce_db():
    with get_connection() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS carts (
                user_id TEXT PRIMARY KEY,
                restaurant_id TEXT
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS cart_items (
                user_id TEXT NOT NULL,
                dish_id TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 20),
                PRIMARY KEY(user_id, dish_id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS order_previews (
                preview_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                preview_data TEXT NOT NULL,
                status TEXT NOT NULL,
                expires_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                order_data TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)


# --------------------------------------------------
# RESTAURANT AND DISH HELPERS
# --------------------------------------------------

def get_restaurant(restaurants, restaurant_id):
    return next(
        (
            r for r in restaurants
            if r["id"].upper() == restaurant_id.upper()
        ),
        None
    )


def get_dish(dishes, dish_id):
    return next(
        (
            d for d in dishes
            if d["id"].upper() == dish_id.upper()
        ),
        None
    )


# --------------------------------------------------
# ALLERGEN HELPERS
# --------------------------------------------------

def normalize_allergens(value):
    """Normalize allergen metadata from strings or lists."""

    if isinstance(value, str):
        values = value.split(";")
    elif isinstance(value, list):
        values = value
    else:
        values = []

    return {
        str(item).strip().lower()
        for item in values
        if str(item).strip()
    }


def get_user_allergens(user):
    return normalize_allergens(user.get("allergens", []))


def is_allergen_data_verified(dish):
    """
    Require an explicit verification flag.

    Missing flags, false flags, and empty allergen metadata
    are treated as unverified.
    """

    return (
        dish.get("allergen_data_verified") is True
        and bool(normalize_allergens(dish.get("allergens", [])))
    )


# --------------------------------------------------
# DIETARY AND ALLERGEN VALIDATION
# --------------------------------------------------

def check_dietary_rules(user, dish):

    diet = str(user.get("diet", "veg")).lower()
    veg_type = str(dish.get("veg_type", "")).lower()

    if diet == "veg" and veg_type != "veg":
        return False, "This dish does not meet your vegetarian preference."

    if diet == "jain":
        if veg_type != "veg" or not dish.get("jain_friendly", False):
            return False, "This dish is not suitable for your Jain preference."

    if diet == "eggetarian" and veg_type == "nonveg":
        return False, "Non-vegetarian dishes are not allowed for your diet."

    user_allergens = get_user_allergens(user)

    if user_allergens:

        if not is_allergen_data_verified(dish):
            return False, (
                "This dish cannot be approved because its allergen "
                "information has not been verified."
            )

        dish_allergens = normalize_allergens(
            dish.get("allergens", [])
        )

        matched = dish_allergens.intersection(user_allergens)

        if matched:
            return False, (
                "This dish contains your restricted allergen(s): "
                + ", ".join(sorted(matched))
            )

    return True, "Dietary checks passed."


# --------------------------------------------------
# DISTANCE CALCULATION
# --------------------------------------------------

def calculate_distance_km(lat1, lng1, lat2, lng2):

    earth_radius = 6371

    lat1, lng1 = math.radians(lat1), math.radians(lng1)
    lat2, lng2 = math.radians(lat2), math.radians(lng2)

    dlat = lat2 - lat1
    dlng = lng2 - lng1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin(dlng / 2) ** 2
    )

    return earth_radius * 2 * math.atan2(
        math.sqrt(a), math.sqrt(1 - a)
    )


# --------------------------------------------------
# CART MANAGEMENT
# --------------------------------------------------

def get_cart(user_id, dishes):

    with get_connection() as connection:

        cart = connection.execute(
            "SELECT restaurant_id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if cart is None:
            return {
                "restaurant_id": None,
                "items": [],
                "total": 0.0
            }

        rows = connection.execute(
            """
            SELECT dish_id, quantity
            FROM cart_items
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchall()

    items = []
    total = 0.0

    for row in rows:

        dish = get_dish(dishes, row["dish_id"])

        if dish is None:
            continue

        subtotal = float(dish["price"]) * row["quantity"]
        total += subtotal

        items.append({
            "dish_id": dish["id"],
            "dish_name": dish["name"],
            "quantity": row["quantity"],
            "price": float(dish["price"]),
            "subtotal": round(subtotal, 2)
        })

    return {
        "restaurant_id": cart["restaurant_id"],
        "items": items,
        "total": round(total, 2)
    }


def add_to_cart(user, dish_id, quantity, dishes, restaurants):

    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise ValueError("Quantity must be a whole number.")

    if quantity < 1 or quantity > 20:
        raise ValueError("Quantity must be between 1 and 20.")

    dish = get_dish(dishes, dish_id)

    if dish is None:
        raise ValueError("Dish not found.")

    restaurant = get_restaurant(restaurants, dish["restaurant_id"])

    if restaurant is None or not restaurant["is_open"]:
        raise ValueError("Restaurant is closed or unavailable.")

    allowed, message = check_dietary_rules(user, dish)

    if not allowed:
        raise ValueError(message)

    user_id = user["user_id"]
    restaurant_id = dish["restaurant_id"]

    with get_connection() as connection:

        connection.execute(
            """
            INSERT OR IGNORE INTO carts (user_id, restaurant_id)
            VALUES (?, NULL)
            """,
            (user_id,)
        )

        cart = connection.execute(
            "SELECT restaurant_id FROM carts WHERE user_id = ?",
            (user_id,)
        ).fetchone()

        if (
            cart["restaurant_id"] is not None
            and cart["restaurant_id"] != restaurant_id
        ):
            raise ValueError(
                "Your cart already contains items from another restaurant. "
                "Clear your cart before choosing another restaurant."
            )

        existing = connection.execute(
            """
            SELECT quantity FROM cart_items
            WHERE user_id = ? AND dish_id = ?
            """,
            (user_id, dish["id"])
        ).fetchone()

        current_quantity = existing["quantity"] if existing else 0
        new_quantity = current_quantity + quantity

        if new_quantity > 20:
            raise ValueError("Maximum quantity per dish is 20.")

        current_rows = connection.execute(
            """
            SELECT dish_id, quantity FROM cart_items
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchall()

        new_total = sum(
            float(get_dish(dishes, row["dish_id"])["price"]) * row["quantity"]
            for row in current_rows
            if get_dish(dishes, row["dish_id"]) is not None
        )

        if existing:
            new_total -= float(dish["price"]) * current_quantity

        new_total += float(dish["price"]) * new_quantity

        if new_total > float(user["budget"]):
            raise ValueError(
                f"This addition would exceed your budget of "
                f"₹{user['budget']:.2f}."
            )

        connection.execute(
            "UPDATE carts SET restaurant_id = ? WHERE user_id = ?",
            (restaurant_id, user_id)
        )

        connection.execute(
            """
            INSERT INTO cart_items (user_id, dish_id, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, dish_id)
            DO UPDATE SET quantity = excluded.quantity
            """,
            (user_id, dish["id"], new_quantity)
        )

    return get_cart(user_id, dishes)


def remove_cart_item(user_id, dish_id, dishes):

    with get_connection() as connection:

        result = connection.execute(
            """
            DELETE FROM cart_items
            WHERE user_id = ? AND dish_id = ?
            """,
            (user_id, dish_id.upper())
        )

        if result.rowcount == 0:
            raise ValueError("Dish not found in your cart.")

        remaining = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM cart_items
            WHERE user_id = ?
            """,
            (user_id,)
        ).fetchone()["total"]

        if remaining == 0:
            connection.execute(
                "UPDATE carts SET restaurant_id = NULL WHERE user_id = ?",
                (user_id,)
            )

    return get_cart(user_id, dishes)


def clear_cart(user_id):

    with get_connection() as connection:

        connection.execute(
            "DELETE FROM cart_items WHERE user_id = ?",
            (user_id,)
        )

        connection.execute(
            "UPDATE carts SET restaurant_id = NULL WHERE user_id = ?",
            (user_id,)
        )

    return {"message": "Cart cleared successfully."}


# --------------------------------------------------
# ORDER PREVIEW
# --------------------------------------------------

def create_order_preview(
    user,
    delivery_address,
    delivery_lat,
    delivery_lng,
    dishes,
    restaurants
):

    user_id = user["user_id"]
    cart = get_cart(user_id, dishes)

    if not cart["items"]:
        raise ValueError("Your cart is empty.")

    restaurant = get_restaurant(restaurants, cart["restaurant_id"])

    if restaurant is None or not restaurant["is_open"]:
        raise ValueError("Restaurant is closed or unavailable.")

    order_items = []
    prep_times = []

    for item in cart["items"]:

        dish = get_dish(dishes, item["dish_id"])

        if dish is None:
            raise ValueError("A dish in your cart is unavailable.")

        allowed, message = check_dietary_rules(user, dish)

        if not allowed:
            raise ValueError(message)

        order_items.append({**item})
        prep_times.append(dish["prep_minutes"])

    total = cart["total"]

    if total > float(user["budget"]):
        raise ValueError("Order exceeds your saved budget.")

    distance = calculate_distance_km(
        restaurant["lat"],
        restaurant["lng"],
        delivery_lat,
        delivery_lng
    )

    preparation_time = max(prep_times)
    travel_time = math.ceil(distance / 20 * 60)

    now = datetime.now(timezone.utc)
    preview_id = str(uuid.uuid4())
    expires_at = now + timedelta(minutes=10)

    preview = {
        "preview_id": preview_id,
        "restaurant_id": restaurant["id"],
        "restaurant_name": restaurant["name"],
        "items": order_items,
        "total_amount": total,
        "delivery_address": delivery_address,
        "distance_km": round(distance, 2),
        "estimated_delivery_minutes": preparation_time + travel_time,
        "high_value_confirmation_required": total > 2000,
        "allergen_restricted": bool(get_user_allergens(user)),
        "status": "pending",
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat()
    }

    with get_connection() as connection:

        connection.execute(
            """
            INSERT INTO order_previews
            (preview_id, user_id, preview_data, status, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                preview_id,
                user_id,
                json.dumps(preview),
                "pending",
                preview["expires_at"]
            )
        )

    return preview


# --------------------------------------------------
# CONFIRM ORDER
# --------------------------------------------------

def confirm_order(
    user_id,
    preview_id,
    confirmed,
    restaurants,
    high_value_confirmed=False
):

    if confirmed is not True:
        raise ValueError("Explicit order confirmation is required.")

    with get_connection() as connection:

        row = connection.execute(
            """
            SELECT * FROM order_previews
            WHERE preview_id = ? AND user_id = ?
            """,
            (preview_id, user_id)
        ).fetchone()

        if row is None:
            raise ValueError("Order preview not found.")

        if row["status"] != "pending":
            raise ValueError("This preview has already been used.")

        expires_at = datetime.fromisoformat(row["expires_at"])

        if datetime.now(timezone.utc) >= expires_at:

            connection.execute(
                """
                UPDATE order_previews SET status = 'expired'
                WHERE preview_id = ?
                """,
                (preview_id,)
            )

            connection.commit()

            raise ValueError(
                "Order preview has expired. Please preview again."
            )

        preview = json.loads(row["preview_data"])

        # Defense in depth: an allergy-restricted preview must
        # never be confirmed.
        if preview.get("allergen_restricted") is True:
            raise ValueError(
                "Order blocked because the preview contains an "
                "allergy restriction that cannot be verified."
            )

        if preview.get("allergen_restricted") is not False:
            raise ValueError(
                "Order blocked because the preview has no verified "
                "allergen safety status."
            )

        if (
            preview["high_value_confirmation_required"]
            and high_value_confirmed is not True
        ):
            raise ValueError(
                "This order exceeds ₹2,000. Additional confirmation is required."
            )

        restaurant = get_restaurant(
            restaurants,
            preview["restaurant_id"]
        )

        if restaurant is None or not restaurant["is_open"]:
            raise ValueError("Restaurant is closed or unavailable.")

        order_id = "ORD-" + uuid.uuid4().hex[:8].upper()
        now = datetime.now(timezone.utc).isoformat()

        order = {
            **preview,
            "order_id": order_id,
            "status": "PLACED",
            "created_at": now
        }

        connection.execute(
            """
            INSERT INTO orders
            (order_id, user_id, order_data, status, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                order_id,
                user_id,
                json.dumps(order),
                "PLACED",
                now
            )
        )

        connection.execute(
            """
            UPDATE order_previews SET status = 'confirmed'
            WHERE preview_id = ?
            """,
            (preview_id,)
        )

        connection.execute(
            "DELETE FROM cart_items WHERE user_id = ?",
            (user_id,)
        )

        connection.execute(
            "UPDATE carts SET restaurant_id = NULL WHERE user_id = ?",
            (user_id,)
        )

    return order


# --------------------------------------------------
# ORDER TRACKING
# --------------------------------------------------

def get_user_order(user_id, order_id):

    with get_connection() as connection:

        row = connection.execute(
            """
            SELECT order_data, status
            FROM orders
            WHERE order_id = ? AND user_id = ?
            """,
            (order_id.strip(), user_id)
        ).fetchone()

        if row is None:
            return None

        order = json.loads(row["order_data"])
        current_status = row["status"]

        if current_status in ("CANCELLED", "DELIVERED"):
            order["status"] = current_status
            return order

        created_at = datetime.fromisoformat(order["created_at"])

        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)

        elapsed_seconds = (
            datetime.now(timezone.utc) - created_at
        ).total_seconds()

        stage_index = min(
            max(0, int(elapsed_seconds // ORDER_STAGE_SECONDS)),
            len(ORDER_STATUSES) - 1
        )

        current_index = (
            ORDER_STATUSES.index(current_status)
            if current_status in ORDER_STATUSES
            else 0
        )

        if stage_index > current_index:

            new_status = ORDER_STATUSES[stage_index]

            order["status"] = new_status
            order["status_updated_at"] = datetime.now(
                timezone.utc
            ).isoformat()

            connection.execute(
                """
                UPDATE orders
                SET status = ?, order_data = ?
                WHERE order_id = ? AND user_id = ?
                """,
                (
                    new_status,
                    json.dumps(order),
                    order_id.strip(),
                    user_id
                )
            )

        else:
            order["status"] = current_status

        return order


# --------------------------------------------------
# MANUAL ORDER STATUS ADVANCEMENT
# --------------------------------------------------

def advance_order_status(user_id, order_id):

    order = get_user_order(user_id, order_id)

    if order is None:
        raise ValueError("Order not found.")

    current_status = order["status"]

    if current_status in ("CANCELLED", "DELIVERED"):
        raise ValueError(
            f"Cannot advance an order with status {current_status}."
        )

    current_index = ORDER_STATUSES.index(current_status)

    if current_index >= len(ORDER_STATUSES) - 1:
        raise ValueError("Order has already been delivered.")

    new_status = ORDER_STATUSES[current_index + 1]

    order["status"] = new_status
    order["status_updated_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    with get_connection() as connection:

        connection.execute(
            """
            UPDATE orders
            SET status = ?, order_data = ?
            WHERE order_id = ? AND user_id = ?
            """,
            (
                new_status,
                json.dumps(order),
                order_id,
                user_id
            )
        )

    return order


# --------------------------------------------------
# CANCEL ORDER
# --------------------------------------------------

def cancel_user_order(user_id, order_id):

    order = get_user_order(user_id, order_id)

    if order is None:
        raise ValueError("Order not found.")

    current_status = order["status"]

    if current_status == "CANCELLED":
        raise ValueError("This order has already been cancelled.")

    if current_status in ("OUT_FOR_DELIVERY", "DELIVERED"):
        raise ValueError(
            "This order cannot be cancelled because it is "
            "already out for delivery or delivered."
        )

    order["status"] = "CANCELLED"
    order["cancelled_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    with get_connection() as connection:

        connection.execute(
            """
            UPDATE orders
            SET status = ?, order_data = ?
            WHERE order_id = ? AND user_id = ?
            """,
            (
                "CANCELLED",
                json.dumps(order),
                order_id,
                user_id
            )
        )

    return order


# --------------------------------------------------
# INITIALIZE DATABASE
# --------------------------------------------------

init_commerce_db()
