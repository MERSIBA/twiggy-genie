
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI, AuthenticationError, APIConnectionError, RateLimitError

# Load backend/.env
env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(env_path)

api_key = os.getenv("OPENAI_API_KEY")
model = os.getenv("OPENAI_MODEL", "gpt-6-luna")

if not api_key:
    print("ERROR: OPENAI_API_KEY not found in backend/.env")
    raise SystemExit(1)

try:
    print("Connecting to OpenAI...")
    client = OpenAI(api_key=api_key)

    response = client.responses.create(
        model=model,
        input="Reply with exactly: Twiggy Genie AI connection successful!"
    )

    print("\nPASS: OpenAI API connection successful!")
    print("Model:", model)
    print("AI response:", response.output_text)

except AuthenticationError:
    print("ERROR: API key is invalid or authentication failed.")

except RateLimitError as error:
    print("ERROR: API quota or rate limit issue.")
    print(error)

except APIConnectionError:
    print("ERROR: Could not connect to OpenAI. Check your internet.")

except Exception as error:
    print("ERROR:", type(error).__name__, str(error))
