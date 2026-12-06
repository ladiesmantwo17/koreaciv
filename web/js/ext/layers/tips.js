// Hover tooltips for the map-art layers (HTML strings; every data value is escaped). Each says where the number comes
// from and the caveat that matters for it (FAF values are model estimates; bases have no published headcount; the
// trade arc is a drawing aid; curated landmarks are an editorial pick).
import { esc, compact, int, pct, money } from "../../format.js";
import { KO, t as tr } from "../../i18n.js";
import { FORT_KINDS, fortKind, WONDER_KINDS } from "../../render/art/sites.js";
import { MODE_STYLE } from "../../render/art/improvements.js";

const muted = (s) => `<span class="muted">${s}</span>`;
const num = (n, d = 1) => (n == null || !Number.isFinite(n) ? "–" : compact(n));

function usd(n) {
  if (n == null || !Number.isFinite(n)) return "–";
  if (KO) return money(n);
  const a = Math.abs(n);
  if (a >= 1e12) return `₩${(n / 1e12).toFixed(2)} trillion`;
  if (a >= 1e9) return `₩${(n / 1e9).toFixed(a >= 1e10 ? 1 : 2)} billion`;
  if (a >= 1e6) return `₩${(n / 1e6).toFixed(1)} million`;
  return `₩${int(n)}`;
}

const HUB_NAME = { L: tr("Large airport (10M+ passengers)"), M: tr("Medium airport (1M+ passengers)"), S: tr("Small airport") };

export const tips = {
  port(p, m) {
    const yr = p.year ?? "";
    const lines = [
      `<b>${esc(p.name)}</b> ${muted(`${esc(p.name_ko || "")} · ${esc(p.state || "")}`)}`,
      tr("#{rank} by ship tonnage · {gt} gross tons of ships in and out ({year})", { rank: esc(p.rank), gt: `<b>${num(p.gt)}</b>`, year: esc(yr) }),
    ];
    if (p.calls != null) lines.push(tr("{n} ship calls", { n: int(p.calls) }));
    lines.push(muted(tr("Ministry of Oceans and Fisheries (KOSIS): ship traffic, not cargo. Location: Wikidata.")));
    return lines.join("<br>");
  },
  airport(a) {
    const lines = [`<b>${esc(a.id)} · ${esc(a.name)}</b> ${muted(esc([a.name_ko, a.state].filter(Boolean).join(" · ")))}`];
    if (a.hub) lines.push(esc(HUB_NAME[a.hub] || a.hub));
    if (a.passengers != null) lines.push(tr("{n} passengers (arriving and departing) in {year}", { n: `<b>${num(a.passengers)}</b>`, year: esc(a.year) }));
    if (a.flights != null) lines.push(`${tr("{n} flights", { n: int(a.flights) })} · ${a.cargo_t != null ? tr("{n} t of cargo", { n: num(a.cargo_t) }) : ""}`);
    lines.push(muted(tr("Airport statistics via KOSIS. Location: Wikidata.")));
    return lines.join("<br>");
  },
  fort(f, m) {
    const comp = m.data.military?.components?.find((c) => c.id === f.component);
    const name = comp?.name || FORT_KINDS[fortKind(f.component)]?.name || "Defense site";
    const tier = { major: "Major installation", base: "Base", site: "Site" }[f.tier] || "";
    const status = { act: "", semi: " · semi-active", care: " · caretaker status" }[f.status] ?? "";
    const lines = [
      `<b>${esc(f.name)}</b> ${muted(esc(f.state || ""))}`,
      `${esc(name)}${f.joint ? " · joint base" : ""} · ${esc(tier)}${esc(status)}`,
    ];
    if (f.area_km2 != null) lines.push(`Boundary ${int(f.area_km2)} km²`);
    lines.push(muted("DoD MIRTA. Sized by boundary area: no per-base headcount is published."));
    return lines.join("<br>");
  },
  range(r, m) {
    const comp = m.data.military?.components?.find((c) => c.id === r.component);
    return [
      `<b>${esc(r.name)}</b> ${muted(esc(r.state || ""))}`,
      `Restricted ground · ${esc(comp?.name || "")} · ${int(r.area_km2)} km²`,
      muted("One of the 30 largest DoD boundaries (MIRTA), drawn on the hexes it covers."),
    ].join("<br>");
  },
  wonder(x, m) {
    const k = tr(WONDER_KINDS[x.kind]?.name || "Wonder");
    const rule = m.data.wonders?.rules?.find((r) => r.id === x.rule);
    const mt = x.metrics || {};
    const lines = [`<b>${esc(x.name)}</b> ${muted(esc([x.name_ko, x.state].filter(Boolean).join(" · ")))}`];
    if (x.rule === "world_heritage") {
      lines.push(`${esc(k)} · ${tr("UNESCO World Heritage")}${mt.inscribed ? `, ${tr("inscribed {year}", { year: esc(mt.inscribed) })}` : ""}`);
    } else {
      lines.push(`${esc(k)} · ${tr("#{rank} by visitors among national parks", { rank: esc(x.rank) })}`);
      if (mt.visits != null) lines.push(tr("{n} visitors ({year})", { n: `<b>${num(mt.visits)}</b>`, year: esc(mt.year) }));
    }
    if (rule?.text) lines.push(muted(esc(rule.text)));
    return lines.join("<br>");
  },
  route(rt, m) {
    const r = rt.route;
    const t = m.data.trade || {};
    const a = rt.a?.short || rt.a?.name || r.a, b = rt.b?.short || rt.b?.name || r.b;
    const modes = Object.entries(r.modes || {}).filter(([, v]) => v >= 0.05).sort((p, q) => q[1] - p[1])
      .map(([k, v]) => `${esc(MODE_STYLE[k]?.label || k)} ${Math.round(v * 100)}%`).join(" · ");
    const com = t.commodities?.[r.top_commodity];
    const lines = [
      `<b>${esc(a)} ⇄ ${esc(b)}</b> ${muted(`trade route #${esc(r.rank)}`)}`,
      `<b>${usd(r.value_musd * 1e6)}</b> of freight a year, ${num(r.tons_k * 1e3)} short tons (FAF ${esc(t.year ?? "")} estimate)`,
    ];
    if (modes) lines.push(modes);
    if (com) lines.push(`Top commodity: ${esc(com)}`);
    lines.push(muted("Both directions summed. Drawn as an arc between each zone's largest city: FAF records where freight starts and ends, not its route."));
    return lines.join("<br>");
  },
};
