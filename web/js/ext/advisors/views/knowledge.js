// Knowledge advisor: university degrees and the Science yield.
import { esc, fin, ratio, colorScale, robustDomain, RAMPS } from "../core/util.js";
import { money, pct, int, count3, fmtShort } from "../core/fmt.js";
import { barList, histogram, rampLegend } from "../core/charts.js";
import { createTable } from "../core/table.js";
import { createScatter } from "../core/scatter.js";
import { section, tiles, segmented, mapPicker, frameBtn, sourcesHtml, topBy } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { scienceLens } from "../core/lenses.js";
import { t as tr } from "../../../i18n.js";

const METRO_MIN = 100000;

export function mount(ctx) {
  const { app, data, el, link } = ctx;
  const n = data.nat;
  const nation = app.data.nation;
  const { metros, counties } = data.levels;
  const sci = nation.yields?.find((y) => y.key === "science");
  const usSci = n.yields?.science;
  // Science workers are establishment jobs (where people work), so shares are of establishment jobs, as in the
  // Science yield report; agriculture (employed residents) is left out of the base.
  const estJobs = (o) => Object.entries(o?.jobs || {}).reduce((a, [k, v]) => (k === "agriculture" || !fin(v) ? a : a + v), 0) || null;
  const usShare = ratio(usSci, estJobs(n));
  const wavg = (k) => {
    if (!counties) return null;
    let a = 0, w = 0;
    for (const r of counties.rows) if (fin(r.v[k]) && fin(r.v.population)) { a += r.v[k] * r.v.population; w += r.v.population; }
    return w ? a / w : null;
  };

  el.insertAdjacentHTML("beforeend", tiles([
    { label: tr("Science workers"), value: count3(usSci), sub: tr("{pct} of establishment jobs", { pct: pct(usShare) }), color: sci?.color },
    { label: tr("Degree holders"), value: pct(wavg("bachelors")), sub: tr("Koreans 25+, 4-year degree or more") },
    { label: tr("Graduates"), value: count3(counties ? counties.rows.reduce((a, r) => a + (r.v.graduates || 0), 0) : null), sub: tr("2025 census") },
  ]));

  // --- the map: degrees by default (the scatter's x axis), or the Science yield's share by city -----------------
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const picker = mapPicker(ctx, mapRow, {
    value: counties ? "bachelors" : "science",
    options: [
      ...(counties ? [{ value: "bachelors", label: tr("Degrees"), lens: () => "bachelors" }] : []),
      { value: "science", label: tr("Science jobs"), lens: () => scienceLens(data) },
      { value: "terrain", label: tr("Terrain"), lens: () => null },
    ],
  });

  // --- science yield --------------------------------------------------------------------------------------------
  const sBody = section(el, { title: tr("The Science yield"), note: `${esc(sci?.description || tr("Workers in professional, scientific & technical services and information."))} ${tr("Cities of {n}+ people for the share ranking.", { n: count3(METRO_MIN) })}` });
  const sHost = document.createElement("div");
  let mode = "share";
  segmented(sBody, { label: tr("Rank by"), value: mode, options: [{ value: "share", label: tr("Share of jobs") }, { value: "abs", label: tr("Most workers") }], onChange: (v) => { mode = v; drawSci(); } });
  const sMap = document.createElement("button");
  sMap.type = "button";
  sMap.className = "adv-mini";
  sMap.textContent = tr("Colour the map by science jobs");
  sMap.addEventListener("click", () => picker.set("science"));
  sBody.querySelector(".adv-seg")?.after(sMap);
  sBody.appendChild(sHost);
  const share = (r) => ratio(r.v.y_science, estJobs(r.ref));
  function drawSci() {
    sHost.innerHTML = "";
    const list = mode === "abs" ? topBy(metros.rows, (r) => r.v.y_science, { n: 12 }) : topBy(metros.rows, share, { n: 12, min: METRO_MIN });
    barList(sHost, {
      rank: true, ariaLabel: tr("Science leaders"),
      rows: list.map((x) => ({ key: x.r.key, label: x.r.name, sub: mode === "abs" ? pct(share(x.r)) : `×${(share(x.r) / usShare).toFixed(2)} national`, value: x.v, text: mode === "abs" ? count3(x.v) : pct(x.v), color: sci?.color, row: x.r })),
      onHover: (r) => link.hover(r ? rowsHighlight(metros, [r.row]) : null),
      onClick: (r) => metros.focus(r.row),
    });
  }
  drawSci();

  if (!counties) {
    el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">${tr("counties.json is not built, so the si-gun-gu charts are missing.")}</p>`);
    el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["kosis_establishments", "kosis_labour"], []));
    return {};
  }

  // --- degrees vs income ----------------------------------------------------------------------------------------
  const dBody = section(el, { title: tr("Degrees and wages"), note: tr("Share of Koreans 25+ with a 4-year degree or more against the average wage of earners living there; colour = median age. Drag to select; hover the map to find a place.") });
  const dCtl = document.createElement("div");
  dCtl.className = "adv-row";
  dBody.appendChild(dCtl);
  let level = "counties";
  segmented(dCtl, { label: tr("Places"), value: level, options: [{ value: "counties", label: tr("Si-gun-gu") }, { value: "metros", label: tr("Cities") }], onChange: (v) => { level = v; drawDeg(); } });
  const lv = () => data.levels[level];
  const ageDom = robustDomain(counties.rows.map((r) => r.v.age), 0.02) || [40, 60];
  const ageColor = colorScale({ type: "seq", domain: ageDom, ramp: RAMPS.seq });
  const scatter = createScatter(dBody, {
    height: 300, points: [],
    x: { label: tr("Degree holders (25+)"), fmt: (v) => fmtShort("pct", v) },
    y: { label: tr("Average wage"), fmt: money },
    size: { label: tr("Population"), fmt: count3, max: 14, min: 1.4 },
    color: (c) => ageColor(c), colorLabel: tr("Median age"), colorFmt: (v) => (+v).toFixed(1),
    onHover: (p) => link.hover(p ? rowsHighlight(lv(), [p.row]) : null),
    onClick: (p) => lv().focus(p.row),
    onBrush: (set) => {
      const sel = set ? lv().rows.filter((r) => set.has(r.key)) : [];
      link.base(sel.length ? rowsHighlight(lv(), sel, { dim: true }) : null, { frame: sel.length > 1 });
      selInfo.innerHTML = sel.length ? `${tr("{n} selected", { n: `<b>${int(sel.length)}</b>` })} · ${tr("{n} people", { n: count3(sel.reduce((a, r) => a + (r.v.population || 0), 0)) })} ${frameBtn()}<button type="button" class="adv-mini" data-clear>${tr("Clear")}</button>` : "";
    },
  });
  dBody.insertAdjacentHTML("beforeend", rampLegend({ ramp: RAMPS.seq, domain: ageDom, fmt: (v) => (+v).toFixed(0), label: tr("Median age") }));
  const selInfo = document.createElement("div");
  selInfo.className = "adv-brushinfo";
  dBody.appendChild(selInfo);
  const clearSel = () => { scatter.setSelected(null); link.base(null); selInfo.innerHTML = ""; };
  selInfo.addEventListener("click", (e) => { if (e.target.closest("[data-clear]")) clearSel(); });
  function drawDeg() {
    clearSel();
    const rows = lv().rows;
    scatter.update({
      points: rows.map((r) => ({ key: r.key, x: r.v.bachelors, y: r.v.income, s: r.v.population, c: r.v.age, label: r.name, sub: r.sub, row: r })),
      labels: topBy(rows, (r) => r.v.population, { n: 6 }).map((x) => x.r.key),
    });
  }
  drawDeg();

  // --- degrees by si-gun-gu ----------------------------------------------------------------------------------
  const bBody = section(el, { title: tr("Where the graduates live"), note: tr("Si-gun-gu by the share of Koreans aged 25+ with a 4-year university degree or more (2025 census). Hover a bar to outline those si-gun-gu.") });
  const bHost = document.createElement("div");
  bBody.appendChild(bHost);
  const bbHist = histogram(bHost, {
    values: counties.rows.map((r) => ({ key: r.key, v: r.v.bachelors, w: r.v.population })), bins: 30, domain: [0.1, 0.75], height: 120,
    fmt: (v) => fmtShort("pct", v), unitLabel: "si-gun-gu", label: tr("Histogram of si-gun-gu degree shares"),
    colorOf: (_, t) => colorScale({ type: "seq", domain: [0, 1], ramp: RAMPS.seq })(t),
    onHover: (bin) => link.hover(bin ? rowsHighlight(counties, bin.keys.map((k) => counties.byKey.get(k)), { dim: true }) : null),
  });
  createTable(bBody, {
    caption: tr("Si-gun-gu degrees"), rank: true, maxHeight: 240, search: tr("Search si-gun-gu"),
    rows: counties.rows.filter((r) => fin(r.v.bachelors)),
    columns: [
      { key: "name", label: tr("Si-gun-gu"), align: "l", value: (r) => r.name, html: (r) => `${esc(r.name)} <span class="sub">${esc(r.sub)}</span>` },
      { key: "population", label: tr("People"), value: (r) => r.v.population, text: (r) => count3(r.v.population) },
      { key: "bachelors", label: tr("Degrees"), value: (r) => r.v.bachelors, text: (r) => pct(r.v.bachelors), bar: { max: 0.8, color: "rgba(74,134,214,.4)" } },
      { key: "age", label: tr("Median age"), value: (r) => r.v.age, text: (r) => (fin(r.v.age) ? r.v.age.toFixed(1) : "–") },
    ],
    sort: { key: "bachelors", dir: "desc" },
    onHover: (r) => link.hover(r ? rowsHighlight(counties, [r]) : null),
    onClick: (r) => counties.focus(r),
  });

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["kosis_establishments", "kosis_labour", "kosis_census", "kosis_wages"], [
    tr("Science workers are establishment jobs counted where people work, as a share of all establishment jobs there (Establishment Labor Survey); farm workers, counted where they live, are left out of the base."),
    tr("Degrees count Korean nationals only (2025 census) and leave out 2- and 3-year college graduates."),
    tr("The Science jobs map colours cities only (grey hexes are outside them)."),
    tr("City values in the scatter are population-weighted roll-ups of their si-gun-gu (approximate)."),
    ...(data.countiesOffMap ? [tr("{n} of the smallest gu are smaller than one hex, so selecting them outlines nothing on the map.", { n: int(data.countiesOffMap) })] : []),
  ]));

  return {
    onMapHover(h) {
      const r = h.cell >= 0 ? lv().rowAtCell(h.cell) : null;
      scatter.setHot(r ? r.key : null);
      const c = h.cell >= 0 ? counties.rowAtCell(h.cell) : null;
      bbHist.setHot(c ? bbHist.binOf(c.v.bachelors)?.i ?? null : null);
    },
    onEscape() {
      if (scatter.selected) { clearSel(); return true; }
      return false;
    },
  };
}
