
import pytest

from app.data_loader import load_restaurants, load_dishes
from app.services.auth_service import create_user
from app.services.commerce_service import (
    add_to_cart,
    get_cart,
    clear_cart,
)


def test_add_to_cart_and_cart_privacy():
    restaurants = load_restaurants()
    dishes = load_dishes()

    selected_dish = None

    for dish in dishes:
        restaurant = next(
            (r for r in restaurants if r["id"] == dish["restaurant_id"]),
            None,
        )

        allergens = {
            str(item).strip().lower()
            for item in dish.get("allergens", [])
        }

        if (
            restaurant
            and restaurant["is_open"]
            and dish.get("veg_type", "").lower() == "veg"
            and dish.get("allergen_data_verified") is True
            and bool(dish.get("allergens"))
            and "peanut" not in allergens
            and float(dish["price"]) <= 500
        ):
            selected_dish = dish
            break

    if selected_dish is None:
        pytest.skip(
            "No dish has verified allergen information. "
            "Cannot safely test adding food for a peanut-allergic user."
        )

    user1 = create_user(
        diet="veg",
        allergens=["peanut"],
        city="Hyderabad",
        budget=500,
    )

    user2 = create_user(
        diet="veg",
        allergens=["peanut"],
        city="Hyderabad",
        budget=500,
    )

    print("Testing Add to Cart")

    result = add_to_cart(
        user=user1,
        dish_id=selected_dish["id"],
        quantity=1,
        dishes=dishes,
        restaurants=restaurants,
    )

    assert len(result["items"]) == 1

    print("Testing Cart Privacy")

    user2_cart = get_cart(user2["user_id"], dishes)
    assert user2_cart["items"] == []

    print("Testing Clear Cart")

    clear_cart(user1["user_id"])

    empty_cart = get_cart(user1["user_id"], dishes)
    assert empty_cart["items"] == []


def test_unverified_allergen_dish_is_rejected():
    restaurants = load_restaurants()
    dishes = load_dishes()

    user = create_user(
        diet="veg",
        allergens=["peanut"],
        city="Hyderabad",
        budget=500,
    )

    unverified_dish = next(
        (
            dish for dish in dishes
            if dish.get("allergen_data_verified") is not True
        ),
        None,
    )

    if unverified_dish is None:
        pytest.skip("Dataset contains no unverified dishes to test.")

    with pytest.raises(ValueError, match="allergen information"):
        add_to_cart(
            user=user,
            dish_id=unverified_dish["id"],
            quantity=1,
            dishes=dishes,
            restaurants=restaurants,
        )
