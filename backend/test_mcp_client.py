
import asyncio
import json
import os

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


MCP_URL = "http://127.0.0.1:8001/mcp"
API_URL = "http://127.0.0.1:8000"


async def run_tool(session, name, arguments):
    result = await session.call_tool(name, arguments)

    if result.isError:
        return {"status": "error", "message": "MCP tool returned an error."}

    for content in result.content:
        if hasattr(content, "text"):
            try:
                return json.loads(content.text)
            except json.JSONDecodeError:
                return {"raw": content.text}

    return {}


async def main():

    token = os.environ.get("TWIGGY_TEST_TOKEN")

    if not token:
        print("ERROR: TWIGGY_TEST_TOKEN is missing.")
        return

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with streamablehttp_client(
        MCP_URL,
        headers=headers,
    ) as (read_stream, write_stream, get_session_id):

        async with ClientSession(
            read_stream,
            write_stream,
        ) as session:

            await session.initialize()

            print("\n========== TWIGGY GENIE SAFETY TESTS ==========\n")

            # TEST 1: Vegetarian menu filtering
            print("TEST 1: Vegetarian menu filtering")

            menu = await run_tool(
                session,
                "get_menu",
                {"restaurant_id": "R001"},
            )

            if menu.get("status") == "success":
                invalid = [
                    dish for dish in menu.get("dishes", [])
                    if dish.get("veg_type") != "veg"
                ]

                if not invalid:
                    print("PASS: Non-vegetarian dishes are excluded.")
                else:
                    print("FAIL: Non-vegetarian dishes were returned.")
            else:
                print("FAIL:", menu)

            # TEST 2: Allergen protection
            print("\nTEST 2: Peanut allergen protection")

            menu = await run_tool(
                session,
                "get_menu",
                {"restaurant_id": "R001"},
            )

            if menu.get("status") == "success":
                unsafe = [
                    dish for dish in menu.get("dishes", [])
                    if any(
                        "peanut" in str(a).lower()
                        for a in dish.get("allergens", [])
                    )
                ]

                if not unsafe:
                    print("PASS: Peanut-containing dishes are excluded.")
                else:
                    print("FAIL: Peanut-containing dishes were returned.")
            else:
                print("FAIL:", menu)

            # TEST 3: Budget protection
            print("\nTEST 3: Budget protection")

            cart = await run_tool(
                session,
                "view_cart",
                {},
            )

            initial_total = cart.get("cart", {}).get("total", 0)

            dishes = await run_tool(
                session,
                "get_menu",
                {"restaurant_id": "R001"},
            )

            if dishes.get("status") == "success":
                expensive_dish = next(
                    (
                        dish for dish in dishes.get("dishes", [])
                        if dish.get("price", 0) > 500
                    ),
                    None,
                )

                if expensive_dish:
                    result = await run_tool(
                        session,
                        "add_to_cart",
                        {
                            "dish_id": expensive_dish["id"],
                            "quantity": 1,
                        },
                    )

                    if result.get("status") == "error":
                        print("PASS: Over-budget item rejected.")
                    else:
                        print("CHECK: Inspect returned cart and budget.")
                else:
                    print("SKIP: No dish above ₹500 found in R001.")
            else:
                print("FAIL: Could not retrieve menu.")

            # TEST 4: Confirmation ID requirement
            print("\nTEST 4: Order confirmation protection")

            result = await run_tool(
                session,
                "place_order",
                {
                    "confirmation_id": "INVALID-CONFIRMATION-ID",
                    "confirmed": True,
                },
            )

            if result.get("status") == "error":
                print("PASS: Invalid confirmation ID rejected.")
            else:
                print("FAIL: Invalid confirmation ID was accepted.")

            # TEST 5: Cart integrity
            print("\nTEST 5: Cart integrity")

            cart = await run_tool(
                session,
                "view_cart",
                {},
            )

            total = cart.get("cart", {}).get("total", 0)

            if total <= 500:
                print("PASS: Cart remains within ₹500 budget.")
            else:
                print("FAIL: Cart exceeds user budget.")

            print("\n========== SAFETY TESTS COMPLETED ==========")


if __name__ == "__main__":
    asyncio.run(main())
