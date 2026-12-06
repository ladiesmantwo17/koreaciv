// Culture advisor ("Keeper of Wonders"): wonders by published rule (wonders.json: national parks by visitors, UNESCO
// World Heritage sites by inscription) and natural disaster damage by province (disasters.json, lazy-loaded).
import { esc, fin, el as mk } from "../core/util.js";
import { int, count3 } from "../core/fmt.js";
import { barList } from "../core/charts.js";
import { section, tiles, segmented, sourcesHtml } from "../core/view.js";
import { rowsHighlight } from "../core/data.js";
import { focusPoint } from "../core/frame.js";

const KIND = {
  natural: { label: "Nature", color: "#6aa84f" },
  landmark: { label: "Heritage", color: "#e0b54c" },
};
const RULE_TITLE = { national_park: "National parks", world_heritage: "UNESCO World Heritage" };
const won = (v) => (fin(v) ? `₩${count3(v)}` : "–");

export async function mount(ctx) {
  const { app, data, el, link } = ctx;
  const disastersP = app.loadData("disasters").catch(() => null); // lazy: only this advisor needs it
  const wd = await app.loadData("wonders").catch(() => null);
  const { states } = data.levels;
  const wonders = (wd?.wonders || []).map((w) => ({ ...w, key: w.id }));
  const byRule = (id) => wonders.filter((w) => w.rule === id).length;

  // --- headline -------------------------------------------------------------------------------------------------
  const tileEl = mk("div");
  el.appendChild(tileEl);
  const drawTiles = (dis) => {
    tileEl.innerHTML = tiles([
      { label: "Wonders", value: int(wonders.length), sub: `${byRule("national_park")} national parks · ${byRule("world_heritage")} World Heritage sites` },
      { label: "Park visits", value: count3(wd?.national?.park_visits), sub: `all national parks, ${wd?.national?.park_visits_year || ""}` },
      { label: "Disaster damage", value: won(dis?.national?.total), sub: dis ? `${dis.years.join("–")}, current won` : "loading…" },
    ]);
  };
  drawTiles(null);

  // --- wonders --------------------------------------------------------------------------------------------------
  let wonderBars = [];
  const bubbles = ctx.bubbles("wonders", {
    rMax: 9, minR: 9, alpha: 0.28,
    tip: (b) => `<b>${esc(b.it.name)}</b>${b.it.name_ko ? ` ${esc(b.it.name_ko)}` : ""}<br>${esc(RULE_TITLE[b.it.rule] || b.it.kind)} #${b.it.rank} · ${esc(metricText(b.it))}`,
    onHover: (b) => { for (const w of wonderBars) w.setHot(b ? b.key : null); },
    onClick: (b) => flyTo(b.it),
  });
  if (wonders.length) {
    const wBody = section(el, { title: "Wonders", kicker: "Each chosen by a published rule", note: "Hover a wonder to find it on the map; click to fly there. National parks are ranked by visitors, World Heritage sites listed in order of inscription." });
    let kind = "all";
    segmented(wBody, {
      label: "Kind", value: kind,
      options: [{ value: "all", label: "All" }, ...Object.entries(KIND).filter(([k]) => wonders.some((w) => w.kind === k)).map(([k, v]) => ({ value: k, label: v.label }))],
      onChange: (v) => { kind = v; drawWonders(); },
    });
    const wHost = mk("div");
    wBody.appendChild(wHost);
    function drawWonders() {
      wHost.innerHTML = "";
      wonderBars = [];
      const vis = wonders.filter((w) => kind === "all" || w.kind === kind);
      for (const rule of wd.rules || []) {
        const list = vis.filter((w) => w.rule === rule.id);
        if (!list.length) continue;
        wHost.insertAdjacentHTML("beforeend", `<h4 class="adv-h4">${esc(RULE_TITLE[rule.id] || rule.id)}</h4><p class="adv-note adv-rule">${esc(rule.text)}</p>`);
        const host = mk("div");
        wHost.appendChild(host);
        const parks = rule.id === "national_park";
        wonderBars.push(barList(host, {
          rank: true, compact: true, ariaLabel: RULE_TITLE[rule.id] || rule.id,
          rows: list.map((w) => ({ key: w.key, label: w.short || w.name, full: `${w.name} ${w.name_ko || ""}`, sub: w.state, value: parks ? w.metrics?.visits : null, text: metricText(w), color: KIND[w.kind]?.color })),
          onHover: (r) => {
            const w = r ? wonders.find((x) => x.key === r.key) : null;
            link.hover(w ? { cells: new Set(w.cell != null ? [w.cell] : []), label: w.short || w.name } : null);
            bubbles.setHot(w ? w.key : null);
          },
          onClick: (r) => flyTo(wonders.find((x) => x.key === r.key)),
        }));
      }
      bubbles.set(vis.filter((w) => fin(w.x) && fin(w.y)).map((w) => ({ key: w.key, x: w.x, y: w.y, value: 1, color: KIND[w.kind]?.color || "#ccc", it: w })), { vMax: 1 });
    }
    drawWonders();
    const missing = Object.values(wd.unplaced || {}).flat();
    wBody.insertAdjacentHTML("beforeend", `<p class="adv-note">Map markers: <i class="dot" style="background:${KIND.natural.color}"></i>nature · <i class="dot" style="background:${KIND.landmark.color}"></i>heritage.${missing.length ? ` Not located in Wikidata, so not mapped: ${esc(missing.join(", "))}.` : ""}</p>`);
  } else el.insertAdjacentHTML("beforeend", `<p class="adv-empty pad">wonders.json is not built.</p>`);
  function flyTo(w) {
    if (w) focusPoint(app, w.x, w.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3.2)));
  }

  // --- disasters ------------------------------------------------------------------------------------------------
  const dBody = section(el, { title: "Natural disasters", kicker: "Damage by province" });
  dBody.innerHTML = `<p class="adv-note">Loading…</p>`;
  disastersP.then((dis) => {
    if (!el.isConnected) return;
    drawTiles(dis);
    if (!dis) { dBody.innerHTML = `<p class="adv-empty">disasters.json is not built.</p>`; return; }
    dBody.innerHTML = `<p class="adv-note adv-rule">${esc(dis.rule)}</p>`;
    let mode = "total";
    const years = Object.keys(dis.national.by_year);
    const host = mk("div");
    segmented(dBody, {
      label: "Period", value: mode,
      options: [{ value: "total", label: `${years[0]}–${years[years.length - 1]}` }, ...years.map((y) => ({ value: y, label: y }))],
      onChange: (v) => { mode = v; draw(); },
    });
    dBody.appendChild(host);
    const rowOf = new Map(states.rows.map((r) => [r.v.abbr, r]));
    function draw() {
      host.innerHTML = "";
      const val = (s) => (mode === "total" ? s.total : s.by_year[mode]);
      const list = Object.entries(dis.states).filter(([, s]) => fin(val(s))).sort((a, b) => val(b[1]) - val(a[1]));
      barList(host, {
        rank: true, ariaLabel: "Disaster damage by province",
        rows: list.map(([a, s]) => ({ key: a, label: rowOf.get(a)?.name || a, value: val(s), text: won(val(s)), color: "#cf6a4a", row: rowOf.get(a) })),
        onHover: (r) => link.hover(r?.row ? rowsHighlight(states, [r.row]) : null),
        onClick: (r) => r.row && states.focus(r.row),
      });
      const nat = mode === "total" ? dis.national.total : dis.national.by_year[mode];
      host.insertAdjacentHTML("beforeend", `<p class="adv-note">Nationwide: <b>${won(nat)}</b>. By year: ${years.map((y) => `${y} ${won(dis.national.by_year[y])}`).join(" · ")}.</p>`);
    }
    draw();
  });

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["kosis_parks", "wikidata_places", "kosis_disasters"], [
    "Park visitors are as the Korea National Park Service counts them (entrance counters and estimates); a park with several entrances may count one walker more than once.",
    "World Heritage sites with many parts (royal tombs, seowon, Gaya tumuli, tidal flats) are shown at the single point Wikidata gives the whole property.",
    "Disaster damage is property damage the Ministry of the Interior and Safety records, in current won (not adjusted for inflation). There is no open si-gun-gu series, so there is no disaster lens.",
    "No universities: no open table ranks Korean universities by research spending.",
  ]));

  return {
    onMapHover(h) {
      if (h.item?.kind === "wonder") for (const w of wonderBars) w.setHot(h.item.data?.id ?? null);
    },
    onMapClick(ev) {
      if (ev.item?.kind !== "wonder") return false;
      flyTo(wonders.find((w) => w.id === ev.item.data?.id));
      return true;
    },
  };
}

function metricText(w) {
  const m = w.metrics || {};
  if (w.rule === "national_park") return fin(m.visits) ? `${count3(m.visits)} visits` : "–";
  return fin(m.inscribed) ? `inscribed ${m.inscribed}` : "World Heritage";
}
