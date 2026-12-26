
import asyncio
import os
import sys
import json

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    token = os.getenv("TWIGGY_TEST_TOKEN")

    if not token:
        print("FAIL: TWIGGY_TEST_TOKEN is not set.")
        return False

    headers = {
        "Authorization": f"Bearer {token}"
    }

    # The real confirmation ID from the successful preview.
    confirmation_id = "c0eb03f7-4704-4b15-8398-ec59eb541dd5"

    try:
        async with streamablehttp_client(
            "http://127.0.0.1:8001/mcp",
            headers=headers
        ) as (read_stream, write_stream, get_session_id):

            async with ClientSession(
                read_stream,
                write_stream
            ) as session:

                await session.initialize()

                print("Testing order without user confirmation...")

                result = await session.call_tool(
                    "place_order",
                    {
                        "confirmation_id": confirmation_id,
                        "confirmed": False,
                        "high_value_confirmed": False
                    }
                )

                if result.structuredContent:
                    print(json.dumps(
                        result.structuredContent,
                        indent=4,
                        ensure_ascii=False
                    ))
                else:
                    for item in result.content:
                        if hasattr(item, "text"):
                            print(item.text)

                response_text = json.dumps(
                    result.structuredContent,
                    default=str
                ) if result.structuredContent else str(result.content)

                if result.isError or any(
                    word in response_text.lower()
                    for word in ["error", "not confirmed", "confirmation required"]
                ):
                    print("\nPASS: Order was not placed without confirmation.")
                    return True

                print("\nFAIL: Could not verify confirmation protection.")
                return False

    except Exception as error:
        print(f"\nTEST FAILED: {type(error).__name__}: {error}")
        return False


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)
