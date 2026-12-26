
import json
import os
import re

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

BACKEND_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)

load_dotenv(os.path.join(BACKEND_DIR, ".env"))

MCP_URL = os.getenv(
    "TWIGGY_MCP_URL",
    "http://127.0.0.1:8001/mcp"
)

PENDING_CONFIRMATIONS = {}
LAST_ORDER_IDS = {}


# ---------------------------------------------------------
# MCP RESPONSE HELPERS
# ---------------------------------------------------------

def parse_tool_result(result):
    """Convert MCP results into Python data without raising tool errors."""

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
        elif isinstance(data, list) and data:
            message = str(data[0])
        else:
            message = str(data) or "The requested operation was rejected."

        return {
            "status": "error",
            "message": message
        }

    return data


async def call_tool(session, name, arguments=None):
    """Call an authenticated MCP tool."""

    result = await session.call_tool(name, arguments or {})
    return parse_tool_result(result)


def get_items(data, *keys):
    """Extract lists from MCP tool responses."""

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)

            if isinstance(value, list):
                return value

    return []


def format_restaurants(restaurants, menus):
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

        if not dishes:
            continue

        lines.append(f"**{name}** ({restaurant_id})")

        for dish in dishes[:5]:

            dish_name = dish.get("name", "Dish")

            dish_id = dish.get(
                "id",
                dish.get("dish_id", "")
            )

            price = dish.get("price")

            price_text = (
                f" - ₹{price}"
                if price is not None
                else ""
            )

            lines.append(
                f"- {dish_name}{price_text} [{dish_id}]"
            )

    return "\n".join(lines)


def format_result(result):
    """Format a tool result for chat display."""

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


def get_preview_total(result):
    """
    Extract the total from either a top-level response
    or the nested preview returned by preview_order.
    """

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


# ---------------------------------------------------------
# MESSAGE HELPERS
# ---------------------------------------------------------

def is_confirmation(message):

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
    """Extract a complete order ID."""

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


# ---------------------------------------------------------
# INTERNAL CHAT FUNCTION
# ---------------------------------------------------------

async def _chat_with_agent(
    message: str,
    user: dict,
    access_token: str,
    conversation_id: str = None
):
    """Local deterministic assistant using authenticated MCP tools."""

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

            # --------------------------------
            # 1. HIGH-VALUE ORDER CONFIRMATION
            # --------------------------------

            pending = PENDING_CONFIRMATIONS.get(user_id)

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

                    order_id = extract_placed_order_id(result)

                    if order_id:
                        LAST_ORDER_IDS[user_id] = order_id

                reply = format_result(result)

            # --------------------------------
            # 2. NORMAL ORDER CONFIRMATION
            # --------------------------------

            elif is_confirmation(text):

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

                        order_id = extract_placed_order_id(result)

                        if order_id:
                            LAST_ORDER_IDS[user_id] = order_id

                    reply = format_result(result)

            # --------------------------------
            # 3. TRACK ORDER
            # --------------------------------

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
                        {
                            "order_id": order_id
                        }
                    )

                    reply = format_result(result)

            # --------------------------------
            # 4. CANCEL ORDER
            # --------------------------------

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
                        {
                            "order_id": order_id
                        }
                    )

                    reply = format_result(result)

            # --------------------------------
            # 5. VIEW CART
            # --------------------------------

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

            # --------------------------------
            # 6. PREVIEW ORDER
            # --------------------------------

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

                        if high_value:

                            reply = (
                                f"Your order total is ₹{total:.2f}, "
                                "which exceeds ₹2,000.\n"
                                "No order has been placed.\n"
                                "Please review the preview. "
                                "Reply 'yes' to explicitly confirm "
                                "this high-value order.\n\n"
                                + format_result(result)
                            )

                        else:

                            reply = (
                                "Here is your order preview. "
                                "No order has been placed. "
                                "Reply 'yes' to confirm.\n"
                                + format_result(result)
                            )

                    else:

                        reply = format_result(result)

            # --------------------------------
            # 7. ADD DISH TO CART
            # --------------------------------

            elif (
                "add" in lowered
                and "cart" in lowered
            ):

                dish_match = re.search(
                    r"\bD\d{4}\b",
                    text,
                    re.IGNORECASE
                )

                quantity_match = re.search(
                    r"\b(\d+)\s*(?:x|pieces?|plates?)?\b",
                    lowered
                )

                if not dish_match:

                    reply = (
                        "Please provide the dish ID "
                        "shown in the menu, for example D0001."
                    )

                else:

                    quantity = (
                        int(quantity_match.group(1))
                        if quantity_match
                        else 1
                    )

                    try:

                        result = await call_tool(
                            session,
                            "add_to_cart",
                            {
                                "dish_id": dish_match.group(0).upper(),
                                "quantity": quantity
                            }
                        )

                        reply = format_result(result)

                    except Exception as error:

                        reply = (
                            "Unable to update your cart: "
                            + str(error)
                        )

            # --------------------------------
            # 8. GET MENU
            # --------------------------------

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

            # --------------------------------
            # 9. SEARCH RESTAURANTS
            # --------------------------------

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
                    )[:6]

                    suitable_restaurants = []
                    menus = []

                    for restaurant in restaurants:

                        restaurant_id = restaurant.get(
                            "id",
                            restaurant.get("restaurant_id")
                        )

                        if not restaurant_id:
                            continue

                        try:

                            menu = await call_tool(
                                session,
                                "get_menu",
                                {
                                    "restaurant_id": restaurant_id
                                }
                            )

                            dishes = get_items(
                                menu,
                                "dishes",
                                "menu",
                                "items"
                            )

                            if dishes:
                                suitable_restaurants.append(restaurant)
                                menus.append(menu)

                        except Exception:
                            continue

                    reply = format_restaurants(
                        suitable_restaurants,
                        menus
                    )

                    if not reply:

                        reply = (
                            f"I searched open restaurants in {city}, "
                            "but couldn't retrieve available menu items. "
                            "Please try again."
                        )

                    else:

                        reply = (
                            f"Here are restaurants and menu items "
                            f"available in {city}:\n\n{reply}"
                        )

            # --------------------------------
            # 10. UNSUPPORTED REQUEST
            # --------------------------------

            else:

                reply = (
                    "I can help you find restaurants, view menus "
                    "using restaurant IDs, add dishes using dish IDs, "
                    "view your cart, preview checkout, and track or "
                    "cancel orders using order IDs. "
                    "This temporary local mode requires the IDs "
                    "shown in the results."
                )

            return {
                "status": "success",
                "reply": reply,
                "conversation_id": current_conversation_id,
                "mode": "local_fallback"
            }


# ---------------------------------------------------------
# PUBLIC CHAT FUNCTION
# ---------------------------------------------------------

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
