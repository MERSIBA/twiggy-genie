
import asyncio
import os
import sys

sys.path.insert(
    0,
    os.path.dirname(os.path.abspath(__file__))
)

from app.services.agent_service import chat_with_agent
from app.services.auth_service import get_user_from_token


async def main():

    token = os.getenv("TWIGGY_TEST_TOKEN")

    if not token:
        print("ERROR: TWIGGY_TEST_TOKEN is missing.")
        return

    user = get_user_from_token(token)

    if not user:
        print("ERROR: Invalid test user token.")
        return

    print("Authenticated user:", user["user_id"])
    print("Diet:", user["diet"])
    print("City:", user["city"])
    print("Budget:", user["budget"])

    print("\nSending food request to Twiggy Genie AI...\n")

    result = await chat_with_agent(
        message="Find me vegetarian restaurants in Hyderabad.",
        user=user,
        access_token=token
    )

    print("\n========== AI AGENT RESPONSE ==========\n")
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
