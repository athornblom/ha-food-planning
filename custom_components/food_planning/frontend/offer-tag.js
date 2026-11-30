/* Price tags for offers. */
import { el } from "./ui.js";

/** 34.9 -> "34:90", 35 -> "35:-" (as on Swedish price signs). */
export function formatKr(value) {
  const cents = Math.round(value * 100);
  const whole = Math.floor(cents / 100);
  const rest = cents % 100;
  return rest ? `${whole}:${String(rest).padStart(2, "0")}` : `${whole}:-`;
}

/** "34:90", or "2 för 30" for multi-buy offers. */
export function offerPrice(offer, o) {
  if (offer.pieces > 1) return `${offer.pieces} ${o.pieces} ${formatKr(offer.price).replace(/:-$/, "")}`;
  return formatKr(offer.price);
}

/** "sön 15/11". */
export function formatOfferDate(iso, lang) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(lang === "en" ? "en-GB" : "sv-SE", { weekday: "short", day: "numeric", month: "numeric" });
}

/** Sorts recipes for the offer filter: real deals first, then any offer. */
export function offerScore(recipe) {
  const offers = Object.values(recipe.offers || {});
  return offers.filter((list) => list[0].deal).length * 10 + offers.length;
}

/**
 * The price-sign tag: price first, the discount next to it when the flyer
 * states it. Faded when the discount is unknown or small.
 */
export function offerTag(offer, o, { label = "", chain = false } = {}) {
  const tag = el("button", { cls: `offer-tag${offer.deal ? "" : " weak"}`, attrs: { type: "button" } });
  const parts = [`🏷${label ? ` ${label}` : ""} ${offerPrice(offer, o)}`];
  tag.append(document.createTextNode(parts.join("")));
  if (offer.discount_percent) tag.append(document.createTextNode(" "), el("b", { text: `−${offer.discount_percent} %` }));
  if (offer.member) tag.append(document.createTextNode(` ${o.plus}`));
  if (chain && offer.chain) tag.append(document.createTextNode(` ${offer.chain}`));
  tag.title = `${offer.store}: ${offer.heading}`;
  return tag;
}

/** Store, price, ordinary price and saving, end date: shown on tap. */
export function offerDetails(offers, o) {
  const [best, ...others] = offers;
  const row = (k, v) => el("div", { cls: "r" }, el("span", { cls: "k", text: k }), el("span", { text: v }));
  const box = el(
    "div",
    { cls: "offer-pop" },
    el("div", { cls: "r" }, el("strong", { text: best.store }), el("span", { text: [offerPrice(best, o), best.quantity].filter(Boolean).join(" · ") }))
  );
  if (best.discount_source === "stated" && best.ordinary_price) {
    box.append(row(o.ordinary, `${formatKr(best.ordinary_price)} · ${o.save(formatKr(best.saving || 0), best.discount_percent)}`));
  } else if (best.discount_source === "lowest_30d" && best.ordinary_price) {
    box.append(row(o.lowest, `${formatKr(best.ordinary_price)} (−${best.discount_percent} %)`));
  } else {
    box.append(el("div", { cls: "k", text: o.unknown }));
  }
  if (best.comparison) box.append(row(o.compare, best.comparison));
  const extras = [best.member ? o.member : null, best.max_per_household ? o.max(best.max_per_household) : null].filter(Boolean);
  if (extras.length) box.append(el("div", { cls: "k", text: extras.join(" · ") }));
  box.append(row(o.until, formatOfferDate(best.valid_until, o.lang)));
  for (const other of others) {
    box.append(row(`${o.also} ${other.store}`, [offerPrice(other, o), other.discount_percent ? `−${other.discount_percent} %` : null].filter(Boolean).join(" ")));
  }
  return box;
}
