// Economy advisor: GRDP by industry, city GRDP on the map, leaders, specialisation and growth vs output.
import { esc, fin, ratio, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { money, pct, int, signedPct, count3, fmtShort } from "../core/fmt.js";
import { barList, rampLegend, sizeLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, selectBox, sourcesHtml, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { icon } from "../../../ui/icon.js";
import { hasIcon } from "../../../icons.js";
import { t as tr, KO } from "../../../i18n.js";

export const METRO_MIN = 100000;
const short = (s) => String(s || "").replace(/\s*\(.*\)\s*$/, "");
const lower = (s) => (KO ? s : s.toLowerCase());
// An industry's share of a place's jobs. Establishment jobs are counted where people work, so they are divided by
// the place's establishment jobs; agriculture is employed residents (the establishment survey misses farm
// households), so it is divided by employed residents.
const jobsTotal = (o) => Object.entries(o?.jobs || {}).reduce((a, [k, v]) => (k === "agriculture" || !fin(v) ? a : a + v), 0) || null;
const jobShare = (o, k) => ratio(o?.jobs?.[k], k === "agriculture" ? o?.employed : jobsTotal(o));
const indIcon = (k) => (hasIcon(`i-${k}`) ? icon(`i-${k}`, "•", { size: 14 }) : k === "government" ? icon("i-public_admin", "🏛", { size: 14 }) : "");

export function mount(ctx) {
  const { app, data, el, link, params } = ctx;
  const nation = app.data.nation;
  const n = nation.nation || {};
  const metros = data.levels.metros;
  const rows = metros.rows;
  const gdpInd = n.gdp_by_industry || {};
  const jobInd = Object.keys(nation.industries || {});

  // --- headline -------------------------------------------------------------------------------------------------
  const topInd = Object.entries(gdpInd).filter(([, v]) => fin(v)).sort((a, b) => b[1] - a[1])[0];
  el.insertAdjacentHTML("beforeend", tiles([
    { label: tr("GDP {year}", { year: n.gdp_year || "" }), value: money(n.gdp), sub: tr("current won (sum of GRDP)") },
    { label: tr("Per person"), value: money(ratio(n.gdp, n.population)), sub: tr("GDP ÷ residents") },
    { label: tr("Top industry"), value: topInd ? short(nation.gdp_industries?.[topInd[0]] || topInd[0]) : "–", sub: topInd ? tr("{pct} of GDP", { pct: pct(topInd[1] / n.gdp) }) : "" },
  ]));

  // --- GDP by industry ------------------------------------------------------------------------------------------
  const stRows = data.levels.states.rows;
  const indBody = section(el, { title: tr("GDP by industry"), kicker: tr("South Korea"), note: tr("Value added by each industry, where the work is done (shares are of GDP, which also includes net product taxes). Hover an industry to light up the provinces where it is the biggest share of the economy; click it to rank the cities that specialise in it.") });
  const indRows = Object.entries(gdpInd).filter(([, v]) => fin(v)).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({
    key: k, label: short(nation.gdp_industries?.[k] || k), full: nation.gdp_industries?.[k], value: v, text: money(v), sub: pct(v / n.gdp), icon: indIcon(k),
  }));
  const states = app.data.states || [];
  const indBars = barList(indBody, {
    rows: indRows, ariaLabel: tr("GDP by industry"),
    onHover: (r) => {
      if (!r) return link.hover(null);
      const top = states.map((s, i) => ({ i, v: ratio(s.gdp_by_industry?.[r.key], s.gdp) })).filter((x) => fin(x.v)).sort((a, b) => b.v - a.v).slice(0, 8);
      link.hover({ states: new Set(top.map((x) => x.i)), dimOthers: true });
    },
    onClick: (r) => { setIndustry(r.key === "government" ? "public_admin" : r.key); specBody.scrollIntoView({ behavior: "smooth", block: "start" }); },
  });

  // --- map: city GRDP circles ------------------------------------------------------------------------------------
  const mapBody = section(el, { title: tr("City economies on the map"), note: tr("Each circle is a city: its area is the city's GRDP, its colour GRDP per person. Hover a circle for numbers; click to open the city.") });
  const ppDomain = robustDomain(rows.filter((r) => r.v.population >= 100000).map((r) => r.v.gdp_pc), 0.03, true) || [2e7, 1.5e8];
  const ppColor = colorScale({ type: "seq", domain: ppDomain, ramp: RAMPS.gold });
  const gMax = Math.max(...rows.map((r) => r.v.gdp || 0));
  const bubbles = ctx.bubbles("gdp", {
    rMax: 30, minR: 1.5, alpha: 0.6,
    tip: (b) => `<b>${esc(b.row.name)}</b> <span class="sub">${esc(b.row.sub)}</span><br>GRDP <b>${money(b.row.v.gdp)}</b> · ${tr("per person")} <b>${money(b.row.v.gdp_pc)}</b><br>${tr("{n} people", { n: count3(b.row.v.population) })}`,
    onHover: (b) => { table.setHot(b ? b.key : null); scatter.setHot(b ? b.key : null); link.hover(b ? rowsHighlight(metros, [b.row]) : null); },
    onClick: (b) => app.selectCity(b.row.ref),
  });
  const bubbleItems = rows.filter((r) => fin(r.v.gdp)).map((r) => ({ key: r.key, x: app.w.grid.cx(r.ref.cell), y: app.w.grid.cy(r.ref.cell), value: r.v.gdp, color: ppColor(r.v.gdp_pc), row: r }));
  bubbles.set(bubbleItems, { vMax: gMax });
  const showBubbles = document.createElement("label");
  showBubbles.className = "adv-check";
  showBubbles.innerHTML = `<input type="checkbox" checked> ${tr("Show GRDP circles")}`;
  showBubbles.querySelector("input").addEventListener("change", (e) => bubbles.set(e.target.checked ? bubbleItems : [], { vMax: gMax }));
  mapBody.appendChild(showBubbles);
  mapBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.gold, domain: ppDomain, fmt: money, label: tr("GRDP per person") })
    + sizeLegend([1e13, 1e14].filter((v) => v <= gMax), (v) => 30 * Math.sqrt(v / gMax) , money, tr("Circle area = GRDP (at the home zoom)")));

  // --- leaders --------------------------------------------------------------------------------------------------
  const lBody = section(el, { title: tr("Leading cities"), note: tr("GRDP per person ranks only cities of {n}+ people (small cities with one big plant swing wildly).", { n: count3(METRO_MIN) }) });
  const big = rows.filter((r) => (r.v.population || 0) >= METRO_MIN);
  segmented(lBody, {
    label: tr("Rank by"), value: "gdp",
    options: [{ value: "gdp", label: tr("Largest GRDP") }, { value: "gdp_pc", label: tr("GRDP per person") }, { value: "growth", label: tr("Fastest growing") }],
    onChange: (v) => { table.setRows(v === "gdp" ? rows : big); table.setColumns(cols, { key: v, dir: "desc" }); },
  });
  const cols = [
    { key: "name", label: tr("City"), align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
    { key: "gdp", label: "GRDP", value: (r) => r.v.gdp, text: (r) => money(r.v.gdp), bar: { max: gMax, color: "rgba(224,181,76,.35)" } },
    { key: "gdp_pc", label: tr("Per person"), value: (r) => r.v.gdp_pc, text: (r) => money(r.v.gdp_pc) },
    { key: "growth", label: tr("Growth"), value: (r) => r.v.growth, text: (r) => signedPct(r.v.growth) },
  ];
  const table = createTable(lBody, {
    caption: tr("Cities by GRDP"), columns: cols, rows, sort: { key: "gdp", dir: "desc" }, rank: true, maxHeight: 280,
    search: tr("Search cities"),
    onHover: (r) => { link.hover(r ? rowsHighlight(metros, [r]) : null); bubbles.setHot(r ? r.key : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => app.selectCity(r.ref),
  });

  // --- specialisation -------------------------------------------------------------------------------------------
  const specBody = section(el, { title: tr("Who specialises in what"), note: tr("Location quotient: the industry's share of a city's establishment jobs ÷ its national share (for agriculture, of employed residents). ×2 means twice as concentrated as the country. Cities of {n}+ people; the 15 most specialised are outlined on the map.", { n: count3(METRO_MIN) }) });
  let industry = params.industry && jobInd.includes(params.industry) ? params.industry : "manufacturing";
  const indSel = selectBox(specBody, {
    label: tr("Industry"), value: industry,
    options: jobInd.map((k) => ({ value: k, label: short(nation.industries[k]) })),
    onChange: (v) => setIndustry(v),
  });
  const specInfo = document.createElement("p");
  specInfo.className = "adv-note";
  specBody.appendChild(specInfo);
  const lq = (r, k = industry) => {
    const us = jobShare(n, k);
    return us ? ratio(jobShare(r.ref, k), us) : null;
  };
  const specTable = createTable(specBody, {
    caption: tr("Most specialised cities"), rank: true, maxHeight: 260, rows: [],
    columns: [
      { key: "name", label: tr("City"), align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "share", label: tr("Share of jobs"), value: (r) => jobShare(r.ref, industry), text: (r) => pct(jobShare(r.ref, industry)) },
      { key: "lq", label: "LQ", value: (r) => lq(r), text: (r) => (fin(lq(r)) ? `×${lq(r).toFixed(2)}` : "–"), bar: { max: 1, color: "rgba(74,134,214,.4)" } },
      { key: "workers", label: tr("Workers"), value: (r) => r.ref.jobs?.[industry], text: (r) => count3(r.ref.jobs?.[industry]) },
    ],
    sort: { key: "lq", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(metros, [r]) : null); scatter.setHot(r ? r.key : null); bubbles.setHot(r ? r.key : null); },
    onClick: (r) => app.selectCity(r.ref),
  });

  // --- scatter --------------------------------------------------------------------------------------------------
  const scBody = section(el, { title: tr("Growth vs output"), note: tr("Each dot is a city: GRDP per person across, population growth up, size = population. Drag a rectangle to select cities and outline them on the map.") });
  const scCtl = document.createElement("div");
  scCtl.className = "adv-row";
  scBody.appendChild(scCtl);
  let colorBy = "lq", allMetros = false;
  selectBox(scCtl, {
    label: tr("Colour"), value: colorBy,
    options: [{ value: "lq", label: tr("Specialisation (chosen industry)") }, { value: "unemployment", label: tr("Unemployment") }, { value: "income", label: tr("Average wage ≈") }, { value: "none", label: tr("None") }],
    onChange: (v) => { colorBy = v; drawScatter(); },
  });
  segmented(scCtl, { label: tr("Cities"), value: "big", options: [{ value: "big", label: `${count3(METRO_MIN)}+` }, { value: "all", label: tr("All") }], onChange: (v) => { allMetros = v === "all"; drawScatter(); } });
  const legendEl = document.createElement("div");
  const scatter = createScatter(scBody, {
    points: [], height: 300,
    x: { label: tr("GRDP per person"), fmt: (v) => money(v), log: true },
    y: { label: tr("Population growth"), fmt: (v) => fmtShort("signed", v) },
    size: { label: tr("Population"), fmt: count3, max: 15, min: 2 },
    refY: [{ v: n.growth ?? 0, label: `national ${signedPct(n.growth)}` }],
    onHover: (p) => { link.hover(p ? rowsHighlight(metros, [p.row]) : null); bubbles.setHot(p ? p.key : null); table.setHot(p ? p.key : null, false); },
    onClick: (p) => app.selectCity(p.row.ref),
    onBrush: (set) => {
      const sel = set ? rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(metros, sel, { dim: true }) : specHighlight(), { frame: sel.length > 1 });
      bubbles.setSelected(set);
      brushInfo.innerHTML = sel.length ? brushSummary(sel) : "";
    },
  });
  scBody.appendChild(legendEl);
  const brushInfo = document.createElement("div");
  brushInfo.className = "adv-brushinfo";
  scBody.appendChild(brushInfo);
  function brushSummary(sel) {
    const pop = sel.reduce((a, r) => a + (r.v.population || 0), 0);
    const gdp = sel.reduce((a, r) => a + (r.v.gdp || 0), 0);
    return `${tr("{n} cities selected", { n: `<b>${sel.length}</b>` })} · ${tr("{n} people", { n: count3(pop) })} · ${money(gdp)} GRDP (${tr("{pct} of the country", { pct: pct(gdp / n.gdp) })}) ${frameBtn()}<button type="button" class="adv-mini" data-clear>${tr("Clear")}</button>`;
  }
  brushInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) { scatter.setSelected(null); link.base(specHighlight()); bubbles.setSelected(null); brushInfo.innerHTML = ""; } });

  function drawScatter() {
    const list = rows.filter((r) => allMetros || (r.v.population || 0) >= METRO_MIN);
    const cv = (r) => (colorBy === "lq" ? lq(r) : colorBy === "none" ? null : r.v[colorBy]);
    let color = null, legend = "";
    if (colorBy !== "none") {
      const dom = robustDomain(list.map(cv), 0.03, colorBy === "lq") || [0, 1];
      const spec = colorBy === "lq" ? { type: "seq", domain: [Math.max(0.2, dom[0]), Math.max(1.5, dom[1])], log: true, ramp: RAMPS.seq } : { type: "seq", domain: dom, ramp: colorBy === "unemployment" ? RAMPS.heat : RAMPS.gold };
      const cs = colorScale(spec);
      color = (c) => cs(c);
      const f = colorBy === "lq" ? (v) => `×${v.toFixed(1)}` : colorBy === "unemployment" ? (v) => pct(v) : money;
      legend = rampLegend({ ramp: spec.ramp, domain: spec.domain, fmt: f, log: spec.log, label: colorBy === "lq" ? tr("Specialisation in {industry}", { industry: lower(short(nation.industries[industry])) }) : colorBy === "unemployment" ? tr("Unemployment") : tr("Average wage (≈)") });
    }
    const labels = [...list].sort((a, b) => (b.v.population || 0) - (a.v.population || 0)).slice(0, 8).map((r) => r.key);
    scatter.update({
      points: list.filter((r) => fin(r.v.gdp_pc) && fin(r.v.growth)).map((r) => ({ key: r.key, x: r.v.gdp_pc, y: r.v.growth, s: r.v.population, c: cv(r), label: r.name, sub: r.sub, row: r })),
      color, labels, colorLabel: colorBy === "none" ? null : colorBy === "lq" ? "LQ" : colorBy === "unemployment" ? "Unemployment" : "Wage",
      colorFmt: colorBy === "lq" ? (v) => `×${(+v).toFixed(2)}` : colorBy === "unemployment" ? pct : money,
    });
    legendEl.innerHTML = legend;
  }

  let specTop = [];
  const specHighlight = () => (specTop.length ? rowsHighlight(metros, specTop, { ringMax: 15 }) : null);
  function setIndustry(k) {
    industry = k;
    indSel.set(k);
    const list = big.filter((r) => fin(lq(r))).sort((a, b) => lq(b) - lq(a));
    specTop = list.slice(0, 15);
    const maxLq = Math.max(1, ...list.slice(0, 40).map((r) => lq(r)));
    specTable.setColumns([
      { key: "name", label: tr("City"), align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "share", label: tr("Share of jobs"), value: (r) => jobShare(r.ref, industry), text: (r) => pct(jobShare(r.ref, industry)) },
      { key: "lq", label: "LQ", value: (r) => lq(r), text: (r) => (fin(lq(r)) ? `×${lq(r).toFixed(2)}` : "–"), bar: { max: maxLq, color: "rgba(74,134,214,.45)" } },
      { key: "workers", label: tr("Workers"), value: (r) => r.ref.jobs?.[industry], text: (r) => count3(r.ref.jobs?.[industry]) },
    ], { key: "lq", dir: "desc" });
    specTable.setRows(list);
    const us = jobShare(n, k);
    specInfo.innerHTML = tr(k === "agriculture" ? "Nationally {pct} of employed residents ({n} people) are in {industry}." : "Nationally {pct} of establishment jobs ({n} people) are in {industry}.", { pct: `<b>${pct(us)}</b>`, n: count3(n.jobs?.[k]), industry: esc(lower(short(nation.industries[k]))) });
    if (!scatter.selected) link.base(specHighlight());
    indBars.setSelected(k === "public_admin" ? "government" : k);
    drawScatter();
  }
  setIndustry(industry);

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["kosis_grdp", "kosis_establishments", "kosis_labour", "kosis_population"], [
    tr("GRDP and establishment jobs are counted where the work is done; agriculture workers and unemployment are counted where people live (Regional Employment Survey)."),
    tr("GRDP is {src} while population is December {year}: per-person figures divide numbers two years apart.", { src: esc(nation.gdp_vintage || "KOSIS"), year: esc(String(nation.year || "")) }),
    tr("GRDP by industry is published for provinces only, so the industry chart ranks provinces; cities are ranked by establishment jobs."),
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? metros.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      specTable.setHot(r ? r.key : null);
    },
    onEscape() {
      if (scatter.selected) { scatter.setSelected(null); link.base(specHighlight()); bubbles.setSelected(null); brushInfo.innerHTML = ""; return true; }
      return false;
    },
  };
}
