
import csv
from pathlib import Path


# Find the main project directory
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Competition dataset location
DATA_DIR = PROJECT_ROOT / "data" / "raw"

RESTAURANTS_FILE = DATA_DIR / "restaurants.csv"
DISHES_FILE = DATA_DIR / "dishes.csv"


def parse_bool(value):
    """Convert CSV boolean values into Python booleans."""
    return str(value).strip().lower() == "true"


def parse_allergens(value):
    """Convert semicolon-separated allergens into a normalized list."""
    if not value or not str(value).strip():
        return []

    return [
        allergen.strip().lower()
        for allergen in str(value).split(";")
        if allergen.strip()
    ]


def load_restaurants():
    """Load restaurant records from the competition CSV."""

    if not RESTAURANTS_FILE.exists():
        raise FileNotFoundError(
            f"Restaurants file not found: {RESTAURANTS_FILE}"
        )

    restaurants = []

    with open(
        RESTAURANTS_FILE,
        mode="r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        for row in reader:
            restaurant = {
                "id": row["id"],
                "name": row["name"],
                "city": row["city"],
                "cuisine": row["cuisine"],
                "description": row["description"],
                "lat": float(row["lat"]),
                "lng": float(row["lng"]),
                "rating": float(row["rating"]),
                "open_hours": row["open_hours"],
                "is_open": parse_bool(row["is_open"]),
                "price_band": int(row["price_band"]),
            }

            restaurants.append(restaurant)

    return restaurants


def load_dishes():
    """
    Load dish records from the competition CSV.

    Allergen data is considered verified only when the CSV
    explicitly contains an allergen_data_verified column
    with the value true.

    Existing datasets without this column default to unverified.
    """

    if not DISHES_FILE.exists():
        raise FileNotFoundError(
            f"Dishes file not found: {DISHES_FILE}"
        )

    dishes = []

    with open(
        DISHES_FILE,
        mode="r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        fieldnames = reader.fieldnames or []

        has_verification_column = (
            "allergen_data_verified" in fieldnames
        )

        for row in reader:
            allergens = parse_allergens(row.get("allergens"))

            allergen_data_verified = (
                has_verification_column
                and parse_bool(row.get("allergen_data_verified"))
                and bool(allergens)
            )

            dish = {
                "id": row["id"],
                "restaurant_id": row["restaurant_id"],
                "name": row["name"],
                "veg_type": row["veg_type"].lower(),
                "jain_friendly": parse_bool(row["jain_friendly"]),
                "spice_level": int(row["spice_level"]),
                "allergens": allergens,
                "allergen_data_verified": allergen_data_verified,
                "price": float(row["price"]),
                "prep_minutes": int(row["prep_minutes"]),
                "rating": float(row["rating"]),
            }

            dishes.append(dish)

    return dishes


def validate_dataset(restaurants, dishes):
    """Check that the competition dataset is loaded correctly."""

    restaurant_ids = {r["id"] for r in restaurants}
    dish_ids = {d["id"] for d in dishes}

    assert len(restaurants) == 120, (
        f"Expected 120 restaurants, found {len(restaurants)}"
    )

    assert len(dishes) == 3000, (
        f"Expected 3000 dishes, found {len(dishes)}"
    )

    assert len(restaurant_ids) == len(restaurants), (
        "Duplicate restaurant IDs found"
    )

    assert len(dish_ids) == len(dishes), (
        "Duplicate dish IDs found"
    )

    for dish in dishes:
        assert dish["restaurant_id"] in restaurant_ids, (
            f"Unknown restaurant ID: {dish['restaurant_id']}"
        )

        assert isinstance(dish["allergen_data_verified"], bool), (
            f"Invalid allergen verification status: {dish['id']}"
        )

    print("Dataset validation successful!")


def main():
    print("Loading Twiggy Genie dataset...")

    restaurants = load_restaurants()
    dishes = load_dishes()

    validate_dataset(restaurants, dishes)

    verified_count = sum(
        dish["allergen_data_verified"]
        for dish in dishes
    )

    print("--------------------------------")
    print(f"Restaurants loaded: {len(restaurants)}")
    print(f"Dishes loaded: {len(dishes)}")
    print(f"Allergen-verified dishes: {verified_count}")
    print("--------------------------------")

    print("\nFirst restaurant:")
    print(restaurants[0])

    print("\nFirst dish:")
    print(dishes[0])


if __name__ == "__main__":
    main()
