"""Build the deploy packages: two single-language sites from one codebase, koreaciv-en.zip and koreaciv-ko.zip in the
project root. Each unzips to a koreaciv-en/ or koreaciv-ko/ folder holding the static site. (dist/koreaciv-en/ and
dist/koreaciv-ko/ are the same folders unzipped, kept for local testing.)

The two sites differ only in index.html: the Korean one says <html lang="ko">, which makes web/js/i18n.js look up
every text in web/i18n/ko.json, and its title, social tags and static labels are translated here with that table.

The site gets a copy of the source code as koreaciv-source.zip, linked from the in-app help, so anyone can download,
run and remix it. Both zips are deterministic (sorted entries, fixed timestamps), so rebuilding from unchanged files
gives byte-identical archives.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import zipfile
from pathlib import Path

from .core.paths import ROOT, WEB

NAME = "koreaciv"
LANGS = ("en", "ko")
DIST = ROOT / "dist"
# Where dist/ is served (GitHub Pages). Each site lives at SITE_URL + "koreaciv-<lang>/"; the social tags in index.html
# need that absolute address, so the YOUR-SITE placeholder is filled in per site here.
SITE_URL = "https://ladiesmantwo17.github.io/koreaciv/"
PLACEHOLDER = "https://YOUR-SITE/koreaciv/"
# dist/index.html: the root of the served folder, linking to the two sites.
ROOT_PAGE = """<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>koreaciv</title>
  <style>
    body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #131e2a; color: #f8f0d8;
           font-family: system-ui, sans-serif; }
    main { text-align: center; padding: 2rem; }
    h1 { color: #c9a45c; letter-spacing: .05em; }
    a { display: inline-block; margin: .5rem; padding: .8rem 1.6rem; border: 1px solid #c9a45c; border-radius: 6px;
        color: #f8f0d8; text-decoration: none; }
    a:hover { background: #c9a45c; color: #131e2a; }
  </style>
</head>
<body>
  <main>
    <h1>koreaciv</h1>
    <p>대한민국을 전략 게임 지도로 &middot; South Korea as a strategy-game map</p>
    <a href="koreaciv-ko/" lang="ko">한국어</a>
    <a href="koreaciv-en/" lang="en">English</a>
  </main>
</body>
</html>
"""
SOURCE_ZIP = f"{NAME}-source.zip"

# What goes into the source zip (relative to ROOT). Downloads, caches and build output are left out: anyone can
# recreate them with `uv run python -m pipeline all`.
SOURCE_ITEMS = ["README.md", "LICENSE", "pyproject.toml", "uv.lock", ".gitignore", "docs", "pipeline", "tests", "web"]
SKIP_NAMES = {"__pycache__", ".DS_Store"}
SKIP_SUFFIXES = {".pyc", ".part"}
# Dev-only pages (the art gallery) ship in the source zip but not on the public site.
SITE_SKIP_DIRS = {"dev"}

ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def _files(base: Path, rel_items):
    for item in rel_items:
        p = base / item
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not (SKIP_NAMES & set(f.relative_to(base).parts)) and f.suffix not in SKIP_SUFFIXES:
                    yield f


def _zip(path: Path, files, base: Path, prefix: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".zip.part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(set(files), key=lambda f: f.relative_to(base).as_posix()):
            info = zipfile.ZipInfo(f"{prefix}/{f.relative_to(base).as_posix()}", ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, f.read_bytes(), compresslevel=9)
    tmp.replace(path)
    return path.stat().st_size


def translate_index(text: str, table: dict) -> str:
    """index.html for the Korean site: lang="ko", and every attribute value or text node that is a key of the table
    (title, social tags, aria-labels, placeholders) replaced by its Korean text."""
    def tr(s):
        k = html.unescape(s)
        return html.escape(table[k], quote=True) if k in table else s
    text = text.replace('<html lang="en">', '<html lang="ko">', 1)
    text = re.sub(r'((?:content|title|aria-label|placeholder|alt)=")([^"]+)(")', lambda m: m[1] + tr(m[2]) + m[3], text)
    def node(m):
        core = m[1].strip()
        return ">" + m[1].replace(core, tr(core), 1) + "<"
    return re.sub(r">([^<>]*[A-Za-z][^<>]*)<", node, text)


def cmd_package() -> None:
    missing = [p for p in ("data/cities.json", "data/world.json", "index.html", "i18n/ko.json") if not (WEB / p).exists()]
    if missing:
        raise SystemExit(f"web/ is incomplete ({', '.join(missing)} missing): run `uv run python -m pipeline all` first")
    if DIST.exists():
        shutil.rmtree(DIST)
    (ROOT / f"{NAME}.zip").unlink(missing_ok=True)  # older single-site layout
    src_files = list(_files(ROOT, SOURCE_ITEMS))
    table = json.loads((WEB / "i18n" / "ko.json").read_text(encoding="utf-8"))
    mb = lambda b: f"{b / 1e6:.1f} MB"  # noqa: E731
    for lang in LANGS:
        name = f"{NAME}-{lang}"
        site = DIST / name
        site.mkdir(parents=True)
        # 1. The site: web/ without the dev pages (and, on the English site, without the Korean table).
        n_site = 0
        for f in _files(WEB, ["."]):
            rel = f.relative_to(WEB)
            if rel.parts[0] in SITE_SKIP_DIRS or (lang == "en" and rel.parts[0] == "i18n"):
                continue
            dst = site / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            n_site += 1
        idx = site / "index.html"
        text = idx.read_text(encoding="utf-8").replace(PLACEHOLDER, f"{SITE_URL}{name}/")
        if lang == "ko":
            text = translate_index(text, table)
            # The Korean link-preview card (made with web/dev/og.html) replaces the default one.
            shutil.copy2(WEB / "i18n" / "og-image.png", site / "og-image.png")
        idx.write_text(text, encoding="utf-8")
        # 2. The source code, served next to the site.
        src_size = _zip(site / SOURCE_ZIP, src_files, ROOT, NAME)
        # 3. The whole site as one zip, for uploading.
        bundle = ROOT / f"{name}.zip"
        site_size = _zip(bundle, _files(site, ["."]), site, name)
        print(f"{bundle.name}  ({mb(site_size)})  ← upload this: it unzips to {name}/ ({n_site} site files + {SOURCE_ZIP})")
    print(f"  {SOURCE_ZIP}: {len(src_files)} files, {mb(src_size)}")
    (DIST / "index.html").write_text(ROOT_PAGE, encoding="utf-8")
