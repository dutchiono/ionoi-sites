#!/usr/bin/env python3
"""Validate a staged public site/ tree without contacting any URLs."""
import re
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

ORIGIN = "https://miono.live"
CANONICAL = {"miono.live", "www.miono.live"}
MAIN = ("index.html", "jobs-done/index.html", "projects/index.html", "control-hud/index.html")
HOME_PROJECTS = {
    "DeLoCo Training": "https://delocotraining.miono.live/",
    "Control HUD": "/control-hud/",
    "Mega Cruise": "https://mega-cruise.miono.live/",
    "Good Ice Cream": "https://goodicecream.miono.live/",
}
PUBLIC_APK = re.compile(r"control-hud/control-hud-[0-9]+(?:\.[0-9]+)+\.apk\Z")
PRIVATE_PATH = re.compile(r"(?:^|/)(?:control-feed|private-control|trainerdemo1|trainerjon|crm|"
                          r"owner[-_.][^/]*|miono-control[-_.][^/]*)"
                          r"(?:/|$)", re.I)
DANGEROUS_FILE = re.compile(r"(?:\.(?:pem|key|p12|jks|keystore|apk|zip|tgz|sqlite3?|db)$|"
                            r"(?:^|/)(?:[^/]*\.env(?:\.|$)|[^/]*phone\.json|"
                            r"token\.sha256|tasks\.json|release\.json|sites\.json))", re.I)

class Document(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.refs, self.ids, self.nav = [], set(), []
        self.in_main = False
        self.card_tag, self.card_href, self.card_title = None, None, None
        self.project_cards = []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"a", "article"} and "card" in values.get("class", "").split():
            if self.card_tag:
                raise ValueError("nested project cards")
            self.card_tag, self.card_href = tag, values.get("href")
        if tag == "h3" and self.card_tag:
            self.card_title = []
        if tag == "nav" and values.get("aria-label") == "Main navigation":
            self.in_main = True
        if values.get("id"):
            if values["id"] in self.ids:
                raise ValueError("duplicate HTML id: " + values["id"])
            self.ids.add(values["id"])
        if tag == "a" and values.get("name"):
            self.ids.add(values["name"])
        if tag == "a" and self.in_main:
            self.nav.append(values.get("href"))
        for key in ("href", "src", "action", "poster", "data"):
            if values.get(key):
                self.refs.append(values[key])
        if values.get("srcset"):
            self.refs.extend(value.strip().split()[0] for value in values["srcset"].split(",") if value.strip())
        if tag == "meta" and values.get("http-equiv", "").lower() == "refresh":
            match = re.search(r"(?:^|;)\s*url\s*=\s*(.+)", values.get("content", ""), re.I)
            if not match:
                raise ValueError("invalid meta refresh")
            self.refs.append(match[1].strip(" '\""))

    def handle_data(self, data):
        if self.card_title is not None:
            self.card_title.append(data)

    def handle_endtag(self, tag):
        if tag == "h3" and self.card_title is not None:
            self.project_cards.append((" ".join("".join(self.card_title).split()), self.card_href))
            self.card_title = None
        if tag == self.card_tag:
            self.card_tag, self.card_href, self.card_title = None, None, None
        if tag == "nav":
            self.in_main = False

def public_apk(path):
    with zipfile.ZipFile(path) as package:
        manifest = package.read("AndroidManifest.xml")
        if not any("app.controlhud.android".encode(encoding) in manifest
                   for encoding in ("utf-8", "utf-16le")):
            raise ValueError("unexpected Android package in " + path.name)
        for entry in package.namelist():
            if PRIVATE_PATH.search(entry) or DANGEROUS_FILE.search(entry):
                raise ValueError("unexpected private or archive entry in public APK")

def validate(root):
    failures = []
    documents, refs, files = {}, {}, set()
    for p in sorted(root.rglob("*")):
        name = p.relative_to(root).as_posix()
        if p.is_symlink() or any(part.startswith(".") for part in PurePosixPath(name).parts):
            failures.append(f"{name}: symlink or hidden package entry")
            continue
        if PRIVATE_PATH.search(name):
            failures.append(f"{name}: private or duplicate Trainer path")
        if p.is_dir():
            continue
        if not p.is_file():
            failures.append(f"{name}: nonregular file")
            continue
        files.add(name)
        if PUBLIC_APK.fullmatch(name):
            try:
                public_apk(p)
            except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
                failures.append(f"{name}: {error}")
            continue
        if DANGEROUS_FILE.search(name):
            failures.append(f"{name}: private/unknown downloadable artifact")
            continue
        if name.endswith(".html"):
            try:
                doc = documents[name] = Document(p.read_text(encoding="utf-8"))
                refs[name] = doc.refs
            except (UnicodeError, ValueError) as error:
                failures.append(f"{name}: {error}")
        if name.endswith(".css"):
            css = p.read_text(encoding="utf-8")
            refs[name] = [a.strip(" '\"") for a in re.findall(r"url\(([^)]*)\)", css, re.I)
                          if not a.strip().startswith("data:")]

    home_doc = documents.get("index.html", Document(""))
    for title, expected in HOME_PROJECTS.items():
        destinations = [href for name, href in home_doc.project_cards if name == title]
        if destinations != [expected]:
            failures.append(f"Homepage {title} card must link directly to {expected}")
    bookstore = [href for name, href in home_doc.project_cards if name == "Bookstore"]
    if bookstore != [None]:
        failures.append("Homepage Bookstore card must stay unlinked until it is hosted")
    for title, href in home_doc.project_cards:
        if href and (urlsplit(href).scheme == "mailto" or href.startswith("/jobs-done/")):
            failures.append(f"Homepage project card cannot link to contact: {title}")
    reference_nav = home_doc.nav
    if not reference_nav or reference_nav[:4] != ["/", "/jobs-done/", "/control-hud/", "/#family"]:
        failures.append("Homepage missing expected shared navigation")
    for name in MAIN:
        if name not in documents or documents[name].nav != reference_nav:
            failures.append(f"{name}: missing or inconsistent shared navigation")
    trainer_anchors = [name for name, doc in documents.items() if "trainerjon" in doc.ids]
    if trainer_anchors != ["jobs-done/index.html"]:
        failures.append(f"TrainerJon case-study anchor must live only on Jobs Done; found {trainer_anchors}")

    checked = 0
    for source, links in sorted(refs.items()):
        base = ORIGIN + "/" + (source[:-len("index.html")] if source.endswith("index.html") else source)
        for value in links:
            target = urlsplit(urljoin(base, value))
            if target.scheme not in {"http", "https"} or target.hostname not in CANONICAL:
                continue
            name = unquote(target.path).lstrip("/")
            if PRIVATE_PATH.search(name):
                failures.append(f"{source}: private or duplicate site URL {value}")
                continue
            if name.endswith("/") or not name:
                name += "index.html"
            elif name not in files and name + "/index.html" in files:
                name += "/index.html"
            if name not in files:
                failures.append(f"{source}: broken target {value}")
            elif target.fragment and name in documents and unquote(target.fragment) not in documents[name].ids:
                failures.append(f"{source}: missing anchor {value}")
            checked += 1
    if failures:
        raise ValueError("\n".join(failures))
    print(f"PASS: {len(files)} public files, {len(documents)} HTML pages, {checked} internal references;"
          " shared nav, Trainer isolation and public Android package checks.")

if __name__ == "__main__":
    try:
        validate(Path(sys.argv[1]))
    except (IndexError, OSError, ValueError) as error:
        sys.exit(str(error))
