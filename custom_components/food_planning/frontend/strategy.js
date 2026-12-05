/* The generated dashboard. */
import { DASHBOARD_STRINGS } from "./strings.js";
import { offersEnabled } from "./ui.js";

// HA finds a custom dashboard strategy by the element name
// ll-strategy-dashboard-<type> and calls its static generate(config, hass).
export class FoodPlanningDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    const t = DASHBOARD_STRINGS[config?.language] || DASHBOARD_STRINGS.sv;
    const lang = config?.language ? { language: config.language } : {};
    // The shared look: use the "HA Dashboard" theme when it's installed (theme: false turns that off,
    // theme: "Other" picks another). Same theme as ha-dashboard, so both look like one app.
    const themeName = config?.theme === false ? undefined : config?.theme || (hass?.themes?.themes?.["HA Dashboard"] ? "HA Dashboard" : undefined);
    // Subviews: the header shows a back arrow to wherever the dashboard was
    // opened from (or back_path), and the nav card switches between views.
    const view = (title, path, cards) => ({
      title,
      path,
      subview: true,
      ...(themeName ? { theme: themeName } : {}),
      ...(config?.back_path ? { back_path: config.back_path } : {}),
      type: "sections",
      max_columns: 3,
      sections: [
        {
          type: "grid",
          column_span: 3,
          cards: [{ type: "custom:food-planning-nav", active: path, ...lang }, ...[].concat(cards)],
        },
      ],
    });
    return {
      views: [
        // The tab and the header already say which view it is.
        view(t.recipes, "recept", { type: "custom:food-planning-card", title: false, ...lang }),
        view(t.dinners, "middagar", { type: "custom:food-planning-kitchen-card", ...lang }),
        view(t.shopping, "inkopslista", { type: "custom:food-planning-list-card", list: "shopping", title: false, ...lang }),
        ...(offersEnabled(hass) ? [view(t.offers, "erbjudanden", { type: "custom:food-planning-offers-card", title: false, ...lang })] : []),
      ],
    };
  }
}
