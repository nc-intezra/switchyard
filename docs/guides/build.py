#!/usr/bin/env python3
"""Build the Switchyard guides into PDFs with a cover page, contents and index.

    pip install -r docs/guides/requirements.txt
    python docs/guides/build.py              # all guides, into dist/guides/
    python docs/guides/build.py admin --html # one guide, and keep the HTML

Each guide is docs/guides/<name>/guide.md. Headings are numbered by this
script, so write them without numbers:

    # Chapter              -> 1, 2, 3 ...   ("# Appendix A: ..." -> A, B ...)
    ## Section             -> 1.1, 1.2 ...
    ### Subsection         -> 1.1.1 ...

Index entries are HTML comments, invisible on GitHub, placed under the heading
they belong to. Separate entries with ";" and a sub-entry with "!":

    <!-- index: TLS!ACME mode; Let's Encrypt -->
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import markdown
from weasyprint import CSS, HTML

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
GUIDES = ["admin", "operator", "user"]

HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
INDEX = re.compile(r"<!--\s*index:\s*(.+?)\s*-->")
APPENDIX = re.compile(r"^Appendix ([A-Z])\s*[:.]\s*(.+)$")


def version() -> str:
    text = (REPO / "backend/switchyard/__init__.py").read_text()
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def build_date() -> str:
    """Date of the last commit to the guides, so rebuilds are reproducible."""
    try:
        out = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", str(HERE)],
            cwd=REPO, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        out = ""
    day = dt.date.fromisoformat(out) if out else dt.date.today()
    return f"{day:%B} {day.day}, {day.year}"


def slugify(text: str) -> str:
    """GitHub-style anchor, so links in the Markdown work on GitHub and in the PDF."""
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[`*_]", "", text).strip().lower()
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"\s", "-", text)


@dataclass
class Heading:
    level: int
    number: str
    title: str
    slug: str


@dataclass
class Guide:
    meta: dict[str, str]
    body: str
    headings: list[Heading] = field(default_factory=list)
    # term -> sub-term ("" for the term itself) -> list of heading slugs
    index: dict[str, dict[str, list[str]]] = field(default_factory=dict)


def parse(path: Path) -> Guide:
    text = path.read_text()
    meta: dict[str, str] = {}
    if text.startswith("---\n"):
        head, text = text[4:].split("\n---\n", 1)
        for line in head.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()

    guide = Guide(meta=meta, body="")
    counters = [0, 0, 0]
    appendix = None
    seen: set[str] = set()
    current: Heading | None = None
    out: list[str] = []
    in_fence = False

    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue

        m = HEADING.match(line)
        if m:
            level, title = len(m.group(1)), m.group(2)
            slug = base = slugify(title)
            n = 1
            while slug in seen:
                slug, n = f"{base}-{n}", n + 1
            seen.add(slug)
            if level == 1:
                a = APPENDIX.match(title)
                counters = [counters[0] + (0 if a else 1), 0, 0]
                appendix = a.group(1) if a else None
                number = f"Appendix {appendix}" if a else str(counters[0])
                shown = a.group(2) if a else title
            else:
                counters[level - 1] += 1
                for i in range(level, 3):
                    counters[i] = 0
                top = appendix or str(counters[0])
                number = ".".join([top, *map(str, counters[1:level])])
                shown = title
            current = Heading(level, number, shown, slug)
            guide.headings.append(current)
            out.append(
                f'{m.group(1)} <span class="num">{html.escape(number)}</span> {shown} {{#{slug}}}'
            )
            continue

        for im in INDEX.finditer(line):
            if current is None:
                sys.exit(f"{path}: index entry before the first heading: {im.group(0)}")
            for entry in im.group(1).split(";"):
                term, _, sub = (p.strip() for p in entry.partition("!"))
                if term:
                    refs = guide.index.setdefault(term, {}).setdefault(sub, [])
                    if current.slug not in refs:
                        refs.append(current.slug)
        line = INDEX.sub("", line)

        # GitHub task lists -> boxes on paper
        line = re.sub(r"^(\s*)- \[ \] ", r"\1- ☐ ", line)
        out.append(line)

    guide.body = "\n".join(out)
    return guide


def sort_key(term: str) -> tuple[str, str]:
    bare = re.sub(r"^[^A-Za-z0-9]+", "", term).lower()
    return (bare, term)


def render_cover(g: Guide, ver: str, date: str) -> str:
    m = g.meta
    return f"""
<section class="cover">
  <div class="brand">
    <svg viewBox="0 0 64 64" width="64" height="64" aria-hidden="true">
      <rect width="64" height="64" rx="14" fill="currentColor"/>
      <g fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round">
        <path d="M14 20h36M14 32h12c8 0 10 12 24 12M14 44h36"/>
      </g>
      <g fill="#fff"><circle cx="14" cy="20" r="4"/><circle cx="14" cy="32" r="4"/>
      <circle cx="14" cy="44" r="4"/><circle cx="50" cy="20" r="4"/><circle cx="50" cy="44" r="4"/></g>
    </svg>
    <span>Switchyard</span>
  </div>
  <div class="cover-title">
    <h1 class="title">{html.escape(m.get("title", "Guide"))}</h1>
    <p class="subtitle">{html.escape(m.get("subtitle", ""))}</p>
  </div>
  <dl class="cover-meta">
    <dt>Version</dt><dd>{html.escape(ver)}</dd>
    <dt>Published</dt><dd>{html.escape(date)}</dd>
    <dt>For</dt><dd>{html.escape(m.get("audience", ""))}</dd>
  </dl>
  <p class="cover-foot">Switchyard is free software under the GPL-3.0 license.
  github.com/nc-intezra/switchyard</p>
</section>"""


def render_toc(g: Guide) -> str:
    rows = []
    for h in g.headings:
        if h.level > 2:
            continue
        rows.append(
            f'<li class="toc-{h.level}"><a href="#{h.slug}">'
            f'<span class="num">{html.escape(h.number)}</span> '
            f"{_inline(h.title)}</a></li>"
        )
    return f'<section class="toc"><h1 class="front">Contents</h1><ul>{"".join(rows)}</ul></section>'


def render_index(g: Guide) -> str:
    groups: dict[str, list[str]] = {}
    for term in sorted(g.index, key=sort_key):
        subs = g.index[term]
        letter = sort_key(term)[0][:1].upper() or "#"
        if letter.isdigit():
            letter = "#"
        refs = lambda slugs: ", ".join(f'<a class="pg" href="#{s}"></a>' for s in slugs)  # noqa: E731
        item = f'<li><span class="term">{_inline(term)}</span>'
        if "" in subs:
            item += f" {refs(subs[''])}"
        others = sorted((s for s in subs if s), key=str.lower)
        if others:
            item += "<ul>" + "".join(
                f'<li><span class="term">{_inline(s)}</span> {refs(subs[s])}</li>' for s in others
            ) + "</ul>"
        groups.setdefault(letter, []).append(item + "</li>")
    body = "".join(
        f'<div class="letter"><h3>{k}</h3><ul>{"".join(v)}</ul></div>' for k, v in groups.items()
    )
    return f'<section class="index"><h1 class="front" id="index">Index</h1><div class="cols">{body}</div></section>'


def _inline(text: str) -> str:
    """Markdown for a heading or index term: escape, then `code`."""
    text = html.escape(text, quote=False)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)


def build(name: str, out_dir: Path, keep_html: bool) -> Path:
    src = HERE / name / "guide.md"
    g = parse(src)
    ver, date = version(), build_date()
    body = markdown.markdown(
        g.body, extensions=["tables", "fenced_code", "attr_list", "sane_lists"]
    )
    title = f"Switchyard {g.meta.get('title', name)}"
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(g.meta.get('subtitle', ''))}">
<meta name="generator" content="docs/guides/build.py">
</head><body data-guide="{html.escape(g.meta.get('title', ''))}" data-version="{ver}">
{render_cover(g, ver, date)}
{render_toc(g)}
<main>{body}</main>
{render_index(g)}
</body></html>"""

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"switchyard-{name}-guide-{ver}"
    css = (HERE / "guide.css").read_text().replace(
        "@@FOOTER@@", f"Switchyard {ver} · {g.meta.get('title', '')}"
    )
    if keep_html:
        (out_dir / f"{stem}.html").write_text(
            doc.replace("</head>", f"<style>{css}</style></head>")
        )
    pdf = out_dir / f"{stem}.pdf"
    HTML(string=doc, base_url=str(src.parent) + "/").write_pdf(
        pdf, stylesheets=[CSS(string=css)]
    )
    return pdf


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("guides", nargs="*", metavar="guide", help=f"any of {', '.join(GUIDES)}")
    ap.add_argument("--out", type=Path, default=REPO / "dist/guides")
    ap.add_argument("--html", action="store_true", help="also write the HTML")
    args = ap.parse_args()
    unknown = set(args.guides) - set(GUIDES)
    if unknown:
        ap.error(f"unknown guide: {', '.join(sorted(unknown))}")
    for name in args.guides or GUIDES:
        print(build(name, args.out, args.html))
    return 0


if __name__ == "__main__":
    sys.exit(main())
