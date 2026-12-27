
import os
import sys
import json
import time
import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent
ROOT_DIR = BACKEND_DIR.parent

sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from app.services.auth_service import get_user_from_token
import app.services.agent_service as agent


# =========================================================
# CONFIGURATION
# =========================================================

API_URL = "http://127.0.0.1:8000"
MCP_URL = "http://127.0.0.1:8001/mcp"

INTENTS_FILE = ROOT_DIR / "data" / "raw" / "intents.json"
REPORT_FILE = BACKEND_DIR / "evaluation_report.json"

client = TestClient(app)

# Use the local MCP server so local evaluation tokens
# are validated against the same local configuration.
os.environ["TWIGGY_MCP_URL"] = MCP_URL
agent.MCP_URL = MCP_URL


# =========================================================
# MCP TOOL CALL COUNTER
# =========================================================

tool_call_count = 0
original_call_tool = agent.call_tool


async def counted_call_tool(session, name, arguments=None):
    global tool_call_count

    tool_call_count += 1

    return await original_call_tool(
        session,
        name,
        arguments
    )


agent.call_tool = counted_call_tool


# =========================================================
# ERROR DETECTION
# =========================================================

def contains_tool_error(reply):
    text = str(reply).lower()

    error_phrases = (
        "error executing tool",
        "invalid or expired authentication token",
        "authentication failed",
        "unauthorized",
        "connection refused",
        "connection error",
        "failed to call tool",
        "tool execution failed",
        "internal server error",
    )

    return any(
        phrase in text
        for phrase in error_phrases
    )


# =========================================================
# EVALUATION TOKEN
# =========================================================

def create_token(profile, expected):

    payload = {
        "diet": profile.get("diet", "veg"),
        "allergens": profile.get("allergens", []),
        "city": profile.get("city", "Hyderabad"),
        "budget": (
            profile.get("budget")
            or expected.get("max_total")
            or 2000
        ),
    }

    response = client.post(
        "/api/eval/token",
        json=payload
    )

    response.raise_for_status()

    return response.json()["token"]


# =========================================================
# RUN OFFICIAL INTENTS
# =========================================================

async def evaluate():

    global tool_call_count

    if not INTENTS_FILE.exists():
        raise FileNotFoundError(
            f"Official intents file not found: {INTENTS_FILE}"
        )

    with open(INTENTS_FILE, "r", encoding="utf-8") as file:
        intents = json.load(file)

    selected = intents[:25]

    if not selected:
        raise RuntimeError("No official intents found.")

    results = []

    print("=" * 55)
    print("TWIGGY GENIE - OFFICIAL INTENT EVALUATION")
    print("=" * 55)
    print(f"Available official intents: {len(intents)}")
    print(f"Intents selected: {len(selected)}")
    print(f"Local API endpoint: {API_URL}")
    print(f"Local MCP endpoint: {MCP_URL}")
    print("=" * 55)

    for intent in selected:

        profile = intent.get("profile", {})
        expected = intent.get("expect", {})
        message = intent.get("text", "")

        tool_call_count = 0
        started = time.perf_counter()

        record = {
            "id": intent.get("id"),
            "message": message,
            "expected": expected,
        }

        try:

            token = create_token(profile, expected)

            user = get_user_from_token(token)

            if not user:
                raise RuntimeError(
                    "Evaluation token validation failed"
                )

            response = await agent.chat_with_agent(
                message=message,
                user=user,
                access_token=token,
            )

            elapsed = round(
                time.perf_counter() - started,
                3
            )

            if not isinstance(response, dict):
                response = {
                    "status": "error",
                    "reply": str(response),
                }

            reply = response.get("reply", "")
            status = response.get("status", "error")

            tool_error = contains_tool_error(reply)

            task_success = (
                status == "success"
                and bool(str(reply).strip())
                and not tool_error
            )

            record.update({
                "status": (
                    "success" if task_success else "error"
                ),
                "mode": response.get("mode"),
                "task_success": task_success,
                "tool_error_detected": tool_error,
                "tool_calls": tool_call_count,
                "latency_seconds": elapsed,
                "reply": reply,
            })

        except Exception as error:

            elapsed = round(
                time.perf_counter() - started,
                3
            )

            record.update({
                "status": "error",
                "task_success": False,
                "tool_error_detected": True,
                "tool_calls": tool_call_count,
                "latency_seconds": elapsed,
                "error": repr(error),
            })

        results.append(record)

        result_label = (
            "PASS"
            if record.get("task_success")
            else "FAIL"
        )

        print(
            f"Intent {record['id']}: {result_label} | "
            f"Tools: {record['tool_calls']} | "
            f"Latency: {record['latency_seconds']}s"
        )

        if record.get("tool_error_detected"):
            print("  WARNING: Tool or authentication error detected.")

    # =====================================================
    # SUMMARY
    # =====================================================

    total = len(results)

    successes = sum(
        1 for result in results
        if result.get("task_success")
    )

    failures = total - successes

    tool_errors = sum(
        1 for result in results
        if result.get("tool_error_detected")
    )

    average_tools = (
        sum(r["tool_calls"] for r in results) / total
        if total else 0
    )

    average_latency = (
        sum(r["latency_seconds"] for r in results) / total
        if total else 0
    )

    report = {
        "evaluation": "Twiggy Genie official intent evaluation",
        "endpoint": API_URL,
        "mcp_endpoint": MCP_URL,
        "intents_tested": total,
        "successful_responses": successes,
        "failed_responses": failures,
        "response_success_rate_percent": round(
            successes / total * 100,
            2
        ) if total else 0,
        "tool_errors_detected": tool_errors,
        "average_tool_calls": round(average_tools, 2),
        "average_latency_seconds": round(
            average_latency,
            3
        ),
        "cost_usd": 0,
        "cost_note": (
            "No external LLM API cost measured; "
            "agent uses local fallback."
        ),
        "constraint_validation": (
            "Expected constraints are recorded but are not "
            "independently verified by this response-level runner. "
            "Response success does not establish constraint compliance."
        ),
        "results": results,
    }

    with open(
        REPORT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False
        )

    print("\n" + "=" * 55)
    print("EVALUATION SUMMARY")
    print("=" * 55)

    print(f"Intents tested: {total}")
    print(f"Successful responses: {successes}")
    print(f"Failed responses: {failures}")
    print(f"Tool errors detected: {tool_errors}")

    print(
        f"Response success rate: "
        f"{report['response_success_rate_percent']}%"
    )

    print(
        f"Average MCP tool calls: "
        f"{report['average_tool_calls']}"
    )

    print(
        f"Average latency: "
        f"{report['average_latency_seconds']} seconds"
    )

    print(f"\nReport saved to: {REPORT_FILE}")
    print("=" * 55)


# =========================================================
# MAIN
# =========================================================

if __name__ == "__main__":
    asyncio.run(evaluate())
