/* The full recipe view. */
import { categoryLabel } from "./categories.js";
import { formatCountdown, formatDuration, recipeDurations } from "./durations.js";
import { offerDetails, offerTag } from "./offer-tag.js";
import { DOMAIN, OFFER_STRINGS, TIMER_STRINGS } from "./strings.js";
import { timerHub } from "./timers.js";
import { SHARED_CSS, cornerButton, el, errorMessage, formatMinutes, hostOf, lines, recipeImage, safeUrl } from "./ui.js";

/** Full-screen recipe view, appended to document.body so no card layout clips it. */
export class FoodPlanningRecipeDialog extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._editing = false;
    this._confirmingDelete = false;
    this._onKey = (ev) => {
      if (ev.key === "Escape" && !this._editing) this.close();
    };
    // Browsers drop the wake lock when the page is hidden; take it again
    // when it's visible while cooking mode is on.
    this._onVisibility = () => {
      if (this._cooking && !this._wakeLock && document.visibilityState === "visible") {
        this._requestWakeLock();
      }
    };
  }

  setup({ hass, t, uid, recipes, categories, week, onClose }) {
    this._hass = hass;
    this._t = t;
    this._o = OFFER_STRINGS[t.lang] || OFFER_STRINGS.sv;
    this._uid = uid;
    this._onClose = onClose;
    this._doneChips = new Set();
    this._openOffer = null;
    timerHub.connect(hass);
    this.update(recipes, categories, week);
  }

  connectedCallback() {
    document.addEventListener("keydown", this._onKey);
    document.addEventListener("visibilitychange", this._onVisibility);
    this._unsubTimers = timerHub.subscribe(() => this._updateChips());
  }

  disconnectedCallback() {
    document.removeEventListener("keydown", this._onKey);
    document.removeEventListener("visibilitychange", this._onVisibility);
    if (this._unsubTimers) this._unsubTimers();
    this._unsubTimers = null;
    this._stopCooking();
  }

  /** A step's text with each cooking time turned into a timer chip. */
  _stepNodes(text, durations) {
    const nodes = [];
    let pos = 0;
    for (const found of durations) {
      if (found.index > pos) nodes.push(document.createTextNode(text.slice(pos, found.index)));
      const original = text.slice(found.index, found.index + found.length);
      const label = found.label;
      const button = el("button", { cls: "chip", attrs: { type: "button" } });
      const chip = { button, label, original, seconds: found.seconds };
      button.addEventListener("click", () => this._chipClicked(chip));
      this._chips.push(chip);
      nodes.push(button);
      pos = found.index + found.length;
    }
    if (pos < text.length) nodes.push(document.createTextNode(text.slice(pos)));
    return nodes;
  }

  _chipTimer(chip) {
    return timerHub.timers.find((timer) => timer.recipe_uid === this._uid && timer.label === chip.label);
  }

  async _chipClicked(chip) {
    const timer = this._chipTimer(chip);
    try {
      if (!timer) {
        await timerHub.start(chip.seconds, chip.label, this._uid);
      } else if (timer.status === "running") {
        await timerHub.call("pause_timer", { timer: timer.id });
      } else if (timer.status === "paused") {
        await timerHub.call("resume_timer", { timer: timer.id });
      } else {
        timerHub.silence(timer);
        await timerHub.call("cancel_timer", { timer: timer.id });
      }
    } catch (err) {
      this._setStatus(errorMessage(err), true);
    }
  }

  /** Show each chip's timer: idle, counting down, paused or done. */
  _updateChips() {
    const tt = TIMER_STRINGS[this._t.lang] || TIMER_STRINGS.sv;
    for (const chip of this._chips || []) {
      const timer = this._chipTimer(chip);
      if (timer?.status === "finished") this._doneChips.add(chip.label);
      let text;
      let state = "";
      let label;
      if (!timer) {
        const done = this._doneChips.has(chip.label);
        text = `${done ? "✓" : "⏱"} ${chip.original}`;
        state = done ? "done" : "";
        label = tt.start(formatDuration(chip.seconds));
      } else if (timer.status === "running") {
        text = `⏱ ${formatCountdown(timerHub.remaining(timer))}`;
        state = "running";
        label = tt.pause;
      } else if (timer.status === "paused") {
        text = `⏸ ${formatCountdown(timerHub.remaining(timer))}`;
        state = "paused";
        label = tt.resume;
      } else {
        text = `⏰ ${tt.finished}`;
        state = "finished";
        label = tt.dismiss;
      }
      if (chip.button.textContent !== text) chip.button.textContent = text;
      chip.button.className = `chip ${state}`;
      chip.button.setAttribute("aria-label", `${label}: ${chip.label}`);
      chip.button.title = label;
    }
  }

  async _requestWakeLock() {
    try {
      const lock = await navigator.wakeLock.request("screen");
      lock.addEventListener("release", () => {
        if (this._wakeLock === lock) this._wakeLock = null;
      });
      this._wakeLock = lock;
      return true;
    } catch (err) {
      this._setStatus(errorMessage(err), true);
      return false;
    }
  }

  async _toggleCooking() {
    const t = this._t;
    if (this._cooking) {
      this._stopCooking();
      this._setStatus("");
    } else if (!("wakeLock" in navigator)) {
      this._setStatus(window.isSecureContext ? t.wakeUnsupported : t.wakeNeedsHttps, true);
      return;
    } else if (await this._requestWakeLock()) {
      this._cooking = true;
      this._setStatus(t.cookingActive);
    }
    this._render();
  }

  _stopCooking() {
    this._cooking = false;
    if (this._wakeLock) {
      this._wakeLock.release().catch(() => {});
      this._wakeLock = null;
    }
  }

  close() {
    this.remove();
    if (this._onClose) this._onClose();
  }

  update(recipes, categories, week) {
    if (categories) this._categories = categories;
    if (week) this._week = week;
    const recipe = recipes.find((r) => r.uid === this._uid);
    if (!recipe) {
      this.close();
      return;
    }
    // Any change elsewhere (a shopping list tick) re-sends every recipe;
    // only re-render when this one changed.
    const inWeek = Boolean(this._week?.uids?.has(recipe.uid));
    const key = JSON.stringify([recipe, this._categories, this._week?.enabled, inWeek]);
    const unchanged = key === this._recipeKey;
    this._recipe = recipe;
    // Cooked today: it counts once a day, so offer to undo instead.
    this._justCooked = Boolean(recipe.last_cooked) && new Date(recipe.last_cooked).toDateString() === new Date().toDateString();
    this._recipeKey = key;
    // Don't throw away what the user is typing when data changes elsewhere.
    if (this._editing || unchanged) return;
    this._render();
  }

  _setStatus(text, isError = false) {
    this._statusText = text ? { text, isError } : null;
    if (!this._status) return;
    this._status.textContent = text || "";
    this._status.classList.toggle("error", isError);
    this._status.toggleAttribute("hidden", !text);
  }

  _style() {
    return el("style", {
      text:
        SHARED_CSS +
        `
      .backdrop {
        position: fixed; inset: 0; z-index: 9999; background: rgba(0, 0, 0, 0.55);
        display: flex; align-items: flex-start; justify-content: center;
        overflow-y: auto; padding: 24px 12px; box-sizing: border-box;
      }
      .panel {
        position: relative; width: 100%; max-width: 760px; overflow: hidden;
        background: var(--card-background-color, #fff); color: var(--primary-text-color);
        border-radius: var(--fp-radius); box-shadow: 0 10px 40px rgba(0, 0, 0, 0.4);
        font-family: var(--paper-font-body1_-_font-family, inherit);
      }
      .backdrop { padding-bottom: 140px; }
      food-planning-timers.floating {
        position: fixed; z-index: 1; left: 50%; bottom: 16px; transform: translateX(-50%);
        width: min(560px, calc(100% - 32px));
      }
      button.chip {
        display: inline-flex; align-items: center; padding: 1px 10px; margin: 0 2px;
        border-radius: 999px; font-size: 0.95em; line-height: 1.5; white-space: nowrap;
        background: transparent; color: var(--primary-color);
        border: 1px solid var(--primary-color); font-variant-numeric: tabular-nums;
      }
      button.chip.running, button.chip.finished { background: var(--primary-color); color: var(--text-primary-color, #fff); }
      button.chip.paused { border-style: dashed; }
      button.chip.done { color: var(--success-color, #43a047); border-color: var(--success-color, #43a047); }
      button.chip.finished { animation: chip-pulse 1s ease-in-out infinite; }
      @keyframes chip-pulse { 50% { filter: brightness(1.2); } }
      .hero { width: 100%; max-height: 360px; aspect-ratio: 16 / 9; object-fit: cover; display: block; }
      .corner { position: absolute; top: 12px; right: 12px; display: flex; gap: 8px; }
      .corner button {
        width: 40px; height: 40px; padding: 0; border-radius: 50%;
        display: flex; align-items: center; justify-content: center;
        background: rgba(0, 0, 0, 0.45); color: #fff; font-size: 18px;
        backdrop-filter: blur(4px); -webkit-backdrop-filter: blur(4px);
        transition: background 0.15s;
      }
      .corner button:hover { background: rgba(0, 0, 0, 0.65); }
      .corner button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
      .corner ha-icon { --mdc-icon-size: 22px; }
      .content { padding: 20px 24px 24px; }
      h2 { margin: 0; font-size: 26px; line-height: 1.2; font-weight: 600; padding-right: 96px; }
      .hero + .corner + .content h2 { padding-right: 0; }
      .meta { margin: 6px 0 0; color: var(--secondary-text-color); font-size: 14px; }
      .meta a { color: var(--primary-color); }
      .state {
        display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
        margin-top: 14px; padding: 10px 14px; border-radius: 8px;
        background: var(--secondary-background-color);
      }
      .state span { flex: 1; }
      .columns {
        display: grid; gap: 24px; margin-top: 20px;
        grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
      }
      @media (max-width: 640px) { .columns { grid-template-columns: 1fr; } }
      h3 {
        margin: 0 0 8px; font-size: 13px; letter-spacing: 0.08em; text-transform: uppercase;
        color: var(--secondary-text-color); font-weight: 600;
      }
      ul.ingredients { list-style: none; margin: 0; padding: 0; }
      ul.ingredients li { padding: 6px 0; border-bottom: 1px solid var(--divider-color); line-height: 1.35; }
      ul.ingredients label { display: flex; align-items: baseline; gap: 10px; cursor: pointer; }
      ul.ingredients input { width: 18px; height: 18px; flex: none; margin: 0; position: relative; top: 3px; accent-color: var(--primary-color); }
      ul.ingredients .offer-tag { margin-left: auto; position: relative; top: -1px; }
      ul.ingredients .offer-pop { margin-left: 28px; }
      .offers-line { font-size: 12px; color: var(--secondary-text-color); margin: 0 0 6px; }
      ol.steps { margin: 0; padding: 0; list-style: none; counter-reset: step; }
      ol.steps li {
        counter-increment: step; position: relative; padding: 0 0 14px 40px; line-height: 1.5;
      }
      ol.steps li::before {
        content: counter(step); position: absolute; left: 0; top: 0;
        width: 26px; height: 26px; border-radius: 50%; font-size: 13px; font-weight: 600;
        display: flex; align-items: center; justify-content: center;
        background: var(--primary-color); color: var(--text-primary-color, #fff);
      }
      .notes {
        margin-top: 8px; padding: 12px 14px; border-radius: 8px; line-height: 1.5;
        background: var(--secondary-background-color); white-space: pre-line;
      }
      .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 24px; align-items: center; }
      .actions .spacer { flex: 1; }
      form label { display: block; margin-top: 14px; font-size: 13px; color: var(--secondary-text-color); }
      form label > input, form label > textarea { margin-top: 4px; }
      form textarea { resize: vertical; line-height: 1.45; }
      .row { display: grid; grid-template-columns: 2fr 1fr 1fr; gap: 12px; }
      .tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
      .pick { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
      .pick button {
        padding: 6px 12px; font-size: 13px; background: transparent;
        color: var(--primary-text-color); border: 1px solid var(--divider-color);
      }
      .pick button.on { background: var(--primary-color); color: var(--text-primary-color, #fff); border-color: transparent; }
      .pick button.cat { padding: 6px 12px; font-size: 13px; opacity: 0.7; }
      .pick button.cat.on { background: var(--cat); color: #fff; opacity: 1; }
      .pick button.cat.on.dot::before { background: #fff; }
      .hint { font-size: 12px; color: var(--secondary-text-color); margin: 6px 0 0; }
      @media (max-width: 640px) {
        .row { grid-template-columns: 1fr 1fr; }
        .row > :first-child { grid-column: 1 / -1; }
      }
    `,
    });
  }

  _render() {
    // Keep a status message across re-renders (data updates, toggles).
    const status = this._statusText;
    if (this._editing) this._renderEdit();
    else this._renderView();
    if (status) this._setStatus(status.text, status.isError);
  }

  _shell(...content) {
    const t = this._t;
    const corner = el("div", { cls: "corner" });
    if (!this._editing) {
      const cookingButton = cornerButton(
        "mdi:chef-hat",
        "🍳",
        this._cooking ? t.cookingOn : t.cookingMode
      );
      cookingButton.classList.toggle("on", Boolean(this._cooking));
      cookingButton.setAttribute("aria-pressed", String(Boolean(this._cooking)));
      cookingButton.addEventListener("click", () => this._toggleCooking());
      corner.append(cookingButton);
      const editButton = cornerButton("mdi:pencil", "✎", t.edit);
      editButton.addEventListener("click", () => {
        this._editing = true;
        this._confirmingDelete = false;
        this._setStatus("");
        this._render();
      });
      corner.append(editButton);
    }
    const closeButton = cornerButton("mdi:close", "✕", t.close);
    closeButton.addEventListener("click", () => this.close());
    corner.append(closeButton);

    const recipe = this._recipe;
    const hasImage = Boolean(safeUrl(recipe.image_url));
    const panel = el(
      "div",
      { cls: "panel", attrs: { role: "dialog", "aria-modal": "true", "aria-label": recipe.title } },
      hasImage ? recipeImage(recipe, "hero") : null,
      corner,
      el("div", { cls: "content" }, ...content)
    );
    // Keep the scroll position when re-rendering (e.g. while cooking).
    const scrollTop = this.shadowRoot.querySelector(".backdrop")?.scrollTop || 0;
    const backdrop = el("div", { cls: "backdrop" }, panel);
    if (!this._editing) {
      const timers = document.createElement("food-planning-timers");
      timers.className = "floating";
      timers.language = t.lang || "sv";
      backdrop.append(timers);
    }
    backdrop.addEventListener("click", (ev) => {
      if (ev.target === backdrop && !this._editing) this.close();
    });
    this.shadowRoot.replaceChildren(this._style(), backdrop);
    if (scrollTop) backdrop.scrollTop = scrollTop;
  }

  _renderView() {
    const t = this._t;
    const recipe = this._recipe;

    const meta = el("p", { cls: "meta" });
    const metaParts = [];
    if (recipe.total_minutes) metaParts.push(el("span", { cls: "time", text: `⏱ ${formatMinutes(recipe.total_minutes)}` }));
    if (recipe.servings) metaParts.push(document.createTextNode(recipe.servings));
    const source = safeUrl(recipe.source_url);
    if (source) {
      metaParts.push(
        el("a", {
          text: `${t.source}: ${hostOf(source)}`,
          attrs: { href: source, target: "_blank", rel: "noopener noreferrer" },
        })
      );
    }
    metaParts.forEach((part, i) => {
      if (i) meta.append(document.createTextNode(" · "));
      meta.append(part);
    });

    let state = null;
    const stateLines = [];
    if (recipe.on_list) stateLines.push(t.onList(recipe.on_list));
    if (stateLines.length) {
      state = el(
        "div",
        { cls: "state" },
        el("span", {}, ...stateLines.map((line) => el("div", { text: line })))
      );
    }

    // Ingredients to put on the shopping list. Starts as everything but
    // what's always at home, until the user changes the selection.
    const wanted = recipe.ingredients.filter((i) => !(recipe.staples || []).includes(i));
    const wantedKey = JSON.stringify(wanted);
    if (!this._selectionTouched && this._selectionKey !== wantedKey) {
      this._selected = new Set(wanted);
      this._selectionKey = wantedKey;
    }
    const ingredients = el("ul", { cls: "ingredients" });
    const addButton = el("button");
    const updateAddButton = () => {
      const n = recipe.ingredients.filter((i) => this._selected.has(i)).length;
      addButton.textContent = `🛒 ${t.addSelected(n)}`;
      addButton.disabled = n === 0;
    };
    const offers = this._week?.offers ? recipe.offers || {} : {};
    recipe.ingredients.forEach((text, index) => {
      const box = el("input", { attrs: { type: "checkbox" } });
      box.checked = this._selected.has(text);
      const label = el("label", {}, box, el("span", { text }));
      box.addEventListener("change", () => {
        this._selectionTouched = true;
        if (box.checked) this._selected.add(text);
        else this._selected.delete(text);
        updateAddButton();
      });
      const li = el("li", {}, label);
      const found = offers[String(index)];
      if (found) {
        const tag = offerTag(found[0], this._o);
        tag.addEventListener("click", (ev) => {
          ev.preventDefault();
          this._openOffer = this._openOffer === index ? null : index;
          this._render();
        });
        label.append(tag);
        if (this._openOffer === index) li.append(offerDetails(found, this._o));
      }
      ingredients.append(li);
    });
    const onOffer = Object.values(offers);
    updateAddButton();
    const left = el(
      "section",
      {},
      el("h3", { text: t.ingredients }),
      el("p", { cls: "hint", text: t.selectHint }),
      onOffer.length ? el("p", { cls: "offers-line", text: this._o.onOffer(onOffer.length) }) : null,
      ingredients
    );
    const right = el("section", {});
    this._chips = [];
    if (recipe.steps.length) {
      const durations = recipeDurations(recipe.steps);
      right.append(
        el("h3", { text: t.steps }),
        el(
          "ol",
          { cls: "steps" },
          ...recipe.steps.map((step, i) => el("li", {}, ...this._stepNodes(step, durations[i])))
        )
      );
    }
    if (recipe.notes) {
      right.append(el("h3", { text: t.notes }), el("div", { cls: "notes", text: recipe.notes }));
    }

    addButton.addEventListener("click", () =>
      this._addToList(addButton, recipe.ingredients.filter((i) => this._selected.has(i)))
    );
    const cookedButton = el("button", { cls: "secondary", text: this._justCooked ? t.cookedUndo : `✓ ${t.cooked}` });
    cookedButton.addEventListener("click", () => this._markCooked(cookedButton));
    let weekButton = null;
    if (this._week?.enabled) {
      const inWeek = this._week.uids?.has(recipe.uid);
      weekButton = el("button", { cls: "secondary", text: inWeek ? t.weekIn : t.weekAdd });
      weekButton.disabled = Boolean(inWeek);
      weekButton.addEventListener("click", async () => {
        weekButton.disabled = true;
        try {
          await this._hass.callWS({ type: `${DOMAIN}/week/update`, action: "add", uid: recipe.uid });
          this._setStatus(t.weekAddedToast);
        } catch (err) {
          this._setStatus(errorMessage(err), true);
          weekButton.disabled = false;
        }
      });
    }
    const actions = el(
      "div",
      { cls: "actions" },
      addButton,
      cookedButton,
      weekButton,
      el("span", { cls: "spacer" })
    );
    if (this._confirmingDelete) {
      const cancel = el("button", { cls: "secondary", text: t.cancel });
      cancel.addEventListener("click", () => {
        this._confirmingDelete = false;
        this._render();
      });
      const confirm = el("button", { cls: "danger", text: t.confirmRemove });
      confirm.addEventListener("click", () => this._remove(confirm));
      actions.append(cancel, confirm);
    } else {
      const remove = el("button", { cls: "danger-outline", text: t.remove });
      remove.addEventListener("click", () => {
        this._confirmingDelete = true;
        this._render();
      });
      actions.append(remove);
    }
    this._status = el("p", { cls: "status", attrs: { hidden: "" } });

    const tags = (recipe.categories || []).length
      ? el("div", { cls: "tags" }, ...recipe.categories.map((c) => categoryLabel(c)))
      : null;

    this._shell(
      el("h2", { text: recipe.title }),
      meta,
      tags,
      state,
      el("div", { cls: "columns" }, left, right),
      actions,
      this._status
    );
    this._updateChips();
  }

  _renderEdit() {
    const t = this._t;
    const recipe = this._recipe;
    const field = (label, control) => el("label", { text: label }, control);
    const input = (value) => {
      const node = el("input", { attrs: { type: "text" } });
      node.value = value || "";
      return node;
    };
    const area = (value, rows) => {
      const node = el("textarea", { attrs: { rows: String(rows) } });
      node.value = value || "";
      return node;
    };

    const title = input(recipe.title);
    const servings = input(recipe.servings);
    const time = el("input", { attrs: { type: "number", min: "1", max: "10080", step: "1", inputmode: "numeric" } });
    time.value = recipe.total_minutes || "";
    const ingredients = area(recipe.ingredients.join("\n"), Math.min(14, recipe.ingredients.length + 2));
    const steps = area(recipe.steps.join("\n"), Math.min(14, recipe.steps.length + 3));
    const notes = area(recipe.notes, 3);
    const source = input(recipe.source_url);
    const selected = new Set(recipe.categories || []);
    const picker = el("div", { cls: "pick" });
    for (const name of this._categories || []) {
      const b = categoryLabel(name, "button");
      b.type = "button";
      b.classList.toggle("on", selected.has(name));
      b.addEventListener("click", () => {
        if (selected.has(name)) selected.delete(name);
        else selected.add(name);
        b.classList.toggle("on", selected.has(name));
      });
      picker.append(b);
    }
    const categoriesField = el(
      "div",
      {},
      el("label", { text: t.fieldCategories }),
      picker,
      el("p", { cls: "hint", text: t.categoriesHint })
    );

    const save = el("button", { text: t.save, attrs: { type: "submit" } });
    const cancel = el("button", { cls: "secondary", text: t.cancel, attrs: { type: "button" } });
    cancel.addEventListener("click", () => {
      this._editing = false;
      this._setStatus("");
      this._render();
    });
    this._status = el("p", { cls: "status", attrs: { hidden: "" } });

    const form = el(
      "form",
      {},
      el("div", { cls: "row" }, field(t.fieldTitle, title), field(t.fieldServings, servings), field(t.fieldTime, time)),
      categoriesField,
      field(t.fieldIngredients, ingredients),
      field(t.fieldSteps, steps),
      field(t.fieldNotes, notes),
      field(t.fieldSource, source),
      el("div", { cls: "actions" }, save, cancel),
      this._status
    );
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!title.value.trim()) {
        this._setStatus(t.titleRequired, true);
        return;
      }
      save.disabled = true;
      try {
        await this._hass.callWS({
          type: `${DOMAIN}/recipes/update`,
          uid: this._uid,
          title: title.value.trim(),
          servings: servings.value.trim() || null,
          total_minutes: Math.round(Number(time.value)) > 0 ? Math.min(10080, Math.round(Number(time.value))) : null,
          ingredients: lines(ingredients.value),
          steps: lines(steps.value),
          notes: notes.value.trim() || null,
          source_url: source.value.trim() || null,
          categories: (this._categories || []).filter((c) => selected.has(c)),
        });
        this._editing = false;
        this._setStatus("");
        this._render();
      } catch (err) {
        this._setStatus(this._errorText(err), true);
        save.disabled = false;
      }
    });

    this._shell(el("h2", { text: t.edit }), form);
    title.focus();
  }

  _errorText(err) {
    return err?.code === "unauthorized" ? this._t.adminOnly : errorMessage(err);
  }

  async _addToList(button, ingredients) {
    button.disabled = true;
    try {
      const result = await this._hass.callWS({
        type: "call_service",
        domain: DOMAIN,
        service: "add_recipe_to_shopping_list",
        service_data: { recipe: this._uid, ingredients },
        return_response: true,
      });
      this._setStatus(this._t.added(result?.response?.added ?? 0));
    } catch (err) {
      this._setStatus(errorMessage(err), true);
    } finally {
      button.disabled = !ingredients.length;
    }
  }

  async _markCooked(button) {
    button.disabled = true;
    try {
      const undo = Boolean(this._justCooked);
      await this._hass.callWS({ type: `${DOMAIN}/recipes/cooked`, uid: this._uid, undo });
      this._justCooked = !undo;
      this._setStatus(undo ? this._t.cookedUndone : this._t.cookedDone);
      this._render();
    } catch (err) {
      this._setStatus(errorMessage(err), true);
      button.disabled = false;
    }
  }

  async _remove(button) {
    button.disabled = true;
    try {
      await this._hass.callWS({ type: `${DOMAIN}/recipes/delete`, uid: this._uid });
      this.close();
    } catch (err) {
      this._setStatus(this._errorText(err), true);
      button.disabled = false;
    }
  }
}
