/* Tabs between the views. */
import { NAV_STRINGS } from "./strings.js";
import { TOKENS_CSS, el, findListEntity, offersEnabled } from "./ui.js";

export const NAV_ITEMS = [
  { key: "recipes", path: "recept", icon: "📖" },
  { key: "shopping", path: "inkopslista", icon: "🛒" },
  { key: "dinners", path: "middagar", icon: "🍽" },
  { key: "offers", path: "erbjudanden", icon: "🏷", offers: true },
];

// Opening the dashboard shows the recipes. While there's something to buy, it
// goes to the tab this device used last instead, handy in the store. Only on entering the dashboard, not when a tab
// is clicked, and a link straight to another tab is left alone.
export const LAST_VIEW_KEY = "food_planning.last_view:";

export let navSwitching = false;

export function navLocation() {
  const parts = window.location.pathname.split("/").filter(Boolean);
  const last = parts[parts.length - 1];
  if (NAV_ITEMS.some((item) => item.path === last)) {
    return { base: "/" + parts.slice(0, -1).join("/"), current: last };
  }
  // The dashboard's own URL without a view shows the first view.
  return { base: "/" + parts.join("/"), current: NAV_ITEMS[0].path };
}

function somethingToBuy(hass) {
  const entity = findListEntity(hass, "shopping_list", "todo.food_planning_shopping_list");
  return Number(hass?.states?.[entity]?.state) > 0;
}

// Switch to another Food Planning view. Embedded in a host dashboard (config embedded: true), ask the host
// with a food-planning-navigate event ({ view: "middagar" }); on the generated dashboard, change the
// address as before, so links like /dashboard-mat/middagar keep working.
export function goToView(card, path) {
  if (card._config?.embedded) {
    card.dispatchEvent(new CustomEvent("food-planning-navigate", { detail: { view: path }, bubbles: true, composed: true }));
    return;
  }
  navigateTo(`${navLocation().base}/${path}`);
}

export function navigateTo(path) {
  window.history.replaceState(window.history.state, "", path);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: true } }));
}

/**
 * Tabs for the Food Planning views. Switching replaces the history entry,
 * so the view's back arrow leaves the dashboard instead of going back
 * through the tabs.
 */
export class FoodPlanningNav extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  setConfig(config) {
    this._config = config || {};
    this._t = NAV_STRINGS[this._config.language] || NAV_STRINGS.sv;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._timers) this._timers.hass = hass;
    const offers = offersEnabled(hass);
    if (offers !== this._offers) {
      this._offers = offers;
      this._render();
    }
  }

  connectedCallback() {
    const switching = navSwitching;
    navSwitching = false;
    if (this._config?.active && this._config.active !== navLocation().current) return; // e.g. edit-mode preview
    const { base, current } = navLocation();
    const key = LAST_VIEW_KEY + base;
    let last = null;
    try {
      last = window.localStorage.getItem(key);
    } catch (_err) {
      /* storage blocked */
    }
    // The offers view only exists while offers are on.
    const known = NAV_ITEMS.some((i) => i.path === last && (!i.offers || offersEnabled(this._hass)));
    if (!switching && somethingToBuy(this._hass) && current === NAV_ITEMS[0].path && last && last !== current && known) {
      navSwitching = true;
      navigateTo(`${base}/${last}`);
      return;
    }
    try {
      window.localStorage.setItem(key, current);
    } catch (_err) {
      /* storage blocked */
    }
  }

  getCardSize() {
    return 1;
  }

  getGridOptions() {
    // Grows with the running timers shown under the tabs.
    return { columns: "full", rows: "auto" };
  }

  _render() {
    const { base, current } = navLocation();
    const nav = el("nav", { attrs: { role: "tablist" } });
    for (const item of NAV_ITEMS) {
      if (item.offers && !this._offers) continue;
      const active = item.path === (this._config.active || current);
      const tab = el("button", {
        cls: active ? "active" : "",
        attrs: { role: "tab", "aria-selected": String(active) },
      }, el("span", { cls: "icon", text: item.icon }), el("span", { text: this._t[item.key] }));
      tab.addEventListener("click", () => {
        if (active) return;
        navSwitching = true;
        navigateTo(`${base}/${item.path}`);
      });
      nav.append(tab);
    }
    const style = el("style", {
      text: TOKENS_CSS + `
      nav {
        display: flex; gap: 4px; padding: 4px; border-radius: calc(var(--fp-control-radius) + 4px);
        background: var(--fp-card); box-shadow: var(--ha-card-box-shadow, none);
        border: 1px solid var(--fp-border);
      }
      button {
        flex: 1; display: flex; align-items: center; justify-content: center; gap: 8px;
        font: inherit; font-weight: 500; cursor: pointer; border: none; border-radius: var(--fp-control-radius);
        padding: 10px 12px; background: transparent; color: var(--fp-ink);
      }
      button.active { background: var(--fp-accent); color: var(--fp-on-accent); }
      food-planning-timers { margin-top: 8px; }
      @media (max-width: 560px) {
        .icon { display: none; }
        nav { gap: 2px; }
        /* As wide as their text: four equal ones are too narrow for Erbjudanden. */
        button { flex: 1 1 auto; padding: 10px 4px; font-size: clamp(11px, 3.4vw, 13px); white-space: nowrap; }
      }
    `,
    });
    this._timers = document.createElement("food-planning-timers");
    this._timers.language = this._config.language || "sv";
    if (this._hass) this._timers.hass = this._hass;
    this.shadowRoot.replaceChildren(style, nav, this._timers);
  }
}
