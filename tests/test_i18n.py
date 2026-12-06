"""The Korean table (web/i18n/ko.json) covers every text the code translates, and keeps its placeholders."""

import html
import json
import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
# t("…"), t('…') or t(`…`) (or tr(…), where a file imports t as tr) with a literal first argument (a template with
# ${…} is not a literal).
CALL = re.compile(r"""\b(?:t|tr)\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`[^`$]*`)""")
# t(cond ? "a" : "b", …) and t(x || "fallback"): the literals in a ternary or a fallback are translated too.
STR = r'''("(?:[^"\\]|\\.)*")'''
TERNARY = re.compile(r"\b(?:t|tr)\(\s*[^(),?`]+\?\s*" + STR + r"\s*:\s*" + STR)
FALLBACK = re.compile(r"\b(?:t|tr)\(\s*[^\"'`(),|]+\|\|\s*" + STR + r"\s*[,)]")
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def literals() -> dict[str, str]:
    out = {}
    for f in sorted(p for p in (WEB / "js").rglob("*.js") if p.name != "i18n.js"):
        text = f.read_text(encoding="utf-8")
        for m in CALL.finditer(text):
            raw = m[1]
            s = json.loads(raw) if raw[0] == '"' else raw[1:-1].replace("\\'", "'")
            out.setdefault(s, f.relative_to(WEB).as_posix())
        for rx in (TERNARY, FALLBACK):
            for m in rx.finditer(text):
                for raw in m.groups():
                    if raw != '""':
                        out.setdefault(json.loads(raw), f.relative_to(WEB).as_posix())
    return out


def data_texts() -> dict[str, str]:
    """Every text the paths in web/i18n/fields.json reach in web/data, as {text: "file path"}; loose (~) paths may
    also be covered by a {placeholder} pattern, so they are returned with a trailing "~"."""
    fields = json.loads((WEB / "i18n" / "fields.json").read_text(encoding="utf-8"))
    out = {}
    for name, paths in fields.items():
        f = WEB / "data" / f"{name}.json"
        if name.startswith("_") or not f.exists():
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        for path in paths:
            loose = path.endswith("~")
            steps = re.findall(r"\[\]|\*|[^.[\]*]+", path.lstrip("!").rstrip("~"))

            def walk(node, i):
                if isinstance(node, list) and steps[i] == "[]":
                    items = node
                elif isinstance(node, dict) and steps[i] == "*":
                    items = node.values()
                elif isinstance(node, dict) and steps[i] in node:
                    items = [node[steps[i]]]
                else:
                    return
                for x in items:
                    if i == len(steps) - 1:
                        if isinstance(x, str) and re.search("[A-Za-z]", x):
                            out.setdefault(x, f"{name}:{path}")
                    else:
                        walk(x, i + 1)
            walk(data, 0)
    return out


def pattern_match(table: dict, s: str) -> bool:
    for k in table:
        if not PLACEHOLDER.search(k):
            continue
        rx = "".join("(.+?)" if PLACEHOLDER.fullmatch(part) else re.escape(part)
                      for part in re.split(r"(\{\w+\})", k))
        if re.fullmatch(rx, s):
            return True
    return False


class KoreanTableTest(unittest.TestCase):
    def setUp(self):
        self.table = json.loads((WEB / "i18n" / "ko.json").read_text(encoding="utf-8"))

    def test_every_literal_has_korean(self):
        missing = {s: f for s, f in literals().items() if s not in self.table}
        self.assertEqual(missing, {}, f"{len(missing)} texts without a Korean entry")

    def test_every_data_text_has_korean(self):
        missing = {s: where for s, where in data_texts().items()
                   if s not in self.table and not (where.endswith("~") and pattern_match(self.table, s))}
        self.assertEqual(missing, {}, f"{len(missing)} data texts without a Korean entry")

    def test_index_html_has_korean(self):
        """The text `pipeline package` translates in index.html (prose attributes and text nodes)."""
        src = re.sub(r"<script.*?</script>|<style.*?</style>", "", (WEB / "index.html").read_text(encoding="utf-8"),
                     flags=re.S)
        texts = [html.unescape(m[1]) for m in re.finditer(r'(?:content|title|aria-label|placeholder|alt)="([^"]+)"', src)]
        texts += [html.unescape(m[1].strip()) for m in re.finditer(r">([^<>]*[A-Za-z][^<>]*)<", src)]
        # Prose only: not URLs, the viewport string or one-word tag values (website, koreaciv, summary_large_image).
        prose = {s for s in texts if " " in s and not re.match(r"https?://|width=", s)}
        self.assertEqual(sorted(prose - set(self.table)), [])

    def test_placeholders_match(self):
        bad = [k for k, v in self.table.items() if set(PLACEHOLDER.findall(k)) != set(PLACEHOLDER.findall(v))]
        self.assertEqual(bad, [])

    def test_no_empty_translation(self):
        self.assertEqual([k for k, v in self.table.items() if not v.strip()], [])


if __name__ == "__main__":
    unittest.main()
