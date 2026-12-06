// People advisor: population, growth, density, age, regional extinction risk and foreign residents.
import { esc, fin, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { pct, int, signedPct, count3, fmtShort, fmtValue } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, mapPicker, frameBtn, sourcesHtml, topBy } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { growthLens } from "../core/lenses.js";
import { t as tr } from "../../../i18n.js";

const METRO_MIN = 100000;

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const { states, metros, counties } = data.levels;
  const yrs = n.growth_years || [];

  el.insertAdjacentHTML("beforeend", tiles([
    { label: tr("Residents"), value: count3(n.population), sub: data.vintage },
    { label: `Growth ${yrs.join("–")}`, value: signedPct(n.growth, 2), sub: tr("resident registration") },
    { label: tr("Cities"), value: int(metros.rows.length), sub: counties ? `${int(counties.rows.length)} si-gun-gu` : "" },
  ]));

  // --- the map: growth by default, so the map tells the same story as the first chart ---------------------------
  let gLevel = "metros";
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const lensOpt = (value, label, id) => ({ value, label: tr(label), lens: () => id });
  const picker = mapPicker(ctx, mapRow, {
    value: "growth",
    options: [
      { value: "growth", label: tr("Growth"), lens: () => growthLens(data, gLevel) },
      ...(counties ? [lensOpt("density", "Density", "density"), lensOpt("age", "Age", "age"), lensOpt("ageing", "65+", "ageing"),
        lensOpt("extinction", "Extinction risk", "extinction"), lensOpt("tfr", "Fertility", "tfr"), lensOpt("foreign_born", "Foreign", "foreign_born")] : []),
      { value: "terrain", label: tr("Terrain"), lens: () => null },
    ],
  });

  // --- growth ---------------------------------------------------------------------------------------------------
  const gBody = section(el, { title: tr("Who is growing, who is shrinking"), note: tr("Change in registered residents, December {from} to December {to}, on today's borders. Cities of {n}+ people.", { from: yrs[0], to: yrs[yrs.length - 1], n: count3(METRO_MIN) }) });
  const gHost = document.createElement("div");
  segmented(gBody, { label: tr("Areas"), value: gLevel, options: [{ value: "metros", label: tr("Cities") }, { value: "states", label: tr("Provinces") }], onChange: (v) => { gLevel = v; drawGrowth(); if (picker.value === "growth") picker.refresh(); } });
  gBody.appendChild(gHost);
  function drawGrowth() {
    gHost.innerHTML = "";
    const lv = gLevel === "metros" ? metros : states;
    const min = gLevel === "metros" ? METRO_MIN : 0;
    const fast = topBy(lv.rows, (r) => r.v.growth, { n: 8, min });
    const slow = topBy(lv.rows, (r) => r.v.growth, { n: 8, min, asc: true });
    const max = Math.max(...[...fast, ...slow].map((x) => Math.abs(x.v)));
    const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: gLevel === "metros" ? x.r.sub : "", value: x.v, text: signedPct(x.v), tone: x.v >= 0 ? "good" : "bad", row: x.r }));
    const opts = {
      diverging: true, max,
      onHover: (r) => link.hover(r ? rowsHighlight(lv, [r.row]) : null),
      onClick: (r) => lv.focus(r.row),
    };
    gHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${tr("Fastest growing")}</h4>`);
    barList(gHost, { ...opts, rows: mk(fast), ariaLabel: tr("Fastest growing") });
    gHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${slow.every((x) => x.v < 0) ? tr("Shrinking") : tr("Slowest growing")}</h4>`);
    barList(gHost, { ...opts, rows: mk(slow), ariaLabel: tr("Slowest growing") });
  }
  drawGrowth();

  if (!counties) {
    el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">${tr("counties.json is not built, so the si-gun-gu charts are missing.")}</p>`);
    el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["kosis_population"], []));
    return {};
  }

  // --- density --------------------------------------------------------------------------------------------------
  const dBody = section(el, { title: tr("How crowded"), note: tr("Si-gun-gu by residents per km² (log scale). Switch to <i>people</i> to weight each by its population: most Koreans live in the dense tail. Hover a bar to see those si-gun-gu; click to keep them outlined.") });
  const dCtl = document.createElement("div");
  dCtl.className = "adv-row";
  dBody.appendChild(dCtl);
  let weighted = false, pinnedBin = null;
  segmented(dCtl, { label: tr("Count"), value: "counties", options: [{ value: "counties", label: tr("Si-gun-gu") }, { value: "people", label: tr("People") }], onChange: (v) => { weighted = v === "people"; drawHist(); } });
  const dLens = document.createElement("button");
  dLens.type = "button";
  dLens.className = "adv-mini";
  dLens.textContent = tr("Colour the map by density");
  dLens.addEventListener("click", () => picker.set("density"));
  dCtl.appendChild(dLens);
  const histHost = document.createElement("div");
  dBody.appendChild(histHost);
  const binInfo = document.createElement("div");
  binInfo.className = "adv-brushinfo";
  dBody.appendChild(binInfo);
  let hist = null;
  const usDensity = counties.rows.reduce((a, r) => a + (r.v.population || 0), 0) / counties.rows.reduce((a, r) => a + (r.v.land_km2 || 0), 0);
  const cByKey = counties.byKey;
  const densRamp = RAMPS.heat;
  function drawHist() {
    histHost.innerHTML = "";
    const vals = counties.rows.map((r) => ({ key: r.key, v: r.v.density, w: r.v.population }));
    const dom = [5, 30000];
    hist = histogram(histHost, {
      values: vals, log: true, bins: 30, domain: dom, weighted, height: 130,
      fmt: (v) => fmtShort("float", v), unitLabel: "si-gun-gu", weightFmt: (w) => `${count3(w)} people`,
      label: tr("Histogram of si-gun-gu population density"),
      colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: densRamp })(t),
      markers: [{ v: usDensity, label: tr("National average") }],
      onHover: (bin) => link.hover(bin ? rowsHighlight(counties, bin.keys.map((k) => cByKey.get(k)), { dim: true }) : null),
      onClick: (bin) => {
        pinnedBin = pinnedBin === bin.i ? null : bin.i;
        const rows = pinnedBin != null ? bin.keys.map((k) => cByKey.get(k)) : [];
        link.base(rows.length ? rowsHighlight(counties, rows, { dim: true }) : null, { frame: rows.length > 1 });
        binInfo.innerHTML = rows.length ? `${tr("{n} si-gun-gu of {from}–{to} people/km²", { n: `<b>${int(rows.length)}</b>`, from: fmtShort("float", bin.x0), to: fmtShort("float", bin.x1) })} · ${tr("{n} people", { n: count3(rows.reduce((a, r) => a + (r.v.population || 0), 0)) })} ${frameBtn()}<button type="button" class="adv-mini" data-clear>${tr("Clear")}</button>` : "";
      },
    });
  }
  binInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) { pinnedBin = null; link.base(null); binInfo.innerHTML = ""; } });
  drawHist();

  // --- regional extinction risk ---------------------------------------------------------------------------------
  const xRows = counties.rows.filter((r) => fin(r.v.extinction));
  const atRisk = xRows.filter((r) => r.v.extinction < 0.5), high = xRows.filter((r) => r.v.extinction < 0.2);
  const xBody = section(el, { title: tr("Regional extinction risk"), note: tr("Women aged 20–39 ÷ residents aged 65+. Below 0.5 a place is 'at risk' of not renewing its population, below 0.2 at 'high risk'. {n} of {total} si-gun-gu are at risk ({pct} of residents), {high} at high risk.", { n: `<b>${int(atRisk.length)}</b>`, total: int(xRows.length), pct: pct(atRisk.reduce((a, r) => a + (r.v.population || 0), 0) / n.population), high: `<b>${int(high.length)}</b>` }) });
  const xCtl = document.createElement("div");
  xCtl.className = "adv-row";
  xBody.appendChild(xCtl);
  xCtl.innerHTML = `<button type="button" class="adv-mini" data-map="extinction">${tr("Colour the map by extinction risk")}</button><button type="button" class="adv-mini" data-sel="high">${tr("Outline the high-risk si-gun-gu")}</button>`;
  xCtl.addEventListener("click", (e) => {
    if (e.target.closest("[data-map]")) picker.set("extinction");
    if (e.target.closest("[data-sel]")) link.base(rowsHighlight(counties, high, { dim: true }), { frame: true });
  });
  const lowest = topBy(xRows, (r) => r.v.extinction, { n: 10, asc: true });
  barList(xBody, {
    rows: lowest.map((x) => ({ key: x.r.key, label: x.r.name, sub: x.r.sub, value: x.v, text: x.v.toFixed(2), tone: "bad", row: x.r })),
    ariaLabel: tr("Si-gun-gu most at risk"),
    onHover: (r) => link.hover(r ? rowsHighlight(counties, [r.row]) : null),
    onClick: (r) => counties.focus(r.row),
  });

  // --- age and foreign residents --------------------------------------------------------------------------------
  const aBody = section(el, { title: tr("Age and foreign residents"), note: tr("Each dot is a si-gun-gu: median age across, share of foreign residents up, size = population, colour = density. Drag a rectangle to select; they light up on the map. Hover the map to find one here.") });
  const aCtl = document.createElement("div");
  aCtl.className = "adv-row";
  aBody.appendChild(aCtl);
  aCtl.innerHTML = `<span class="adv-note">${tr("Colour the map by")}</span><button type="button" class="adv-mini" data-map="age">${tr("median age")}</button><button type="button" class="adv-mini" data-map="foreign_born">${tr("foreign residents")}</button>`;
  aCtl.addEventListener("click", (e) => { const v = e.target.closest("[data-map]")?.dataset.map; if (v) picker.set(v); });
  const dDom = robustDomain(counties.rows.map((r) => r.v.density), 0.02, true) || [1, 2000];
  const dColor = colorScale({ type: "seq", domain: dDom, log: true, ramp: RAMPS.heat });
  const big = topBy(counties.rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key);
  const scatter = createScatter(aBody, {
    height: 310,
    points: counties.rows.map((r) => ({ key: r.key, x: r.v.age, y: r.v.foreign_born, s: r.v.population, c: r.v.density, label: r.name, sub: r.sub, row: r })),
    x: { label: tr("Median age"), fmt: (v) => String(+v.toFixed(0)) },
    y: { label: tr("Foreign residents"), fmt: (v) => fmtShort("pct", v) },
    size: { label: tr("Population"), fmt: count3, max: 14, min: 1.4 },
    color: (c) => dColor(c), colorLabel: "Density", colorFmt: (v) => `${fmtValue("float", v)} /km²`,
    labels: big,
    refX: fin(medianOf(counties.rows, "age")) ? [{ v: medianOf(counties.rows, "age"), label: tr("median si-gun-gu") }] : [],
    onHover: (p) => link.hover(p ? rowsHighlight(counties, [p.row]) : null),
    onClick: (p) => counties.focus(p.row),
    onBrush: (set) => {
      const sel = set ? counties.rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(counties, sel, { dim: true }) : null, { frame: sel.length > 1 });
      selInfo.innerHTML = sel.length ? selSummary(sel) : "";
    },
  });
  aBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: dDom, log: true, fmt: (v) => fmtShort("float", v), label: tr("People per km²") }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  aBody.appendChild(selInfo);
  function selSummary(sel) {
    const pop = sel.reduce((a, r) => a + (r.v.population || 0), 0);
    const top = [...sel].sort((a, b) => (b.v.population || 0) - (a.v.population || 0)).slice(0, 5);
    return `${tr("{n} si-gun-gu", { n: `<b>${int(sel.length)}</b>` })} · ${tr("{n} people", { n: count3(pop) })} (${tr("{pct} of South Korea", { pct: pct(pop / n.population) })})<br><span class="sub">${tr("Largest:")} ${top.map((r) => `${esc(r.name)}, ${esc(r.sub)}`).join(" · ")}</span> ${frameBtn()}<button type="button" class="adv-mini" data-clear>Clear</button>`;
  }
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) { scatter.setSelected(null); link.base(null); selInfo.innerHTML = ""; } });

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["kosis_population", "kosis_age", "kosis_foreign", "korea_boundaries"], [
    tr("The growth map colours cities by their own change; grey hexes are outside them. Switch the chart to Provinces to colour every hex by its province."),
    tr("Growth and the population totals use December resident registration; density, age and the extinction index use the latest month ({src}).", { src: esc(tr(data.countyVintage)) }),
    tr("A si-gun-gu's dot shows its median age; the median of a group of si-gun-gu is not the average of their medians."),
    tr("Foreign residents are 2024 figures, so Incheon's four gu created in 2026 have none."),
    ...(data.countiesOffMap ? [tr("{n} of the smallest gu are smaller than one hex, so selecting them outlines nothing on the map.", { n: int(data.countiesOffMap) })] : []),
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? counties.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      hist?.setHot(r ? hist.binOf(r.v.density)?.i ?? null : null);
    },
    onEscape() {
      if (scatter.selected || pinnedBin != null) {
        scatter.setSelected(null); pinnedBin = null; link.base(null); selInfo.innerHTML = ""; binInfo.innerHTML = "";
        return true;
      }
      return false;
    },
  };
}

function medianOf(rows, k) {
  const s = rows.map((r) => r.v[k]).filter(fin).sort((a, b) => a - b);
  return s.length ? s[Math.floor(s.length / 2)] : null;
}
