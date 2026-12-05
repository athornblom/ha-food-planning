/* The recipes. */
import { CATEGORY_ICONS, categoryColor, categoryLabel } from "./categories.js";
import { offerScore } from "./offer-tag.js";
import { RecipesElement } from "./recipes-element.js";
import { DOMAIN, OFFER_STRINGS, STRINGS } from "./strings.js";
import { CHIP_ROW_CSS, QUICK_MINUTES, SHARED_CSS, URL_RE, el, errorMessage, formatMinutes, recipeImage } from "./ui.js";

export class FoodPlanningCard extends RecipesElement {
  constructor() {
    super();
    this._search = "";
    this._category = null;
    this._offerFilter = false;
  }

  setConfig(config) {
    this._config = config || {};
    // embedded: inside a host dashboard (e.g. ha-dashboard's Mat tab), without its own frame.
    this.toggleAttribute("embedded", !!this._config.embedded);
    this._t = STRINGS[this._config.language] || STRINGS.sv;
    this._o = OFFER_STRINGS[this._config.language] || OFFER_STRINGS.sv;
    this._build();
    this._renderGrid();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: "full", min_rows: 4 };
  }

  static getStubConfig() {
    return {};
  }

  _build() {
    const t = this._t;
    const style = el("style", {
      text:
        SHARED_CSS +
        CHIP_ROW_CSS +
        `
      ha-card { padding: 16px; }
      h1 { margin: 0 0 12px; font-size: 20px; font-weight: 500; }
      .add { display: flex; gap: 8px; align-items: flex-start; }
      /* One line, as tall as the button; grows with pasted recipe text (see _growInput). */
      .add textarea { flex: 1; height: 40px; min-height: 40px; max-height: 200px; line-height: 20px; resize: none; overflow-y: hidden; }
      .add button { flex: none; height: 40px; }
      .tools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 16px; }
      .tools input { flex: 1 1 200px; width: auto; }
      .chips { display: flex; gap: 6px; flex-wrap: wrap; }
      .chip {
        padding: 6px 12px; font-size: 13px; background: transparent;
        color: var(--fp-ink); border: 1px solid var(--fp-border);
      }
      .chip.active { background: var(--fp-accent); color: var(--fp-on-accent); border-color: transparent; }
      .categories { margin-top: 8px; }
      .categories:empty { display: none; }
      .grid {
        display: grid; gap: 12px; margin-top: 16px;
        grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
      }
      .tile {
        all: unset; cursor: pointer; display: flex; flex-direction: column; overflow: hidden;
        border-radius: var(--fp-radius); background: var(--fp-surface); border: 1px solid var(--fp-surface-border);
        box-shadow: var(--ha-card-box-shadow, none); transition: transform 0.15s; position: relative;
      }
      .tile:hover, .tile:focus-visible { transform: translateY(-2px); }
      .tile:focus-visible { outline: 2px solid var(--fp-accent); }
      .tile img, .tile .placeholder { width: 100%; aspect-ratio: 4 / 3; object-fit: cover; }
      /* Inline images leave a gap under them, which moved titles out of line. */
      .tile img { display: block; }
      .tile .badge { position: absolute; top: 8px; left: 8px; box-shadow: 0 1px 4px rgba(0,0,0,.4); }
      .tile .badge { background: rgba(0, 0, 0, 0.65); color: #fff; }
      .tile .badge.meal { top: 38px; }
      .tile .badge.time { left: auto; right: 8px; background: rgba(0, 0, 0, 0.65); color: #fff; }
      .tile .badge.time.quick { background: var(--fp-accent); color: var(--fp-on-accent); }
      .tile .name { padding: 8px 10px 4px; font-weight: 500; line-height: 1.25; }
      .tile .cats { display: flex; flex-wrap: wrap; gap: 4px; padding: 0 10px 6px; }
      .tile .meta { padding: 0 10px 10px; font-size: 12px; color: var(--fp-ink2); }
      .tile .meta:empty { display: none; }
      .tile .cats:empty + .meta:empty { display: none; }
      .tile > :last-child { margin-bottom: 4px; }
      .chip.cat {
        padding: 5px 12px; font-size: 13px; cursor: pointer;
        background: color-mix(in srgb, var(--cat) 16%, transparent);
        color: color-mix(in srgb, var(--cat) 75%, var(--fp-ink));
        border: 1px solid color-mix(in srgb, var(--cat) 35%, transparent);
      }
      .chip.cat.active {
        background: var(--cat); color: #fff; border-color: transparent;
      }
      .chip.cat.active.dot::before { background: #fff; }
      .chip.edit { border-style: dashed; color: var(--fp-ink2); }
      .cat-editor {
        margin-top: 10px; padding: 12px; border-radius: var(--fp-radius);
        border: 1px solid var(--fp-border); background: var(--fp-raised);
      }
      .cat-editor h2 { margin: 0 0 8px; font-size: 15px; font-weight: 500; }
      .cat-editor .rows { display: grid; gap: 12px; }
      .cat-editor .centry { display: grid; gap: 4px; }
      .cat-editor input.desc {
        padding: 5px 10px; font-size: 13px;
        margin-left: calc(1.6em + 24px); width: calc(100% - 1.6em - 24px);
      }
      .cat-editor .crow { display: flex; gap: 6px; align-items: center; }
      .cat-editor .crow .cat { flex: none; min-width: 1.6em; justify-content: center; }
      .cat-editor .crow input { flex: 1; padding: 6px 10px; }
      .cat-editor .crow button { padding: 6px 10px; flex: none; }
      .cat-editor .add-row { display: flex; gap: 6px; margin-top: 10px; }
      .cat-editor .add-row input { flex: 1; padding: 6px 10px; }
      .cat-editor .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
      .cat-editor .hint { font-size: 12px; color: var(--fp-ink2); margin: 8px 0 0; }
      .empty { margin: 16px 0 0; color: var(--fp-ink2); }
      .tile .imgwrap { position: relative; display: block; }
      .tile .imgwrap .offer-tag {
        position: absolute; left: 8px; bottom: 8px; box-shadow: 0 1px 4px rgba(0,0,0,.35); pointer-events: none;
      }
      .chip.offers.active { background: #ffd21f; color: #2a2100; }
    `,
    });

    this._input = el("textarea", { attrs: { rows: "1", placeholder: t.placeholder } });
    this._growInput = () => {
      const box = this._input;
      box.style.height = "auto";
      const h = Math.min(Math.max(box.scrollHeight + 2, 40), 200);
      box.style.height = `${h}px`;
      box.style.overflowY = h >= 200 ? "auto" : "hidden";
    };
    this._input.addEventListener("input", this._growInput);
    this._input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey && URL_RE.test(this._input.value.trim())) {
        ev.preventDefault();
        this._add();
      }
    });
    this._addButton = el("button", { text: t.add });
    this._addButton.addEventListener("click", () => this._add());
    this._status = el("p", { cls: "status", attrs: { hidden: "" } });

    this._searchInput = el("input", { attrs: { type: "search", placeholder: t.search } });
    this._searchInput.addEventListener("input", () => {
      this._search = this._searchInput.value.trim().toLowerCase();
      this._renderGrid();
    });
    this._chips = el("div", { cls: "chips" });
    this._quick = false;
    this._quickChip = el("button", { cls: "chip", text: t.filterQuick });
    this._quickChip.addEventListener("click", () => {
      this._quick = !this._quick;
      this._renderGrid();
    });
    this._chips.append(this._quickChip);
    this._offerChip = el("button", { cls: "chip offers", text: this._o.filter, attrs: { hidden: "" } });
    this._offerChip.addEventListener("click", () => {
      this._offerFilter = !this._offerFilter;
      this._renderGrid();
    });
    this._chips.append(this._offerChip);
    this._categoryChips = el("div", { cls: "categories chip-row" });
    this._grid = el("div", { cls: "grid" });
    this._empty = el("p", { cls: "empty", attrs: { hidden: "" } });

    const card = el(
      "ha-card",
      {},
      this._config.title === false ? null : el("h1", { text: this._config.title || t.title }),
      el("div", { cls: "add" }, this._input, this._addButton),
      this._status,
      el("div", { cls: "tools" }, this._searchInput, this._chips),
      this._categoryChips,
      this._grid,
      this._empty
    );
    this.shadowRoot.replaceChildren(style, card);
  }

  async _add() {
    const value = this._input.value.trim();
    if (!value || !this._hass) return;
    const data = URL_RE.test(value) ? { url: value } : { text: value };
    this._addButton.disabled = true;
    this._input.disabled = true;
    this._setStatus(this._t.importing);
    try {
      const result = await this._hass.callWS({
        type: "call_service",
        domain: DOMAIN,
        service: "import_recipe",
        service_data: data,
        return_response: true,
      });
      this._input.value = "";
      this._growInput();
      const response = result?.response || {};
      this._setStatus((response.created === false ? this._t.exists : this._t.imported)(response.title || ""));
    } catch (err) {
      this._setStatus(errorMessage(err), true);
    } finally {
      this._addButton.disabled = false;
      this._input.disabled = false;
    }
  }

  _renderCategoryChips() {
    if (!this._categoryChips) return;
    const used = new Set((this._recipes || []).flatMap((r) => r.categories || []));
    const shown = this._categories.filter((c) => used.has(c));
    const edit = el("button", { cls: "chip edit", text: this._t.editCategories });
    edit.addEventListener("click", () => this._toggleCategoryEditor());
    if (!shown.length) {
      this._categoryChips.replaceChildren(edit);
      return;
    }
    const chip = (label, value) => {
      const node = value === null ? el("button", { cls: "chip", text: label }) : categoryLabel(value, "button");
      node.classList.add("chip");
      node.classList.toggle("active", this._category === value);
      node.addEventListener("click", () => {
        this._category = value;
        this._renderCategoryChips();
        this._renderGrid();
      });
      return node;
    };
    this._categoryChips.replaceChildren(
      chip(this._t.allCategories, null),
      ...shown.map((c) => chip(c, c)),
      edit
    );
  }

  _toggleCategoryEditor() {
    if (this._catEditor) {
      this._catEditor.remove();
      this._catEditor = null;
      return;
    }
    const t = this._t;
    const rowsBox = el("div", { cls: "rows" });
    const rows = [];
    const addRow = (orig, value, description) => {
      const input = el("input", { attrs: { type: "text", "aria-label": t.catTitle } });
      input.value = value;
      const desc = el("input", { cls: "desc", attrs: { type: "text", placeholder: t.catDescription, "aria-label": t.catDescription } });
      desc.value = description || "";
      const preview = categoryLabel(value || "?");
      preview.textContent = (CATEGORY_ICONS[value.toLowerCase()] || "").trim();
      const remove = el("button", { cls: "secondary", text: "✕", attrs: { type: "button", title: t.catRemove, "aria-label": t.catRemove } });
      const row = {
        orig,
        input,
        desc,
        node: el("div", { cls: "centry" }, el("div", { cls: "crow" }, preview, input, remove), desc),
      };
      input.addEventListener("input", () => {
        const name = input.value.trim();
        preview.style.setProperty("--cat", categoryColor(name || "?"));
        preview.textContent = (CATEGORY_ICONS[name.toLowerCase()] || "").trim();
        preview.classList.toggle("dot", !CATEGORY_ICONS[name.toLowerCase()]);
      });
      remove.addEventListener("click", () => {
        rows.splice(rows.indexOf(row), 1);
        row.node.remove();
      });
      rows.push(row);
      rowsBox.append(row.node);
      return row;
    };
    const descriptions = this._categoryDescriptions || {};
    for (const name of this._categories) addRow(name, name, descriptions[name]);

    const newInput = el("input", { attrs: { type: "text", placeholder: t.catNew } });
    const addButton = el("button", { cls: "secondary", text: t.catAdd, attrs: { type: "button" } });
    const add = () => {
      const name = newInput.value.trim();
      if (!name) return;
      newInput.value = "";
      addRow(null, name, "").desc.focus();
    };
    addButton.addEventListener("click", add);
    newInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        add();
      }
    });

    const status = el("p", { cls: "status", attrs: { hidden: "" } });
    const setStatus = (text, isError = false) => {
      status.textContent = text;
      status.classList.toggle("error", isError);
      status.toggleAttribute("hidden", !text);
    };
    const save = el("button", { text: t.catSave });
    const saveSort = el("button", { cls: "secondary", text: t.catSaveSort });
    const cancel = el("button", { cls: "secondary", text: t.cancel });
    cancel.addEventListener("click", () => this._toggleCategoryEditor());
    const submit = async (recategorize) => {
      const categories = [];
      const renames = {};
      const descriptions = {};
      for (const row of rows) {
        const name = row.input.value.trim();
        if (!name) continue;
        categories.push(name);
        descriptions[name] = row.desc.value.trim();
        if (row.orig && row.orig !== name) renames[row.orig] = name;
      }
      for (const b of [save, saveSort, cancel]) b.disabled = true;
      setStatus(recategorize ? t.catSorting : "");
      try {
        const result = await this._hass.callWS({
          type: `${DOMAIN}/categories/set`,
          categories,
          renames,
          descriptions,
          recategorize,
        });
        this._toggleCategoryEditor();
        this._setStatus(recategorize ? t.catSorted(result?.changed ?? 0) : t.catSaved);
      } catch (err) {
        setStatus(err?.code === "unauthorized" ? t.adminOnly : errorMessage(err), true);
        for (const b of [save, saveSort, cancel]) b.disabled = false;
      }
    };
    save.addEventListener("click", () => submit(false));
    saveSort.addEventListener("click", () => submit(true));

    this._catEditor = el(
      "div",
      { cls: "cat-editor" },
      el("h2", { text: t.catTitle }),
      rowsBox,
      el("div", { cls: "add-row" }, newInput, addButton),
      el("div", { cls: "actions" }, save, saveSort, cancel),
      el("p", { cls: "hint", text: t.catSortHint }),
      status
    );
    this._categoryChips.after(this._catEditor);
  }

  _renderGrid() {
    if (!this._grid) return;
    const t = this._t;
    const recipes = this._recipes || [];
    this._quickChip.classList.toggle("active", this._quick);
    this._offerChip.toggleAttribute("hidden", !this._offersEnabled);
    const offerFilter = this._offerFilter && this._offersEnabled;
    this._offerChip.classList.toggle("active", offerFilter);
    const shown = recipes.filter((r) => {
      if (offerFilter && !Object.keys(r.offers || {}).length) return false;
      if (this._quick && !(r.total_minutes && r.total_minutes <= QUICK_MINUTES)) return false;
      if (this._category && !(r.categories || []).includes(this._category)) return false;
      if (!this._search) return true;
      return (
        r.title.toLowerCase().includes(this._search) ||
        r.ingredients.some((i) => i.toLowerCase().includes(this._search))
      );
    });

    if (this._quick) shown.sort((a, b) => a.total_minutes - b.total_minutes);
    else if (offerFilter) shown.sort((a, b) => offerScore(b) - offerScore(a));
    this._grid.replaceChildren(...shown.map((recipe) => this._tile(recipe)));
    let emptyText = "";
    if (this._recipes !== null) {
      if (recipes.length === 0) emptyText = t.empty;
      else if (shown.length === 0) emptyText = t.noMatch;
    }
    this._empty.textContent = emptyText;
    this._empty.toggleAttribute("hidden", !emptyText);
  }

  _tile(recipe) {
    const t = this._t;
    const tile = el("button", { cls: "tile", attrs: { type: "button" } });
    const offers = Object.values(recipe.offers || {});
    if (this._offersEnabled && offers.length) {
      const deals = offers.filter((list) => list[0].deal).length;
      const badge = el("span", { cls: `offer-tag${deals ? "" : " weak"}`, text: this._o.onOffer(deals || offers.length) });
      tile.append(el("span", { cls: "imgwrap" }, recipeImage(recipe), badge));
    } else {
      tile.append(recipeImage(recipe));
    }
    if (recipe.total_minutes) {
      const time = el("span", { cls: "badge time", text: `⏱ ${formatMinutes(recipe.total_minutes)}` });
      time.classList.toggle("quick", recipe.total_minutes <= QUICK_MINUTES);
      tile.append(time);
    }
    if (recipe.meal) {
      const { state, bought, count } = recipe.meal;
      tile.append(el("span", { cls: "badge meal", text: state === "ready" ? `✓ ${t.ready}` : `🛒 ${t.bought(bought, count)}` }));
    }
    tile.append(
      el("span", { cls: "name", text: recipe.title }),
      el("span", { cls: "cats" }, ...(recipe.categories || []).map((c) => categoryLabel(c))),
      el("span", { cls: "meta", text: recipe.servings || "" })
    );
    tile.addEventListener("click", () => this._open(recipe.uid));
    return tile;
  }

  _changed() {
    if (this._category && !this._categories.includes(this._category)) this._category = null;
    this._renderCategoryChips();
    this._renderGrid();
  }
}
