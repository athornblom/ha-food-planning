/* "Have this already?" before shopping. */
import { DOMAIN } from "./strings.js";
import { SHARED_CSS, el, errorMessage, lockScroll } from "./ui.js";

/** "Have this already?": everything the recipes need, ticked, to add to the list. */
export class FoodPlanningShopCheck extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._rows = null;
    this._chosen = new Set();
    this._onKey = (ev) => {
      if (ev.key === "Escape") this.remove();
    };
  }

  setup({ hass, t, recipes, onAdded }) {
    this._hass = hass;
    this._t = t;
    this._recipes = recipes;
    this._onAdded = onAdded;
  }

  connectedCallback() {
    this._unlock = lockScroll();
    document.addEventListener("keydown", this._onKey);
    this._render();
    this._load();
  }

  disconnectedCallback() {
    this._unlock?.();
    this._unlock = null;
    document.removeEventListener("keydown", this._onKey);
  }

  async _load() {
    try {
      const { rows } = await this._hass.callWS({ type: `${DOMAIN}/meals/rows`, recipes: this._recipes });
      this._chosen = new Set(rows.filter((r) => !r.staple && !r.on_list).map((r) => r.key));
      this._rows = rows;
    } catch (err) {
      this._error = errorMessage(err);
    }
    this._render();
  }

  async _toggleStaple(row) {
    const staple = !row.staple;
    try {
      await this._hass.callWS({ type: `${DOMAIN}/staples/set`, product: row.key, staple });
      row.staple = staple;
      if (staple) this._chosen.delete(row.key);
      else this._chosen.add(row.key);
      this._error = null;
    } catch (err) {
      this._error = errorMessage(err);
    }
    this._render();
  }

  async _add(button) {
    button.disabled = true;
    try {
      const result = await this._hass.callWS({
        type: `${DOMAIN}/meals/shop`,
        recipes: this._recipes,
        products: [...this._chosen],
      });
      this._onAdded(result?.added ?? 0);
      this.remove();
    } catch (err) {
      this._error = errorMessage(err);
      this._render();
    }
  }

  _row(row) {
    const t = this._t;
    const box = el("input", { attrs: { type: "checkbox" } });
    box.checked = this._chosen.has(row.key);
    box.addEventListener("change", () => {
      if (box.checked) this._chosen.add(row.key);
      else this._chosen.delete(row.key);
      this._updateAdd();
    });
    const sub = [row.on_list ? t.checkOnList : null, ...row.recipes].filter(Boolean).join(" · ");
    const label = el(
      "label",
      {},
      box,
      el("span", { cls: "what" }, el("span", { text: row.text }), el("span", { cls: "sub", text: sub }))
    );
    const li = el("li", {}, label);
    if (!row.optional) {
      const home = el("button", {
        cls: row.staple ? "home on" : "home",
        text: "🏠",
        attrs: { type: "button", title: t.checkStaple, "aria-label": t.checkStaple, "aria-pressed": String(row.staple) },
      });
      home.addEventListener("click", () => this._toggleStaple(row));
      li.append(home);
    }
    return li;
  }

  _updateAdd() {
    const n = this._chosen.size;
    this._addButton.textContent = this._t.checkAdd(n);
    // None ticked is fine: everything is at home.
    this._addButton.disabled = this._rows === null;
  }

  _render() {
    const t = this._t;
    const style = el("style", {
      text:
        SHARED_CSS +
        `
      .backdrop {
        position: fixed; inset: 0; z-index: 9999; background: rgba(0, 0, 0, 0.55);
        overscroll-behavior: contain;
        display: flex; align-items: flex-start; justify-content: center; padding: 24px 12px; box-sizing: border-box;
      }
      .panel {
        width: 100%; max-width: 560px; max-height: 100%; display: flex; flex-direction: column;
        background: var(--card-background-color, #fff); color: var(--primary-text-color);
        border-radius: var(--fp-radius); overflow: hidden;
      }
      header, footer { padding: 14px 18px; }
      footer { display: flex; gap: 8px; flex-wrap: wrap; border-top: 1px solid var(--divider-color); }
      footer .grow { flex: 1; }
      h2 { margin: 0; font-size: 20px; font-weight: 500; }
      .hint { margin: 4px 0 0; font-size: 13px; color: var(--secondary-text-color); }
      ul { list-style: none; margin: 0; padding: 0 18px; overflow-y: auto; overscroll-behavior: contain; }
      li { display: flex; align-items: center; gap: 8px; border-bottom: 1px solid var(--divider-color); }
      label { flex: 1; min-width: 0; display: flex; gap: 12px; align-items: center; padding: 8px 0; cursor: pointer; }
      label input { width: 22px; height: 22px; flex: none; accent-color: var(--primary-color); }
      .what { display: flex; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
      .sub { font-size: 12px; color: var(--secondary-text-color); }
      .home { background: transparent; padding: 0; width: 40px; height: 40px; opacity: 0.35; filter: grayscale(1); flex: none; }
      .home.on { opacity: 1; filter: none; }
      .status { margin: 0; padding: 0 18px 8px; }
    `,
    });
    this._addButton = el("button", { cls: "grow" });
    this._addButton.addEventListener("click", () => this._add(this._addButton));
    this._updateAdd();
    const cancel = el("button", { cls: "secondary", text: t.cancel });
    cancel.addEventListener("click", () => this.remove());
    const list = el("ul", {}, ...(this._rows || []).map((row) => this._row(row)));
    const panel = el(
      "div",
      { cls: "panel", attrs: { role: "dialog", "aria-modal": "true", "aria-label": t.checkTitle } },
      el("header", {}, el("h2", { text: t.checkTitle }), el("p", { cls: "hint", text: t.checkHint })),
      list,
      this._error ? el("p", { cls: "status error", text: this._error }) : null,
      el("footer", {}, this._addButton, cancel)
    );
    const backdrop = el("div", { cls: "backdrop" }, panel);
    backdrop.addEventListener("click", (ev) => {
      if (ev.target === backdrop) this.remove();
    });
    const scroll = this.shadowRoot.querySelector("ul")?.scrollTop || 0;
    this.shadowRoot.replaceChildren(style, backdrop);
    list.scrollTop = scroll;
  }
}
