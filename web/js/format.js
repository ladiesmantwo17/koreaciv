import { KO } from "./i18n.js";

// Korean units: 만 (1e4), 억 (1e8), 조 (1e12), to three significant figures.
export function compactKo(n) {
  const a = Math.abs(n);
  const sig = (d, unit) => (+(n / d).toFixed(a / d >= 100 ? 0 : a / d >= 10 ? 1 : 2)).toLocaleString("en-US") + unit;
  if (a >= 1e4 && a < 1e12) {
    const d = a >= 1e8 ? 1e8 : 1e4;
    if (Math.abs(+(n / d).toFixed(0)) >= 1e4) return compactKo(Math.sign(n) * d * 1e4); // 9999.6만 → 1억
  }
  if (a >= 1e12) return sig(1e12, "조");
  if (a >= 1e8) return sig(1e8, "억");
  if (a >= 1e4) return sig(1e4, "만");
  return Math.round(n).toLocaleString("en-US");
}

export function compact(n) {
  if (n == null || Number.isNaN(n)) return "–";
  if (KO) return compactKo(n);
  const a = Math.abs(n);
  if (a >= 1e12) return (n / 1e12).toFixed(a >= 1e13 ? 1 : 2) + "T";
  if (a >= 1e9) return (n / 1e9).toFixed(a >= 1e11 ? 0 : 1) + "B";
  if (a >= 1e6) return (n / 1e6).toFixed(a >= 1e8 ? 0 : 1) + "M";
  if (a >= 1e3) return (n / 1e3).toFixed(a >= 1e5 ? 0 : 1).replace(/\.0$/, "") + "K";
  return String(Math.round(n));
}

export const money = (n) => (n == null ? "–" : KO ? compact(n) + "원" : "₩" + compact(n));
export const dollars = (n) => (n == null ? "–" : KO ? Math.round(n).toLocaleString("en-US") + "원" : "₩" + Math.round(n).toLocaleString("en-US"));
export const int = (n) => (n == null ? "–" : Math.round(n).toLocaleString("en-US"));
export const pct = (x, d = 1) => (x == null ? "–" : (x * 100).toFixed(d) + "%");

export function yieldValue(y, v) {
  return y.unit === "krw" ? money(v) : compact(v);
}

export function popShort(n) {
  if (KO) return compactKo(n);
  if (n >= 1e7) return Math.round(n / 1e6) + "M";
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
  return Math.round(n / 1e3) + "K";
}

export const esc = (s) =>
  String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
