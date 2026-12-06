// City View gu tile map: one hex per gu (and gun) of a city made of several si-gun-gu (gutiles.json for the layout,
// counties.json for the figures). Tiles are coloured by the chosen measure; clicking or focusing a tile shows its
// figures below the map. A gu with no figure for a measure (Incheon's 2026 gu in the 2025 census) is hatched and
// says "no figure yet", never drawn as 0.
import { esc, int, pct } from "../../format.js";
import { compact } from "./fmt.js";
import { t as tr } from "../../i18n.js";

const MEASURES = [
  { key: "density", label: tr("People per km²"), fmt: (v) => int(v) },
  { key: "ageing", label: tr("Aged 65+"), fmt: (v) => pct(v, 1) },
  { key: "growth", label: tr("Population change 2021–25"), fmt: (v) => `${v >= 0 ? "+" : ""}${pct(v, 1)}`, diverging: true },
  { key: "home_price", label: tr("Home prices, 5-year change"), fmt: (v) => `${v >= 0 ? "+" : ""}${pct(v, 1)}`, diverging: true },
  { key: "bachelors", label: tr("University degree (25+)"), fmt: (v) => pct(v, 0) },
];
// The read-out under the map: every field that has a value; the others are listed as "no figure yet".
const FIELDS = [
  ["population", tr("Residents"), (v) => int(v)],
  ["density", tr("People per km²"), (v) => int(v)],
  ["growth", tr("Population change 2021–25"), (v) => `${v >= 0 ? "+" : ""}${pct(v, 1)}`],
  ["age", tr("Median age"), (v) => v.toFixed(1)],
  ["ageing", tr("Aged 65+"), (v) => pct(v, 1)],
  ["extinction", tr("Extinction-risk index"), (v) => v.toFixed(2)],
  ["tfr", tr("Fertility rate"), (v) => v.toFixed(2)],
  ["bachelors", tr("University degree (25+)"), (v) => pct(v, 1)],
  ["unemployment", tr("Unemployment"), (v) => pct(v, 1)],
  ["home_price", tr("Home prices, 5-year change"), (v) => `${v >= 0 ? "+" : ""}${pct(v, 1)}`],
  ["foreign_born", tr("Foreign residents"), (v) => pct(v, 1)],
];
const R = 22; // hex circumradius in SVG units
const SQ3 = Math.sqrt(3);
const LOW = [42, 52, 72], HIGH = [232, 196, 104], NEG = [96, 150, 220];

const mix = (a, b, t) => `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * t)).join(",")})`;
const shortName = (n) => String(n || "").replace(/-(gu|gun)$/, "");

function rowsOf(data, ids) {
  const col = Object.fromEntries(data.columns.map((k, j) => [k, j]));
  const out = new Map();
  for (const r of data.rows) if (ids.has(r[col.geoid])) out.set(r[col.geoid], Object.fromEntries(data.columns.map((k, j) => [k, r[j]])));
  return out;
}

function colourer(measure, vals) {
  const xs = vals.filter((v) => v != null);
  if (!xs.length) return () => null;
  if (measure.diverging) {
    const m = Math.max(...xs.map(Math.abs)) || 1;
    return (v) => (v == null ? null : v >= 0 ? mix(LOW, HIGH, Math.min(1, v / m)) : mix(LOW, NEG, Math.min(1, -v / m)));
  }
  const lo = Math.min(...xs), hi = Math.max(...xs);
  return (v) => (v == null ? null : mix(LOW, HIGH, hi > lo ? (v - lo) / (hi - lo) : 0.5));
}

/** The tile map's HTML, or null when the city has no tile layout (a single si-gun-gu). */
export function guTilesHtml(m, tiles, counties, measureKey = "density") {
  const layout = tiles?.cities?.[m.city.id];
  if (!layout || !counties?.rows) return null;
  const rows = rowsOf(counties, new Set(layout.map((t) => t.geoid)));
  const measure = MEASURES.find((x) => x.key === measureKey) || MEASURES[0];
  const colour = colourer(measure, layout.map((t) => rows.get(t.geoid)?.[measure.key]));
  const pts = layout.map((t) => ({ ...t, x: R * SQ3 * (t.q + t.r / 2), y: R * 1.5 * t.r }));
  const minX = Math.min(...pts.map((p) => p.x)) - R, maxX = Math.max(...pts.map((p) => p.x)) + R;
  const minY = Math.min(...pts.map((p) => p.y)) - R, maxY = Math.max(...pts.map((p) => p.y)) + R;
  const corner = (x, y) => Array.from({ length: 6 }, (_, i) => {
    const a = (Math.PI / 180) * (60 * i - 30);
    return `${(x + (R - 1) * Math.cos(a)).toFixed(1)},${(y + (R - 1) * Math.sin(a)).toFixed(1)}`;
  }).join(" ");
  const hexes = pts.map((p) => {
    const r = rows.get(p.geoid) || {};
    const v = r[measure.key];
    const fill = colour(v);
    const name = r.name || p.geoid;
    const tip = `${name}${r.name_ko ? ` (${r.name_ko})` : ""}: ${v == null ? tr("no figure yet") : measure.fmt(v)}`;
    return `<g class="cv-gu" data-gu="${esc(p.geoid)}" tabindex="0" role="button" aria-label="${esc(tip)}">
      <title>${esc(tip)}</title>
      <polygon points="${corner(p.x, p.y)}" fill="${fill || "url(#cv-gu-none)"}"/>
      <text x="${p.x.toFixed(1)}" y="${(p.y + 3).toFixed(1)}"${shortName(name).length > 7 ? ` style="font-size:${(52 / shortName(name).length).toFixed(1)}px"` : ""}>${esc(shortName(name))}</text></g>`;
  }).join("");
  const options = MEASURES.map((x) => `<option value="${x.key}"${x.key === measure.key ? " selected" : ""}>${esc(x.label)}</option>`).join("");
  return `<div class="cv-gutiles" data-measure="${esc(measure.key)}">
    <label class="cv-gu-pick">${tr("Colour by")} <select data-gu-measure>${options}</select></label>
    <svg viewBox="${minX.toFixed(1)} ${minY.toFixed(1)} ${(maxX - minX).toFixed(1)} ${(maxY - minY).toFixed(1)}" role="group" aria-label="${esc(tr("{name}: one hex per gu, in their real arrangement (north up)", { name: m.city.name }))}">
      <defs><pattern id="cv-gu-none" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <rect width="6" height="6" fill="#2a2f3a"/><line x1="0" y1="0" x2="0" y2="6" stroke="#4a5060" stroke-width="2"/></pattern></defs>
      ${hexes}</svg>
    <div class="cv-gu-out" aria-live="polite"><p class="muted cv-note">${tr("Tap or hover a hex for that gu's figures.")}</p></div>
    <p class="cv-note">${tr("One hex per gu and gun, placed roughly where it lies (outlying gun pulled in). Hatched: no figure yet (Incheon's gu created in 2026 have none in the 2025 census).")} ${esc(counties.vintage || "")}.</p>
  </div>`;
}

function detail(r) {
  const have = FIELDS.filter(([k]) => r[k] != null);
  const missing = FIELDS.filter(([k]) => r[k] == null).map(([, l]) => l);
  return `<div class="cv-gu-h"><b>${esc(r.name)}</b>${r.name_ko ? ` <span>${esc(r.name_ko)}</span>` : ""}${r.land_km2 != null ? ` <small>${compact(r.land_km2)} km²</small>` : ""}</div>
    <dl class="cv-gu-dl">${have.map(([k, l, f]) => `<dt>${esc(l)}</dt><dd>${esc(f(r[k]))}</dd>`).join("")}</dl>
    ${missing.length ? `<p class="muted cv-note">${tr("No figure yet: {list}.", { list: esc(missing.join(", ")) })}</p>` : ""}`;
}

/** Wire the tiles: hover, focus or tap shows a gu; the select recolours (re-rendering through rerender(key)). */
export function mountGuTiles(host, m, tiles, counties, rerender) {
  const root = host?.querySelector(".cv-gutiles");
  if (!root) return;
  const rows = rowsOf(counties, new Set((tiles.cities[m.city.id] || []).map((t) => t.geoid)));
  const out = root.querySelector(".cv-gu-out");
  let pinned = null;
  const show = (id) => {
    root.querySelectorAll(".cv-gu").forEach((g) => g.classList.toggle("lit", g.dataset.gu === id));
    if (id && rows.get(id)) out.innerHTML = detail(rows.get(id));
  };
  root.querySelectorAll(".cv-gu").forEach((g) => {
    g.addEventListener("pointerenter", () => show(g.dataset.gu));
    g.addEventListener("pointerleave", () => show(pinned));
    g.addEventListener("focus", () => show(g.dataset.gu));
    g.addEventListener("click", () => { pinned = g.dataset.gu; show(pinned); });
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pinned = g.dataset.gu; show(pinned); } });
  });
  root.querySelector("[data-gu-measure]")?.addEventListener("change", (e) => rerender(e.target.value));
}
