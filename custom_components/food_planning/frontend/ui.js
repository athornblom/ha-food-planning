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

export const SHARED_CSS = `
  :host { --fp-radius: var(--ha-card-border-radius, 12px); --fp-danger: var(--error-color, #db4437); }
  button {
    font: inherit; cursor: pointer; border: none; border-radius: 999px;
    padding: 8px 16px; background: var(--primary-color); color: var(--text-primary-color, #fff);
  }
  button.secondary {
    background: transparent; color: var(--primary-text-color);
    border: 1px solid var(--divider-color);
  }
  button.danger { background: var(--fp-danger); color: #fff; }
  button.danger-outline {
    background: transparent; color: var(--fp-danger); border: 1px solid var(--fp-danger);
  }
  button:disabled { opacity: 0.5; cursor: default; }
  input, textarea {
    font: inherit; box-sizing: border-box; width: 100%; padding: 9px 12px; border-radius: 8px;
    border: 1px solid var(--divider-color); background: var(--card-background-color);
    color: var(--primary-text-color);
  }
  .placeholder {
    display: flex; align-items: center; justify-content: center;
    background: var(--secondary-background-color); color: var(--secondary-text-color);
    font-size: 40px;
  }
  .status { font-size: 14px; color: var(--secondary-text-color); margin: 8px 0 0; }
  .status.error { color: var(--fp-danger); }
  .badge {
    display: inline-block; font-size: 12px; padding: 2px 8px; border-radius: 999px;
    background: var(--secondary-background-color); color: var(--secondary-text-color);
  }
  .cat {
    display: inline-flex; align-items: center; gap: 4px; font-size: 12px; font-weight: 500;
    padding: 2px 9px; border-radius: 999px; line-height: 1.5; white-space: nowrap;
    background: color-mix(in srgb, var(--cat) 16%, transparent);
    color: color-mix(in srgb, var(--cat) 75%, var(--primary-text-color));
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
  .offer-tag.weak { background: color-mix(in srgb, #ffd21f 35%, var(--card-background-color, #fff)); color: var(--primary-text-color); }
  .offer-tag.weak b { color: inherit; }
  .offer-pop {
    margin: 4px 0 6px; padding: 8px 10px; border-radius: 8px; font-size: 12px; line-height: 1.45;
    background: var(--secondary-background-color); display: grid; gap: 2px;
  }
  .offer-pop .r { display: flex; justify-content: space-between; gap: 12px; }
  .offer-pop .r > :last-child { text-align: right; }
  .offer-pop .k { color: var(--secondary-text-color); }
`;

/** A row of chips to swipe sideways, instead of several rows. */
export const CHIP_ROW_CSS = `
  .chip-row { display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; margin: 0 -16px; padding: 0 16px; }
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
