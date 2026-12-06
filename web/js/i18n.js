// Language. koreaciv ships as two single-language sites (`pipeline package` builds koreaciv-en and koreaciv-ko);
// the page's <html lang> says which one this is. For local testing, ?lang=ko or ?lang=en overrides it.
//
// Text is written in English in the code and looked up in one table, web/i18n/ko.json ({English: Korean}). The
// package step uses the same table for index.html's title and social tags. A string missing from the table shows in
// English; tests/test_i18n.py lists every t("…") literal and data-file text without a Korean entry.

const override = new URLSearchParams(location.search).get("lang");
export const LANG = override === "ko" || override === "en" ? override : document.documentElement.lang === "ko" ? "ko" : "en";
export const KO = LANG === "ko";
if (override) document.documentElement.lang = LANG;

const load = (f) => fetch(new URL(`../i18n/${f}`, import.meta.url)).then((r) => r.json()).catch(() => ({}));
const [TABLE, FIELDS] = KO ? await Promise.all([load("ko.json"), load("fields.json")]) : [{}, {}];

/** Translate `s` (English, as written in the code) and fill {name} placeholders from `vars`. */
export function t(s, vars) {
  let out = s == null ? s : (KO && TABLE[s]) || s;
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m));
  return out;
}

// Keys with {placeholders} as patterns, for data text that has numbers or names in it ("3 units, KEPCO: 고리").
// The captured parts are translated too.
let patterns = null;
function byPattern(s) {
  patterns ??= Object.keys(TABLE).filter((k) => /\{\w+\}/.test(k)).map((k) => {
    const names = [];
    const src = k.split(/(\{\w+\})/).map((part) => {
      const m = /^\{(\w+)\}$/.exec(part);
      if (!m) return part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      names.push(m[1]);
      return "(.+?)";
    }).join("");
    return { re: new RegExp(`^${src}$`), names, key: k };
  });
  for (const p of patterns) {
    const m = p.re.exec(s);
    if (m) return t(p.key, Object.fromEntries(p.names.map((n, i) => [n, t(m[i + 1])])));
  }
  return s;
}

/** Translate a data file's text fields in place (the paths in web/i18n/fields.json). */
export function localizeData(name, data) {
  if (!KO || !data || !FIELDS[name]) return data;
  for (const path of FIELDS[name]) {
    if (path.startsWith("!")) continue; // checked by the tests, translated where shown
    const loose = path.endsWith("~");
    const steps = (loose ? path.slice(0, -1) : path).match(/\[\]|\*|[^.[\]*]+/g) || [];
    const tr = (s) => (typeof s !== "string" ? s : TABLE[s] ? TABLE[s] : loose ? byPattern(s) : s);
    const walk = (node, i) => {
      if (node == null || typeof node !== "object") return;
      const step = steps[i], last = i === steps.length - 1;
      const keys = step === "[]" ? (Array.isArray(node) ? node.keys() : []) : step === "*" ? Object.keys(node) : [step];
      for (const k of keys) {
        if (!(k in node)) continue;
        if (last) node[k] = tr(node[k]);
        else walk(node[k], i + 1);
      }
    };
    walk(data, 0);
  }
  return data;
}

/** English plural: "1 unit" / "3 units". Korean has no plural: the singular form's translation is used for both. */
export const plural = (n, one, many, vars) => t(n === 1 || KO ? one : many, { n, ...vars });

// Place names. On the Korean site every loaded object that has both `name` and `name_ko` gets its Korean name as
// `name` (short forms: 서울, not 서울특별시; 충북, not 충청북도) and its English name as `name_ko`, so code that shows
// "name (name_ko)" stays bilingual the other way round.
const PROVINCE_KO = {
  BSN: "부산", CBK: "충북", CNM: "충남", DGU: "대구", DJN: "대전", GWN: "강원", GBK: "경북", GGI: "경기", GNM: "경남",
  ICN: "인천", JJU: "제주", JBK: "전북", JNG: "전남광주", SJG: "세종", SEL: "서울", USN: "울산",
};
export const provinceKo = (abbr) => PROVINCE_KO[abbr];
const shortCity = (ko) => {
  const s = ko.replace(/(특별시|광역시|특별자치시)$/, "");
  return s.length > 2 && s.endsWith("시") ? s.slice(0, -1) : s;
};

export function localizeNames(node) {
  if (!KO || node == null || typeof node !== "object") return node;
  if (Array.isArray(node)) {
    for (const x of node) localizeNames(x);
    return node;
  }
  if (typeof node.name === "string" && typeof node.name_ko === "string" && node.name_ko) {
    const en = node.name;
    const ko = (node.abbr && PROVINCE_KO[node.abbr]) || (typeof node.full === "string" ? shortCity(node.name_ko) : node.name_ko);
    if (typeof node.full === "string") {
      const st = node.states?.[0];
      node.full = node.full.includes(", ") && PROVINCE_KO[st] ? `${ko}, ${PROVINCE_KO[st]}` : ko;
    }
    if (typeof node.short === "string") node.short = ko;
    node.name = ko;
    node.name_ko = en;
  }
  for (const v of Object.values(node)) if (v && typeof v === "object") localizeNames(v);
  return node;
}

// Fonts. Latin glyphs keep the game's serif; Hangul falls through to the Korean fonts.
export const SERIF = '"Palatino Linotype", Palatino, "Book Antiqua", Georgia, "Nanum Myeongjo", AppleMyungjo, Batang, serif';
export const SANS = '-apple-system, "Segoe UI", system-ui, "Apple SD Gothic Neo", "Malgun Gothic", "Noto Sans KR", sans-serif';

/** Translate index.html's static text in place (on the Korean site, the package step has done it already). */
export function translateDocument(root = document) {
  if (!KO) return;
  document.title = t(document.title);
  for (const el of root.querySelectorAll("[aria-label], [title], [placeholder]")) {
    for (const a of ["aria-label", "title", "placeholder"]) if (el.hasAttribute(a)) el.setAttribute(a, t(el.getAttribute(a)));
  }
  const walk = document.createTreeWalker(root.body || root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const s = n.nodeValue.trim();
    if (s && TABLE[s]) n.nodeValue = n.nodeValue.replace(s, TABLE[s]);
  }
}
