
from app.data_loader import load_restaurants, load_dishes
from app.services.auth_service import create_user
from app.services.commerce_service import (
    add_to_cart,
    get_cart,
    clear_cart
)

restaurants = load_restaurants()
dishes = load_dishes()

# Find an open restaurant and a vegetarian dish
# that does not contain peanuts.
selected_dish = None

for dish in dishes:
    restaurant = next(
        (r for r in restaurants if r["id"] == dish["restaurant_id"]),
        None
    )

    allergens = {
        str(item).strip().lower()
        for item in dish.get("allergens", [])
    }

    if (
        restaurant
        and restaurant["is_open"]
        and dish["veg_type"].lower() == "veg"
        and "peanut" not in allergens
        and float(dish["price"]) <= 500
    ):
        selected_dish = dish
        break

assert selected_dish is not None, "No suitable test dish found."

# Create two separate users
user1 = create_user(
    diet="veg",
    allergens=["peanut"],
    city="Hyderabad",
    budget=500
)

user2 = create_user(
    diet="veg",
    allergens=["peanut"],
    city="Hyderabad",
    budget=500
)

print("Testing Add to Cart")

result = add_to_cart(
    user=user1,
    dish_id=selected_dish["id"],
    quantity=1,
    dishes=dishes,
    restaurants=restaurants
)

print(result)
assert len(result["items"]) == 1

print("\nTesting Cart Privacy")

user2_cart = get_cart(user2["user_id"], dishes)

print("User 2 cart:", user2_cart)
assert user2_cart["items"] == []

print("\nTesting Clear Cart")

clear_cart(user1["user_id"])

empty_cart = get_cart(user1["user_id"], dishes)

print("After clearing:", empty_cart)
assert empty_cart["items"] == []

print("\nAll commerce service tests passed!")
