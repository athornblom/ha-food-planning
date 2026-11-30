/* Category labels: colors and icons. */
import { el } from "./ui.js";

// Icons for the default categories (and common ones users add); others get
// a dot. Matched case-insensitively.
export const CATEGORY_ICONS = {
  frukost: "🥐", breakfast: "🥐",
  lunch: "🥪",
  middag: "🍽️", dinner: "🍽️",
  förrätt: "🥗", starter: "🥗",
  efterrätt: "🍰", dessert: "🍰", efterrätter: "🍰", desserts: "🍰",
  bakning: "🧁", baking: "🧁",
  mellanmål: "🍎", snack: "🍎",
  plockmat: "🫒", tilltugg: "🫒", snacks: "🫒", "finger food": "🫒", tapas: "🫒", appetizers: "🫒",
  vegetariskt: "🥦", vegetarian: "🥦", vegan: "🌱", veganskt: "🌱",
  snabbt: "⚡", quick: "⚡",
  soppa: "🍲", soup: "🍲",
  sallad: "🥗", salad: "🥗",
  fisk: "🐟", fish: "🐟", "fisk & skaldjur": "🐟", seafood: "🦐",
  kyckling: "🍗", chicken: "🍗",
  kött: "🥩", meat: "🥩",
  pasta: "🍝",
  matlåda: "🍱", "lunch box": "🍱", matlådor: "🍱",
  helg: "🕯️", weekend: "🕯️",
  fest: "🎉",
  dryck: "🍹", drinks: "🍹", drink: "🍹",
  party: "🎉",
  tillbehör: "🥖", "side dish": "🥖", sides: "🥖",
  sås: "🥣", sauce: "🥣",
};

export const CATEGORY_COLORS = [
  "#e53935", "#d81b60", "#8e24aa", "#5e35b1", "#1e88e5", "#00897b", "#43a047",
  "#f4511e", "#6d4c41", "#c0ca33", "#ffb300", "#7cb342", "#00acc1",
];

// The default categories get colors that don't clash with each other.
export const FIXED_COLORS = {
  frukost: 7, breakfast: 7,
  middag: 4, dinner: 4,
  förrätt: 3, starter: 3,
  efterrätt: 1, dessert: 1,
  bakning: 8, baking: 8,
  plockmat: 2, "finger food": 2,
  mellanmål: 0, snack: 0,
  soppa: 10, soup: 10,
  sallad: 11, salad: 11,
  vegetariskt: 6, vegetarian: 6,
  matlåda: 5, "lunch box": 5,
  helg: 12, weekend: 12,
};

export function categoryColor(name) {
  const key = name.toLowerCase();
  if (key in FIXED_COLORS) return CATEGORY_COLORS[FIXED_COLORS[key]];
  let hash = 0;
  for (const ch of key) hash = (hash * 31 + ch.codePointAt(0)) >>> 0;
  return CATEGORY_COLORS[hash % CATEGORY_COLORS.length];
}

/** A colored label for a category, e.g. "🍰 Efterrätt". */
export function categoryLabel(name, tag = "span") {
  const icon = CATEGORY_ICONS[name.toLowerCase()];
  const node = el(tag, { cls: "cat", text: icon ? `${icon} ${name}` : name });
  node.style.setProperty("--cat", categoryColor(name));
  if (!icon) node.classList.add("dot");
  return node;
}
