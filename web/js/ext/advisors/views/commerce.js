// Commerce advisor ("Master of Trade"): the busiest ports and airports and the road and rail network
// (infrastructure.json). No freight routes: Korea's origin–destination freight data (KTDB) needs an application.
import { esc, fin, el as mk } from "../core/util.js";
import { int, count3 } from "../core/fmt.js";
import { barList, sizeLegend } from "../core/charts.js";
import { section, tiles, segmented, sourcesHtml } from "../core/view.js";
import { focusPoint } from "../core/frame.js";
import { t as tr } from "../../../i18n.js";

const PORT_COLOR = "#4f9ad6", AIR_COLOR = "#e6cf86";

export async function mount(ctx) {
  const { app, el, link, data } = ctx;
  const infra = await app.loadData("infrastructure").catch(() => null);
  if (!infra) {
    el.innerHTML = `<p class="adv-empty pad">${tr("infrastructure.json is not built, so the Master of Trade has nothing to report.")}</p>`;
    return {};
  }

  // --- headline -------------------------------------------------------------------------------------------------
  const topPort = infra.ports?.[0], topAir = [...(infra.airports || [])].sort((a, b) => (b.passengers || 0) - (a.passengers || 0))[0];
  const pax = (infra.airports || []).reduce((a, x) => a + (x.passengers || 0), 0);
  el.insertAdjacentHTML("beforeend", tiles([
    { label: tr("Busiest port"), value: topPort ? `${count3(topPort.gt)} GT` : "–", sub: topPort ? tr("{name}, ships' gross tons {year}", { name: topPort.name, year: topPort.year }) : "" },
    { label: tr("Busiest airport"), value: topAir ? count3(topAir.passengers) : "–", sub: topAir ? tr("{id} passengers {year}", { id: topAir.id, year: topAir.year }) : "" },
    { label: tr("Air passengers"), value: count3(pax), sub: tr("all {n} airports", { n: int(infra.airports?.length || 0) }) },
  ]));

  // --- ports and airports -----------------------------------------------------------------------------------------
  let portBars = null, airBars = null, portBubbles = null, airBubbles = null;
  {
    const v = infra.vintage || {};
    const pBody = section(el, { title: tr("Ports"), kicker: esc(v.ports || ""), note: esc(infra.rules?.ports || "") });
    const ports = (infra.ports || []).map((p) => ({ ...p, key: `p${p.id}` }));
    const portHover = (p) => {
      link.hover(p ? { cells: new Set(p.cell != null ? [p.cell] : []), label: p.name } : null);
      portBubbles?.setHot(p ? p.key : null);
    };
    portBars = barList(pBody, {
      rank: true, ariaLabel: tr("Busiest ports by ships' gross tonnage"),
      rows: ports.map((p) => ({ key: p.key, label: p.name, sub: `${p.state} · ${tr("{n} ship calls", { n: count3(p.calls) })}`, value: p.gt, text: `${count3(p.gt)} GT`, color: PORT_COLOR })),
      onHover: (r) => portHover(r ? ports.find((p) => p.key === r.key) : null),
      onClick: (r) => flyTo(ports.find((p) => p.key === r.key)),
    });
    pBody.insertAdjacentHTML("beforeend", `<p class="adv-note">${tr("Gross tonnage (GT) measures the size of the ships that entered and left, not the cargo they carried.")}${infra.unplaced?.ports?.length ? ` ${tr("Not located in Wikidata, so not mapped: {list}.", { list: esc(infra.unplaced.ports.join(", ")) })}` : ""}</p>`);

    const aBody = section(el, { title: tr("Airports"), kicker: esc(v.airports || ""), note: esc(infra.rules?.airports || "") });
    const airports = (infra.airports || []).map((a) => ({ ...a, key: `a${a.id}` }));
    let aMode = "pax";
    const aHost = mk("div");
    segmented(aBody, { label: tr("Rank by"), value: aMode, options: [{ value: "pax", label: tr("Passengers") }, { value: "cargo", label: tr("Cargo") }], onChange: (x) => { aMode = x; drawAir(); } });
    aBody.appendChild(aHost);
    const airHover = (a) => {
      link.hover(a ? { cells: new Set(a.cell != null ? [a.cell] : []), label: `${a.id} · ${a.name}` } : null);
      airBubbles?.setHot(a ? a.key : null);
    };
    function drawAir() {
      aHost.innerHTML = "";
      const k = aMode === "pax" ? "passengers" : "cargo_t";
      const list = airports.filter((a) => fin(a[k]) && a[k] > 0).sort((a, b) => b[k] - a[k]);
      airBars = barList(aHost, {
        rank: true, ariaLabel: aMode === "pax" ? tr("Busiest airports by passengers") : tr("Busiest cargo airports"),
        rows: list.map((a) => ({
          key: a.key, label: `${a.id} ${a.name}`, full: a.name, value: a[k],
          text: aMode === "pax" ? count3(a[k]) : `${count3(a[k])} t`,
          sub: aMode === "pax" ? `${count3(a.flights)} flights` : `${a.state}`, color: AIR_COLOR,
        })),
        onHover: (r) => airHover(r ? airports.find((a) => a.key === r.key) : null),
        onClick: (r) => flyTo(airports.find((a) => a.key === r.key)),
      });
      aHost.insertAdjacentHTML("beforeend", `<p class="adv-note">${aMode === "pax" ? tr("Passengers arriving and departing in the year (a round trip counts twice).") : tr("Air cargo loaded and unloaded, in tonnes.")}</p>`);
    }
    drawAir();

    // On the map: circles for ports (gross tons) and airports (passengers).
    const mBody = section(el, { title: tr("On the map") });
    let show = "both";
    segmented(mBody, {
      label: tr("Show"), value: show,
      options: [{ value: "both", label: tr("Ports & airports") }, { value: "ports", label: tr("Ports") }, { value: "air", label: tr("Airports") }, { value: "none", label: tr("None") }],
      onChange: (x) => { show = x; drawSites(); },
    });
    const sizeBox = mk("div");
    mBody.appendChild(sizeBox);
    portBubbles = ctx.bubbles("ports", {
      rMax: 20, alpha: 0.5,
      tip: (b) => `<b>${esc(b.it.name)}</b><br>${tr("Port")} · <b>${count3(b.it.gt)} GT</b> (${b.it.year}) · ${tr("rank {n}", { n: b.it.rank })}<br><span class="sub">${tr("{n} ship calls", { n: count3(b.it.calls) })}</span>`,
      onHover: (b) => portBars?.setHot(b ? b.key : null),
      onClick: (b) => { portBars?.setHot(b.key); flyTo(b.it); },
    });
    airBubbles = ctx.bubbles("airports", {
      rMax: 16, alpha: 0.5,
      tip: (b) => `<b>${esc(b.it.id)} · ${esc(b.it.name)}</b><br>${esc(infra.hubs?.[b.it.hub] || tr("Airport"))} · ${tr("{n} passengers", { n: `<b>${count3(b.it.passengers)}</b>` })}${fin(b.it.cargo_t) ? `<br><span class="sub">${tr("{n} t air cargo", { n: count3(b.it.cargo_t) })}</span>` : ""}`,
      onHover: (b) => airBars?.setHot(b ? b.key : null),
      onClick: (b) => { airBars?.setHot(b.key); flyTo(b.it); },
    });
    function drawSites() {
      const pMax = Math.max(1, ...ports.map((p) => p.gt || 0)), aMax = Math.max(1, ...airports.map((a) => a.passengers || 0));
      portBubbles.set(show === "both" || show === "ports" ? ports.filter((p) => fin(p.gt)).map((p) => ({ key: p.key, x: p.x, y: p.y, value: p.gt, color: PORT_COLOR, it: p })) : [], { vMax: pMax });
      airBubbles.set(show === "both" || show === "air" ? airports.filter((a) => fin(a.passengers) && a.passengers > 0).map((a) => ({ key: a.key, x: a.x, y: a.y, value: a.passengers, color: AIR_COLOR, it: a })) : [], { vMax: aMax });
      sizeBox.innerHTML = (show === "both" || show === "ports" ? sizeLegend([100e6, 1e9], (x) => 20 * Math.sqrt(x / pMax), (x) => `${count3(x)} GT`, tr("Ports (blue): ships' gross tonnage")) : "")
        + (show === "both" || show === "air" ? sizeLegend([1e6, 20e6], (x) => 16 * Math.sqrt(x / aMax), (x) => count3(x), tr("Airports (gold): passengers")) : "");
    }
    drawSites();

    // Roads and rail: the counts and rules (the map-art layers draw them; switches live in the Map menu).
    const nBody = section(el, { title: tr("Roads and rails"), open: false });
    const nRoad = [0, 0], nRail = [0, 0];
    for (const r of infra.roads || []) nRoad[r[2]] = (nRoad[r[2]] || 0) + 1;
    for (const r of infra.rail || []) nRail[r[2]] = (nRail[r[2]] || 0) + 1;
    const toggles = (() => { try { return app.ui.mapToggles?.() || []; } catch { return []; } })();
    nBody.innerHTML = `<p class="adv-note">${(infra.road_classes || []).map((c, i) => `<b>${esc(c.name)}</b>: ${tr("{n} hex links", { n: int(nRoad[i] || 0) })}`).join(" · ")}<br>${(infra.rail_tiers || []).map((c, i) => `<b>${esc(c.name)}</b>: ${tr("{n} hex links", { n: int(nRail[i] || 0) })}`).join(" · ")}</p>
      <p class="adv-note">${esc(infra.rules?.roads || "")}</p><p class="adv-note">${esc(infra.rules?.rail || "")}</p>
      ${toggles.length ? `<p class="adv-note">${tr("Switch the road, rail and site art on or off from the <b>Map</b> menu beside Resources.")}</p>` : ""}`;
  }
  function flyTo(p) {
    if (!p) return;
    focusPoint(app, p.x, p.y, Math.min(app.cam.maxScale, Math.max(app.cam.scale, (app.cam.fitScale || 1) * 3)));
  }

  el.insertAdjacentHTML("beforeend", sourcesHtml(data, infra.sources || [], [
    tr("Port and airport figures are 2025 totals (12 months) from the Ministry of Oceans and Fisheries and the airport operators, via KOSIS. Positions are Wikidata points."),
    tr("Port size is the gross tonnage of the ships that called, not cargo tonnes: KOSIS has no open per-port cargo table that lines up with these ports."),
    tr("No freight routes between cities: Korea's origin–destination freight data (Korea Transport Database) is released only on application."),
    tr("Natural Earth roads and rails are map art, not statistics: a simplified alignment that misses newer expressways and does not mark KTX lines."),
  ]));

  return {
    onMapHover(h) {
      portBars?.setHot(h.item?.kind === "port" ? `p${h.item.data?.id}` : null);
      airBars?.setHot(h.item?.kind === "airport" ? `a${h.item.data?.id}` : null);
    },
    onMapClick(ev) {
      if (ev.item?.kind === "port" || ev.item?.kind === "airport") { flyTo(ev.item.data); return true; }
      return false;
    },
  };

}
