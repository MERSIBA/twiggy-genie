from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

response = client.post(
    "/api/eval/token",
    json={
        "diet": "veg",
        "allergens": ["peanut", "dairy"],
        "city": "Hyderabad",
        "budget": 500
    }
)

print("Status Code:", response.status_code)
print("Response:", response.json())

assert response.status_code == 200
assert "token" in response.json()

print("\nEval token API test passed!")