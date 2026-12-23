"""Is there something private or secret in what goes into Git or to others? Runs before every commit, by hand, by an agent or by the release plan (see hooks/pre-commit).
    python tools/release/private.py                what is staged now, with all its files as a whole
    python tools/release/private.py --all          every file that Git knows here
    python tools/release/private.py --since COMMIT [UNTIL] everything new since then, each commit by itself: files, messages, names and addresses of the authors
    python tools/release/private.py --text FILE    one text, for example the message of a commit
    python tools/release/private.py --zip FILE     every file in a ZIP, also in the jars inside it
Exit code 0: nothing found. 1: found; each line says where and what kind, never the value. 2: it could not be checked, and that is no "clean".
The user's own words (names, accounts, folders) stand in .release/private-words.txt, one regular expression in each line; that file never goes into Git.
What is right although it looks private stands in private-ok.txt beside this file: PATH | the piece of text | why."""
import io, re, subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
WORDS, RIGHT = ROOT / ".release" / "private-words.txt", Path(__file__).resolve().with_name("private-ok.txt")
KINDS = [(k, re.compile(x)) for k, x in (
    ("a private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("a key or token", r"\b(?:sk-[A-Za-z0-9_\-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|glpat-[\w\-]{18,}|xox[abprs]-[\w\-]{10,}|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w\-]{35}|ya29\.[\w\-]{20,}|perm:[\w=.\-]{20,})"),
    ("a signed token", r"\beyJ[\w\-]{15,}\.[\w\-]{15,}\.[\w\-]{10,}"),
    ("a password or key in the text", r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?key|account[_-]?key|auth[_-]?token|subscription[_-]?key)\b[\"']?\s*[:=]\s*[\"'][^\"'\s{}<>$%]{12,}[\"']"),
    ("a password in an address", r"\b[a-z][a-z0-9+.\-]*://[^/\s:@\"'{}<>]+:[^/\s@\"'{}<>]{3,}@"),
    ("a link that lets others in", r"\btcp://[\w.\-]+:\d+#\S{8,}"),
    ("an e-mail address", r"(?i)(?<![\w.%+\-])(?!no-?reply@)[a-z0-9._%+\-]+@(?!(?:[a-z0-9\-]+\.)*(?:example|invalid|localhost|local|test)\b)(?!example\.(?:com|org|net)\b)(?!users\.noreply\.github\.com\b)(?:[a-z0-9\-]+\.)+[a-z]{2,}\b"),
    ("a folder of a user", r"(?i)(?:\b[a-z]:[\\/]+Users[\\/]+|(?<![\w.])/mnt/[a-z]/Users/|\bwsl(?:\$|\.localhost)[\\/]+[\w.\-]+[\\/]+home[\\/]+|(?<![\w.])/home/|(?<![\w.])/Users/)(?!(?:me|you|user|name|public|default|somebody|runner)\b|NAME|USER|<|\{|\$|%|\.\.\.)[\w.\-]+"),
    ("an id of a chat or session",  # those that begin like these are made up
     r"(?i)\b(?!01a00000-|00000000-|123e4567-)[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b"),
    ("a folder of one PC", r"(?<![\w.])/mnt/[abd-z]/\w"),
    ("an address in a private network", r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"),
)]
NAMES = re.compile(r"(?i)(?:^|/)(?:\.env(?:\..+)?|[^/]*\.(?:pem|key|pfx|p12|jks|kdbx|crt)|auth\.json|\.credentials\.json|control\.json|acp_token\.json|id_(?:rsa|ed25519)[^/]*|private-words\.txt|[^/]*\.jsonl|\.?netrc)$")
APART = re.compile(r"^(?:\.release|\.hoghm|\.idea)/")  # what belongs to one PC stays out of this repository, also the user's own Library
PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".mp4", ".mp3")
PACKED = (".zip", ".jar", ".docx", ".xlsx", ".pptx", ".whl", ".nupkg")


def git(*a, raw=False):
    p = subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True)
    if p.returncode:
        raise OSError("git %s: %s" % (a[0], p.stderr.decode("utf-8", "replace").strip()[:300]))
    return p.stdout if raw else p.stdout.decode("utf-8")


def words():
    if not WORDS.is_file():
        raise OSError("%s is missing: without it nobody knows the user's own words. One regular expression in each line." % WORDS)
    found = [x.strip() for x in WORDS.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    if not found:
        raise OSError("%s is empty." % WORDS)
    return [("one of the user's own words", re.compile(x, re.I)) for x in found]


def right():
    """{path: [pieces of text that may stand there]}"""
    out = {}
    for x in RIGHT.read_text(encoding="utf-8").splitlines() if RIGHT.is_file() else ():
        if x.strip() and not x.startswith("#"):
            path, piece, why = (y.strip() for y in x.split(" | ", 2))
            out.setdefault(path, []).append(piece)
    return out


def look(name, data, kinds, fine):
    """Yields what is wrong with one file. A value is never repeated: this text goes into logs and to agents."""
    known = fine.get(name, []) if name != "tools/release/" + RIGHT.name else [x for y in fine.values() for x in y]
    if NAMES.search(name) and "the file itself" not in known:
        yield "%s: a file of this name doesn't belong there" % name
    for k, rule in kinds:
        if rule.search(name):
            yield "%s: its name holds %s" % (name, k)
    if name.lower().endswith(PACKED):
        yield from inside(name, data, kinds, fine)
    elif name.lower().endswith(PICTURES) and "the file itself" not in known:
        yield "%s: a picture or recording. Look at it, and write it into private-ok.txt" % name
    elif b"\0" in data[:100000] and data[:2] not in (b"\xff\xfe", b"\xfe\xff") and not name.endswith(".class") and "the file itself" not in known:
        yield "%s: no text, so it can't be looked into. Look at it, and write it into private-ok.txt" % name
    else:
        both = data.decode("utf-16", "replace") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8", "replace")
        for nr, line in enumerate(both.splitlines(), 1):
            for piece in known:
                line = line.replace(piece, "")
            for k, rule in kinds:
                if rule.search(line):
                    yield "%s:%d: %s" % (name, nr, k)


def inside(name, data, kinds, fine):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for x in z.infolist():
                if not x.is_dir():
                    yield from look(name + "!" + x.filename, z.read(x), kinds, {name + "!" + x.filename: [y for path in {x.filename, x.filename.split("/", 1)[-1], x.filename.split("app/", 1)[-1]} for y in fine.get(path, [])]})
    except zipfile.BadZipFile:
        yield "%s: a package that can't be opened" % name


def staged():
    for x in git("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z").split("\0"):
        if x:
            yield x, git("show", ":" + x, raw=True)


def known():
    for x in git("ls-files", "-z").split("\0"):
        if x:
            yield x, git("show", ":" + x, raw=True)


def since(base, tip="HEAD"):
    """Every commit by itself: what a later one takes out again stays in the history."""
    for c in git("rev-list", base + ".." + tip).split():
        for x in sorted(set(git("diff-tree", "--no-commit-id", "--name-only", "--no-renames", "--diff-filter=d", "-r", "-m", "-z", c).split("\0")) - {""}):
            yield x, git("show", c + ":" + x, raw=True), " (in commit %s)" % c[:10]
        yield "commit " + c[:10], git("log", "-1", "--format=%B%n%an <%ae>%n%cn <%ce>", c, raw=True)
    yield from staged()


def check(files):
    kinds, fine, found = KINDS + words(), right(), []
    for name, data, *where in files:
        if APART.match(name):
            found.append("%s: this folder stays out of this repository%s" % (name, "".join(where)))
        found += [x + "".join(where) for x in look(name, data, kinds, fine)]
    return found


def main(a):
    if a[:1] == ["--all"]:
        files = known()
    elif a[:1] == ["--since"]:
        files = since(*a[1:3])
    elif a[:1] == ["--text"]:
        files = [("the text", Path(a[1]).read_bytes())]
    elif a[:1] == ["--zip"]:
        files = [(Path(a[1]).name, Path(a[1]).read_bytes())]
    elif not a:
        files = staged()
    else:
        raise OSError(__doc__)
    found = check(files)
    print("\n".join(found[:60] + (["and %d more" % (len(found) - 60)] if len(found) > 60 else [])) if found else "Nothing private found.")
    return 1 if found else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, IndexError, re.error) as e:
        print("It could not be checked: %s" % e)
        sys.exit(2)
