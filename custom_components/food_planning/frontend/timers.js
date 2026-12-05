/* Cooking timers: the shared connection, and the bar. */
import { formatCountdown } from "./durations.js";
import { DOMAIN, TIMER_STRINGS } from "./strings.js";
import { TOKENS_CSS, cornerButton, el } from "./ui.js";

/**
 * One subscription to the integration's timers per page, shared by the
 * timer bars and the recipe view. Counts down against the server's clock,
 * and rings on this device when a timer finishes while the page is open.
 */
export const timerHub = {
  hass: null,
  timers: [],
  offset: 0,
  listeners: new Set(),
  _unsub: null,
  _subscribing: false,
  _statuses: null,
  _ringing: new Set(),
  _ticker: null,
  _audio: null,
  _ringLoop: null,

  _failedAt: 0,

  connect(hass) {
    if (!hass) return;
    this.hass = hass;
    // set hass runs on every state change; after a failure (integration
    // not loaded) wait a while before trying again.
    if (!this._unsub && !this._subscribing && Date.now() - this._failedAt > 30000) this._subscribe();
  },

  async _subscribe() {
    this._subscribing = true;
    try {
      this._unsub = await this.hass.connection.subscribeMessage(
        (msg) => this._receive(msg),
        { type: `${DOMAIN}/timers/subscribe` }
      );
    } catch (_err) {
      this._failedAt = Date.now(); // integration not loaded: no timers
    } finally {
      this._subscribing = false;
    }
  },

  _receive(msg) {
    const now = Date.parse(msg.now);
    if (Number.isFinite(now)) this.offset = now - Date.now();
    this.timers = msg.timers || [];
    const statuses = new Map(this.timers.map((timer) => [timer.id, timer.status]));
    if (this._statuses) {
      for (const timer of this.timers) {
        const before = this._statuses.get(timer.id);
        if (timer.status === "finished" && before && before !== "finished") this._ringing.add(timer.id);
      }
    }
    for (const id of [...this._ringing]) if (statuses.get(id) !== "finished") this._ringing.delete(id);
    this._statuses = statuses;
    this._updateTicker();
    this._updateRinging();
    this._notify();
  },

  _notify() {
    for (const listener of [...this.listeners]) listener();
  },

  subscribe(listener) {
    this.listeners.add(listener);
    this._updateTicker();
    return () => {
      this.listeners.delete(listener);
      this._updateTicker();
    };
  },

  _updateTicker() {
    const needed = this.listeners.size && this.timers.some((timer) => timer.status === "running");
    if (needed && !this._ticker) {
      this._ticker = setInterval(() => this._notify(), 1000);
    } else if (!needed && this._ticker) {
      clearInterval(this._ticker);
      this._ticker = null;
    }
  },

  remaining(timer) {
    if (timer.status === "paused") return timer.remaining || 0;
    if (timer.status !== "running" || !timer.ends_at) return 0;
    return Math.max(0, (Date.parse(timer.ends_at) - (Date.now() + this.offset)) / 1000);
  },

  isRinging(timer) {
    return this._ringing.has(timer.id);
  },

  /** Sorted for display: finished first, then soonest. */
  sorted() {
    return [...this.timers].sort(
      (a, b) =>
        (a.status === "finished" ? 0 : 1) - (b.status === "finished" ? 0 : 1) ||
        this.remaining(a) - this.remaining(b)
    );
  },

  async call(service, data) {
    this.unlockAudio();
    const result = await this.hass.callWS({
      type: "call_service",
      domain: DOMAIN,
      service,
      service_data: data,
      ...(service === "start_timer" ? { return_response: true } : {}),
    });
    return result?.response;
  },

  start(seconds, label, recipeUid) {
    return this.call("start_timer", {
      duration: { seconds: Math.round(seconds) },
      label,
      ...(recipeUid ? { recipe: recipeUid } : {}),
    });
  },

  silence(timer) {
    this._ringing.delete(timer.id);
    this._updateRinging();
  },

  // Browsers only allow sound after the user has touched the page.
  unlockAudio() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    try {
      if (!this._audio) this._audio = new Ctx();
      if (this._audio.state === "suspended") this._audio.resume();
    } catch (_err) {
      this._audio = null;
    }
  },

  _updateRinging() {
    if (this._ringing.size && !this._ringLoop) {
      const started = Date.now();
      const ring = () => {
        if (!this._ringing.size || Date.now() - started > 120000) {
          clearInterval(this._ringLoop);
          this._ringLoop = null;
          return;
        }
        this._beep();
      };
      ring();
      this._ringLoop = setInterval(ring, 2500);
    } else if (!this._ringing.size && this._ringLoop) {
      clearInterval(this._ringLoop);
      this._ringLoop = null;
    }
  },

  _beep() {
    if (navigator.vibrate) navigator.vibrate([300, 150, 300]);
    const ctx = this._audio;
    if (!ctx || ctx.state !== "running") return;
    for (let i = 0; i < 3; i++) {
      const at = ctx.currentTime + i * 0.3;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = 880;
      gain.gain.setValueAtTime(0.0001, at);
      gain.gain.exponentialRampToValueAtTime(0.4, at + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.22);
      osc.connect(gain).connect(ctx.destination);
      osc.start(at);
      osc.stop(at + 0.25);
    }
  },
};

document.addEventListener("pointerdown", () => timerHub.unlockAudio(), { capture: true });

/**
 * The running timers, with pause, +1 min and cancel. Hidden when there are
 * none. Used under the dashboard tabs and floating in the recipe view.
 */
export class FoodPlanningTimers extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._rows = new Map();
    this._language = "sv";
  }

  set language(value) {
    this._language = value;
    this._render();
  }

  set hass(hass) {
    timerHub.connect(hass);
  }

  connectedCallback() {
    this._unsub = timerHub.subscribe(() => this._update());
    this._render();
  }

  disconnectedCallback() {
    if (this._unsub) this._unsub();
    this._unsub = null;
  }

  _update() {
    // Re-render when the set of timers or their states change; otherwise
    // only the countdowns (keeps buttons stable under the finger).
    const key = timerHub
      .sorted()
      .map((timer) => `${timer.id}:${timer.status}:${timerHub.isRinging(timer)}`)
      .join("|");
    if (key !== this._key) {
      this._render();
      return;
    }
    for (const timer of timerHub.timers) {
      const row = this._rows.get(timer.id);
      if (row && timer.status === "running") row.time.textContent = formatCountdown(timerHub.remaining(timer));
    }
  }

  _render() {
    const t = TIMER_STRINGS[this._language] || TIMER_STRINGS.sv;
    const timers = timerHub.sorted();
    this._key = timers.map((timer) => `${timer.id}:${timer.status}:${timerHub.isRinging(timer)}`).join("|");
    this._rows.clear();
    this.toggleAttribute("hidden", !timers.length);
    const list = el("div", { cls: "list", attrs: { role: "list", "aria-label": t.timers } });
    for (const timer of timers) {
      const finished = timer.status === "finished";
      const time = el("span", {
        cls: "time",
        text: finished ? t.finished : formatCountdown(timerHub.remaining(timer)),
      });
      const buttons = el("span", { cls: "buttons" });
      const button = (icon, fallback, label, onClick) => {
        const b = cornerButton(icon, fallback, label);
        b.addEventListener("click", async () => {
          b.disabled = true;
          try {
            await onClick();
          } catch (_err) {
            b.disabled = false;
          }
        });
        buttons.append(b);
      };
      if (timer.status === "running") {
        button("mdi:pause", "⏸", t.pause, () => timerHub.call("pause_timer", { timer: timer.id }));
      } else if (timer.status === "paused") {
        button("mdi:play", "▶", t.resume, () => timerHub.call("resume_timer", { timer: timer.id }));
      }
      const plus = el("button", { cls: "plus", text: t.addMinute, attrs: { type: "button" } });
      plus.addEventListener("click", () =>
        timerHub.call("extend_timer", { timer: timer.id, duration: { seconds: 60 } })
      );
      buttons.append(plus);
      button(
        finished ? "mdi:bell-off" : "mdi:close",
        finished ? "🔕" : "✕",
        finished ? t.dismiss : t.cancel,
        () => {
          timerHub.silence(timer);
          return timerHub.call("cancel_timer", { timer: timer.id });
        }
      );
      const row = el(
        "div",
        {
          cls: `row ${timer.status} ${timerHub.isRinging(timer) ? "ringing" : ""}`,
          attrs: { role: "listitem" },
        },
        el("span", { cls: "icon", text: finished ? "⏰" : timer.status === "paused" ? "⏸" : "⏱" }),
        el(
          "span",
          { cls: "what" },
          el("span", { cls: "label", text: timer.label }),
          timer.recipe && timer.recipe !== timer.label
            ? el("span", { cls: "recipe", text: timer.recipe })
            : null
        ),
        time,
        buttons
      );
      // Tapping a ringing timer silences it on this device.
      if (timerHub.isRinging(timer)) row.addEventListener("click", () => timerHub.silence(timer));
      this._rows.set(timer.id, { time });
      list.append(row);
    }
    const style = el("style", {
      text: TOKENS_CSS + `
      :host { display: block; }
      :host([hidden]) { display: none; }
      .list { display: flex; flex-direction: column; gap: 6px; }
      .row {
        display: flex; align-items: center; gap: 10px; padding: 8px 8px 8px 14px;
        border-radius: var(--fp-control-radius); background: var(--fp-card);
        color: var(--fp-ink); border: 1px solid var(--fp-border);
        box-shadow: var(--ha-card-box-shadow, 0 2px 8px rgba(0, 0, 0, 0.15));
      }
      .row.paused { opacity: 0.75; }
      .row.finished { border-color: var(--fp-accent); }
      .row.ringing { animation: pulse 1s ease-in-out infinite; background: var(--fp-accent); color: var(--fp-on-accent); }
      @keyframes pulse { 50% { transform: scale(1.02); filter: brightness(1.15); } }
      .icon { font-size: 18px; }
      .what { flex: 1; min-width: 0; display: flex; flex-direction: column; }
      .label { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .recipe { font-size: 12px; opacity: 0.7; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .time { font-variant-numeric: tabular-nums; font-size: 20px; font-weight: 600; }
      .buttons { display: flex; gap: 4px; align-items: center; }
      button {
        font: inherit; cursor: pointer; border: none; color: inherit;
        background: rgba(127, 127, 127, 0.15);
      }
      .buttons button:not(.plus) {
        width: 36px; height: 36px; padding: 0; border-radius: 50%;
        display: flex; align-items: center; justify-content: center;
      }
      .plus { padding: 8px 10px; border-radius: var(--fp-control-radius); font-size: 13px; white-space: nowrap; }
      button:disabled { opacity: 0.5; }
      ha-icon { --mdc-icon-size: 20px; }
      @media (max-width: 420px) { .plus { display: none; } }
    `,
    });
    this.shadowRoot.replaceChildren(style, list);
  }
}
