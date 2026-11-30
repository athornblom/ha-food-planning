/* What's bought, what's on the list, and suggestions. */
import { offerTag } from "./offer-tag.js";
import { RecipesElement } from "./recipes-element.js";
import { DOMAIN, OFFER_STRINGS, STRINGS } from "./strings.js";
import { QUICK_MINUTES, SHARED_CSS, el, errorMessage, formatMinutes, recipeImage } from "./ui.js";

/** Inhandlat, På listan and Förslag: from what to eat to having cooked it. */
export class FoodPlanningKitchenCard extends RecipesElement {
  constructor() {
    super();
    this._chosen = new Set();
  }

  setConfig(config) {
    this._config = config || {};
    this._t = STRINGS[this._config.language] || STRINGS.sv;
    this._o = OFFER_STRINGS[this._config.language] || OFFER_STRINGS.sv;
    this._status = el("p", { cls: "status", attrs: { hidden: "" } });
    this._box = el("div");
    this._card = el("ha-card", {}, this._box, this._status);
    this.shadowRoot.replaceChildren(el("style", { text: SHARED_CSS + CSS }), this._card);
    this._changed();
  }

  getCardSize() {
    return 5;
  }

  getGridOptions() {
    return { columns: "full" };
  }

  _changed() {
    if (this._recipes === null) return;
    const t = this._t;
    const { ready = [], on_list: onList = [], suggestions = [] } = this._kitchen || {};
    this._byUid = new Map(this._recipes.map((r) => [r.uid, r]));
    const suggested = new Set(suggestions.map((s) => s.recipe_uid));
    for (const uid of this._chosen) if (!suggested.has(uid)) this._chosen.delete(uid);
    const sections = [];
    if (ready.length) {
      sections.push(this._section(t.ready, t.readyHint, ready.map((meal) => this._readyRow(meal))));
    }
    if (onList.length) {
      sections.push(this._section(t.onListTitle, "", onList.map((meal) => this._onListRow(meal))));
    }
    if (this._weeklyEnabled) sections.push(this._suggestions(suggestions));
    this._box.replaceChildren(...sections);
    // Nothing to show, e.g. suggestions are off.
    this._card.toggleAttribute("hidden", !sections.length);
  }

  _section(title, hint, rows, footer = null) {
    return el(
      "section",
      {},
      el("header", {}, el("h2", { text: title }), hint ? el("span", { cls: "hint", text: hint }) : null),
      ...rows,
      footer
    );
  }

  _row(item, details, buttons, lead = null) {
    const recipe = this._byUid.get(item.recipe_uid);
    const meta = el("div", { cls: "meta" });
    if (item.total_minutes) {
      meta.append(el("span", { text: `${item.total_minutes <= QUICK_MINUTES ? "⚡" : "⏱"} ${formatMinutes(item.total_minutes)}` }));
    }
    meta.append(...details);
    const open = el(
      "div",
      { cls: "open", attrs: { role: "button", tabindex: "0" } },
      el("div", { cls: "title", text: item.title }),
      meta
    );
    open.addEventListener("click", () => this._open(item.recipe_uid));
    open.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") this._open(item.recipe_uid);
    });
    const thumb = recipe ? recipeImage(recipe, "thumb") : el("div", { cls: "thumb placeholder", text: "🍽" });
    return el("div", { cls: "row" }, lead, thumb, open, el("div", { cls: "acts" }, ...buttons));
  }

  _button(text, label, message, cls = "icon") {
    const button = el("button", { cls, text, attrs: { type: "button", title: label, "aria-label": label } });
    button.addEventListener("click", () => this._call(message, button));
    return button;
  }

  async _call(message, button) {
    if (button) button.disabled = true;
    try {
      const result = await this._hass.callWS(message);
      this._setStatus("");
      return result;
    } catch (err) {
      this._setStatus(errorMessage(err), true);
      return null;
    } finally {
      if (button) button.disabled = false;
    }
  }

  _readyRow(meal) {
    const t = this._t;
    const uid = meal.recipe_uid;
    return this._row(meal, [], [
      this._button(`✓ ${t.cooked}`, t.cooked, { type: `${DOMAIN}/recipes/cooked`, uid }, "secondary"),
      this._button("✕", t.removeReady, { type: `${DOMAIN}/meals/remove`, uid }),
    ]);
  }

  _onListRow(meal) {
    const t = this._t;
    return this._row(
      meal,
      [el("span", { text: t.bought(meal.bought, meal.count) })],
      [this._button("✕", t.removeOnList, { type: `${DOMAIN}/meals/remove`, uid: meal.recipe_uid })]
    );
  }

  _suggestions(suggestions) {
    const t = this._t;
    const shop = el("button", { cls: "grow" });
    const update = () => {
      shop.textContent = t.shopChosen(this._chosen.size);
      shop.disabled = !this._chosen.size;
    };
    update();
    shop.addEventListener("click", () => this._shop([...this._chosen]));
    const again = el("button", { cls: "secondary", text: t.newSuggestions, attrs: { type: "button" } });
    again.addEventListener("click", async () => {
      this._setStatus(t.planning);
      const result = await this._call({ type: `${DOMAIN}/suggestions/update`, action: "plan" }, again);
      if (result && !result.added) this._setStatus(t.noSuggestions);
    });
    const rows = suggestions.map((item) => {
      const uid = item.recipe_uid;
      const box = el("input", { attrs: { type: "checkbox", "aria-label": item.title } });
      box.checked = this._chosen.has(uid);
      box.addEventListener("change", () => {
        if (box.checked) this._chosen.add(uid);
        else this._chosen.delete(uid);
        update();
      });
      const details = [];
      const deal = (item.deals || [])[0];
      if (deal) {
        const name = deal.product.charAt(0).toUpperCase() + deal.product.slice(1);
        const tag = offerTag({ ...deal, deal: true }, this._o, { label: name });
        tag.tabIndex = -1;
        tag.style.pointerEvents = "none";
        details.push(tag);
      } else if (item.reason) {
        details.push(el("span", { text: item.reason }));
      }
      const change = (action) => ({ type: `${DOMAIN}/suggestions/update`, action, uid });
      return this._row(
        item,
        details,
        [this._button("↻", t.swap, change("swap")), this._button("✕", t.removeSuggestion, change("remove"))],
        box
      );
    });
    const footer = el("footer", {}, suggestions.length ? shop : null, again);
    const hint = suggestions.length ? t.suggestionsHint : "";
    return this._section(t.suggestions, hint, rows, footer);
  }
}

const CSS = `
      ha-card[hidden] { display: none; }
      section + section { border-top: 1px solid var(--divider-color); }
      header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 0 12px; padding: 14px 16px 6px; }
      h2 { margin: 0; font-size: 18px; font-weight: 500; }
      .hint { font-size: 13px; color: var(--secondary-text-color); }
      .row { display: flex; gap: 12px; align-items: center; padding: 8px 16px; }
      .row > input { width: 22px; height: 22px; flex: none; margin: 0; accent-color: var(--primary-color); }
      .thumb { width: 48px; height: 48px; flex: none; border-radius: 8px; object-fit: cover; font-size: 22px; }
      .open { flex: 1; min-width: 0; cursor: pointer; }
      .open:focus-visible { outline: 2px solid var(--primary-color); border-radius: 4px; }
      .title { font-weight: 500; line-height: 1.25; overflow-wrap: anywhere; }
      .meta { display: flex; flex-wrap: wrap; gap: 2px 8px; align-items: center; margin-top: 2px; font-size: 12px; color: var(--secondary-text-color); }
      .acts { display: flex; gap: 2px; align-items: center; flex: none; }
      .acts .secondary { padding: 6px 12px; font-size: 13px; white-space: nowrap; }
      .icon { width: 36px; height: 36px; padding: 0; border-radius: 50%; font-size: 15px; background: transparent; color: var(--secondary-text-color); }
      .icon:hover { background: var(--secondary-background-color); }
      footer { display: flex; flex-wrap: wrap; gap: 8px; padding: 8px 16px 14px; }
      footer .grow { flex: 1 1 auto; }
      .status { padding: 0 16px 14px; margin: 0; }
      .status[hidden] { display: none; }
`;
