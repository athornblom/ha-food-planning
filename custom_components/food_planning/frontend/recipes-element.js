/* Shared base of the recipe and kitchen cards. */
import { DOMAIN } from "./strings.js";

/** What the recipe and kitchen cards share: the recipes, and opening one. */
export class RecipesElement extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._recipes = null;
    this._categories = [];
    this._categoryDescriptions = {};
    this._kitchen = null;
    this._unsub = null;
    this._subscribing = false;
    this._failedAt = 0;
  }

  set hass(hass) {
    this._hass = hass;
    this._connect();
  }

  connectedCallback() {
    this._connect();
  }

  disconnectedCallback() {
    if (this._unsub) this._unsub();
    this._unsub = null;
  }

  _connect() {
    // set hass runs on every state change; after a failure (integration
    // not loaded) wait a while before trying again.
    if (!this._hass || !this.isConnected || this._unsub || this._subscribing) return;
    if (Date.now() - this._failedAt > 30000) this._subscribe();
  }

  async _subscribe() {
    this._subscribing = true;
    try {
      // Re-subscribed automatically by the websocket library on reconnect.
      this._unsub = await this._hass.connection.subscribeMessage(
        (msg) => {
          this._recipes = msg.recipes;
          this._kitchen = msg.kitchen || null;
          this._weeklyEnabled = Boolean(msg.weekly_enabled);
          this._offersEnabled = Boolean(msg.offers_enabled);
          this._categories = msg.categories || [];
          this._categoryDescriptions = msg.category_descriptions || {};
          this._changed();
          if (this._dialog) this._dialog.update(this._recipes, this._categories, this._offersEnabled);
        },
        { type: `${DOMAIN}/recipes/subscribe` }
      );
      if (!this.isConnected) this.disconnectedCallback();
    } catch (_err) {
      this._failedAt = Date.now();
      this._setStatus(this._t.notLoaded, true);
    } finally {
      this._subscribing = false;
    }
  }

  _setStatus(text, isError = false) {
    if (!this._status) return;
    this._status.textContent = text || "";
    this._status.classList.toggle("error", isError);
    this._status.toggleAttribute("hidden", !text);
  }

  /** "Have this already?", then what's still ticked goes on the list. */
  _shop(recipes) {
    const check = document.createElement("food-planning-shop-check");
    check.setup({ hass: this._hass, t: this._t, recipes, onAdded: (n) => this._setStatus(this._t.shopped(n)) });
    document.body.append(check);
  }

  _open(uid) {
    if (this._dialog) this._dialog.close();
    const dialog = document.createElement("food-planning-recipe-dialog");
    dialog.setup({
      hass: this._hass,
      t: this._t,
      uid,
      recipes: this._recipes || [],
      categories: this._categories,
      offers: this._offersEnabled,
      onClose: () => {
        if (this._dialog === dialog) this._dialog = null;
      },
    });
    this._dialog = dialog;
    document.body.append(dialog);
  }
}
