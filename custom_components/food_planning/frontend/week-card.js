/* The week's dinners. */
import { offerTag } from "./offer-tag.js";
import { RecipesElement } from "./recipes-element.js";
import { DOMAIN, OFFER_STRINGS, STRINGS } from "./strings.js";
import { QUICK_MINUTES, SHARED_CSS, el, errorMessage, formatMinutes, recipeImage } from "./ui.js";

/** Veckans middagar: what to cook this week, and shopping for it. */
export class FoodPlanningWeekCard extends RecipesElement {
  setConfig(config) {
    this._config = config || {};
    this._t = STRINGS[this._config.language] || STRINGS.sv;
    this._o = OFFER_STRINGS[this._config.language] || OFFER_STRINGS.sv;
    const style = el("style", { text: SHARED_CSS + WEEK_CSS });
    this._status = el("p", { cls: "status", attrs: { hidden: "" } });
    this._weekBox = el("div", { cls: "week" });
    this.shadowRoot.replaceChildren(style, el("ha-card", {}, this._weekBox, this._status));
    this._renderWeek();
  }

  getCardSize() {
    return 5;
  }

  getGridOptions() {
    return { columns: "full" };
  }

  _changed() {
    this._renderWeek();
  }

  async _weekAction(action, uid, button) {
    if (button) button.disabled = true;
    if (action === "plan") this._setStatus(this._t.weekPlanning);
    try {
      const result = await this._hass.callWS({ type: `${DOMAIN}/week/update`, action, ...(uid ? { uid } : {}) });
      if (action === "plan") this._setStatus(result?.added ? this._t.weekPlanned(result.added) : this._t.weekNoMore);
      if (button) button.disabled = false;
    } catch (err) {
      this._setStatus(errorMessage(err), true);
      if (button) button.disabled = false;
    }
  }

  /** "Have this already?", then what's still ticked goes on the list. */
  _checkAndShop() {
    const check = document.createElement("food-planning-shop-check");
    check.setup({ hass: this._hass, t: this._t, onAdded: (n) => this._setStatus(this._t.weekShopped(n)) });
    document.body.append(check);
  }

  _renderWeek() {
    if (!this._weekBox) return;
    const t = this._t;
    if (this._recipes === null) return;
    if (!this._weeklyEnabled) {
      this._weekBox.replaceChildren(el("div", { cls: "wempty", text: t.weekOff }));
      return;
    }
    const week = this._week;
    const dinners = week?.dinners || [];
    const header = el("header", {}, el("h2", { text: t.weekTitle }));
    if (!dinners.length) {
      const plan = el("button", { cls: "secondary", text: t.weekPlan });
      plan.addEventListener("click", () => this._weekAction("plan", null, plan));
      this._weekBox.replaceChildren(header, el("div", { cls: "wempty" }, el("span", { text: t.weekEmpty }), plan));
      return;
    }
    const cooked = dinners.filter((d) => d.cooked).length;
    header.append(el("span", { cls: "progress", text: t.weekProgress(cooked, dinners.length, (week.week || "").split("-W")[1] || "") }));
    const byUid = new Map((this._recipes || []).map((r) => [r.uid, r]));
    const rows = dinners.map((dinner) => this._weekRow(dinner, byUid.get(dinner.recipe_uid)));
    const shop = el("button", { cls: "grow", text: t.weekShop });
    shop.disabled = !dinners.some((d) => !d.cooked && !d.idea);
    shop.addEventListener("click", () => this._checkAndShop());
    const again = el("button", { cls: "secondary", text: t.weekNew });
    again.addEventListener("click", () => this._weekAction("plan", null, again));
    this._weekBox.replaceChildren(header, ...rows, el("footer", {}, shop, again));
  }

  _weekRow(dinner, recipe) {
    const t = this._t;
    const thumb = recipe ? recipeImage(recipe, "thumb") : el("div", { cls: "thumb placeholder", text: "💡" });
    const info = el("div", { cls: "open" });
    if (dinner.idea) info.append(el("div", { cls: "from", text: t.weekIdea }));
    else if (dinner.rolled_over && !dinner.cooked) info.append(el("div", { cls: "from", text: t.weekRolled }));
    info.append(el("div", { cls: "title", text: dinner.title }));
    const meta = el("div", { cls: "dmeta" });
    if (dinner.cooked) meta.append(el("span", { cls: "ok", text: t.weekCooked }));
    else if (recipe) {
      if (dinner.total_minutes) {
        meta.append(el("span", { text: `${dinner.total_minutes <= QUICK_MINUTES ? "⚡" : "⏱"} ${formatMinutes(dinner.total_minutes)}` }));
      }
      const deal = (dinner.deals || [])[0];
      if (deal) {
        const name = deal.product.charAt(0).toUpperCase() + deal.product.slice(1);
        const tag = offerTag({ ...deal, deal: true }, this._o, { label: name });
        tag.tabIndex = -1;
        tag.style.pointerEvents = "none";
        meta.append(tag);
      }
      if (dinner.added) meta.append(el("span", { text: t.weekAdded }));
    }
    info.append(meta);
    if (dinner.reason && !dinner.cooked) info.append(el("div", { cls: "reason", text: dinner.reason }));
    if (recipe) {
      info.setAttribute("role", "button");
      info.tabIndex = 0;
      info.addEventListener("click", () => this._open(recipe.uid));
      info.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") this._open(recipe.uid);
      });
    }
    const acts = el("div", { cls: "acts" });
    const key = dinner.recipe_uid || dinner.title;
    const act = (icon, label, action, on = false) => {
      const button = el("button", { text: icon, attrs: { type: "button", title: label, "aria-label": label } });
      button.classList.toggle("on", on);
      button.addEventListener("click", () => this._weekAction(action, key, button));
      acts.append(button);
    };
    if (!dinner.cooked) {
      if (recipe) act("📌", dinner.pinned ? t.weekUnpin : t.weekPin, dinner.pinned ? "unpin" : "pin", dinner.pinned);
      if (!dinner.pinned && !dinner.added) act("↻", t.weekSwap, "swap");
      act("✕", t.weekRemove, "remove");
    }
    return el("div", { cls: `dish${dinner.cooked ? " done" : ""}` }, thumb, info, acts);
  }
}

const WEEK_CSS = `
      .status { padding: 0 16px 14px; }
      .status[hidden] { display: none; }
      .week { margin-top: 16px; border: 1px solid var(--divider-color); border-radius: var(--fp-radius); overflow: hidden; }
      .week:empty { display: none; }
      .week header { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; padding: 12px 14px 6px; }
      .week h2 { margin: 0; font-size: 16px; font-weight: 500; }
      .week .progress { font-size: 12px; color: var(--secondary-text-color); white-space: nowrap; }
      .week .dish {
        display: grid; grid-template-columns: 48px minmax(0, 1fr) auto; gap: 12px; align-items: center;
        padding: 8px 14px; border-top: 1px solid var(--divider-color);
      }
      .week .thumb { width: 48px; height: 48px; border-radius: 8px; object-fit: cover; font-size: 22px; }
      .week .open { cursor: pointer; display: block; min-width: 0; }
      .week .open:focus-visible { outline: 2px solid var(--primary-color); border-radius: 4px; }
      .week .from { font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--primary-color); }
      .week .title { font-weight: 500; line-height: 1.25; }
      .week .dmeta { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: center; margin-top: 3px; font-size: 12px; color: var(--secondary-text-color); }
      .week .reason { font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; }
      .week .ok { color: var(--success-color, #43a047); }
      .week .warn { color: var(--warning-color, #ffa600); }
      .week .done .title { text-decoration: line-through; color: var(--secondary-text-color); }
      .week .done .thumb { opacity: 0.45; }
      .week .acts { display: flex; gap: 2px; }
      .week .acts button {
        width: 34px; height: 34px; padding: 0; border-radius: 50%; font-size: 15px;
        background: transparent; color: var(--secondary-text-color);
      }
      .week .acts button:hover { background: var(--secondary-background-color); }
      .week .acts button.on { color: var(--primary-color); }
      .week footer { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 14px 14px; border-top: 1px solid var(--divider-color); }
      .week footer .grow { flex: 1 1 auto; }
      .week .wempty { padding: 4px 14px 14px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; color: var(--secondary-text-color); }
`;
