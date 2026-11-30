"""The default recipe categories, and what each means."""

from __future__ import annotations

# Recipe categories a new install starts with; users add and remove their own.
# No "quick" category: the cooking time and the card's quick filter cover it.
DEFAULT_CATEGORIES = {
    "sv": [
        "Frukost",
        "Middag",
        "Förrätt",
        "Efterrätt",
        "Bakning",
        "Plockmat",
        "Mellanmål",
        "Soppa",
        "Sallad",
        "Vegetariskt",
        "Matlåda",
        "Helg",
    ],
    "en": [
        "Breakfast",
        "Dinner",
        "Starter",
        "Dessert",
        "Baking",
        "Finger food",
        "Snack",
        "Soup",
        "Salad",
        "Vegetarian",
        "Lunch box",
        "Weekend",
    ],
}


# What each default category means, told to the AI so it picks well, with
# examples from each language's own food culture. Keyed by lowercase name;
# users can write their own in the category editor.
_SV_DESCRIPTIONS = {
    "frukost": (
        "Äts på morgonen: gröt, filmjölk eller yoghurt med müsli, ägg, "
        "smörgåsar, frukostbullar, pannkakor."
    ),
    "middag": (
        "En huvudrätt till lunch eller middag: köttbullar med potatis, "
        "pasta, gryta, fiskgratäng, tacos, pyttipanna."
    ),
    "förrätt": (
        "En liten rätt som serveras vid bordet före huvudrätten: toast "
        "skagen, löjromstoast, carpaccio, en liten soppa."
    ),
    "efterrätt": (
        "Något sött efter maten: kladdkaka med grädde, äppelpaj med "
        "vaniljsås, pannacotta, glass, chokladmousse."
    ),
    "bakning": (
        "Bakas av deg eller smet: bröd, kanelbullar, småkakor, mjuka kakor, tårtor."
    ),
    "plockmat": (
        "Smårätter att ställa fram och dela, gärna till dryck, mingel eller "
        "fredagsmys: chips och dipp, ostbricka, oliver, tapas, minipizzor, "
        "nötter, snacks, salt eller sött."
    ),
    "mellanmål": (
        "Något litet och vardagligt för en person mellan måltiderna: "
        "smörgås, knäckebröd med ost, yoghurt, frukt, smoothie. Inte mat "
        "att ställa fram och dela."
    ),
    "soppa": (
        "Soppa eller gryta som äts med sked: ärtsoppa, köttsoppa, fisksoppa, linssoppa."
    ),
    "sallad": (
        "Sallad som måltid eller tillbehör: kycklingsallad, pastasallad, coleslaw."
    ),
    "vegetariskt": "Innehåller inget kött, ingen fågel och ingen fisk.",
    "matlåda": (
        "Håller sig och går bra att värma: bra att laga i stor sats och ta "
        "med till jobbet."
    ),
    "helg": (
        "Tar längre tid eller är lite finare: söndagsstek, långkok, middag "
        "med gäster, högtidsmat."
    ),
}


_EN_DESCRIPTIONS = {
    "breakfast": ("Eaten in the morning: porridge, eggs, pancakes, yoghurt bowls."),
    "dinner": "A main course for lunch or dinner.",
    "starter": ("A small plated dish served at the table before the main course."),
    "dessert": "A sweet dish served after a meal: cake, pie, mousse, ice cream.",
    "baking": "Baked from a dough or batter: bread, buns, cookies, cakes.",
    "finger food": (
        "Bites or small dishes put out to share, often with drinks: dips, "
        "chips, nuts, olives, tapas, party or movie-night snacks."
    ),
    "snack": (
        "A small everyday bite for one person between meals: a sandwich, "
        "yoghurt, fruit, a smoothie. Not food put out to share."
    ),
    "soup": "A soup or stew eaten with a spoon.",
    "salad": "A salad, as a meal or a side.",
    "vegetarian": "Contains no meat, poultry or fish.",
    "lunch box": "Keeps and reheats well: good to cook in bulk and take along.",
    "weekend": "Takes longer or is a bit fancier: for weekends and guests.",
}


DEFAULT_CATEGORY_DESCRIPTIONS = _SV_DESCRIPTIONS | _EN_DESCRIPTIONS
