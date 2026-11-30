/* Finding cooking times in recipe steps. */

export const TIME_WORDS = {
  en: 1, ett: 1, "två": 2, tre: 3, fyra: 4, fem: 5, sex: 6, sju: 7, "åtta": 8, nio: 9, tio: 10,
  elva: 11, tolv: 12, femton: 15, tjugo: 20, trettio: 30, fyrtio: 40, femtio: 50,
  one: 1, a: 1, an: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8,
  nine: 9, ten: 10, twelve: 12, fifteen: 15, twenty: 20, thirty: 30, forty: 40, fifty: 50,
};

export const UNIT_HOURS = "timmar|timmen|timme|tim|hours|hour|hrs|hr|h";

export const UNIT_MINUTES = "minuterna|minuter|minuten|minut|min|minutes|minute|mins";

export const UNIT_SECONDS = "sekunder|sekund|sek|seconds|second|secs|sec";

export const TIME_RE = (() => {
  const words = Object.keys(TIME_WORDS).sort((a, b) => b.length - a.length).join("|");
  const num = `(\\d+(?:[.,]\\d+)?(?:\\s*½)?|½|${words})`;
  // Not a time to wait: "två minuter kortare än anvisat", "5 min less".
  const relative =
    "(?!\\s+(?:kortare|längre|mindre|tidigare|senare|" +
    "shorter|longer|less|earlier|later)(?![\\p{L}]))";
  const end = `(?![\\p{L}\\d])${relative}`;
  const main =
    `(?<![\\p{L}\\d])${num}(?:\\s*(?:-|–|—|till|to|or|eller)\\s*${num})?` +
    `\\s*(${UNIT_HOURS}|${UNIT_MINUTES}|${UNIT_SECONDS})${end}` +
    `(?:\\s*(?:och|and|,)?\\s*(\\d+)\\s*(?:${UNIT_MINUTES})${end})?`;
  const special = `(?<![\\p{L}\\d])(?:(?:en|ett)\\s+)?(halvtimme|halvtimma|kvart|half an hour|half hour)${end}`;
  return new RegExp(`${main}|${special}`, "giu");
})();

export function parseTimeNumber(text) {
  if (!text) return null;
  const word = TIME_WORDS[text.toLowerCase()];
  if (word !== undefined) return word;
  const half = text.includes("½");
  const digits = text.replace("½", "").replace(",", ".").trim();
  const value = (digits ? parseFloat(digits) : 0) + (half ? 0.5 : 0);
  return Number.isFinite(value) ? value : null;
}

export function unitSeconds(unit) {
  const u = unit.toLowerCase();
  if (new RegExp(`^(?:${UNIT_HOURS})$`).test(u)) return 3600;
  if (new RegExp(`^(?:${UNIT_SECONDS})$`).test(u)) return 1;
  return 60;
}

/** The sentence or clause around a match, for the timer's label. */
export function clauseAround(text, start, end, stops = /[.!?;:\n]/) {
  let from = start;
  while (from > 0 && !stops.test(text[from - 1])) from--;
  let to = end;
  while (to < text.length && !stops.test(text[to])) to++;
  let clause = text.slice(from, to).trim();
  if (clause.length > 60) clause = `${clause.slice(0, 57).trimEnd()}…`;
  return clause.charAt(0).toUpperCase() + clause.slice(1);
}

/**
 * Each step's cooking times, with labels that are unique within the recipe
 * (the labels name the timers).
 */
export function recipeDurations(steps) {
  const parsed = steps.map((step) => parseDurations(step));
  const all = parsed.flat();
  const shared = new Set(all.map((f) => f.label).filter((label, i, labels) => labels.indexOf(label) !== i));
  for (const found of all) if (shared.has(found.label)) found.label = found.short;
  const seen = new Map();
  for (const found of all) {
    const n = (seen.get(found.label) || 0) + 1;
    seen.set(found.label, n);
    if (n > 1) found.label = `${found.label} (${n})`;
  }
  return parsed;
}

/**
 * Find cooking times in a recipe step: "10 min", "25–30 minuter",
 * "1 timme och 15 minuter", "1 ½ h", "en kvart", "half an hour".
 * Returns [{ index, length, seconds, maxSeconds, label }].
 */
export function parseDurations(text) {
  const found = [];
  if (!text) return found;
  TIME_RE.lastIndex = 0;
  let match;
  while ((match = TIME_RE.exec(text))) {
    let seconds;
    let maxSeconds = null;
    if (match[5]) {
      seconds = /kvart/i.test(match[5]) ? 900 : 1800;
    } else {
      const unit = unitSeconds(match[3]);
      const low = parseTimeNumber(match[1]);
      const high = parseTimeNumber(match[2]);
      const extra = match[4] ? parseInt(match[4], 10) * 60 : 0;
      if (low === null) continue;
      seconds = Math.round(low * unit + extra);
      if (high !== null && high > low) maxSeconds = Math.round(high * unit + extra);
    }
    if (seconds < 5 || seconds > 86400) continue;
    found.push({
      index: match.index,
      length: match[0].length,
      seconds,
      maxSeconds,
      label: clauseAround(text, match.index, match.index + match[0].length),
      // Shorter, for when two times share a sentence ("bryn 3 min, sjud 15 min").
      short: clauseAround(text, match.index, match.index + match[0].length, /[.!?;:\n,]/),
    });
  }
  return found;
}

/** "10 min", "1 h 15 min", "30 s". */
export function formatDuration(seconds) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.round(seconds % 60);
  const parts = [];
  if (h) parts.push(`${h} h`);
  if (m) parts.push(`${m} min`);
  if (s && !h) parts.push(`${s} s`);
  return parts.join(" ") || "0 s";
}

/** "1:05:09" or "7:42". */
export function formatCountdown(seconds) {
  const total = Math.max(0, Math.ceil(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}
