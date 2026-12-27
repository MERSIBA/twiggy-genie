
import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP, Context
from mcp.server.transport_security import TransportSecuritySettings

from app.services.auth_service import get_user_from_token
from app.services.commerce_service import (
    get_cart,
    add_to_cart as commerce_add_to_cart,
    create_order_preview,
    confirm_order,
    get_user_order,
    cancel_user_order,
    clear_cart as commerce_clear_cart,
)


# ---------------------------------------------------------
# MCP SERVER
# ---------------------------------------------------------

mcp = FastMCP(
    "Twiggy Genie",
    transport_security=TransportSecuritySettings(
        allowed_hosts=[
    "twiggy-genie-capd.onrender.com",
    "127.0.0.1:8001",
    "localhost:8001",
]
    )
)

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR.parent / "data" / "raw"

RESTAURANTS_FILE = DATA_DIR / "restaurants.json"
DISHES_FILE = DATA_DIR / "dishes.json"


# ---------------------------------------------------------
# DATA LOADING
# ---------------------------------------------------------

def load_json_file(file_path: Path):
    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def load_restaurants():
    return load_json_file(RESTAURANTS_FILE)


def load_dishes():
    """
    Load dishes and normalize allergen verification metadata.

    Existing JSON records without an explicit verification flag
    are treated as unverified.
    """

    dishes = load_json_file(DISHES_FILE)

    for dish in dishes:
        raw_allergens = dish.get("allergens", [])

        if isinstance(raw_allergens, str):
            allergens = [
                item.strip().lower()
                for item in raw_allergens.split(";")
                if item.strip()
            ]
        elif isinstance(raw_allergens, list):
            allergens = [
                str(item).strip().lower()
                for item in raw_allergens
                if str(item).strip()
            ]
        else:
            allergens = []

        dish["allergens"] = allergens

        # Only an explicit true value with non-empty allergen
        # metadata can qualify as verified.
        dish["allergen_data_verified"] = (
            dish.get("allergen_data_verified") is True
            and bool(allergens)
        )

    return dishes


# ---------------------------------------------------------
# ALLERGEN SAFETY
# ---------------------------------------------------------

def get_user_allergens(user):
    """Return normalized allergens declared by the user."""

    raw_allergens = user.get("allergens", [])

    if isinstance(raw_allergens, str):
        raw_allergens = raw_allergens.split(";")

    return {
        str(item).strip().lower()
        for item in raw_allergens
        if str(item).strip()
    }


def user_has_allergies(user):
    return bool(get_user_allergens(user))


def allergy_data_is_verified(dish):
    return (
        dish.get("allergen_data_verified") is True
        and bool(dish.get("allergens"))
    )


def dish_is_allowed(dish, user):
    """Apply dietary and strict allergen verification checks."""

    diet = str(user.get("diet", "veg")).lower()
    veg_type = str(dish.get("veg_type", "")).lower()

    if diet == "veg" and veg_type != "veg":
        return False

    if diet == "jain":
        if veg_type != "veg":
            return False

        if not dish.get("jain_friendly", False):
            return False

    if diet == "eggetarian" and veg_type == "nonveg":
        return False

    user_allergens = get_user_allergens(user)

    if user_allergens:
        # Unknown or unverified allergen data must never be
        # treated as proof that a dish is safe.
        if not allergy_data_is_verified(dish):
            return False

        dish_allergens = {
            str(item).strip().lower()
            for item in dish.get("allergens", [])
        }

        if user_allergens.intersection(dish_allergens):
            return False

    return True


def allergy_order_blocked(user):
    """
    Fail closed for users with declared allergies.

    The current dataset contains zero verified allergen records.
    Therefore no order can be safely previewed or placed for
    allergy-restricted users until verified records are supplied.
    """

    if not user_has_allergies(user):
        return False

    return True


# ---------------------------------------------------------
# AUTHENTICATION
# ---------------------------------------------------------

def get_authenticated_user(ctx: Context):
    """Authenticate every MCP request using its Bearer token."""

    try:
        request = ctx.request_context.request
        authorization = request.headers.get("authorization", "")
    except (AttributeError, TypeError):
        raise ValueError(
            "Unable to read authentication headers. "
            "Use the remote Streamable HTTP MCP endpoint."
        )

    if not authorization.startswith("Bearer "):
        raise ValueError("A valid Bearer token is required.")

    token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise ValueError("Authentication token is missing.")

    user = get_user_from_token(token)

    if user is None:
        raise ValueError("Invalid or expired authentication token.")

    return user


def get_user_id(user):
    return user["user_id"]


# ---------------------------------------------------------
# TOOL 1: SEARCH RESTAURANTS
# ---------------------------------------------------------

@mcp.tool()
def search_restaurants(
    ctx: Context,
    city: str = "",
    cuisine: str = "",
    min_rating: float = 0,
    open_only: bool = True,
) -> dict:
    """Search restaurants using the authenticated user's profile."""

    user = get_authenticated_user(ctx)
    restaurants = load_restaurants()

    search_city = city.strip() if city.strip() else user.get("city", "")

    results = []

    for restaurant in restaurants:

        if search_city:
            if restaurant["city"].lower() != search_city.lower():
                continue

        if cuisine:
            if cuisine.lower() not in restaurant["cuisine"].lower():
                continue

        if float(restaurant.get("rating", 0)) < min_rating:
            continue

        if open_only and not restaurant.get("is_open", False):
            continue

        results.append(restaurant)

    return {
        "status": "success",
        "count": len(results),
        "restaurants": results,
    }


# ---------------------------------------------------------
# TOOL 2: GET MENU
# ---------------------------------------------------------

@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> dict:
    """Get only dishes allowed by the user's dietary profile."""

    user = get_authenticated_user(ctx)

    restaurants = load_restaurants()
    dishes = load_dishes()

    restaurant = next(
        (
            item for item in restaurants
            if item["id"].upper() == restaurant_id.upper()
        ),
        None,
    )

    if restaurant is None:
        return {
            "status": "error",
            "message": "Restaurant not found.",
        }

    allowed_dishes = [
        dish for dish in dishes
        if dish["restaurant_id"].upper() == restaurant_id.upper()
        and dish_is_allowed(dish, user)
    ]

    return {
        "status": "success",
        "restaurant_id": restaurant["id"],
        "restaurant_name": restaurant["name"],
        "count": len(allowed_dishes),
        "dishes": allowed_dishes,
        "allergen_safety_note": (
            "Only dishes with verified allergen metadata are eligible "
            "for allergy-restricted users. Missing verification means "
            "the dish is excluded."
            if user_has_allergies(user)
            else None
        ),
    }


# ---------------------------------------------------------
# TOOL 3: ADD TO CART
# ---------------------------------------------------------

@mcp.tool()
def add_to_cart(
    ctx: Context,
    dish_id: str,
    quantity: int = 1,
) -> dict:
    """Add a dish only if it passes dietary and allergen checks."""

    user = get_authenticated_user(ctx)

    dishes = load_dishes()
    restaurants = load_restaurants()

    dish = next(
        (
            item for item in dishes
            if str(item.get("id", "")).upper() == dish_id.upper()
        ),
        None,
    )

    if dish is None:
        return {
            "status": "error",
            "message": "Dish not found.",
        }

    if not dish_is_allowed(dish, user):
        return {
            "status": "error",
            "message": (
                "This dish cannot be added because it does not pass "
                "your dietary and verified allergen safety checks."
            ),
        }

    result = commerce_add_to_cart(
        user,
        dish_id,
        quantity,
        dishes,
        restaurants,
    )

    return {
        "status": "success",
        "message": "Cart updated.",
        "cart": result,
    }


# ---------------------------------------------------------
# TOOL 4: VIEW CART
# ---------------------------------------------------------

@mcp.tool()
def view_cart(ctx: Context) -> dict:
    """View the authenticated user's cart."""

    user = get_authenticated_user(ctx)

    cart = get_cart(
        get_user_id(user),
        load_dishes(),
    )

    return {
        "status": "success",
        "cart": cart,
    }

# ---------------------------------------------------------
# TOOL: CLEAR CART
# ---------------------------------------------------------

@mcp.tool()
def clear_cart(ctx: Context) -> dict:
    """Clear all items from the authenticated user's cart."""

    user = get_authenticated_user(ctx)
    user_id = get_user_id(user)

    result = commerce_clear_cart(user_id)

    return {
        "status": "success",
        "message": result["message"],
        "cart": get_cart(user_id, load_dishes()),
    }

# ---------------------------------------------------------
# TOOL 5: PREVIEW ORDER
# ---------------------------------------------------------

@mcp.tool()
def preview_order(
    ctx: Context,
    delivery_address: str = "",
    delivery_lat: float = 17.3850,
    delivery_lng: float = 78.4867,
) -> dict:
    """Preview an order only when allergy restrictions permit it."""

    user = get_authenticated_user(ctx)

    if allergy_order_blocked(user):
        return {
            "status": "error",
            "message": (
                "Order preview blocked: your profile contains declared "
                "allergies, but the current dataset has no verified "
                "allergen records. We cannot establish that any dish "
                "is safe for your allergies."
            ),
        }

    address = delivery_address.strip() or user.get("address") or ""

    if not address:
        return {
            "status": "error",
            "message": "Please provide a delivery address before previewing.",
        }

    preview = create_order_preview(
        user,
        address,
        delivery_lat,
        delivery_lng,
        load_dishes(),
        load_restaurants(),
    )

    return {
        "status": "success",
        "message": "Review the order preview before confirming.",
        "confirmation_id": preview.get("preview_id"),
        "preview": preview,
    }


# ---------------------------------------------------------
# TOOL 6: PLACE ORDER
# ---------------------------------------------------------

@mcp.tool()
def place_order(
    ctx: Context,
    confirmation_id: str,
    confirmed: bool,
    high_value_confirmed: bool = False,
) -> dict:
    """Place an order only with valid confirmation and safety checks."""

    user = get_authenticated_user(ctx)

    if allergy_order_blocked(user):
        return {
            "status": "error",
            "message": (
                "Order blocked: verified allergen information is "
                "unavailable for the current dataset. No order was placed."
            ),
        }

    if not confirmation_id or not confirmation_id.strip():
        return {
            "status": "error",
            "message": "A valid confirmation ID from preview_order is required.",
        }

    if confirmed is not True:
        return {
            "status": "error",
            "message": "Explicit order confirmation is required.",
        }

    result = confirm_order(
        get_user_id(user),
        confirmation_id,
        confirmed,
        load_restaurants(),
        high_value_confirmed=high_value_confirmed,
    )

    return {
        "status": "success",
        "message": "Order placed successfully.",
        "order": result,
    }


# ---------------------------------------------------------
# TOOL 7: TRACK ORDER
# ---------------------------------------------------------

@mcp.tool()
def track_order(ctx: Context, order_id: str) -> dict:
    """Track an order belonging to the authenticated user."""

    user = get_authenticated_user(ctx)

    if not order_id or not order_id.strip():
        return {
            "status": "error",
            "message": "Order ID is required.",
        }

    order = get_user_order(
        get_user_id(user),
        order_id,
    )

    if order is None:
        return {
            "status": "error",
            "message": "Order not found for this user.",
        }

    return {
        "status": "success",
        "order": order,
    }


# ---------------------------------------------------------
# TOOL 8: CANCEL ORDER
# ---------------------------------------------------------

@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> dict:
    """Cancel an order belonging to the authenticated user."""

    user = get_authenticated_user(ctx)

    if not order_id or not order_id.strip():
        return {
            "status": "error",
            "message": "Order ID is required."
        }

    try:
        result = cancel_user_order(
            get_user_id(user),
            order_id.strip()
        )

        return {
            "status": "success",
            "message": "Order cancelled successfully.",
            "order": result
        }

    except ValueError as error:
        return {
            "status": "error",
            "message": str(error)
        }

    except Exception:
        return {
            "status": "error",
            "message": "Unable to cancel the order due to an internal error."
        }


# ---------------------------------------------------------
# SERVER ENTRY POINT
# ---------------------------------------------------------

if __name__ == "__main__":
    mcp.settings.host = "127.0.0.1"
    mcp.settings.port = 8001

    print(
        "Twiggy Genie MCP starting on http://127.0.0.1:8001/mcp",
        flush=True,
    )

    mcp.run(transport="streamable-http")
