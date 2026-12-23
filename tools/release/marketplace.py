"""Is this ZIP ready for JetBrains Marketplace? Two parts: the page (name, description, what is new, icon, tags, links, notices) and JetBrains' own Plugin Verifier.
The rules: JetBrains Marketplace Approval Guidelines 1.3 (31 March 2026), read on 8 Dec 2026. Nothing is uploaded here; signing and uploading are done by the user.
    python tools/release/marketplace.py ZIP VERSION      only the page"""
import html.parser, io, json, re, subprocess, sys, urllib.error, urllib.request, zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent.parent
NOTICES = ("LICENSE.md", "PRIVACY.md", "THIRD-PARTY-NOTICES.md")
TAGS = ("AI", "Code Tools", "Education", "Navigation", "Notification and Visualizers", "Productivity", "TeamWork")  # names that were on the upload form in December 2026; it has more
ALLOWED = {"p", "b", "i", "em", "strong", "ul", "ol", "li", "a", "code", "pre", "br", "h3", "h4", "img"}
EMPTY = re.compile(r"(?i)enter short description|add change notes|most html tags may be used|lorem ipsum|\bTODO\b|\bTBD\b|\bXXX\b")


class Words(html.parser.HTMLParser):
    """The text, the links, and the tags that are not closed or not wanted."""
    def __init__(self, source):
        super().__init__()
        self.text, self.links, self.wrong, self.open = "", [], [], []
        self.feed(source)
        self.close()
        self.wrong += ["<%s> is not closed" % x for x in self.open]

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED:
            self.wrong.append("<%s> is not wanted on the page" % tag)
        self.links += [v for k, v in attrs if k in ("href", "src") and v]
        if tag not in ("br", "img"):
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in self.open:
            while self.open.pop() != tag:
                self.wrong.append("a tag inside <%s> is not closed" % tag)

    def handle_data(self, data):
        self.text += data


def reachable(url):
    """None, or why not. The guidelines want every link on the page to open for everybody."""
    for method in ("HEAD", "GET"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method=method, headers={"User-Agent": "link-check"}), timeout=20) as r:
                return None if r.status < 400 else "answer %d" % r.status
        except urllib.error.HTTPError as e:
            why = "answer %d" % e.code
            if e.code not in (403, 405, 501):
                return why
        except OSError as e:
            return str(getattr(e, "reason", e))[:100]
    return why


def icon(data):
    if data is None:
        return "is missing"
    try:
        x = ElementTree.fromstring(data)
    except ElementTree.ParseError:
        return "can't be read"
    size = (x.get("width"), x.get("height"))
    return None if size == ("40", "40") else "must be 40 x 40, it is %s x %s" % size


def page(zip_file, version, root=ROOT, links=True):
    """(what is wrong, what only the user can do, {description, changes, tags, links})"""
    wrong, todo = [], []
    with zipfile.ZipFile(zip_file) as z:
        names = z.namelist()
        jar = next((x for x in names if re.fullmatch(r"[^/]+/lib/[^/]+\.jar", x)), None)
        if not jar or len({x.split("/")[0] for x in names}) != 1:
            return ["the ZIP needs one folder with lib/*.jar"], [], {}
        with zipfile.ZipFile(io.BytesIO(z.read(jar))) as j:
            inner = {x: j.read(x) for x in j.namelist() if x.startswith("META-INF/")}
        top = names[0].split("/")[0]
        for x in NOTICES:
            if "%s/%s" % (top, x) not in names:
                (todo if x == "LICENSE.md" else wrong).append("%s is not in the ZIP%s" % (x, ": choose the licence first" if x == "LICENSE.md" else ""))
    if Path(zip_file).stat().st_size > 400e6:
        wrong.append("the ZIP is bigger than 400 MB")
    x = ElementTree.fromstring(inner["META-INF/plugin.xml"])
    say = lambda n: (x.findtext(n) or "").strip()
    name, number, about, news = say("name"), say("version"), say("description"), say("change-notes")
    if not 1 <= len(name) <= 30 or not name.isascii() or re.search(r"(?i)plugin|intellij|jetbrains", name):
        wrong.append("the name must be at most 30 Latin letters, without Plugin, IntelliJ or JetBrains: %r" % name)
    if number != version:
        wrong.append("plugin.xml says version %s, not %s" % (number, version))
    if not say("vendor"):
        wrong.append("there is no vendor")
    if not re.match(r"[a-z][\w]*(\.[a-z][\w]*)+$", say("id")) or re.search(r"com\.example|jetbrains|intellij", say("id")):
        wrong.append("the id is not fine: %s" % say("id"))
    if x.find("idea-version") is None or not x.find("idea-version").get("since-build"):
        wrong.append("since-build is missing")
    for f in ("pluginIcon.svg", "pluginIcon_dark.svg"):
        why = icon(inner.get("META-INF/" + f))
        if why:
            wrong.append("%s %s" % (f, why))
    found = []
    for what, source, least in (("the description", about, 400), ("what is new", news, 40)):
        w = Words(source)
        text = " ".join(w.text.split())
        found += w.links
        wrong += ["%s: %s" % (what, y) for y in w.wrong]
        if len(text) < least:
            wrong.append("%s is too short: %d letters, at least %d" % (what, len(text), least))
        if EMPTY.search(text):
            wrong.append("%s still has text that only holds the place" % what)
        if what == "the description":
            if not text[:40].isascii():
                wrong.append("the description must begin in English")
            wrong += ["the description says nothing about: %s" % y for y in ("Requirements", "Privacy") if y.lower() not in text.lower()]
        elif version not in text:
            wrong.append("what is new doesn't name %s" % version)
    for f, must in (("README.md", name), ("CHANGELOG.md", version), ("PRIVACY.md", name), ("THIRD-PARTY-NOTICES.md", "Python")):
        if not (root / f).is_file() or must not in (root / f).read_text(encoding="utf-8"):
            wrong.append("%s is missing or doesn't name %s" % (f, must))
    try:
        form = json.loads((root / "idea-plugin/marketplace.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        form = {}
        wrong.append("idea-plugin/marketplace.json can't be read: %s" % e)
    tags = form.get("tags") or []
    if not 1 <= len(tags) <= 6 or len(set(tags)) != len(tags):
        wrong.append("one to six different tags are needed")
    wrong += ["the tag %r is not one of: %s" % (t, ", ".join(TAGS)) for t in tags if t not in TAGS]
    for k in ("source", "issues", "licence", "privacy", "documentation"):
        if not (form.get("links") or {}).get(k):
            todo.append("the link for %s on the page is still empty" % k)
    found += [v for v in (form.get("links") or {}).values() if v]
    for url in sorted(set(found)):
        why = "must begin with https" if not url.startswith("https://") else reachable(url) if links else None
        if why:
            wrong.append("the link %s doesn't open for everybody: %s" % (url, why))
    todo += ["sign the ZIP, choose the vendor's profile, declare trader or non-trader, upload it, add pictures (at least 1200 x 760)"]
    return wrong, todo, {"name": name, "description": about, "changes": news, "tags": tags, "links": form.get("links") or {}}


def verifier(zip_file, conf, reports):
    """JetBrains' verifier against each IDEA that is here. Returns (True, False or None = couldn't be done here, what it said)."""
    jar, ides = Path(conf.get("jar") or "-"), [Path(x) for x in conf.get("ides") or []]
    if not jar.is_file() or not ides or not all(x.is_dir() for x in ides):
        return None, "JetBrains' Plugin Verifier: NOT TESTED. The program or an IDEA is not on this machine."
    java = ides[0] / "jbr/bin" / ("java.exe" if sys.platform == "win32" else "java")
    p = subprocess.run([str(java), "-Xmx2g", "-jar", str(jar), "check-plugin", str(zip_file), *map(str, ides), "-verification-reports-dir", str(reports), "-offline"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    Path(reports).mkdir(parents=True, exist_ok=True)
    (Path(reports) / "output.txt").write_text(p.stdout, encoding="utf-8")
    said = re.findall(r"^Plugin (\S+ against \S+: .+)$", p.stdout, re.M)
    good = p.returncode == 0 and len(said) == len(ides) and all(": Compatible" in x for x in said) and not re.search(r"(?i)\binternal (?:API|method|class|field)[^\n]*usage", p.stdout)
    return good, "\n".join(["JetBrains' Plugin Verifier:"] + ["   " + x for x in said] + ([] if good else [y[:300] for y in p.stdout.strip().splitlines()[-25:]]))


if __name__ == "__main__":
    bad, open_points, form = page(sys.argv[1], sys.argv[2])
    print("\n".join(["WRONG: " + x for x in bad] + ["FOR THE USER: " + x for x in open_points]) or "The page is fine.")
    sys.exit(1 if bad else 0)
