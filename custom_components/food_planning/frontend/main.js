/*
 * Loads and registers everything. One file per card; what they share is in
 * ui.js, strings.js, recipes-element.js, timers.js and offer-tag.js.
 */
import { FoodPlanningTimers } from "./timers.js";
import { FoodPlanningRecipeDialog } from "./recipe-dialog.js";
import { FoodPlanningShopCheck } from "./shop-check.js";
import { FoodPlanningCard } from "./recipes-card.js";
import { FoodPlanningKitchenCard } from "./kitchen-card.js";
import { FoodPlanningListCard } from "./list-card.js";
import { FoodPlanningOffersCard } from "./offers-card.js";
import { FoodPlanningNav } from "./nav.js";
import { FoodPlanningDashboardStrategy } from "./strategy.js";

const ELEMENTS = {
  "food-planning-timers": FoodPlanningTimers,
  "food-planning-recipe-dialog": FoodPlanningRecipeDialog,
  "food-planning-shop-check": FoodPlanningShopCheck,
  "food-planning-card": FoodPlanningCard,
  "food-planning-list-card": FoodPlanningListCard,
  "food-planning-offers-card": FoodPlanningOffersCard,
  "food-planning-nav": FoodPlanningNav,
  "ll-strategy-dashboard-food-planning": FoodPlanningDashboardStrategy,
  "food-planning-kitchen-card": FoodPlanningKitchenCard,
};
for (const [tag, element] of Object.entries(ELEMENTS)) {
  if (!customElements.get(tag)) customElements.define(tag, element);
}

const CARDS = {
  "food-planning-card": ["Food Planning", "Recipes from the Food Planning integration."],
  "food-planning-kitchen-card": ["Food Planning kitchen", "What's bought, what's on the list, and suggestions."],
  "food-planning-nav": ["Food Planning navigation", "Tabs between the Food Planning views."],
  "food-planning-list-card": ["Food Planning list", "The shopping list."],
  "food-planning-offers-card": ["Food Planning offers", "All current offers at the selected stores."],
};
window.customCards = window.customCards || [];
for (const [type, [name, description]] of Object.entries(CARDS)) {
  if (!window.customCards.some((c) => c.type === type)) window.customCards.push({ type, name, description });
}
window.customStrategies = window.customStrategies || [];
window.customStrategies.push({
  type: "food-planning",
  strategyType: "dashboard",
  name: "Food Planning",
  description: "Weekly dinners, shopping list and recipes from the Food Planning integration.",
});
