/* The shopping list. */
import { formatKr, offerDetails, offerTag } from "./offer-tag.js";
import { NAV_ITEMS, goToView, navLocation } from "./nav.js";
import { DOMAIN, LIST_STRINGS, OFFER_STRINGS } from "./strings.js";
import { SHARED_CSS, el, errorMessage, findListEntity, nameKey } from "./ui.js";

/**
 * The shopping list, on top of the integration's to-do
 * entity. Uses Home Assistant's to-do API, so it stays in sync with Assist,
 * the companion app and the merging.
 *
 *   type: custom:food-planning-list-card
 *   list: shopping
 */
export class FoodPlanningListCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._items = null;
    this._editing = null;
    this._showDone = false;
    this._unsub = null;
    this._subscribedTo = null;
    this._offers = null;
    this._offersUnsub = null;
    this._openOffer = null;
  }

  setConfig(config) {
    if (config?.list !== "shopping") {
      throw new Error("list must be 'shopping'");
    }
    this._config = config;
    // embedded: inside a host dashboard (e.g. ha-dashboard's Mat tab), without its own frame.
    this.toggleAttribute("embedded", !!config.embedded);
    const strings = LIST_STRINGS[config.language] || LIST_STRINGS.sv;
    this._t = { ...strings, ...strings[config.list] };
    this._o = OFFER_STRINGS[config.language] || OFFER_STRINGS.sv;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const entity =
      this._config.entity ||
      findListEntity(hass, "shopping_list", "todo.food_planning_shopping_list");
    if (entity !== this._entity) {
      this._entity = entity;
      this._subscribe();
    }
  }

  connectedCallback() {
    if (this._hass && !this._unsub) this._subscribe();
  }

  disconnectedCallback() {
    this._unsubscribe();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: "full", min_rows: 4 };
  }

  _unsubscribe() {
    for (const key of ["_unsub", "_offersUnsub"]) {
      const unsub = this[key];
      this[key] = null;
      if (unsub) unsub.then((fn) => fn()).catch(() => {});
    }
  }

  _subscribe() {
    if (!this._hass || !this._entity || !this.isConnected) return;
    this._unsubscribe();
    this._unsub = this._hass.connection.subscribeMessage(
      (msg) => {
        this._items = msg.items || [];
        // Shown until something is added again.
        if (this._items.some((i) => i.status !== "completed")) this._doneLink = null;
        this._render();
      },
      { type: "todo/item/subscribe", entity_id: this._entity }
    );
    this._unsub.catch((err) => this._setStatus(errorMessage(err), true));
    // Offers are optional: an older integration or offers turned off
    // just means no tags.
    this._offersUnsub = this._hass.connection.subscribeMessage(
      (msg) => {
        this._offers = msg.enabled ? msg : null;
        this._merging = msg.merging !== false;
        this._render();
      },
      { type: `${DOMAIN}/offers/items/subscribe` }
    );
    this._offersUnsub.catch(() => {});
  }

  async _call(service, data) {
    try {
      return await this._hass.callWS({
        type: "call_service",
        domain: "todo",
        service,
        service_data: data,
        target: { entity_id: this._entity },
      });
    } catch (err) {
      this._setStatus(errorMessage(err), true);
      return null;
    }
  }

  /** Done shopping: what's ticked off goes, and says what's bought now. */
  async _finish(button) {
    const t = this._t;
    button.disabled = true;
    try {
      const { ready } = await this._hass.callWS({ type: `${DOMAIN}/shopping/finish` });
      // A link to Middagar, when this card is on the generated dashboard or embedded in a host dashboard.
      const { current } = navLocation();
      const link = (this._config.embedded || NAV_ITEMS.some((i) => i.path === current)) && ready.length;
      const go = link ? el("button", { cls: "secondary", text: t.toDinners }) : null;
      go?.addEventListener("click", () => goToView(this, "middagar"));
      this._doneLink = el("div", { cls: "done-link" }, el("span", { text: t.finished(ready.length) }), go);
      this._setStatus("");
      this._render();
    } catch (err) {
      this._setStatus(errorMessage(err), true);
      button.disabled = false;
    }
  }

  _setStatus(text, isError = false) {
    this._statusText = text ? { text, isError } : null;
    if (!this._status) return;
    this._status.textContent = text || "";
    this._status.classList.toggle("error", isError);
    this._status.toggleAttribute("hidden", !text);
  }

  _render() {
    if (!this._config) return;
    const t = this._t;
    const items = this._items || [];
    const open = items.filter((i) => i.status !== "completed");
    const done = items.filter((i) => i.status === "completed");

    const style = el("style", {
      text:
        SHARED_CSS +
        `
      ha-card { padding: 16px; }
      h1 { margin: 0 0 12px; font-size: 20px; font-weight: 500; }
      form.add { display: flex; gap: 8px; }
      form.add input { flex: 1; }
      .toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
      h2 {
        display: flex; align-items: center; justify-content: space-between;
        margin: 20px 0 4px; font-size: 13px; letter-spacing: 0.08em; text-transform: uppercase;
        color: var(--fp-ink2); font-weight: 600;
      }
      h2 button { padding: 2px 10px; font-size: 12px; text-transform: none; letter-spacing: 0; }
      ul { list-style: none; margin: 0; padding: 0; }
      li {
        display: flex; align-items: center; gap: 10px; padding: 6px 0;
        border-bottom: 1px solid var(--fp-border);
      }
      li input[type=checkbox] { width: 20px; height: 20px; flex: none; accent-color: var(--fp-accent); cursor: pointer; }
      .text { flex: 1; min-width: 0; cursor: text; }
      .summary { line-height: 1.35; overflow-wrap: anywhere; }
      .done .summary { text-decoration: line-through; color: var(--fp-ink2); }
      .desc { font-size: 12px; color: var(--fp-ink2); margin-top: 2px; }
      .icon-button {
        flex: none; width: 32px; height: 32px; padding: 0; border-radius: 50%;
        background: transparent; color: var(--fp-ink2); font-size: 15px;
      }
      .icon-button:hover { background: var(--fp-raised); color: var(--fp-danger); }
      li.editing { flex-wrap: wrap; }
      li.editing input[type=text] { flex: 1 1 200px; }
      .empty { color: var(--fp-ink2); margin: 16px 0 4px; }
      .note { font-size: 12px; color: var(--fp-ink2); margin: 12px 0 0; }
      li.has-offer { flex-wrap: wrap; }
      li .offer-pop { flex-basis: 100%; margin-left: 30px; }
      .all-done { margin: 16px 0 0; font-size: 16px; font-weight: 500; }
      .finish { display: block; width: 100%; margin-top: 12px; padding: 12px 16px; font-weight: 500; }
      .done-link { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: center; margin-top: 12px; }
      .done-link button { padding: 6px 12px; }
      .savings { font-size: 12px; color: var(--fp-ink2); margin: 8px 0 0; }
    `,
    });

    const addInput = el("input", { attrs: { type: "text", placeholder: t.add } });
    const addForm = el("form", { cls: "add" }, addInput, el("button", { text: "+", attrs: { type: "submit", "aria-label": t.add } }));
    addForm.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const value = addInput.value.trim();
      if (!value) return;
      addInput.value = "";
      await this._call("add_item", { item: value });
      this.shadowRoot.querySelector("form.add input")?.focus();
    });

    this._status = el("p", { cls: "status", attrs: { hidden: "" } });

    const content = [];
    if (this._items !== null && !items.length) content.push(el("p", { cls: "empty", text: t.empty }));
    if (open.length) {
      content.push(el("h2", {}, el("span", { text: `${t.open} (${open.length})` })));
      content.push(el("ul", {}, ...open.map((item) => this._row(item))));
      if (this._offers) {
        const seen = new Set();
        let saving = 0;
        for (const item of open) {
          const found = this._offers.items?.[nameKey(item.summary)];
          const key = found && `${found[0].store}|${found[0].heading}`;
          if (found && !seen.has(key)) {
            seen.add(key);
            saving += found[0].saving || 0;
          }
        }
        if (saving > 0) content.push(el("p", { cls: "savings", text: this._o.listSavings(formatKr(saving)) }));
      }
    }
    if (done.length) {
      const toggle = el("button", { cls: "secondary", text: this._showDone ? t.hideDone : t.showDone(done.length) });
      toggle.addEventListener("click", () => {
        this._showDone = !this._showDone;
        this._render();
      });
      content.push(el("h2", {}, el("span", { text: `${t.done} (${done.length})` }), toggle));
      if (this._showDone) content.push(el("ul", {}, ...done.map((item) => this._row(item))));
      // Where you end up after ticking everything off.
      if (!open.length) content.push(el("p", { cls: "all-done", text: t.allDone }));
      const finish = el("button", { cls: "finish", text: t.finish(done.length) });
      finish.addEventListener("click", () => this._finish(finish));
      content.push(finish);
    }

    const card = el(
      "ha-card",
      {},
      this._config.title === false ? null : el("h1", { text: this._config.title || t.title }),
      addForm,
      this._doneLink,
      this._status,
      ...content,
      this._merging === false ? null : el("p", { cls: "note", text: t.merging })
    );
    // Updates arrive while typing (another device, a merge); keep the text.
    const focused = this.shadowRoot.activeElement;
    const keepAdd = focused && focused.closest && focused.closest("form.add") ? this.shadowRoot.querySelector("form.add input")?.value : null;
    const oldEdit = this.shadowRoot.querySelector("li.editing input[type=text]");
    const keepEdit = oldEdit && oldEdit.dataset.uid === this._editing ? oldEdit.value : null;
    this.shadowRoot.replaceChildren(style, card);
    if (keepAdd !== null && keepAdd !== undefined) {
      addInput.value = keepAdd;
      addInput.focus();
    }
    if (this._statusText) this._setStatus(this._statusText.text, this._statusText.isError);
    const editInput = this.shadowRoot.querySelector("li.editing input[type=text]");
    if (editInput) {
      if (keepEdit !== null) editInput.value = keepEdit;
      editInput.focus();
    } else if (this._editing && this._items && !this._items.some((i) => i.uid === this._editing)) {
      this._editing = null; // removed elsewhere
    }
  }

  _row(item) {
    const t = this._t;
    const isDone = item.status === "completed";
    if (this._editing === item.uid) {
      const input = el("input", { attrs: { type: "text", "data-uid": item.uid } });
      input.value = item.summary;
      const save = el("button", { text: t.save, attrs: { type: "submit" } });
      const cancel = el("button", { cls: "secondary", text: t.cancel, attrs: { type: "button" } });
      const form = el("form", { cls: "edit-form" }, input, save, cancel);
      const li = el("li", { cls: "editing" }, form);
      form.style.cssText = "display:flex;gap:8px;flex:1;flex-wrap:wrap";
      const stop = () => {
        this._editing = null;
        this._render();
      };
      cancel.addEventListener("click", stop);
      input.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") stop();
      });
      form.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const value = input.value.trim();
        this._editing = null;
        if (value && value !== item.summary) await this._call("update_item", { item: item.uid, rename: value });
        this._render();
      });
      return li;
    }

    const check = el("input", { attrs: { type: "checkbox", "aria-label": item.summary } });
    check.checked = isDone;
    check.addEventListener("change", () =>
      this._call("update_item", { item: item.uid, status: check.checked ? "completed" : "needs_action" })
    );
    const text = el(
      "div",
      { cls: "text", attrs: { title: t.edit } },
      el("div", { cls: "summary", text: item.summary }),
      item.description ? el("div", { cls: "desc", text: item.description }) : null
    );
    text.addEventListener("click", () => {
      this._editing = item.uid;
      this._render();
    });
    const remove = el("button", { cls: "icon-button", text: "✕", attrs: { "aria-label": t.remove, title: t.remove } });
    remove.addEventListener("click", () => this._call("remove_item", { item: [item.uid] }));
    const found = !isDone && this._offers?.items?.[nameKey(item.summary)];
    if (!found) return el("li", { cls: isDone ? "done" : "" }, check, text, remove);
    const tag = offerTag(found[0], this._o, { chain: true });
    tag.addEventListener("click", () => {
      this._openOffer = this._openOffer === item.uid ? null : item.uid;
      this._render();
    });
    const li = el("li", { cls: "has-offer" }, check, text, tag, remove);
    if (this._openOffer === item.uid) li.append(offerDetails(found, this._o));
    return li;
  }
}
