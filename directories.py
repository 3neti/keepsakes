"""Project paired MkDocs pages into private, source-aware browsing indexes."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

import redemption
import timeline


def pages(site, source, slug):
    folder = site/source/slug
    files = [folder/"index.html", *sorted(folder.glob("page-*/index.html"))]
    for number, path in enumerate(files, 1):
        article = BeautifulSoup(path.read_text(), "html.parser").article
        markers = [re.search(r"Page (\d+) of (\d+)", p.get_text())
                   for p in article.find_all("p", recursive=False)]
        numbers = [tuple(map(int, match.groups())) for match in markers if match]
        if (len(files) > 1 and not numbers) or any(pair != (number, len(files)) for pair in numbers):
            raise ValueError(f"Incomplete pagination in {source}/{slug}")
        for tag in article.select("a[href], img[src]"):
            attr = "src" if tag.name == "img" else "href"
            url = urlsplit(urljoin("/" + path.relative_to(site).as_posix(), tag[attr]))
            if url.scheme or url.netloc or not url.path.startswith("/" + source + "/"):
                raise ValueError("Non-local directory link")
            target = timeline.inside(site/source, url.path[len(source)+2:])
            if target.is_dir():
                target /= "index.html"
            if not target.is_file():
                raise ValueError(f"Missing directory target in {source}/{slug}")
            tag[attr] = ".." + url.path + ("#" + url.fragment if url.fragment else "")
        yield article


def directory(site, slug, summaries):
    doc = BeautifulSoup((site/"primary/index.html").read_text(), "html.parser")
    for tag in doc.select('link[rel="prev"],link[rel="next"],.md-footer__inner,.md-sidebar--secondary'):
        tag.decompose()
    article = doc.article
    article.clear()

    def add(parent, name, text="", **attrs):
        tag = doc.new_tag(name, attrs=attrs)
        if text:
            tag.string = text
        parent.append(tag)
        return tag

    title = redemption.SECTIONS[slug]
    doc.title.string = title + " · " + doc.title.get_text().split(" - ")[-1]
    add(article, "h1", title)
    add(article, "div", id="rx-filter")
    table = listing = None
    if slug in ("selfie", "signature", "location"):
        listing = add(add(article, "div", **{"class": "grid cards"}), "ul")
    elif slug in ("redeemers", "issuers"):
        add(article, "p", "References belong to each source. The same person can appear in both.")
        if slug == "redeemers":
            add(article, "p", f'{summaries[""]["mobiles"]} distinct mobiles across both sources. Numbers are masked.')
        listing = add(article, "ul")
    elif slug in ("stamps", "messages", "destinations", "splashes"):
        add(article, "p", "Configured at export. Historical display is unconfirmed.")
    for source in ("primary", "commercial"):
        section = source.title()
        total = 0
        for page in pages(site, source, slug):
            if slug in ("pay-codes", "redemptions"):
                header = [th.get_text(strip=True) for th in page.select("thead th")]
                if not header:
                    raise ValueError("Missing directory header")
                if table is None:
                    table = add(article, "table")
                    row = add(add(table, "thead"), "tr")
                    for label in header + ["Source"]:
                        add(row, "th", label)
                    tbody = add(table, "tbody")
                    columns = header
                if columns != header:
                    raise ValueError("Directory columns disagree")
                items = page.select("tbody tr")
                for row in items:
                    add(row, "td", section)
                    tbody.append(row)
            elif listing is not None:
                items = page.select("ul > li")
                for item in items:
                    listing.append(item)
                    item.insert(0, add(item, "span", section, **{"class": "rx-badge"}))
                    if item.img:
                        item.img["alt"] = section + " · " + item.img.get("alt", title)
                if slug in ("redeemers", "issuers"):
                    extra = add(article, "section", **{"data-extra": source})
                    if not items:
                        add(extra, "p", section + " · No directory entries captured.")
                    if page.table:
                        add(extra, "h2", section + " · Attempts without contact details")
                        extra.append(page.table)
            elif slug in ("summary", "integrity"):
                block = add(article, "section")
                add(block, "h2", section)
                for node in page.find_all(recursive=False):
                    if node.name != "h1":
                        block.append(node)
                items = [block]
            else:
                items = []
                for heading in page.select("h2"):
                    block = add(article, "section", **{"class": "rx-rider"})
                    add(block, "span", section, **{"class": "rx-badge"})
                    for node in [heading, *heading.find_next_siblings()]:
                        if node is not heading and node.name == "h2":
                            break
                        if node.name == "p" and re.search(r"Page \d+ of \d+", node.get_text()):
                            break
                        block.append(node)
                    items.append(block)
            for item in items:
                item["data-origin"] = source
                for tag in item.select("[id]"):
                    tag["id"] = source + "-" + tag["id"]
            total += len(items)
        metric = {"pay-codes": "codes", "redemptions": "claims", "redeemers": "mobiles"}.get(slug, slug)
        if total != summaries[source].get(metric, total):
            raise ValueError(f"Directory count mismatch in {source}/{slug}")
    return doc


def publish(root, card):
    if not card["herd_site"] or card["timeline"]["kind"] != "paired":
        raise ValueError("Expected a paired Herd collection")
    data = json.loads(redemption.index(root, card).read_text())
    if data["identity"] != card["identity"] or data["timeline"] != card["timeline"]:
        raise ValueError("Rebuild the dashboard first")
    site = timeline.inside(root, card["search"]).parent.parent
    target = redemption.directory_index(root, card)
    hashes = {}
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        for slug in redemption.SECTIONS:
            doc = directory(site, slug, data["summaries"])
            content = doc.encode()
            hashes[slug] = hashlib.sha256(content).hexdigest()
            (Path(folder)/slug).write_bytes(content)
            print(slug, len(doc.select("[data-origin]")))
        for slug, digest in hashes.items():
            os.replace(Path(folder)/slug, target.with_name(digest + ".html"))
    timeline.write_index(target, dict(identity=card["identity"], timeline=card["timeline"], hashes=hashes))


if __name__ == "__main__":
    import app
    import sys
    os.umask(0o077)
    card, = [c for c in app.read_catalog(app.CATALOG, include_herd=True) if c["port"] == int(sys.argv[1])]
    publish(app.CATALOG.parent, card)
