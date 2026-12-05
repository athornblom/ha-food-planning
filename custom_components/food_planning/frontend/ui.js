/* Small helpers the cards share. */
import { formatDuration } from "./durations.js";
import { DOMAIN } from "./strings.js";

export const URL_RE = /^https?:\/\/\S+$/;

export function safeUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(value, window.location.origin);
    if (url.protocol === "https:" || url.protocol === "http:") return url.href;
  } catch (_err) {
    /* not a URL */
  }
  return null;
}

export function hostOf(value) {
  try {
    return new URL(value).hostname.replace(/^www\./, "");
  } catch (_err) {
    return value;
  }
}

/** Create an element with a class, text and children. */
export function el(tag, { cls, text, attrs } = {}, ...children) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  if (attrs) for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  for (const child of children) if (child) node.append(child);
  return node;
}

export function errorMessage(err) {
  return (err && (err.message || err.error?.message)) || String(err);
}

export function lines(text) {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

// The look: read the shared "HA Dashboard" theme's --hd-* variables when it's installed, otherwise Home
// Assistant's own theme. Every style block starts with this, so colours and shapes are changed in one place.
export const TOKENS_CSS = `
  :host {
    --fp-bg: var(--hd-bg, var(--primary-background-color));
    --fp-card: var(--hd-card, var(--ha-card-background, var(--card-background-color)));
    --fp-raised: var(--hd-raised, var(--secondary-background-color));
    --fp-border: var(--hd-border, var(--divider-color));
    --fp-ink: var(--hd-ink, var(--primary-text-color));
    --fp-ink2: var(--hd-ink2, var(--secondary-text-color));
    /* Selected and primary things: neutral with the shared theme, HA's accent colour otherwise. */
    --fp-accent: var(--hd-ink, var(--primary-color));
    --fp-on-accent: var(--hd-bg, var(--text-primary-color, #fff));
    --fp-danger: var(--hd-red, var(--error-color, #db4437));
    --fp-radius: var(--hd-radius-lg, var(--ha-card-border-radius, 12px));
    /* Buttons and chips, and small tags: rounded rectangles with the shared theme, pills otherwise. */
    --fp-control-radius: var(--hd-radius-control, 999px);
    --fp-tag-radius: var(--hd-radius-tag, 999px);
    /* Base text size of the theme (inputs and buttons inherit it); Home Assistant's otherwise. */
    font-size: var(--hd-font-size);
    /* Recipe tiles and offer cards: cards with a hairline border with the shared theme, as before otherwise. */
    --fp-surface: var(--hd-card, var(--secondary-background-color));
    --fp-surface-border: var(--hd-border, transparent);
    /* Dialogs: like ha-dashboard's sheets with the shared theme. */
    --fp-sheet: var(--hd-bg, var(--fp-card));
    --fp-sheet-radius: var(--hd-radius-sheet, 16px);
    --fp-veil: var(--hd-veil, rgba(0, 0, 0, 0.6));
    --fp-font: var(--hd-font, var(--paper-font-body1_-_font-family, inherit));
  }
`;

export const SHARED_CSS = TOKENS_CSS + `
  /* Embedded in a host dashboard: the host draws the frame, so the card is just its content. */
  :host([embedded]) ha-card {
    background: none; border: none; box-shadow: none; padding: 0;
    --ha-card-background: transparent; --ha-card-border-width: 0; --ha-card-box-shadow: none;
  }
  button {
    font: inherit; cursor: pointer; border: none; border-radius: var(--fp-control-radius);
    padding: 8px 16px; background: var(--fp-accent); color: var(--fp-on-accent);
  }
  button.secondary {
    background: transparent; color: var(--fp-ink);
    border: 1px solid var(--fp-border);
  }
  button.danger { background: var(--fp-danger); color: #fff; }
  button.danger-outline {
    background: transparent; color: var(--fp-danger); border: 1px solid var(--fp-danger);
  }
  button:disabled { opacity: 0.5; cursor: default; }
  input, textarea {
    font: inherit; box-sizing: border-box; width: 100%; padding: 9px 12px; border-radius: 8px;
    border: 1px solid var(--fp-border); background: var(--fp-card);
    color: var(--fp-ink);
  }
  .placeholder {
    display: flex; align-items: center; justify-content: center;
    background: var(--fp-raised); color: var(--fp-ink2);
    font-size: 40px;
  }
  .status { font-size: 14px; color: var(--fp-ink2); margin: 8px 0 0; }
  .status.error { color: var(--fp-danger); }
  .badge {
    display: inline-block; font-size: 12px; padding: 2px 8px; border-radius: var(--fp-tag-radius);
    background: var(--fp-raised); color: var(--fp-ink2);
  }
  .cat {
    display: inline-flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 500;
    padding: 2px 9px; border-radius: var(--fp-tag-radius); line-height: 1.5; white-space: nowrap;
    background: color-mix(in srgb, var(--cat) 16%, transparent);
    color: color-mix(in srgb, var(--cat) 75%, var(--fp-ink));
    border: 1px solid color-mix(in srgb, var(--cat) 35%, transparent);
  }
  .cat.dot::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--cat); }
  .time { white-space: nowrap; }
  .offer-tag {
    font: inherit; cursor: pointer; display: inline-flex; align-items: center; gap: 4px;
    font-size: 12px; font-weight: 600; line-height: 1.4; padding: 1px 7px; border-radius: 4px; text-align: left;
    background: #ffd21f; color: #2a2100; border: none; white-space: nowrap; flex: none;
  }
  .offer-tag b { color: #c62828; font-weight: 700; }
  .offer-tag.weak { background: color-mix(in srgb, #ffd21f 35%, var(--card-background-color, #fff)); color: var(--fp-ink); }
  .offer-tag.weak b { color: inherit; }
  .offer-pop {
    margin: 4px 0 6px; padding: 8px 10px; border-radius: 8px; font-size: 12px; line-height: 1.45;
    background: var(--fp-raised); display: grid; gap: 2px;
  }
  .offer-pop .r { display: flex; justify-content: space-between; gap: 12px; }
  .offer-pop .r > :last-child { text-align: right; }
  .offer-pop .k { color: var(--fp-ink2); }
`;

/** A row of chips to swipe sideways, instead of several rows. */
export const CHIP_ROW_CSS = `
  .chip-row { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; margin: 0 -16px; padding: 0 16px;
    /* Fade out at the card's edges, so a row that goes on looks scrollable rather than cut off. */
    -webkit-mask-image: linear-gradient(90deg, transparent, #000 16px, #000 calc(100% - 40px), transparent);
    mask-image: linear-gradient(90deg, transparent, #000 16px, #000 calc(100% - 40px), transparent); }
  .chip-row::-webkit-scrollbar { display: none; }
  .chip-row > * { flex: none; white-space: nowrap; }
`;

let scrollLocks = 0;
let scrollKept = null;

/**
 * Keep the page behind a full-screen view from scrolling. Returns the
 * function that lets it go. Views on top of each other each hold one.
 */
export function lockScroll() {
  const root = document.documentElement;
  if (scrollLocks++ === 0) {
    scrollKept = [root.style.overflow, document.body.style.overflow];
    root.style.overflow = "hidden";
    document.body.style.overflow = "hidden";
  }
  let held = true;
  return () => {
    if (!held) return;
    held = false;
    if (--scrollLocks === 0) [root.style.overflow, document.body.style.overflow] = scrollKept;
  };
}

/** Round icon button for the recipe view's corner; HA's mdi icon if available. */
export function cornerButton(icon, fallback, label) {
  const button = el("button", { attrs: { type: "button", "aria-label": label, title: label } });
  if (customElements.get("ha-icon")) {
    button.append(el("ha-icon", { attrs: { icon } }));
  } else {
    button.textContent = fallback;
  }
  return button;
}

export function recipeImage(recipe, cls) {
  const src = safeUrl(recipe.image_url);
  const placeholder = () => el("div", { cls: `placeholder ${cls || ""}`, text: "🍽" });
  if (!src) return placeholder();
  const img = el("img", {
    cls: cls || "",
    attrs: { src, alt: "", loading: "lazy", referrerpolicy: "no-referrer" },
  });
  img.addEventListener("error", () => img.replaceWith(placeholder()), { once: true });
  return img;
}

/** Same as the integration's name_key: casefold, single spaces. */
export function nameKey(text) {
  return text.toLowerCase().split(/\s+/).filter(Boolean).join(" ");
}

/** Find one of the integration's to-do lists, by its translation key. */
export function findListEntity(hass, key, fallback) {
  const entry = Object.values(hass?.entities || {}).find(
    (e) => e.platform === DOMAIN && e.translation_key === key
  );
  return entry ? entry.entity_id : fallback;
}

/** Whether the offers module is on: it adds its source sensor. */
export function offersEnabled(hass) {
  return Object.values(hass?.entities || {}).some(
    (e) => e.platform === DOMAIN && e.translation_key === "offers_source"
  );
}

// Quick recipes: the "fast" filter shows these, quickest first.
export const QUICK_MINUTES = 30;

/** "25 min", "1 h 30 min". */
export function formatMinutes(minutes) {
  return formatDuration(minutes * 60);
}
