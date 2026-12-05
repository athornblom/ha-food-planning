/* Every offer at the stores. */
import { formatKr, formatOfferDate, offerTag } from "./offer-tag.js";
import { DOMAIN, OFFERS_VIEW_STRINGS, OFFER_STRINGS } from "./strings.js";
import { CHIP_ROW_CSS, SHARED_CSS, el, errorMessage, findListEntity, safeUrl } from "./ui.js";

export const OFFERS_PAGE = 60;

/**
 * Browse all current offers: search, filter by store, discount first.
 *
 *   type: custom:food-planning-offers-card
 */
export class FoodPlanningOffersCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._search = "";
    this._store = null;
    this._onlyDiscount = false;
    this._onlyYours = false;
    this._limit = OFFERS_PAGE;
    this._unsub = null;
  }

  setConfig(config) {
    this._config = config || {};
    // embedded: inside a host dashboard (e.g. ha-dashboard's Mat tab), without its own frame.
    this.toggleAttribute("embedded", !!this._config.embedded);
    this._t = OFFERS_VIEW_STRINGS[this._config.language] || OFFERS_VIEW_STRINGS.sv;
    this._o = OFFER_STRINGS[this._config.language] || OFFER_STRINGS.sv;
    this._build();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._unsub && this.isConnected) this._subscribe();
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this._subscribe();
  }

  disconnectedCallback() {
    if (this._unsub) {
      this._unsub.then((fn) => fn()).catch(() => {});
      this._unsub = null;
    }
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: "full", min_rows: 4 };
  }

  _subscribe() {
    this._unsub = this._hass.connection.subscribeMessage(
      (msg) => {
        this._data = msg;
        this._renderList();
      },
      { type: `${DOMAIN}/offers/subscribe` }
    );
    this._unsub.catch((err) => this._setStatus(errorMessage(err), true));
  }

  _setStatus(text, isError = false) {
    this._status.textContent = text || "";
    this._status.classList.toggle("error", isError);
    this._status.toggleAttribute("hidden", !text);
  }

  _build() {
    const t = this._t;
    const style = el("style", {
      text:
        SHARED_CSS +
        CHIP_ROW_CSS +
        `
      ha-card { padding: 16px; }
      h1 { margin: 0; font-size: 20px; font-weight: 500; }
      .summary { margin: 4px 0 12px; font-size: 13px; color: var(--fp-ink2); }
      .chips { margin-top: 10px; }
      .chip {
        padding: 6px 12px; font-size: 13px; background: transparent;
        color: var(--fp-ink); border: 1px solid var(--fp-border);
      }
      .chip.active { background: var(--fp-accent); color: var(--fp-on-accent); border-color: transparent; }
      .chip.discount.active { background: #ffd21f; color: #2a2100; }
      .grid { display: grid; gap: 10px; margin-top: 14px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
      .offer {
        display: grid; grid-template-columns: 72px minmax(0, 1fr); gap: 12px; padding: 10px;
        border-radius: var(--fp-radius); background: var(--fp-surface); border: 1px solid var(--fp-surface-border); align-items: start;
      }
      .offer img, .offer .placeholder {
        width: 72px; height: 72px; object-fit: contain; border-radius: 8px; background: #fff; font-size: 28px;
      }
      .offer .body { min-width: 0; display: grid; gap: 3px; }
      .offer .head { font-weight: 500; line-height: 1.25; overflow-wrap: anywhere; }
      .offer .desc { font-size: 12px; color: var(--fp-ink2); line-height: 1.35;
        display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
      .offer .price { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 2px; }
      .offer .ord { font-size: 12px; color: var(--fp-ink2); }
      .offer .where { font-size: 12px; color: var(--fp-ink2); }
      .offer .why { font-size: 13px; font-weight: 500; color: var(--fp-accent); overflow-wrap: anywhere; }
      .offer .row { display: flex; align-items: center; gap: 6px; justify-content: space-between; }
      .offer .add {
        width: 30px; height: 30px; padding: 0; border-radius: 50%; flex: none;
        background: transparent; color: var(--fp-accent); border: 1px solid var(--fp-border); font-size: 18px;
      }
      .more { margin-top: 12px; }
      .empty { margin: 16px 0 0; color: var(--fp-ink2); }
    `,
    });
    this._summary = el("p", { cls: "summary", text: t.loading });
    this._searchInput = el("input", { attrs: { type: "search", placeholder: t.search } });
    this._searchInput.addEventListener("input", () => {
      this._search = this._searchInput.value.trim().toLowerCase();
      this._limit = OFFERS_PAGE;
      this._renderList();
    });
    this._chips = el("div", { cls: "chips chip-row" });
    this._status = el("p", { cls: "status", attrs: { hidden: "" } });
    this._grid = el("div", { cls: "grid" });
    this._more = el("button", { cls: "secondary more", attrs: { hidden: "" } });
    this._more.addEventListener("click", () => {
      this._limit += OFFERS_PAGE;
      this._renderList();
    });
    this._empty = el("p", { cls: "empty", attrs: { hidden: "" } });
    const card = el(
      "ha-card",
      {},
      this._config.title === false ? null : el("h1", { text: this._config.title || t.title }),
      this._summary,
      this._searchInput,
      this._chips,
      this._status,
      this._grid,
      this._more,
      this._empty
    );
    this.shadowRoot.replaceChildren(style, card);
  }

  _renderChips(stores) {
    const t = this._t;
    const chip = (label, active, onClick, cls = "") => {
      const node = el("button", { cls: `chip ${cls}`, text: label });
      node.classList.toggle("active", active);
      node.addEventListener("click", () => {
        onClick();
        this._limit = OFFERS_PAGE;
        this._renderList();
      });
      return node;
    };
    // Swiped sideways: what to show first, then where.
    this._chips.replaceChildren(
      chip(`🏷 ${t.onlyDiscount}`, this._onlyDiscount, () => (this._onlyDiscount = !this._onlyDiscount), "discount"),
      chip(t.inRecipes, this._onlyYours, () => (this._onlyYours = !this._onlyYours)),
      chip(t.allStores, this._store === null, () => (this._store = null)),
      ...stores.map((s) => chip(s.title, this._store === s.id, () => (this._store = s.id)))
    );
  }

  _renderList() {
    const t = this._t;
    const data = this._data;
    if (!data) return;
    if (!data.enabled) {
      this._summary.textContent = "";
      this._chips.replaceChildren();
      this._grid.replaceChildren();
      this._more.toggleAttribute("hidden", true);
      this._empty.textContent = t.off;
      this._empty.toggleAttribute("hidden", false);
      return;
    }
    const stores = data.stores || [];
    if (this._store && !stores.some((s) => s.id === this._store)) this._store = null;
    const until = stores.map((s) => s.valid_until).filter(Boolean).sort()[0];
    this._summary.textContent = t.summary(data.offers.length, stores.length, until ? formatOfferDate(until, this._o.lang) : "");
    this._renderChips(stores);
    const minDiscount = data.min_discount ?? 10;
    // On the list, then for the dinners, then the rest by discount.
    const rank = (o) => (o.on_list ? 2 : o.for?.length ? 1 : 0);
    const shown = data.offers
      .filter((o) => {
        if (this._store && o.store_id !== this._store) return false;
        if (this._onlyDiscount && !(o.discount_percent >= minDiscount)) return false;
        if (this._onlyYours && !o.in_recipes) return false;
        if (!this._search) return true;
        return `${o.heading} ${o.description} ${(o.products || []).join(" ")}`.toLowerCase().includes(this._search);
      })
      .sort(
        (a, b) =>
          rank(b) - rank(a) ||
          (b.discount_percent || 0) - (a.discount_percent || 0) ||
          a.unit_price - b.unit_price
      );
    this._grid.replaceChildren(...shown.slice(0, this._limit).map((o) => this._offer(o, minDiscount)));
    const left = shown.length - this._limit;
    this._more.textContent = t.showMore(left);
    this._more.toggleAttribute("hidden", left <= 0);
    this._empty.textContent = shown.length ? "" : t.none;
    this._empty.toggleAttribute("hidden", Boolean(shown.length));
  }

  _offer(o, minDiscount) {
    const t = this._t;
    const offer = { ...o, deal: o.discount_percent >= minDiscount };
    const src = safeUrl(o.image);
    const image = src
      ? el("img", { attrs: { src, alt: "", loading: "lazy", referrerpolicy: "no-referrer" } })
      : el("div", { cls: "placeholder", text: "🏷" });
    if (src) image.addEventListener("error", () => image.replaceWith(el("div", { cls: "placeholder", text: "🏷" })), { once: true });
    const price = el("div", { cls: "price" }, offerTag(offer, this._o));
    if (o.discount_source === "stated" && o.ordinary_price) {
      price.append(el("span", { cls: "ord", text: `${this._o.ordinary.toLowerCase()} ${formatKr(o.ordinary_price)}` }));
    } else if (o.discount_source === "lowest_30d" && o.ordinary_price) {
      price.append(el("span", { cls: "ord", text: `${this._o.lowest.toLowerCase()} ${formatKr(o.ordinary_price)}` }));
    }
    const extras = [o.quantity, o.comparison, o.max_per_household ? this._o.max(o.max_per_household) : null].filter(Boolean);
    const where = `${o.store} · ${this._o.until.toLowerCase()} ${formatOfferDate(o.valid_until, this._o.lang)}`;
    const add = el("button", { cls: "add", text: "+", attrs: { title: t.addToList, "aria-label": t.addToList } });
    add.addEventListener("click", async () => {
      add.disabled = true;
      const name = (o.products || [])[0] || o.heading.charAt(0) + o.heading.slice(1).toLowerCase();
      const item = name.charAt(0).toUpperCase() + name.slice(1);
      try {
        await this._hass.callWS({
          type: "call_service",
          domain: "todo",
          service: "add_item",
          service_data: { item },
          target: { entity_id: findListEntity(this._hass, "shopping_list", "todo.food_planning_shopping_list") },
        });
        this._setStatus(t.added(item));
      } catch (err) {
        this._setStatus(errorMessage(err), true);
        add.disabled = false;
      }
    });
    const why = o.on_list ? t.onList : o.for?.length ? t.forDinner(o.for) : "";
    const body = el(
      "div",
      { cls: "body" },
      el("div", { cls: "row" }, el("span", { cls: "head", text: o.heading }), o.on_list ? null : add),
      o.description ? el("div", { cls: "desc", text: o.description }) : null,
      price,
      extras.length ? el("div", { cls: "where", text: extras.join(" · ") }) : null,
      el("div", { cls: "where", text: where }),
      why ? el("div", { cls: "why", text: why }) : null
    );
    return el("div", { cls: "offer" }, image, body);
  }
}
