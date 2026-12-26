
from app.services.auth_service import (
    create_user,
    create_access_token,
    get_user_from_token
)

print("\nTesting User Creation\n")

user = create_user(
    diet="veg",
    allergens=["peanut", "dairy"],
    city="Hyderabad",
    budget=500
)

print("Created user:")
print(user)

print("\nTesting JWT Token Generation\n")

token = create_access_token(user["user_id"])
print("Token generated:", bool(token))

print("\nTesting Token Verification\n")

verified_user = get_user_from_token(token)

print("Verified user:")
print(verified_user)

assert verified_user is not None
assert verified_user["user_id"] == user["user_id"]
assert verified_user["diet"] == "veg"

print("\nAll authentication tests passed!")
