// Prosperity & Housing advisor: home prices against wages, wages by si-gun-gu, home-price change and unemployment.
import { esc, fin, colorScale, RAMPS } from "../core/util.js";
import { money, pct, int, count3, fmtShort, signedPct } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, lensButton, sourcesHtml, topBy, frameBtn } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { t as tr } from "../../../i18n.js";

const BIG_CITY = 500000;

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const { states, metros, counties } = data.levels;
  // The national average wage: earners' pay is not in counties.json, so weight the si-gun-gu averages by population.
  const natWage = (() => {
    if (!counties) return null;
    let a = 0, w = 0;
    for (const r of counties.rows) if (fin(r.v.income) && fin(r.v.population)) { a += r.v.income * r.v.population; w += r.v.population; }
    return w ? a / w : null;
  })();

  el.insertAdjacentHTML("beforeend", tiles([
    { label: tr("Median home price"), value: money(n.home_value), sub: fin(natWage) ? tr("{x}× an average wage", { x: (n.home_value / natWage).toFixed(1) }) : tr("all housing") },
    { label: tr("Median monthly rent"), value: money(n.median_rent), sub: tr("wolse, deposit not included") },
    { label: tr("Unemployment"), value: pct(n.unemployment), sub: tr("2025 H2") },
  ]));

  // --- home price vs wages --------------------------------------------------------------------------------------
  const aBody = section(el, { title: tr("What a home costs"), note: tr("Median sale price of all housing against the average wage (≈, rolled up from si-gun-gu). The dashed lines mark 5, 10 and 15 years of pay. R-ONE publishes medians for provinces, the whole-province cities and Gwangju only. Drag a rectangle to select; hover the map to find one here.") });
  const aCtl = document.createElement("div");
  aCtl.className = "adv-row";
  aBody.appendChild(aCtl);
  let level = "states";
  segmented(aCtl, { label: tr("Places"), value: level, options: [{ value: "states", label: tr("Provinces") }, { value: "metros", label: tr("Cities") }], onChange: (v) => { level = v; drawAfford(); } });
  const lb = lensButton(app, "home_price", tr("Home price change lens"));
  if (lb) aCtl.appendChild(lb);
  const ratioDomain = [4, 20];
  const ratioColor = colorScale({ type: "seq", domain: ratioDomain, ramp: RAMPS.heat });
  const lv = () => data.levels[level];
  const ratioOf = (r) => (fin(r.v.home_value) && fin(r.v.income) && r.v.income > 0 ? r.v.home_value / r.v.income : null);
  const scatter = createScatter(aBody, {
    height: 300, points: [],
    x: { label: tr("Average wage ≈"), fmt: money },
    y: { label: tr("Median home price"), fmt: money, log: true },
    size: { label: tr("Population"), fmt: count3, max: 14, min: 2 },
    refLines: [{ k: 5, label: "5×" }, { k: 10, label: "10×" }, { k: 15, label: "15×" }],
    color: (c) => ratioColor(c), colorLabel: tr("Price ÷ wage"), colorFmt: (v) => `×${(+v).toFixed(1)}`,
    onHover: (p) => { link.hover(p ? rowsHighlight(lv(), [p.row]) : null); affTable.setHot(p ? p.key : null, false); },
    onClick: (p) => lv().focus(p.row),
    onBrush: (set) => {
      const sel = set ? lv().rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(lv(), sel, { dim: true }) : null, { frame: sel.length > 1 });
      affTable.setSelected(set);
      selInfo.innerHTML = sel.length ? `${tr("{n} selected", { n: `<b>${int(sel.length)}</b>` })} · ${tr("{n} people", { n: count3(sel.reduce((a, r) => a + (r.v.population || 0), 0)) })} ${frameBtn()}<button type="button" class="adv-mini" data-clear>${tr("Clear")}</button>` : "";
    },
  });
  aBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.heat, domain: ratioDomain, fmt: (v) => `×${v}`, label: tr("Home price ÷ average wage") }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  aBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); affTable.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });
  aBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${tr("Prices and rents")}</h4>`);
  const affTable = createTable(aBody, {
    caption: tr("Home price, rent and wages"), rank: true, maxHeight: 300, rows: [],
    columns: [
      { key: "name", label: tr("Place"), align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "home", label: tr("Home"), value: (r) => r.v.home_value, text: (r) => money(r.v.home_value) },
      { key: "rent", label: tr("Rent/mo"), value: (r) => r.v.median_rent, text: (r) => money(r.v.median_rent) },
      { key: "wage", label: tr("Wage ≈"), value: (r) => r.v.income, text: (r) => money(r.v.income) },
      { key: "ratio", label: tr("Years"), value: (r) => ratioOf(r), html: (r) => fin(ratioOf(r)) ? `<span class="dot" style="background:${ratioColor(ratioOf(r))}"></span>×${ratioOf(r).toFixed(1)}` : "–" },
    ],
    sort: { key: "home", dir: "desc" },
    onHover: (r) => { link.hover(r ? rowsHighlight(lv(), [r]) : null); scatter.setHot(r ? r.key : null); },
    onClick: (r) => lv().focus(r),
  });
  function drawAfford() {
    clearSel();
    const rows = lv().rows.filter((r) => fin(r.v.home_value));
    scatter.update({
      points: rows.filter((r) => fin(ratioOf(r))).map((r) => ({ key: r.key, x: r.v.income, y: r.v.home_value, s: r.v.population, c: ratioOf(r), label: r.name, sub: r.sub, row: r })),
      labels: topBy(rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
    });
    affTable.setRows(rows);
  }
  drawAfford();

  // --- wages ----------------------------------------------------------------------------------------------------
  let wHist = null;
  if (counties) {
    const wBody = section(el, { title: tr("Wages"), note: tr("Si-gun-gu by the average taxable pay of wage earners who live there (National Tax Service, 2023). The self-employed and pensioners are not counted. Hover a bar to outline those si-gun-gu.") });
    const wCtl = document.createElement("div");
    wCtl.className = "adv-row";
    wBody.appendChild(wCtl);
    for (const [id, label] of [["income", tr("Wages lens")], ["homeownership", tr("Homeowners lens")]]) {
      const b = lensButton(app, id, label);
      if (b) wCtl.appendChild(b);
    }
    const wHost = document.createElement("div");
    wBody.appendChild(wHost);
    wHist = histogram(wHost, {
      values: counties.rows.map((r) => ({ key: r.key, v: r.v.income, w: r.v.population })), bins: 30, domain: [25e6, 90e6], height: 120,
      fmt: (v) => money(v), unitLabel: "si-gun-gu", label: tr("Histogram of si-gun-gu average wages"),
      colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.heat })(t),
      markers: fin(natWage) ? [{ v: natWage, label: `National ${money(natWage)}` }] : [],
      onHover: (bin) => link.hover(bin ? rowsHighlight(counties, bin.keys.map((k) => counties.byKey.get(k)), { dim: true }) : null),
    });
    const wTable = createTable(wBody, {
      caption: tr("Si-gun-gu wages"), rank: true, maxHeight: 240, rows: counties.rows.filter((r) => fin(r.v.income)), search: tr("Search si-gun-gu"),
      columns: [
        { key: "name", label: tr("Si-gun-gu"), align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
        { key: "population", label: tr("People"), value: (r) => r.v.population, text: (r) => count3(r.v.population) },
        { key: "income", label: tr("Wage"), value: (r) => r.v.income, text: (r) => money(r.v.income), bar: { max: 9e7, color: "rgba(227,178,60,.4)" } },
        { key: "own", label: tr("Owners"), value: (r) => r.v.homeownership, text: (r) => pct(r.v.homeownership) },
      ],
      sort: { key: "income", dir: "desc" },
      onHover: (r) => link.hover(r ? rowsHighlight(counties, [r]) : null),
      onClick: (r) => counties.focus(r),
    });
    ctx.cleanup(() => wTable.destroy());

    // --- home-price change ------------------------------------------------------------------------------------
    const hBody = section(el, { title: tr("Home prices since 2021"), note: tr("Change in the sale price index of all housing, October 2021 to October 2026: from just before the 2022 peak. The index shows movement, not price levels; most rural gun are not surveyed.") });
    const hRows = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: x.r.sub, value: x.v, text: signedPct(x.v), tone: x.v >= 0 ? "good" : "bad", row: x.r }));
    const hOpts = { diverging: true, onHover: (r) => link.hover(r ? rowsHighlight(counties, [r.row]) : null), onClick: (r) => counties.focus(r.row) };
    const up = topBy(counties.rows, (r) => r.v.home_price, { n: 8 });
    const down = topBy(counties.rows, (r) => r.v.home_price, { n: 8, asc: true });
    const hmax = Math.max(...[...up, ...down].map((x) => Math.abs(x.v)));
    hBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${tr("Rose most")}</h4>`);
    barList(hBody, { ...hOpts, max: hmax, rows: hRows(up), ariaLabel: tr("Home prices rose most") });
    hBody.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${tr("Fell most")}</h4>`);
    barList(hBody, { ...hOpts, max: hmax, rows: hRows(down), ariaLabel: tr("Home prices fell most") });
  }

  // --- unemployment ---------------------------------------------------------------------------------------------
  const uBody = section(el, { title: tr("Unemployment"), note: tr("Unemployed ÷ labour force, residents aged 15+ (Regional Employment Survey, second half of 2025). Cities of {n}+ people.", { n: count3(BIG_CITY) }) });
  const uHost = document.createElement("div");
  let uLevel = "states";
  segmented(uBody, { label: tr("Areas"), value: uLevel, options: [{ value: "states", label: tr("Provinces") }, { value: "metros", label: tr("Large cities") }], onChange: (v) => { uLevel = v; drawU(); } });
  uBody.appendChild(uHost);
  function drawU() {
    uHost.innerHTML = "";
    const lvU = uLevel === "states" ? states : metros;
    const min = uLevel === "states" ? 0 : BIG_CITY;
    const high = topBy(lvU.rows, (r) => r.v.unemployment, { n: 8, min });
    const low = topBy(lvU.rows, (r) => r.v.unemployment, { n: 8, min, asc: true });
    const max = Math.max(...high.map((x) => x.v));
    const mk = (list) => list.map((x) => ({ key: x.r.key, label: x.r.name, sub: uLevel === "metros" ? x.r.sub : "", value: x.v, text: pct(x.v), tone: x.v > n.unemployment * 1.03 ? "bad" : x.v < n.unemployment * 0.97 ? "good" : null, row: x.r }));
    const o = { max, onHover: (r) => link.hover(r ? rowsHighlight(lvU, [r.row]) : null), onClick: (r) => lvU.focus(r.row) };
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${tr("Highest")}</h4>`);
    barList(uHost, { ...o, rows: mk(high) });
    uHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${tr("Lowest")}</h4>`);
    barList(uHost, { ...o, rows: mk(low) });
  }
  drawU();

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["rone", "kosis_wages", "kosis_census", "kosis_labour"], [
    tr("Home prices and rents are the Korea Real Estate Board's survey medians for all housing types; rent is the monthly rent of wolse lets, without the deposit. Jeonse (a large deposit instead of rent) is not included."),
    tr("The average wage of a province or city is rolled up from its si-gun-gu weighted by population: an approximation, and only wage earners are counted."),
    tr("Wages are 2023, homeownership the 2025 census and home prices October 2026: the years differ."),
    ...(data.countiesOffMap ? [tr("{n} of the smallest gu are smaller than one hex, so selecting them outlines nothing on the map.", { n: int(data.countiesOffMap) })] : []),
  ]));

  return {
    onMapHover(h) {
      const l = lv();
      const r = h.cell >= 0 ? l.rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      affTable.setHot(r ? r.key : null);
      if (wHist && counties) {
        const c = h.cell >= 0 ? counties.rowAtCell(h.cell) : null;
        wHist.setHot(c ? wHist.binOf(c.v.income)?.i ?? null : null);
      }
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
