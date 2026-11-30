"""The store's sections, in walking order."""

from __future__ import annotations

# Store sections in the order a typical Swedish grocery store is walked,
# from the entrance (fruit and vegetables) to the tills. The shopping list
# is sorted by them.
SECTIONS: dict[str, str] = {
    "fruit_veg": "fruit, vegetables, fresh herbs, potatoes",
    "bread": "bread, crispbread, tortillas, bakery",
    "meat": "fresh meat, poultry, mince",
    "deli": "cold cuts, sausages, bacon, ham",
    "fish": "fresh and smoked fish, seafood",
    "dairy": "milk, cream, yoghurt, butter, eggs",
    "cheese": "cheese",
    "chilled": "other chilled food: fresh pasta, tofu, ready meals, dips",
    "pantry": "pasta, rice, flour, canned food, stock, oil, vinegar, sauces",
    "spices": "dried spices and herbs, salt, pepper",
    "baking": "sugar, baking powder, yeast, chocolate for baking",
    "breakfast": "cereal, muesli, oats, jam, honey, coffee, tea",
    "snacks": "crisps, nuts, sweets, biscuits",
    "drinks": "soft drinks, juice, water, beer",
    "frozen": "frozen food, ice cream",
    "household": "household, hygiene, non-food",
    "other": "anything else",
}


DEFAULT_SECTION = "other"
