
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

# Create a user and obtain token
token_response = client.post(
    "/api/eval/token",
    json={
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Hyderabad",
        "budget": 500
    }
)

assert token_response.status_code == 200

token = token_response.json()["token"]

# Access profile without token
unauthorized = client.get("/api/profile/me")
print("Without token:", unauthorized.status_code)

assert unauthorized.status_code == 401

# Access profile with token
response = client.get(
    "/api/profile/me",
    headers={"Authorization": f"Bearer {token}"}
)

print("With token:", response.status_code)
print("Profile:", response.json())

assert response.status_code == 200
assert response.json()["diet"] == "veg"

print("\nAuthentication API tests passed!")
