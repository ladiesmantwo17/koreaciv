// Map-art extension: tile improvements (expressways and major roads, railways, ports, airports) and wonders, each
// as a static layer drawn into the cached map (nothing animates; an idle map draws no frames), with a switch in the
// "Map" menu. (The US version's forts and trade routes are not drawn: no military layer, no open freight routes.)
//
// Data: infrastructure.json and wonders.json (loaded eagerly by main.js right after the first frame; app.loadData
// returns the same promise). A missing file (null) leaves its layers off and their switches harmless. Defaults: all
// on (roads, rail and hubs only from the region view in: see each layer's minRpx).
import { createModel } from "./model.js";
import { makeLayers } from "./layers.js";
import { tips } from "./tips.js";
import { t as tr } from "../../i18n.js";

const TOGGLES = [
  { id: "roads", label: tr("Roads"), icon: "t-road", def: true, title: tr("Expressways and major roads (Natural Earth, as map art)"), layers: ["roads"] },
  { id: "rail", label: tr("Railways"), icon: "t-rail", def: true, title: tr("Main and secondary rail lines (Natural Earth, as map art)"), layers: ["rail"] },
  { id: "hubs", label: tr("Ports & airports"), icon: "d-harbor", def: true, title: tr("Trade ports by ships' gross tonnage, airports by passengers (KOSIS, 2025)"), layers: ["hubs"] },
  { id: "wonders", label: tr("Wonders"), icon: "w-landmark", def: true, title: tr("National parks by visitors and UNESCO World Heritage sites"), layers: ["wonders", "protected", "plates"] },
];

export function install(app) {
  const model = createModel(app.w);
  const on = Object.fromEntries(TOGGLES.map((t) => [t.id, t.def]));
  const layers = makeLayers(model, on, { tips, app });
  for (const l of layers) app.registerStaticLayer(l);

  for (const t of TOGGLES) {
    app.ui.addMapToggle({
      id: t.id, label: t.label, icon: t.icon, title: t.title, default: t.def,
      get: () => on[t.id],
      set: (v) => {
        on[t.id] = !!v;
        app.requestDraw();
      },
    });
  }

  const apply = (name, data) => {
    model.setData(name, data);
    app.requestDraw();
  };
  for (const name of ["infrastructure", "wonders"]) {
    if (app.data[name] !== undefined) apply(name, app.data[name]);
    else app.loadData(name).then((d) => apply(name, d), (err) => console.warn(`map layers: ${name} failed to load`, err));
  }

  // For debugging and the gallery: the model and switches.
  app.mapArt = { model, on, layers };
}
