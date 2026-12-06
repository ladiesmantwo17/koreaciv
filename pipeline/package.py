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
        if lang == "ko":
            idx = site / "index.html"
            idx.write_text(translate_index(idx.read_text(encoding="utf-8"), table), encoding="utf-8")
        # 2. The source code, served next to the site.
        src_size = _zip(site / SOURCE_ZIP, src_files, ROOT, NAME)
        # 3. The whole site as one zip, for uploading.
        bundle = ROOT / f"{name}.zip"
        site_size = _zip(bundle, _files(site, ["."]), site, name)
        print(f"{bundle.name}  ({mb(site_size)})  ← upload this: it unzips to {name}/ ({n_site} site files + {SOURCE_ZIP})")
    print(f"  {SOURCE_ZIP}: {len(src_files)} files, {mb(src_size)}")
