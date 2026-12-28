"""Build only sanitized guide sources. Never ingest a private inventory or catalog."""
import base64
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urljoin

from mkdocs.commands.build import build
from mkdocs.config import load_config

BASE = Path(__file__).resolve().parent
OUTPUT = Path.home() / "InstanceKeepsakes" / "handbook"
ARTICLE = '<article class="md-content__inner md-typeset">'
PICTURES = {"album.png", "tray.png", "library.png", "saved.png", "timeline.png"}


def chapters(nav):
    for entry in nav:
        for title, value in entry.items():
            if isinstance(value, list):
                yield from chapters(value)
            else:
                yield title, value


def assemble(site):
    config = load_config(config_file=str(BASE / "mkdocs.yml"), site_dir=str(site), strict=True)
    chapters_list = list(chapters(config.nav))
    expected = {path for _, path in chapters_list} | {"assets/guide.css"} | {"assets/" + f for f in PICTURES}
    docs = BASE / "docs"
    actual = {p.relative_to(docs).as_posix() for p in docs.rglob("*") if p.is_file()}
    if actual != expected or any(p.is_symlink() for p in docs.rglob("*")):
        raise ValueError("Review missing or unlisted documentation files before publishing")
    build(config)
    pages = {}
    for title, source in chapters_list:
        route = "/" + (source[:-8] if source.endswith("index.md") else source[:-3] + "/")
        pages[route] = title
    sections = {}
    for page in site.rglob("*.html"):
        html = page.read_text()
        if re.search(r'<(?:script|img|link)\b[^>]*(?:src|href)="(?:https?:)?//', html):
            raise ValueError("A manual asset requires remote access")

        # Material emits small inline scripts. Serve the same code under script-src 'self'.
        def external(match):
            code = match[1]
            name = "assets/guide-" + hashlib.sha256(code.encode()).hexdigest()[:16] + ".js"
            (site / name).write_text(code)
            return '<script src="/manual/' + name + '"></script>'

        html = re.sub(r"<script>(.*?)</script>", external, html, flags=re.S)
        if page.name == "index.html":
            route = "/" + page.relative_to(site).as_posix()[:-10]
            if route not in pages or ARTICLE not in html:
                raise ValueError("Check MkDocs theme and navigation")
            sections[route] = html.split(ARTICLE, 1)[1].split("</article>", 1)[0].strip()
            links = ('<nav class="guide-links" aria-label="Library shortcuts"><a href="/">← Keepsakes</a>'
                     '<a href="/manual/">All topics</a><a href="/manual/Field-Guide.pdf">Download PDF</a>'
                     '<a href="/manual/emergency/">Emergency</a><span id="ks-account"></span></nav>')
            html = html.replace(ARTICLE, ARTICLE + links, 1)
        page.write_text(html)
    if pages.keys() != sections.keys():
        raise ValueError("Missing chapters")
    return pages, sections


def book(title, routes, pages, sections):
    ids = {route: "chapter-" + str(i) for i, route in enumerate(routes, 1)}
    css = (BASE / "manual-print.css").read_text()
    content = [f'<!doctype html><html lang="en"><meta charset="utf-8">'
               f'<meta name="viewport" content="width=device-width, initial-scale=1">'
               f'<title>{title} | Keepsakes</title><style>{css}</style><body>']
    if len(routes) > 1:
        content.append(f'<nav id="contents"><div class="label">KEEPSAKES &nbsp; / &nbsp; OFFLINE EDITION</div>'
                       f'<h1>{title}</h1><p>Choose a chapter, or use Command–F to find a word in the whole book.</p>')
        for i, route in enumerate(routes, 1):
            content.append(f'<a href="#{ids[route]}"><b>{i:02}</b> {pages[route]}</a>')
        content.append('</nav>')
    for i, route in enumerate(routes, 1):
        def href(match):
            destination = urljoin(route, match[1])
            if destination not in pages:
                raise ValueError("Unknown chapter " + destination)
            return 'href="#' + ids[destination] + '"' if destination in ids else 'class="cross-reference"'

        def image(match):
            filename = Path(match[1]).name
            if filename not in PICTURES:
                raise ValueError("Unknown illustration")
            data = base64.b64encode((BASE / "docs/assets" / filename).read_bytes()).decode()
            return 'src="data:image/png;base64,' + data + '"'

        html = re.sub(r'href="(?!https?://)([^"]+)"', href, sections[route])
        html = re.sub(r'src="([^"]+)"', image, html)
        back = '<a href="#contents">Contents ↑</a>' if len(routes) > 1 else ""
        content.append(f'<section id="{ids[route]}"><div class="label">KEEPSAKES &nbsp; / &nbsp; {i:02} {back}</div>{html}</section>')
    return "".join(content) + "</body></html>"


def main():
    os.umask(0o077)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if OUTPUT.is_symlink() or (OUTPUT / "site").is_symlink():
        raise ValueError("Expected a private handbook directory")
    with tempfile.TemporaryDirectory(dir=OUTPUT) as tmp:
        work = Path(tmp)
        site = work / "site"
        pages, sections = assemble(site)
        editions = [
            ("Field-Guide", "Field guide", list(pages)),
            ("User-Manual", "User manual", [p for p in pages if p.startswith("/user-manual/")]),
            ("Owners-Handbook", "Owner’s handbook", [p for p in pages if p.startswith("/owners-handbook/")]),
            ("START-HERE", "Emergency guide", ["/emergency/"]),
        ]
        for filename, title, routes in editions:
            html = book(title, routes, pages, sections)
            if filename == "Field-Guide":
                (work / "START-HERE.html").write_text(html)
            subprocess.run(["weasyprint", "-", str(work / (filename + ".pdf"))],
                           input=html.encode(), check=True)
        shutil.copyfile(work / "Field-Guide.pdf", site / "Field-Guide.pdf")
        target = OUTPUT / "site"
        if target.exists():
            if not (target / "assets/guide.css").is_file():
                raise ValueError("Refusing to replace an unknown directory")
            target.rename(work / "old-site")
        try:
            site.rename(target)
        except OSError:
            if (work / "old-site").exists():
                (work / "old-site").rename(target)
            raise
        for path in work.iterdir():
            if path.is_file():
                path.replace(OUTPUT / path.name)
    print(f"Built {len(pages)} chapters in {OUTPUT}")


if __name__ == "__main__":
    main()
