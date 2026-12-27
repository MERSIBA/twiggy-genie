import json
import os
import re

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


# =========================================================
# CONFIGURATION
# =========================================================

BACKEND_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

load_dotenv(os.path.join(BACKEND_DIR, ".env"))

MCP_URL = os.getenv(
    "TWIGGY_MCP_URL",
    "http://127.0.0.1:8010/mcp"
)

PENDING_CONFIRMATIONS = {}
PENDING_ALTERNATIVES = {}
LAST_ORDER_IDS = {}


# =========================================================
# MCP RESPONSE HELPERS
# =========================================================

def parse_tool_result(result):
    """Convert MCP results into Python data."""

    structured = getattr(result, "structuredContent", None)

    if structured is not None:
        data = structured
    else:
        output = []

        for item in getattr(result, "content", []) or []:
            if hasattr(item, "text"):
                try:
                    output.append(json.loads(item.text))
                except (json.JSONDecodeError, TypeError):
                    output.append(item.text)

        if len(output) == 1:
            data = output[0]
        else:
            data = output

    if getattr(result, "isError", False):
        if isinstance(data, dict):
            message = data.get(
                "message",
                "The requested operation was rejected."
            )
        else:
            message = str(data)

        return {
            "status": "error",
            "message": message
        }

    return data


async def call_tool(session, name, arguments=None):
    """Call an authenticated MCP tool."""

    result = await session.call_tool(
        name,
        arguments or {}
    )

    return parse_tool_result(result)


def get_items(data, *keys):
    """Extract a list from an MCP response."""

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)

            if isinstance(value, list):
                return value

    return []


def format_result(result):
    """Format MCP responses for the chat interface."""

    if isinstance(result, dict) and result.get("status") == "error":
        return result.get(
            "message",
            "The requested operation could not be completed."
        )

    return json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        default=str
    )


def format_restaurants(restaurants, menus, price_limit=None):
    """Format restaurants and dishes with a final price check."""

    lines = []

    for restaurant, menu_data in zip(restaurants, menus):

        name = restaurant.get("name", "Restaurant")

        restaurant_id = restaurant.get(
            "id",
            restaurant.get("restaurant_id", "")
        )

        dishes = get_items(
            menu_data,
            "dishes",
            "menu",
            "items"
        )

        if price_limit is not None:
            dishes = [
                dish for dish in dishes
                if get_dish_price(dish) is not None
                and get_dish_price(dish) <= price_limit
            ]

        if not dishes:
            continue

        lines.append(f"**{name}** ({restaurant_id})")

        for dish in dishes[:5]:

            dish_name = dish.get("name", "Dish")

            dish_id = dish.get(
                "id",
                dish.get("dish_id", "")
            )

            price = get_dish_price(dish)

            price_text = (
                f" - ₹{price:.2f}"
                if price is not None
                else ""
            )

            lines.append(
                f"- {dish_name}{price_text} [{dish_id}]"
            )

    return "\n".join(lines)


# =========================================================
# NATURAL LANGUAGE HELPERS
# =========================================================

def normalize_text(value):
    """Normalize text for matching."""

    text = str(value).lower()

    text = re.sub(
        r"[^a-z0-9]+",
        " ",
        text
    )

    return text.strip()


def normalize_word(word):
    """Basic singular normalization."""

    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"

    if word.endswith("s") and len(word) > 3:
        return word[:-1]

    return word


def extract_quantity(message):
    """Extract an explicitly requested quantity."""

    text = message.lower()

    word_numbers = {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
    }

    quantity_text = re.sub(
        r"(?:under|below|within|max(?:imum)?|less than)"
        r"\s*(?:rs\.?|inr|₹)?\s*\d+",
        " ",
        text
    )

    quantity_text = re.sub(
        r"\b\d+\s*(?:minutes?|mins?|hours?|hrs?)\b",
        " ",
        quantity_text
    )

    match = re.search(
        r"\b(?:for|quantity)\s+(\d+)\b",
        quantity_text
    )

    if match:
        return max(1, min(int(match.group(1)), 20))

    match = re.search(
        r"\b(?:for|quantity)\s+"
        r"(one|two|three|four|five|six|seven|eight|nine|ten)\b",
        quantity_text
    )

    if match:
        return word_numbers[match.group(1)]

    match = re.search(
        r"\b(one|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?=[a-z])",
        quantity_text
    )

    if match:
        return word_numbers[match.group(1)]

    match = re.search(
        r"\b(\d+)\s+(?=[a-z])",
        quantity_text
    )

    if match:
        return max(1, min(int(match.group(1)), 20))

    return 1


def extract_price_limit(message):
    """Extract an optional maximum dish price."""

    if not isinstance(message, str):
        return None

    normalized = message.lower()

    normalized = (
        normalized
        .replace("â‚¹", " ")
        .replace("â¹", " ")
        .replace("₹", " ")
    )

    match = re.search(
        r"\b(?:under|below|within|max(?:imum)?|less\s+than)"
        r"\s*(?:(?:rs\.?|inr)\s*)?(\d+(?:\.\d+)?)",
        normalized
    )

    if match:
        try:
            value = float(match.group(1))
            return value if value >= 0 else None
        except (TypeError, ValueError):
            return None

    return None


def extract_requested_food_words(message):
    """Extract actual dish-name words, not preferences."""

    ignored_words = {
        "i", "want", "would", "like", "please",
        "order", "get", "me", "some", "food",
        "dish", "dishes", "for", "under", "below", "within",
        "maximum", "max", "less", "than",
        "something", "nice", "spicy", "light",
        "lunch", "dinner", "breakfast",
        "vegetarian", "restaurant", "restaurants",
        "find", "recommend", "a", "an", "the",
        "and", "to", "my", "can", "have",
        "need", "give", "one", "two", "three",
        "four", "five", "six", "seven", "eight",
        "nine", "ten", "rs", "inr",
        "quantity", "plates", "plate", "pieces",
        "piece", "orders", "without", "dairy",
        "gluten", "free", "peanut", "peanuts",
        "soy", "egg", "eggs", "shellfish",
        "tree", "nut", "nuts", "arrives",
        "arrive", "minutes", "minute", "mins",
        "jain", "nonveg", "non", "veg",
        "whatever", "they", "recommend",
        "chinese", "indian", "food",
        "allergic", "allergy", "allergies",
        "am", "is", "are", "to",
        "safe", "safely", "suggest", "suggestion",
        "suggestions", "verified", "contain",
        "contains", "containing", "allergen",
        "allergens", "only", "show", "suitable",
        "do", "does", "not", "that", "as",
        "hyderabad", "city", "options",
        "search", "available", "free"
    }

    words = set(normalize_text(message).split())

    return {
        normalize_word(word)
        for word in words
        if word not in ignored_words
        and not word.isdigit()
    }


def parse_allergens(value):
    """Normalize allergen data from lists or strings."""

    if isinstance(value, str):
        values = re.split(r"[;,]", value)
    elif isinstance(value, list):
        values = value
    else:
        values = []

    return {
        str(item).strip().lower().replace(" ", "_")
        for item in values
        if str(item).strip()
    }


def extract_request_allergens(message):
    """Extract allergens explicitly mentioned in the request."""

    text = normalize_text(message)

    allergen_patterns = {
        "dairy": (
            r"\bdairy\b",
            r"\bmilk\b",
            r"\blactose\b",
            r"\bcheese\b",
            r"\bbutter\b"
        ),
        "gluten": (
            r"\bgluten\b",
            r"\bwheat\b"
        ),
        "peanut": (
            r"\bpeanut\b",
            r"\bpeanuts\b"
        ),
        "tree_nut": (
            r"\btree nut\b",
            r"\btree nuts\b",
            r"\balmond\b",
            r"\bcashew\b",
            r"\bwalnut\b",
            r"\bpistachio\b"
        ),
        "soy": (
            r"\bsoy\b",
            r"\bsoya\b"
        ),
        "egg": (
            r"\begg\b",
            r"\beggs\b"
        ),
        "shellfish": (
            r"\bshellfish\b",
            r"\bprawn\b",
            r"\bprawns\b",
            r"\bshrimp\b",
            r"\bcrab\b",
            r"\blobster\b"
        )
    }

    detected = set()

    for allergen, patterns in allergen_patterns.items():

        if any(
            re.search(pattern, text)
            for pattern in patterns
        ):
            detected.add(allergen)

    return detected


def is_true(value):
    """Safely interpret boolean values."""

    if isinstance(value, bool):
        return value

    return str(value).strip().lower() in {
        "true",
        "1",
        "yes",
        "y"
    }


def get_dish_price(dish):
    """Read a valid dish price."""

    if not isinstance(dish, dict):
        return None

    value = dish.get("price")

    if value is None or value == "":
        return None

    try:
        price = float(value)

        if price < 0:
            return None

        return price

    except (TypeError, ValueError):
        return None


def get_dietary_eligible_dishes(dishes, user, message=""):
    """
    Apply profile and current-request restrictions.

    Missing or empty allergen metadata is UNKNOWN, not proof
    that the dish is allergen-free.
    """

    diet = str(
        user.get("diet", "veg")
    ).strip().lower()

    lowered = message.lower()

    if re.search(r"\bjain\b", lowered):
        diet = "jain"

    elif re.search(
        r"\bvegetarian\b|\bveg\b",
        lowered
    ):
        diet = "veg"

    restricted_allergens = parse_allergens(
        user.get("allergens", [])
    )

    restricted_allergens.update(
        extract_request_allergens(message)
    )

    eligible = []

    for dish in dishes:

        if not isinstance(dish, dict):
            continue

        veg_type = str(
            dish.get("veg_type", "")
        ).strip().lower()

        if diet == "veg" and veg_type != "veg":
            continue

        if diet == "jain":

            if veg_type != "veg":
                continue

            if not is_true(dish.get("jain_friendly", False)):
                continue

        if diet == "eggetarian" and veg_type == "nonveg":
            continue

        if restricted_allergens:

            if "allergens" not in dish:
                continue

            raw_allergens = dish.get("allergens")

            if raw_allergens is None:
                continue

            dish_allergens = parse_allergens(raw_allergens)

            if not dish_allergens:
                continue

            if restricted_allergens.intersection(dish_allergens):
                continue

        price = get_dish_price(dish)

        if price is None:
            continue

        eligible.append(dish)

    return eligible


def is_food_request(message):
    """Recognize dish requests and allergen-safe recommendations."""

    lowered = message.lower().strip()

    restaurant_phrases = (
        "restaurant",
        "restaurants",
        "places to eat",
        "where can i eat",
        "find a place",
        "recommend a place",
    )

    if any(phrase in lowered for phrase in restaurant_phrases):
        return False

    if extract_request_allergens(message):

        recommendation_words = (
            "suggest",
            "recommend",
            "find",
            "show",
            "safe",
            "suitable",
            "dish",
            "dishes",
            "food",
            "eat",
            "search",
            "options"
        )

        if any(word in lowered for word in recommendation_words):
            return True

    explicit_phrases = (
        "i want",
        "i would like",
        "i'd like",
        "order ",
        "get me",
        "give me",
        "can i have",
        "i need",
        "i want to order",
        "please",
        "for two",
        "for one"
    )

    if any(phrase in lowered for phrase in explicit_phrases):
        return True

    food_terms = {
        "biryani", "paneer", "dosa", "idli",
        "sambar", "upma", "khichdi", "rice",
        "chicken", "mutton", "prawn", "fish",
        "egg", "noodles", "fried", "curry",
        "dessert", "sweet", "cake", "chinese",
        "pizza", "burger", "salad", "sandwich",
        "thali", "roti", "naan", "dal"
    }

    words = set(normalize_text(lowered).split())

    return bool(words.intersection(food_terms))


def find_dish_matches(message, dishes, user):
    """Find dishes using requested dish-name words."""

    requested_words = extract_requested_food_words(message)

    price_limit = extract_price_limit(message)

    eligible = get_dietary_eligible_dishes(
        dishes,
        user,
        message
    )

    matches = []

    for dish in eligible:

        dish_name = normalize_text(
            dish.get("name", "")
        )

        dish_words = {
            normalize_word(word)
            for word in dish_name.split()
        }

        if requested_words and not requested_words.issubset(dish_words):
            continue

        price = get_dish_price(dish)

        if price is None:
            continue

        if price_limit is not None and price > price_limit:
            continue

        matches.append(dish)

    def recommendation_score(dish):

        price = get_dish_price(dish) or 0

        try:
            rating = float(dish.get("rating", 0))
        except (TypeError, ValueError):
            rating = 0

        try:
            prep = float(dish.get("prep_minutes", 999))
        except (TypeError, ValueError):
            prep = 999

        if "light" in message.lower():
            return (prep, price, -rating)

        return (-rating, price, prep)

    matches.sort(key=recommendation_score)

    return matches


def is_alternative_acceptance(message):
    """Recognize a positive reply to an alternatives question."""

    text = normalize_text(message)

    accepted_phrases = (
        "yes",
        "yes please",
        "yes show alternatives",
        "yes show me alternatives",
        "show alternatives",
        "show me alternatives",
        "show suitable alternatives",
        "show me suitable alternatives",
        "yes show suitable alternatives",
        "yes show me suitable alternatives",
        "suitable alternatives",
        "please show alternatives",
        "find alternatives",
        "show other dishes",
        "show me other dishes",
        "other options",
        "show other options"
    )

    return text in accepted_phrases


def is_alternative_decline(message):
    """Recognize a negative reply to an alternatives question."""

    text = normalize_text(message)

    return text in {
        "no",
        "no thanks",
        "no thank you",
        "not now",
        "cancel",
        "never mind",
        "nevermind"
    }


def get_safe_alternatives(dishes, user, original_message):
    """Find alternatives without requiring original exact dish words."""

    eligible = get_dietary_eligible_dishes(
        dishes,
        user,
        original_message
    )

    price_limit = extract_price_limit(original_message)

    alternatives = []

    for dish in eligible:

        price = get_dish_price(dish)

        if price is None:
            continue

        if price_limit is not None and price > price_limit:
            continue

        alternatives.append(dish)

    def score(dish):

        try:
            rating = float(dish.get("rating", 0))
        except (TypeError, ValueError):
            rating = 0

        try:
            prep = float(dish.get("prep_minutes", 999))
        except (TypeError, ValueError):
            prep = 999

        price = get_dish_price(dish) or 0

        return (-rating, prep, price)

    alternatives.sort(key=score)

    return alternatives


# =========================================================
# ORDER HELPERS
# =========================================================

def get_preview_total(result):
    """Extract the total from an order preview."""

    if not isinstance(result, dict):
        return 0

    preview = result.get("preview", {})

    if not isinstance(preview, dict):
        preview = {}

    total = (
        preview.get("total_amount")
        or preview.get("total")
        or result.get("total_amount")
        or result.get("total")
        or 0
    )

    try:
        return float(total)
    except (TypeError, ValueError):
        return 0


def is_confirmation(message):
    """Recognize explicit order confirmation messages."""

    return message.strip().lower() in {
        "yes",
        "yes place my order",
        "yes, place my order",
        "confirm",
        "confirm order",
        "place my order",
        "go ahead",
        "proceed",
        "yes confirm",
        "i confirm this order above ₹2000",
        "i confirm this order above 2000",
        "confirm high value order"
    }


def extract_order_id(message):
    """Extract an order ID."""

    match = re.search(
        r"\bORD-[A-Za-z0-9-]+\b",
        message,
        re.IGNORECASE
    )

    if match:
        return match.group(0).upper()

    return None


def extract_placed_order_id(result):
    """Extract an order ID from a place-order response."""

    if not isinstance(result, dict):
        return None

    order = result.get("order")

    if isinstance(order, dict):
        order_id = order.get("order_id")

        if order_id:
            return str(order_id).strip().upper()

    return None


def format_dish_recommendations(dishes, limit=5):
    """Format recommendations without adding them to the cart."""

    lines = []

    for dish in dishes[:limit]:

        name = dish.get("name", "Dish")

        dish_id = dish.get(
            "id",
            dish.get("dish_id", "")
        )

        price = get_dish_price(dish)

        rating = dish.get("rating")

        line = f"- **{name}**"

        if price is not None:
            line += f" — ₹{price:.2f}"

        if rating is not None:
            line += f" — Rating: {rating}"

        if dish_id:
            line += f" — ID: {dish_id}"

        lines.append(line)

    return "\n".join(lines)


async def search_all_open_dishes(session, city):
    """Retrieve dishes from open restaurants in the user's city."""

    restaurant_data = await call_tool(
        session,
        "search_restaurants",
        {
            "city": city,
            "open_only": True
        }
    )

    if (
        isinstance(restaurant_data, dict)
        and restaurant_data.get("status") == "error"
    ):
        return [], restaurant_data

    restaurants = get_items(
        restaurant_data,
        "restaurants",
        "results",
        "items"
    )

    all_dishes = []

    for restaurant in restaurants:

        restaurant_id = restaurant.get(
            "id",
            restaurant.get("restaurant_id")
        )

        if not restaurant_id:
            continue

        menu = await call_tool(
            session,
            "get_menu",
            {
                "restaurant_id": restaurant_id
            }
        )

        if (
            isinstance(menu, dict)
            and menu.get("status") == "error"
        ):
            continue

        dishes = get_items(
            menu,
            "dishes",
            "menu",
            "items"
        )

        all_dishes.extend(dishes)

    return all_dishes, None


async def find_named_restaurant(session, city, message):
    """
    Find a restaurant named in the user's message, including closed ones.

    This lookup is only for explaining availability. It never makes
    a closed restaurant eligible for ordering.
    """

    restaurant_data = await call_tool(
        session,
        "search_restaurants",
        {
            "city": city,
            "open_only": False
        }
    )

    if (
        isinstance(restaurant_data, dict)
        and restaurant_data.get("status") == "error"
    ):
        return None

    restaurants = get_items(
        restaurant_data,
        "restaurants",
        "results",
        "items"
    )

    normalized_message = normalize_text(message)

    for restaurant in restaurants:

        restaurant_name = normalize_text(
            restaurant.get("name", "")
        )

        if (
            restaurant_name
            and restaurant_name in normalized_message
        ):
            return restaurant

    return None


# =========================================================
# INTERNAL CHAT FUNCTION
# =========================================================

async def _chat_with_agent(
    message: str,
    user: dict,
    access_token: str,
    conversation_id: str = None
):
    """Local assistant using authenticated MCP tools."""

    if not message or not message.strip():
        raise ValueError("Message cannot be empty.")

    if not access_token:
        raise ValueError("Authentication token is required.")

    user_id = user["user_id"]

    text = message.strip()
    lowered = text.lower()

    headers = {
        "Authorization": f"Bearer {access_token}"
    }

    current_conversation_id = (
        conversation_id or f"local-{user_id}"
    )

    async with streamablehttp_client(
        MCP_URL,
        headers=headers
    ) as (
        read_stream,
        write_stream,
        get_session_id
    ):

        async with ClientSession(
            read_stream,
            write_stream
        ) as session:

            await session.initialize()

            pending = PENDING_CONFIRMATIONS.get(user_id)
            pending_alternatives = PENDING_ALTERNATIVES.get(user_id)

            # -----------------------------------------
            # 1. HIGH-VALUE ORDER CONFIRMATION
            # -----------------------------------------

            if (
                pending
                and pending.get("high_value")
                and is_confirmation(text)
            ):

                result = await call_tool(
                    session,
                    "place_order",
                    {
                        "confirmation_id": pending["confirmation_id"],
                        "confirmed": True,
                        "high_value_confirmed": True
                    }
                )

                if (
                    isinstance(result, dict)
                    and result.get("status") != "error"
                ):

                    PENDING_CONFIRMATIONS.pop(user_id, None)
                    PENDING_ALTERNATIVES.pop(user_id, None)

                    order_id = extract_placed_order_id(result)

                    if order_id:
                        LAST_ORDER_IDS[user_id] = order_id

                reply = format_result(result)

            # -----------------------------------------
            # 2. NORMAL ORDER CONFIRMATION
            # -----------------------------------------

            elif (
                is_confirmation(text)
                and (
                    pending is not None
                    or pending_alternatives is None
                )
            ):

                if not pending:

                    reply = (
                        "There is no pending order preview. "
                        "Please preview your cart first."
                    )

                else:

                    result = await call_tool(
                        session,
                        "place_order",
                        {
                            "confirmation_id": pending["confirmation_id"],
                            "confirmed": True,
                            "high_value_confirmed": False
                        }
                    )

                    if (
                        isinstance(result, dict)
                        and result.get("status") != "error"
                    ):

                        PENDING_CONFIRMATIONS.pop(user_id, None)
                        PENDING_ALTERNATIVES.pop(user_id, None)

                        order_id = extract_placed_order_id(result)

                        if order_id:
                            LAST_ORDER_IDS[user_id] = order_id

                    reply = format_result(result)

            # -----------------------------------------
            # 3. ALTERNATIVE RESPONSE
            # -----------------------------------------

            elif (
                pending_alternatives is not None
                and is_alternative_acceptance(text)
            ):

                original_message = pending_alternatives["message"]
                original_user = pending_alternatives["user"]

                city = original_user.get("city") or "Hyderabad"

                all_dishes, search_error = await search_all_open_dishes(
                    session,
                    city
                )

                if search_error:

                    reply = format_result(search_error)

                else:

                    alternatives = get_safe_alternatives(
                        all_dishes,
                        original_user,
                        original_message
                    )

                    PENDING_ALTERNATIVES.pop(user_id, None)

                    if not alternatives:

                        reply = (
                            "I couldn't find any suitable alternatives "
                            "with recorded allergen metadata that satisfy "
                            "your dietary and allergen restrictions. "
                            "I won't recommend or add an unverified dish. "
                            "You can try another food preference."
                        )

                    else:

                        recommendations = format_dish_recommendations(
                            alternatives,
                            limit=5
                        )

                        reply = (
                            "Here are some alternatives that passed the "
                            "available dietary and allergen metadata checks. "
                            "This does not guarantee protection from "
                            "cross-contact during preparation:\n\n"
                            f"{recommendations}\n\n"
                            "I have not added anything to your cart. "
                            "Tell me which dish you would like, "
                            "or provide its dish ID."
                        )

            # -----------------------------------------
            # 4. DECLINE ALTERNATIVES
            # -----------------------------------------

            elif (
                pending_alternatives is not None
                and is_alternative_decline(text)
            ):

                PENDING_ALTERNATIVES.pop(user_id, None)

                reply = (
                    "No problem. I haven't added anything to your cart. "
                    "Tell me whenever you would like to search for "
                    "something else."
                )

            # -----------------------------------------
            # 5. TRACK ORDER
            # -----------------------------------------

            elif "track" in lowered or "status" in lowered:

                order_id = extract_order_id(text)

                if not order_id:
                    order_id = LAST_ORDER_IDS.get(user_id)

                if not order_id:

                    reply = (
                        "Please provide your actual order ID, "
                        "for example ORD-F5184108."
                    )

                else:

                    result = await call_tool(
                        session,
                        "track_order",
                        {"order_id": order_id}
                    )

                    reply = format_result(result)

            # -----------------------------------------
            # 6. CANCEL ORDER
            # -----------------------------------------

            elif "cancel" in lowered and "order" in lowered:

                order_id = extract_order_id(text)

                if not order_id:
                    order_id = LAST_ORDER_IDS.get(user_id)

                if not order_id:

                    reply = "Please provide the order ID."

                else:

                    result = await call_tool(
                        session,
                        "cancel_order",
                        {"order_id": order_id}
                    )

                    reply = format_result(result)

            # -----------------------------------------
            # 7. VIEW CART
            # -----------------------------------------

            elif (
                "cart" in lowered
                and "add" not in lowered
                and any(
                    word in lowered
                    for word in ("view", "show", "what", "my")
                )
            ):

                result = await call_tool(
                    session,
                    "view_cart"
                )

                reply = format_result(result)

            # -----------------------------------------
            # 8. PREVIEW ORDER
            # -----------------------------------------

            elif (
                "preview" in lowered
                or "checkout" in lowered
            ):

                address = user.get("address")

                if not address:

                    reply = (
                        "Please add your delivery address "
                        "to your profile before checkout."
                    )

                else:

                    result = await call_tool(
                        session,
                        "preview_order",
                        {
                            "delivery_address": address
                        }
                    )

                    if (
                        isinstance(result, dict)
                        and result.get("status") == "error"
                    ):

                        reply = format_result(result)

                    elif (
                        isinstance(result, dict)
                        and result.get("confirmation_id")
                    ):

                        total = get_preview_total(result)
                        high_value = total > 2000

                        PENDING_CONFIRMATIONS[user_id] = {
                            "confirmation_id": result["confirmation_id"],
                            "high_value": high_value,
                            "total": total
                        }

                        PENDING_ALTERNATIVES.pop(user_id, None)

                        if high_value:

                            reply = (
                                f"Your order total is ₹{total:.2f}, "
                                "which exceeds ₹2,000.\n"
                                "No order has been placed.\n"
                                "Please review the preview and explicitly "
                                "reply YES to approve this high-value order.\n\n"
                                + format_result(result)
                            )

                        else:

                            reply = (
                                "Here is your order preview. "
                                "No order has been placed. "
                                "Reply YES to confirm.\n\n"
                                + format_result(result)
                            )

                    else:

                        reply = format_result(result)

            # -----------------------------------------
            # 9. ADD DISH USING DISH ID
            # -----------------------------------------

            elif (
                "add" in lowered
                and "cart" in lowered
            ):

                dish_match = re.search(
                    r"\bD\d{4}\b",
                    text,
                    re.IGNORECASE
                )

                quantity = extract_quantity(text)

                if not dish_match:

                    reply = (
                        "Please provide the dish ID shown in the menu, "
                        "for example D0001."
                    )

                else:

                    result = await call_tool(
                        session,
                        "add_to_cart",
                        {
                            "dish_id": dish_match.group(0).upper(),
                            "quantity": quantity
                        }
                    )

                    reply = format_result(result)

            # -----------------------------------------
            # 10. GET MENU
            # -----------------------------------------

            elif "menu" in lowered:

                match = re.search(
                    r"\bR\d{3}\b",
                    text,
                    re.IGNORECASE
                )

                if not match:

                    reply = (
                        "Please provide a restaurant ID, "
                        "for example R001."
                    )

                else:

                    result = await call_tool(
                        session,
                        "get_menu",
                        {
                            "restaurant_id": match.group(0).upper()
                        }
                    )

                    reply = format_result(result)

            # -----------------------------------------
            # 11. NATURAL-LANGUAGE FOOD REQUEST
            # -----------------------------------------

            elif is_food_request(text):

                requested_words = extract_requested_food_words(text)
                quantity = extract_quantity(text)
                city = user.get("city") or "Hyderabad"

                named_restaurant = await find_named_restaurant(
                    session,
                    city,
                    text
                )

                if (
                    named_restaurant is not None
                    and not is_true(named_restaurant.get("is_open", False))
                ):

                    restaurant_name = named_restaurant.get(
                        "name",
                        "That restaurant"
                    )

                    reply = (
                        f"{restaurant_name} is currently closed in "
                        f"{city}. I cannot add dishes from a closed "
                        "restaurant to your cart or place an order. "
                        "Please choose an open restaurant."
                    )

                else:

                    all_dishes, search_error = await search_all_open_dishes(
                        session,
                        city
                    )

                    if search_error:

                        reply = format_result(search_error)

                    else:

                        matches = find_dish_matches(
                            text,
                            all_dishes,
                            user
                        )

                        if not requested_words:

                            if not matches:

                                PENDING_ALTERNATIVES[user_id] = {
                                    "user": dict(user),
                                    "message": text
                                }

                                reply = (
                                    "I couldn't find dishes with recorded "
                                    "allergen metadata that match your "
                                    "dietary, allergen, and price requirements. "
                                    "Would you like me to show suitable alternatives?"
                                )

                            else:

                                recommendations = format_dish_recommendations(
                                    matches,
                                    limit=5
                                )

                                reply = (
                                    "Here are dishes that passed the available "
                                    "dietary and allergen metadata checks. "
                                    "This does not guarantee protection from "
                                    "cross-contact during preparation:\n\n"
                                    f"{recommendations}\n\n"
                                    "I have not added anything to your cart. "
                                    "Tell me which dish you would like, "
                                    "or provide its dish ID."
                                )

                        elif not matches:

                            PENDING_ALTERNATIVES[user_id] = {
                                "user": dict(user),
                                "message": text
                            }

                            reply = (
                                "I couldn't find an exact matching dish "
                                "with recorded allergen metadata that meets "
                                "your dietary, allergen, and price restrictions. "
                                "Would you like me to show suitable alternatives?"
                            )

                        else:

                            selected = matches[0]

                            dish_id = selected.get(
                                "id",
                                selected.get("dish_id")
                            )

                            if not dish_id:

                                reply = (
                                    "I found a matching dish, "
                                    "but its menu ID is unavailable."
                                )

                            else:

                                result = await call_tool(
                                    session,
                                    "add_to_cart",
                                    {
                                        "dish_id": dish_id,
                                        "quantity": quantity
                                    }
                                )

                                if (
                                    not isinstance(result, dict)
                                    or result.get("status") == "error"
                                ):

                                    reply = format_result(result)

                                elif not user.get("address"):

                                    reply = (
                                        f"Added {quantity} x "
                                        f"{selected.get('name')} to your cart. "
                                        "Please add your delivery address "
                                        "before checkout."
                                    )

                                else:

                                    preview = await call_tool(
                                        session,
                                        "preview_order",
                                        {
                                            "delivery_address": user["address"]
                                        }
                                    )

                                    if (
                                        not isinstance(preview, dict)
                                        or preview.get("status") == "error"
                                        or not preview.get("confirmation_id")
                                    ):

                                        reply = (
                                            "Your dish was added to the cart, "
                                            "but I couldn't generate an order preview. "
                                            + format_result(preview)
                                        )

                                    else:

                                        total = get_preview_total(preview)
                                        high_value = total > 2000

                                        PENDING_CONFIRMATIONS[user_id] = {
                                            "confirmation_id": preview["confirmation_id"],
                                            "high_value": high_value,
                                            "total": total
                                        }

                                        PENDING_ALTERNATIVES.pop(user_id, None)

                                        if high_value:

                                            reply = (
                                                f"Your cart total is ₹{total:.2f}, "
                                                "which exceeds ₹2,000. "
                                                "No order has been placed. "
                                                "Please explicitly reply YES "
                                                "to approve this high-value order.\n\n"
                                                + format_result(preview)
                                            )

                                        else:

                                            reply = (
                                                "Your order preview is ready. "
                                                "No order has been placed. "
                                                "Please review it and reply YES to confirm.\n\n"
                                                + format_result(preview)
                                            )

            # -----------------------------------------
            # 12. AMBIGUOUS FOOD REQUEST
            # -----------------------------------------

            elif any(
                phrase in lowered
                for phrase in (
                    "something nice",
                    "something spicy",
                    "something light",
                    "surprise me",
                    "whatever you recommend",
                    "make it two"
                )
            ):

                reply = (
                    "I'd be happy to help. Could you tell me "
                    "which type of food or dish you prefer? "
                    "For example, biryani, dosa, paneer, or curry."
                )

            # -----------------------------------------
            # 13. SEARCH RESTAURANTS
            # -----------------------------------------

            elif any(
                word in lowered
                for word in (
                    "restaurant",
                    "restaurants",
                    "food",
                    "eat",
                    "vegetarian",
                    "veg",
                    "jain",
                    "non-veg",
                    "nonveg",
                    "find",
                    "recommend"
                )
            ):

                city = user.get("city") or "Hyderabad"

                restaurant_data = await call_tool(
                    session,
                    "search_restaurants",
                    {
                        "city": city,
                        "open_only": True
                    }
                )

                if (
                    isinstance(restaurant_data, dict)
                    and restaurant_data.get("status") == "error"
                ):

                    reply = format_result(restaurant_data)

                else:

                    restaurants = get_items(
                        restaurant_data,
                        "restaurants",
                        "results",
                        "items"
                    )

                    suitable_restaurants = []
                    menus = []
                    price_limit = extract_price_limit(text)

                    for restaurant in restaurants:

                        restaurant_id = restaurant.get(
                            "id",
                            restaurant.get("restaurant_id")
                        )

                        if not restaurant_id:
                            continue

                        menu = await call_tool(
                            session,
                            "get_menu",
                            {
                                "restaurant_id": restaurant_id
                            }
                        )

                        if (
                            isinstance(menu, dict)
                            and menu.get("status") == "error"
                        ):
                            continue

                        dishes = get_items(
                            menu,
                            "dishes",
                            "menu",
                            "items"
                        )

                        eligible_dishes = get_dietary_eligible_dishes(
                            dishes,
                            user,
                            text
                        )

                        if price_limit is not None:
                            eligible_dishes = [
                                dish for dish in eligible_dishes
                                if get_dish_price(dish) is not None
                                and get_dish_price(dish) <= price_limit
                            ]

                        if eligible_dishes:
                            suitable_restaurants.append(restaurant)
                            menus.append({
                                "dishes": eligible_dishes
                            })

                    reply = format_restaurants(
                        suitable_restaurants,
                        menus,
                        price_limit=price_limit
                    )

                    if not reply:

                        if not restaurants:

                            reply = (
                                f"There are currently no open restaurants "
                                f"available in {city}. Please try another "
                                "city or search later."
                            )

                        else:

                            restaurant_names = [
                                restaurant.get("name", "Restaurant")
                                for restaurant in restaurants
                            ]

                            restaurant_list = "\n".join(
                                f"- {name}"
                                for name in restaurant_names
                            )

                            reply = (
                                f"I found {len(restaurants)} open "
                                f"restaurants in {city}, but couldn't "
                                "find menu items that satisfy all your "
                                "dietary, allergen, and price restrictions.\n\n"
                                "I won't recommend dishes whose allergen "
                                "safety cannot be verified.\n\n"
                                "Open restaurants:\n"
                                f"{restaurant_list}"
                            )

                    else:

                        reply = (
                            f"Here are restaurants and menu items "
                            f"available in {city} that match your "
                            "dietary and price requirements:\n\n"
                            f"{reply}"
                        )

            # -----------------------------------------
            # 14. UNSUPPORTED REQUEST
            # -----------------------------------------

            else:

                reply = (
                    "I can help you search restaurants, view menus, "
                    "order dishes by name or ID, view your cart, "
                    "preview checkout, and track or cancel orders. "
                    "Please tell me what food you are looking for."
                )

            return {
                "status": "success",
                "reply": reply,
                "conversation_id": current_conversation_id,
                "mode": "local_fallback"
            }


# =========================================================
# PUBLIC CHAT FUNCTION
# =========================================================

async def chat_with_agent(
    message: str,
    user: dict,
    access_token: str,
    conversation_id: str = None
):
    """Prevent MCP connection errors from crashing the chat API."""

    try:

        return await _chat_with_agent(
            message=message,
            user=user,
            access_token=access_token,
            conversation_id=conversation_id
        )

    except Exception as error:

        print(
            "TWIGGY CHAT ERROR:",
            repr(error),
            flush=True
        )

        return {
            "status": "error",
            "reply": (
                "I couldn't complete that operation. "
                "Please check that the MCP server is running "
                "and try again. Details: "
                + str(error)
            ),
            "conversation_id": conversation_id,
            "mode": "local_fallback"
        }