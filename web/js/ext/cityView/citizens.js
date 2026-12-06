// City View "Citizens" rows: the city's people as rows of small figures (citizens.json, KOSIS).
//
//   citizensHtml(m, data) → HTML      the rows (placeholders for the figure canvases)
//   mountCitizens(host, m, data)       paints the figures and wires the hover / focus read-out
//
// Each row: N figures (workforce 20, ages 10, commute 10 from the file; education and households 10, rounded here
// with the same largest-remainder method), a caption ("each figure ≈ 72K workers"), a read-out line that a hovered or
// focused figure fills ("3 in 10 commuters in Seoul take the subway or a train (KR: 1 in 9)"), and a thin national
// bar for comparison. A missing row is said so, never drawn as zeros.
import { esc, int, pct } from "../../format.js";
import { compact } from "./fmt.js";
import { CATEGORY_COLOR, figureCanvas, loadPainter } from "./figures.js";
import { t as tr, KO, plural } from "../../i18n.js";

const ROWS = [
  { id: "workforce", title: tr("Workforce"), sub: tr("by occupation"), noun: ["worker", tr("workers")], n: null },
  { id: "age", title: tr("Generations"), sub: tr("by age"), noun: ["resident", tr("residents")], n: null },
  { id: "commute", title: tr("Commute"), sub: tr("how commuters get to work"), noun: ["commuter", tr("commuters")], n: null },
  { id: "education", title: tr("Education"), sub: tr("Korean adults 25 and over"), noun: ["adult", tr("adults 25+")], n: 10 },
  { id: "households", title: tr("Households"), sub: tr("who lives together"), noun: ["household", tr("households")], n: 10 },
];

// [singular verb phrase, plural verb phrase] per category, for "1 in 7 workers in X is …" / "7 in 10 … are …".
const PHRASE = {
  workforce: {
    executive: ["is a manager or professional", "are managers or professionals"],
    clerk: ["works in an office", "work in offices"],
    service: ["works in services or sales", "work in services or sales"],
    farmer: ["farms, fishes or works in forestry", "farm, fish or work in forestry"],
    maker: ["is a craft, machine or assembly worker", "are craft, machine or assembly workers"],
    builder: ["is a labourer, cleaner or guard", "are labourers, cleaners or guards"],
  },
  age: {
    child: ["is a child (under 18)", "are children (under 18)"],
    young: ["is a young adult (18–34)", "are young adults (18–34)"],
    midlife: ["is middle-aged (35–64)", "are middle-aged (35–64)"],
    elder: ["is 65 or older", "are 65 or older"],
  },
  commute: {
    car: ["drives (a car, van or truck)", "drive (a car, van or truck)"],
    bus: ["takes a bus or shuttle", "take a bus or shuttle"],
    rail: ["takes the subway or a train", "take the subway or a train"],
    multi: ["combines several modes (e.g. bus + subway)", "combine several modes (e.g. bus + subway)"],
    walk: ["walks to work", "walk to work"],
    other: ["bikes, scoots, takes a taxi or another way", "bike, scoot, take a taxi or another way"],
  },
  education: {
    less_than_hs: ["went no further than middle school", "went no further than middle school"],
    high_school: ["went as far as high school", "went as far as high school"],
    some_college: ["went to a junior college, or to university without a degree", "went to a junior college, or to university without a degree"],
    bachelors: ["has a university degree (and no higher)", "have a university degree (and no higher)"],
    graduate: ["went to graduate school", "went to graduate school"],
  },
  households: {
    one_person: ["is one person living alone", "are one person living alone"],
    couple: ["is a couple on their own", "are couples on their own"],
    family: ["is a couple with children", "are couples with children"],
    single_parent: ["is a single parent with children", "are single parents with children"],
    multigen: ["spans three generations or more", "span three generations or more"],
    other_household: ["is another kind (siblings, grandparents with grandchildren, unrelated people…)", "are other kinds (siblings, grandparents with grandchildren, unrelated people…)"],
  },
};

// Short legend labels (the file's labels are long).
const SHORT = {
  workforce: { executive: "Professionals", clerk: "Office", service: "Service & sales", farmer: "Farm", maker: "Makers", builder: "Labourers" },
  age: { child: "Under 18", young: "18–34", midlife: "35–64", elder: "65+" },
  commute: { car: "Car", bus: "Bus", rail: "Subway & rail", multi: "Several", walk: "Walk", other: "Bike & other" },
  education: { less_than_hs: "Middle school", high_school: "High school", some_college: "Junior college", bachelors: "University", graduate: "Graduate" },
  households: { one_person: "Alone", couple: "Couple", family: "With children", single_parent: "Single parent", multigen: "3 generations", other_household: "Other" },
};

/** Largest-remainder rounding of counts into n figures (the pipeline's method, for rows without figures). */
export function largestRemainder(counts, keys, n) {
  const tot = keys.reduce((a, k) => a + (counts[k] || 0), 0);
  if (!(tot > 0)) return null;
  const raw = keys.map((k) => ((counts[k] || 0) / tot) * n);
  const out = raw.map(Math.floor);
  let left = n - out.reduce((a, v) => a + v, 0);
  const order = raw.map((v, j) => [v - Math.floor(v), j]).sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  for (let k = 0; k < left; k++) out[order[k][1]]++;
  return Object.fromEntries(keys.map((k, j) => [k, out[j]]));
}

/** "1 in 7", "3 in 10", "fewer than 1 in 1,000". */
export function oneIn(share) {
  if (share == null || !Number.isFinite(share)) return null;
  if (share <= 0) return { text: tr("none"), plural: true };
  if (share < 0.001) return { text: tr("fewer than 1 in 1,000"), plural: false };
  if (share >= 0.3) {
    const k = Math.round(share * 10);
    return k >= 10 ? { text: tr("nearly all"), plural: true } : { text: tr("{k} in 10", { k }), plural: k !== 1 };
  }
  const n = Math.round(1 / share);
  return { text: tr("1 in {n}", { n: int(n) }), plural: false };
}

function sentence(rowId, key, share, natShare, cityName, noun, lbl) {
  const a = oneIn(share);
  if (!a) return "";
  // Korean: "서울의 종사자 중 7분의 1: 관리자·전문가 (전국: 9분의 1)" (the English verb phrases do not translate).
  if (KO) return `${cityName}의 ${noun[1]} 중 ${a.text}: ${lbl || key}${natShare != null && oneIn(natShare) ? ` (전국: ${oneIn(natShare).text})` : ""}`;
  const ph = PHRASE[rowId]?.[key] || ["is in this group", "are in this group"];
  const us = oneIn(natShare);
  const lead = a.text.charAt(0).toUpperCase() + a.text.slice(1);
  return `${lead} ${noun[1]} in ${cityName} ${a.plural ? ph[1] : ph[0]}${us ? ` (${tr("KR")}: ${us.text})` : ""}`;
}

function rowModel(rowDef, row, nat, groups, figuresN) {
  const keys = (groups[rowDef.id] || []).map((g) => g.key);
  const n = figuresN[rowDef.id] ?? rowDef.n ?? 10;
  const figs = row.figures || largestRemainder(row.counts || {}, keys, n);
  const natFigs = nat?.figures || (nat ? largestRemainder(nat.counts || {}, keys, n) : null);
  return { keys, n, figs, natFigs };
}

// Specialists by row/key from the file (ratios from unrounded shares).
function specMap(city) {
  const m = new Map();
  for (const s of city?.specialists || []) m.set(`${s.row}|${s.key}`, s);
  return m;
}

/** The Citizens rows. data = citizens.json (or null / undefined while loading). */
export function citizensHtml(m, data) {
  const c = m.city;
  if (data === undefined) return `<p class="muted cv-note">${tr("Loading the citizen mix…")}</p>`;
  if (!data || !data.cities) return `<p class="muted cv-note">${tr("The citizen mix is not available.")}</p>`;
  const row0 = data.cities[c.id];
  if (!row0) {
    return `<p class="muted cv-note">${tr("There are no citizen figures for {name}.", { name: esc(c.name) })}</p>`;
  }
  const nat = data.national || {};
  const groups = data.groups || {};
  const specs = specMap(row0);
  const label = Object.fromEntries(Object.entries(groups).map(([r, gs]) => [r, Object.fromEntries(gs.map((g) => [g.key, g.label]))]));

  // Headline: median age, degrees, one-person households, and the "great person" call-out (the strongest specialist).
  const med = row0.age?.median, usMed = nat.age?.median;
  const ba = row0.education?.bachelors_plus, usBa = nat.education?.bachelors_plus;
  const solo = row0.households?.one_person, usSolo = nat.households?.one_person;
  const chip = (v, us, fmt, lbl, tip) => (v == null ? "" : `<div class="cv-cz-chip" title="${esc(tip)}"><b>${fmt(v)}</b><span>${esc(lbl)}</span>${us != null ? `<small>${tr("KR")} ${fmt(us)}</small>` : ""}</div>`);
  const top = (row0.specialists || []).find((s) => s.ratio >= (data.rule?.specialist_high ?? 1.5));
  const topRow = ROWS.find((r) => r.id === top?.row);
  const great = top && topRow ? `<div class="cv-great" style="--fc:${esc(CATEGORY_COLOR[top.row]?.[top.key] || "#c9a45c")}">
      <span class="cv-great-fig" data-great="${esc(top.row)}|${esc(top.key)}" aria-hidden="true"></span>
      <div><small>${tr("Standout citizens")}</small><b>${esc(label[top.row]?.[top.key] || top.key)}</b>
      <span>${tr("{pct} of {noun} here, {nat} nationally: {x}× the national share.", { pct: pct(top.share, 1), noun: esc(topRow.noun[1]), nat: pct(top.national, 1), x: top.ratio.toFixed(1) })}</span></div></div>` : "";

  const rows = ROWS.map((rd) => {
    const row = row0[rd.id];
    const head = `<div class="cv-cz-h"><b>${esc(rd.title)}</b><span>${esc(rd.sub)}</span></div>`;
    if (!row) {
      return `<div class="cv-cz-row missing" data-row="${rd.id}">${head}
        <p class="muted cv-note">${tr("No figure for {name} in this table, so this row is left out.", { name: esc(c.name) })}</p></div>`;
    }
    const { keys, n, figs, natFigs } = rowModel(rd, row, nat[rd.id], groups, data.figures || {});
    if (!figs) return `<div class="cv-cz-row missing" data-row="${rd.id}">${head}<p class="muted cv-note">${tr("No counts for this row.")}</p></div>`;
    const per = row.total / n;
    const cells = [];
    for (const k of keys) {
      for (let j = 0; j < (figs[k] || 0); j++) {
        const sp = specs.get(`${rd.id}|${k}`);
        const mark = sp ? (sp.ratio >= 1 ? "up" : "down") : "";
        // One tab stop per category (its first figure), not one per figure.
        cells.push(`<span class="cv-fig${mark ? ` ${mark}` : ""}" tabindex="${j ? -1 : 0}" role="img" data-k="${esc(k)}" aria-label="${esc(label[rd.id]?.[k] || k)}"></span>`);
      }
    }
    // Legend: every category, with its share, the national share and a chevron for specialists. Categories that
    // round to no figure are still listed (greyed), so nothing silently disappears.
    const legend = keys.map((k) => {
      const sh = row.shares?.[k], us = nat[rd.id]?.shares?.[k];
      const sp = specs.get(`${rd.id}|${k}`);
      const chev = sp ? `<em class="${sp.ratio >= 1 ? "up" : "down"}" title="${tr("{x}× the national share", { x: sp.ratio.toFixed(1) })}">${sp.ratio >= 1 ? "▲" : "▼"}</em>` : "";
      return `<span class="cv-cz-k${figs[k] ? "" : " zero"}" data-k="${esc(k)}" title="${esc(label[rd.id]?.[k] || k)}: ${sh != null ? pct(sh, 1) : "–"}${us != null ? ` (${tr("KR")} ${pct(us, 1)})` : ""}${figs[k] ? "" : `. ${tr("Rounds to no figure.")}`}"><i style="background:${esc(CATEGORY_COLOR[rd.id]?.[k] || "#888")}"></i>${esc(tr(SHORT[rd.id]?.[k] || k))} <small>${sh != null ? pct(sh, 0) : "–"}</small>${chev}</span>`;
    }).join("");
    // National comparison bar (shares), aligned with the figures' order.
    const usBar = nat[rd.id]?.shares ? `<div class="cv-cz-us" title="${tr("National mix, same order")}"><span>${tr("KR")}</span><div>${keys.map((k) => {
      const s = nat[rd.id].shares[k] || 0;
      return s > 0 ? `<i style="flex:${s};background:${esc(CATEGORY_COLOR[rd.id]?.[k] || "#888")}" title="${esc(tr(SHORT[rd.id]?.[k] || k))}: ${tr("{pct} nationally", { pct: pct(s, 1) })}"></i>` : "";
    }).join("")}</div></div>` : "";
    const cap = `${tr("Each figure ≈ {n} {noun}", { n: compact(per), noun: rd.noun[1] })} · ${tr("{n} in all", { n: compact(row.total) })}${rd.n && !row.figures ? ` · ${tr("rounded here")}` : ""}${row.withheld ? ` · ${plural(row.withheld, "{n} small cell withheld", "{n} small cells withheld")}` : ""}`;
    const extra = rd.id === "age" && med != null ? ` · ${tr("median age")} ${med.toFixed(1)}${usMed != null ? ` (${tr("KR")} ${usMed.toFixed(1)})` : ""}` : "";
    return `<div class="cv-cz-row" data-row="${rd.id}" style="--n:${n}">${head}
      <div class="cv-figs" role="group" aria-label="${esc(rd.title)}: ${keys.filter((k) => figs[k]).map((k) => tr("{a} of {n} {what}", { a: figs[k], n, what: tr(SHORT[rd.id]?.[k] || k) })).join(", ")}">${cells.join("")}</div>
      ${usBar}
      <div class="cv-cz-out" aria-live="polite" data-default="${esc(cap + extra)}">${esc(cap + extra)}</div>
      <div class="cv-cz-legend">${legend}</div>
    </div>`;
  }).join("");

  return `
    <div class="cv-cz-top">
      ${chip(med, usMed, (v) => v.toFixed(1), tr("median age"), tr("Median age of registered residents (November 2026)"))}
      ${chip(ba, usBa, (v) => pct(v, 0), tr("have a degree"), tr("Korean adults 25+ with a university degree or higher (2025 census)"))}
      ${chip(solo, usSolo, (v) => pct(v, 0), tr("live alone"), tr("One-person households, share of all households (2025 census)"))}
    </div>
    ${great}
    <div class="cv-cz">${rows}</div>
    <p class="cv-note">${tr("KOSIS: occupations from the Regional Employment Survey (a sample survey, {period}); ages from resident registration (November 2026); commuting, education and households from the {year} census. Figures are rounded (largest remainder) so each row adds up; hover or tap a figure for its share. ▲▼ = at least 1.5× or at most 0.67× the national share. Commute counts commuters, not all residents; withheld census cells (small counts) count as 0.", { period: esc(data.vintage?.split(";")[0]?.replace("Regional Employment Survey ", "").replace("지역별고용조사 ", "") || ""), year: esc(String(data.year || 2025)) })}</p>`;
}

/** Paint the figure canvases and wire the read-outs. */
export function mountCitizens(host, m, data) {
  if (!host || !data?.cities?.[m.city.id]) return;
  const row0 = data.cities[m.city.id];
  const nat = data.national || {};
  const dpr = Math.min(3, Math.max(1, Math.round((devicePixelRatio || 1) * 2) / 2));
  const paintAll = () => {
    host.querySelectorAll(".cv-cz-row[data-row]").forEach((rowEl) => {
      const rid = rowEl.dataset.row;
      rowEl.querySelectorAll(".cv-fig").forEach((el) => {
        const src = figureCanvas(rid, el.dataset.k, 36, dpr);
        const cv = document.createElement("canvas");
        cv.width = src.width;
        cv.height = src.height;
        cv.getContext("2d").drawImage(src, 0, 0);
        el.replaceChildren(cv);
      });
    });
    const g = host.querySelector("[data-great]");
    if (g) {
      const [rid, k] = g.dataset.great.split("|");
      const src = figureCanvas(rid, k, 36, dpr);
      const cv = document.createElement("canvas");
      cv.width = src.width;
      cv.height = src.height;
      cv.getContext("2d").drawImage(src, 0, 0);
      g.replaceChildren(cv);
    }
  };
  paintAll();
  // Once the citizen painter (render/art/people.js) loads, repaint the figures.
  loadPainter().then(() => { if (host.isConnected) paintAll(); });

  host.querySelectorAll(".cv-cz-row[data-row]").forEach((rowEl) => {
    const rid = rowEl.dataset.row;
    const rd = ROWS.find((r) => r.id === rid);
    const row = row0[rid];
    const out = rowEl.querySelector(".cv-cz-out");
    if (!row || !out) return;
    const show = (k) => {
      rowEl.querySelectorAll("[data-k]").forEach((el) => el.classList.toggle("lit", el.dataset.k === k));
      rowEl.classList.toggle("focus", !!k);
      if (!k) {
        out.textContent = out.dataset.default;
        out.classList.remove("on");
        return;
      }
      const sh = row.shares?.[k], us = nat[rid]?.shares?.[k];
      const lbl = (data.groups?.[rid] || []).find((g) => g.key === k)?.label;
      out.innerHTML = `${esc(sentence(rid, k, sh, us, m.city.name, rd.noun, lbl))}<small>${tr("{pct} here", { pct: sh != null ? pct(sh, 1) : "–" })}${us != null ? ` · ${tr("{pct} nationally", { pct: pct(us, 1) })}` : ""}${row.counts?.[k] != null ? ` · ${tr("≈{n} people", { n: compact(row.counts[k]) })}` : ""}</small>`;
      out.classList.add("on");
    };
    let pinned = null;
    rowEl.addEventListener("pointerover", (e) => {
      const el = e.target.closest("[data-k]");
      if (el && rowEl.contains(el)) show(el.dataset.k);
    });
    rowEl.addEventListener("pointerleave", () => show(pinned));
    rowEl.addEventListener("focusin", (e) => {
      const el = e.target.closest("[data-k]");
      if (el) show(el.dataset.k);
    });
    rowEl.addEventListener("focusout", () => show(pinned));
    // A tap pins the category (phones have no hover); another tap on it lets go.
    rowEl.addEventListener("click", (e) => {
      const el = e.target.closest("[data-k]");
      if (!el) return;
      pinned = pinned === el.dataset.k ? null : el.dataset.k;
      show(pinned);
    });
  });
}
