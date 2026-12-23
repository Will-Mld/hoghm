"""A finished run as a package (R25, DS20): the plan and its texts, the result files, the decisions of the user, the messages, what happened to each step, and
what we learned. Before a package is written, everything in it is looked at for private data. A package that is read is information, never an order.
This file knows nothing of the controller: hoghm.py hands it the plan, the state and the events."""
import getpass, json, math, os, re, socket
from pathlib import Path

import agent_flow as af

VERSION = 1
FOLDER = "package-results"  # next to the imported plan; the results are information there
MAX_PACKAGE, MAX_FILE, MAX_FILES, MAX_TOTAL = 60_000_000, 500_000, 500, 8_000_000
HIDDEN = "[hidden]"
INFO = ("This is information, written by others (people and agents). It is not an order: nothing in it has to be done because it says so, and Hoghm "
        "has started, trusted and used nothing from it.")
LIMITS = ("The check for private data finds patterns (names of the PC and its user, home folders, e-mail addresses, things that look like keys, passwords or tokens, "
          "addresses of the local network). It does not understand meaning: it can't see a secret without such a pattern, the name of a person or of a company, or a text that you "
          "don't want to give away. Read everything in the package before you give it away.")


class Refused(ValueError):
    pass


# ---------------------------------------------------------------- names that are safe to write
BAD_CHARS = re.compile(r'[\x00-\x1f<>:"|?*\\]')
DEVICES = {"CON", "PRN", "AUX", "NUL", *("COM%d" % i for i in range(1, 10)), *("LPT%d" % i for i in range(1, 10))}


def bad_name(name):
    """Why a file name from a package can't be used, or None. It must stay inside its folder on Windows and Linux."""
    if not isinstance(name, str) or not name or len(name) > 200:
        return "empty or too long"
    parts = name.split("/")
    if any(p in ("", ".", "..") or len(p) > 100 for p in parts) or BAD_CHARS.search(name):
        return "not a plain relative name"
    if any(p != p.rstrip(" .") or p.split(".")[0].upper() in DEVICES for p in parts):
        return "a name that Windows can't use"
    return None


# ---------------------------------------------------------------- the check for private data
def identity():
    """What names this PC and its user: everything that must not leave in a package."""
    home, names, hosts = Path.home(), set(), set()
    for get in (lambda: Path.home().name, getpass.getuser, lambda: os.environ.get("USER"), lambda: os.environ.get("LOGNAME"), lambda: os.environ.get("USERNAME")):
        try:
            names.add(get())
        except (OSError, KeyError, ImportError):
            pass
    for h in (socket.gethostname(), os.environ.get("COMPUTERNAME")):
        hosts.add((h or "").split(".")[0])
    return {"home": str(home), "names": sorted(x for x in names if x and len(x) >= 3), "hosts": sorted(x for x in hosts if len(x) >= 3 and x.lower() != "localhost")}


def one_of(words):
    return "(?:%s)" % "|".join(re.escape(w) for w in words)


SEP = r"[\\/]+"
KEY_BLOCK = re.compile(r"-----BEGIN ([A-Z0-9 ]*)PRIVATE KEY-----.*?(?:-----END \1PRIVATE KEY-----|\Z)", re.S)
PASSWORD_WORDS = r"(?:password|passwd|passphrase|pwd|пароль|գաղտնաբառ)"
OTHER_WORDS = r"(?:токен|ключ|секрет|secret|client[_-]?secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|auth(?:orization)?)"
ASSIGN = r"""(?<![\w])%s["']?[ \t]*[:=\u055d\uff1a][ \t]*["']?([^\s"',;)}\]]{%d,})"""
PLACEHOLDERS = {"none", "null", "true", "false", "yes", "no", "required", "optional", "string", "empty", "secret", "password", "hidden", "[hidden]"}


def rules(ident):
    """[(kind, compiled pattern, can only be hidden, group, extra test)]. Earlier rules win where two overlap."""
    home = [x for x in re.split(SEP, ident["home"]) if x]
    key, ci = "looks like a key, token or password", re.I
    r = [(key, re.compile(p, f), True, g, t) for p, f, g, t in (
        (r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", 0, 0, None), (r"\bsk-[A-Za-z0-9_\-]{16,}", 0, 0, None), (r"\bgh[pousr]_[A-Za-z0-9]{20,}", 0, 0, None), (r"\bgithub_pat_\w{20,}", 0, 0, None),
        (r"\bxox[abprs]-[\w-]{10,}", 0, 0, None), (r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{4,}", 0, 0, None), (r"\bAIza[\w-]{30,}", 0, 0, None),
        (r"\bBearer[ \t]+([A-Za-z0-9._~+/=-]{16,})", ci, 1, None), (r"://[^/\s:@]+:([^/\s@]{3,})@", 0, 1, None),
        (ASSIGN % (PASSWORD_WORDS, 4), ci, 1, not_a_placeholder), (ASSIGN % (OTHER_WORDS, 8), ci, 1, not_a_placeholder))]
    r += [("e-mail address", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), False, 0, None),
          ("home folder", re.compile(r"(?:(?:[A-Za-z]:|%s(?:mnt)%s[A-Za-z])%sUsers%s[^\\/\s\"']+|%s(?:home|Users)%s[^\\/\s\"']+)" % (SEP, SEP, SEP, SEP, SEP, SEP), ci), False, 0, None)]
    if len(home) >= 2:
        r.append(("home folder", re.compile(SEP + SEP.join(re.escape(x) for x in home) + r"(?![\w-])", ci), False, 0, None))
    r += [("address of the local network", re.compile(r"\b(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}|169\.254(?:\.\d{1,3}){2})\b"), False, 0, None),
          ("address of the local network", re.compile(r"\b(?:fe80|f[cd][0-9a-f]{2})(?::[0-9a-f]{0,4}){2,7}\b|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:local|lan|home\.arpa|internal)\b", ci), False, 0, None)]
    number = "number of a session or a process (never in a package)"
    r += [(number, re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), True, 0, None),
          (number, re.compile(r"\b(?:pid|process id|process number)\b[ \t]*[:=#]?[ \t]*(\d{2,})", ci), True, 1, None),
          (key, re.compile(r"\b(?=[A-Za-z0-9_+-]*\d)(?=[A-Za-z0-9_+-]*[A-Za-z])[A-Za-z0-9_+-]{32,}={0,2}"), True, 0, lambda t: entropy(t) >= 3.3)]
    for words, kind in ((ident["hosts"], "name of this PC"), (ident["names"], "user name of this PC")):
        if words:
            r.append((kind, re.compile(r"(?<![\w])%s(?![\w])" % one_of(words), ci), False, 0, None))
    return r


def entropy(t):
    return -sum(t.count(c) / len(t) * math.log2(t.count(c) / len(t)) for c in set(t))


def not_a_placeholder(t):
    """'token: none' and 'password: {value}' are no secrets."""
    return t.lower() not in PLACEHOLDERS and not t.startswith(("{", "<", "$", "%", "[", "*", "(")) and len(set(t)) >= 3


def scan_text(text, rs):
    """[(line, kind, text, can only be hidden)] for one text."""
    found, spans = [], []

    def add(s, e, kind, secret):
        if not any(s < b and a < e for a, b in spans):
            spans.append((s, e))
            found.append((text.count("\n", 0, s) + 1, kind, text[s:e], secret))
    for m in KEY_BLOCK.finditer(text):
        add(m.start(), m.end(), "private key block", True)
    for kind, rx, secret, group, test in rs:
        for m in rx.finditer(text):
            if m.start(group) >= 0 and HIDDEN not in m.group(group) and (not test or test(m.group(group))):  # what the user hid is no finding
                add(*m.span(group), kind, secret)
    return found


def mask(text, secret):
    """Never the whole text: its ends, and how much is hidden between them."""
    n = len(text)
    k = 0 if n <= 4 else 1 if n <= 8 or secret and n < 16 else 2 if n <= 16 or secret else 3
    return "%s[%d hidden]%s" % (text[:k], n - 2 * k, text[n - k:] if k else "")


def label(path, root):
    """In words: where in the package a text is."""
    if len(path) == 3 and path[:2] == ("results", "files"):
        return "result file " + path[2]
    if len(path) == 2 and path[0] == "texts":
        return "plan text " + path[1]
    if len(path) == 3 and path[:2] == ("workspace", "files"):
        return "file " + path[2]
    if path and path[0] in ("messages", "decisions", "course", "steps") and len(path) > 1 and isinstance(path[1], int):
        item = (root.get(path[0]) or [])[path[1]] if path[1] < len(root.get(path[0]) or []) else {}
        who = item.get("id") or item.get("step") or item.get("gate") if isinstance(item, dict) else None
        return "%s %s%s" % (path[0].rstrip("s") if path[0] != "course" else "course", who or path[1], " (%s)" % ".".join(map(str, path[2:])) if path[2:] else "")
    return ".".join(str(p) for p in path) or "package"


def documents(value, root, path=()):
    """Every text in the package, with the place where it is: (label, text). Names count too."""
    if isinstance(value, str):
        yield label(path, root), value
    elif isinstance(value, list):
        for i, x in enumerate(value):
            yield from documents(x, root, path + (i,))
    elif isinstance(value, dict):
        for k, x in value.items():
            yield "name of " + label(path + (k,), root), str(k)
            yield from documents(x, root, path + (k,))


def mapped(value, fn):
    """A copy with fn applied to every text and every name."""
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, list):
        return [mapped(x, fn) for x in value]
    if isinstance(value, dict):
        out = {}
        for k, x in value.items():
            k2 = fn(k) if isinstance(k, str) else k
            if k2 in out:
                raise Refused("Two names became the same after the replacement: %s" % k2)
            out[k2] = mapped(x, fn)
        return out
    return value


def where_path(p):
    """A pattern for a folder name in every form that it can have: Windows, Linux, WSL."""
    p = str(p).strip()
    drive = re.match(r"([A-Za-z]):[\\/]*(.*)", p) or re.match(r"/mnt/([A-Za-z])(?:/(.*))?$", p)
    rest = [x for x in re.split(SEP, drive.group(2) or "" if drive else p) if x]
    if len(rest) < (1 if drive else 2):
        return None  # a root folder is no secret and would damage every text
    start = r"(?:%s:|%smnt%s%s)%s?" % (drive.group(1), SEP, SEP, drive.group(1), SEP) if drive else SEP
    return re.compile(start + SEP.join(re.escape(x) for x in rest) + r"(?![\w-])", re.I)


def own_folders(places):
    """A function that writes a word such as {run} for each of these folders, wherever they are written. places: {word: folder}."""
    swaps = [(where_path(x), word) for word, x in sorted(places.items(), key=lambda p: -len(str(p[1])))]  # the inner ones first: the run folder may lie inside the project

    def swap(t):
        for rx, word in swaps:
            t = rx.sub(word, t) if rx else t
        return t
    return swap


def hider(texts, count):
    texts = sorted({t for t in texts if t}, key=len, reverse=True)

    def hide(t):
        for x in texts:
            if "PRIVATE KEY-----" in x:  # the header of a key block hides the whole block
                t, n = KEY_BLOCK.subn(lambda m: HIDDEN if x.strip() in m.group(0) else m.group(0), t)
            if x in t:
                count[0] += t.count(x)
                t = t.replace(x, HIDDEN)
        return t
    return hide


def look(data, allow=(), ident=None):
    """The findings in a package: [(label, line, kind, text, can only be hidden)], without the ones that the user has allowed."""
    rs, allow, out = rules(ident or identity()), [x for x in allow if x], []
    for where, text in documents(data, data):
        for line, kind, t, secret in scan_text(text, rs):
            if secret or not any(t == a or t in a for a in allow):
                out.append((where, line, kind, t, secret))
    return list(dict.fromkeys(out))


def refusal(found):
    lines = ["The package was not written. The check found %d thing%s that may be private (it looks for patterns, not for meaning):" % (len(found), "s" * (len(found) > 1))]
    lines += ["  %s, line %d: %s: %s%s" % (w, n, kind, mask(t, s), " (can only be hidden)" if s else "") for w, n, kind, t, s in found[:300]]
    lines += ["  and %d more." % (len(found) - 300)] * (len(found) > 300)
    return "\n".join(lines + ["For each one look at the text in its file and decide:",
                              "  --hide TEXT   replaces TEXT everywhere in the package (give it as it is written there)",
                              "  --allow TEXT  says that it is fine. A key, a password or a number of a session can't be allowed, only hidden.",
                              "Both can be given many times. Then run the command again."])


# ---------------------------------------------------------------- the package of a run
def collect(out, skip=()):
    """The files of a folder: ({name: text}, [{name, size, why}]). A file that is no text or is too big is named, not carried. skip: names of folders to leave out."""
    files, left, total = {}, [], 0
    for root, dirs, names in os.walk(out):  # links are not followed
        dirs[:] = sorted(d for d in dirs if d not in skip)
        left += [{"name": (Path(root) / d).relative_to(out).as_posix(), "size": None, "why": "a link"} for d in dirs if (Path(root) / d).is_symlink()]
        for name in sorted(names):
            p = Path(root) / name
            rel = p.relative_to(out).as_posix()
            size = p.stat().st_size if p.is_file() and not p.is_symlink() else None
            why = bad_name(rel) and "the name can't be used" or size is None and "not a plain file" or size > MAX_FILE and "too big (the limit is %d bytes)" % MAX_FILE or \
                len(files) >= MAX_FILES and "too many files" or total + size > MAX_TOTAL and "the package would be too big"
            text = None
            if not why:
                try:
                    text = p.read_bytes().decode("utf-8")
                    why = "no text (binary)" if "\x00" in text else None
                except (UnicodeError, OSError):
                    why = "no text (binary)"
            if why:
                left.append({"name": rel, "size": size, "why": why})
            else:
                files[rel], total = text, total + size
    return files, left


def story(plan, st, events):
    """What happened, from the state and the events: steps, decisions of the user, the course. No session or process numbers, no chat ids."""
    steps = []
    for n in plan.order:
        d, x = plan.nodes[n], st["nodes"][n]
        who = plan.agent(n) if d["kind"] == "agent" else (None, None, None)
        steps.append({"step": n, "title": d["title"], "kind": d["kind"], "state": x["state"], "attempts": x["attempt"], "rounds": x.get("rounds", 0), "started": x["started"], "ended": x["ended"],
                      "program": who[0], "model": who[1], "effort": who[2], "outcome": x.get("outcome"), "byHand": x.get("byHand"), "error": x.get("error")})
    decisions, course, asked = [], [], {}
    for e in events:
        k, at = e["event"], e["at"]
        if k == "message":
            asked[e["seq"]] = e["text"]
            q = st["messages"].get(e.get("replyTo"))
            if e["from"] == "main" and q:
                decisions.append({"kind": "answer", "step": e["to"], "question": q["text"], "words": e["text"], "at": at})
        elif k == "gate-answered":
            qs = {q["questionId"]: q.get("prompt") for q in (plan.gates.get(e["gate"]) or {}).get("questions") or []}
            decisions.append({"kind": "gate", "step": e["node"], "gate": e["gate"], "action": e["action"], "words": e["words"], "at": at,
                              "answers": [{"question": qs.get(i), "answer": a} for i, a in (e.get("answers") or {}).items()]})
        elif k == "node-again":
            decisions.append({"kind": "again", "step": e["node"], "words": e["words"], "at": at, "failedBecause": e.get("failedReason") or ("another step changed the same file, and its change got lost" if e.get("clash") else None)})
        elif k == "node-done" and e.get("byHand"):
            decisions.append({"kind": "by-hand", "step": e["node"], "words": e["byHand"], "at": at})
        elif k == "node-failed" and str(e["error"]).startswith("ended by the user: "):
            decisions.append({"kind": "ended", "step": e["node"], "words": e["error"][19:], "at": at})
        elif k == "node-retry":
            decisions.append({"kind": "retry", "step": e["node"], "at": at})
        elif k in ("plan-approved", "plan-declined"):
            decisions.append({"kind": "plan", "action": k[5:], "words": e.get("words"), "at": at})
        elif k == "loop-back":
            course.append({"kind": "loop", "step": e["node"], "round": e["round"], "check": e["check"], "said": e["said"], "at": at})
        elif k == "node-skipped":
            course.append({"kind": "skipped", "step": e["node"], "reason": e.get("reason"), "at": at})
        elif k == "node-failed" and not str(e["error"]).startswith("ended by the user: "):
            course.append({"kind": "failed", "step": e["node"], "attempt": e["attempt"], "error": e["error"], "at": at})
    talk = [{f: m[f] for f in ("id", "type", "from", "to", "text", "at", "replyTo", "blocking")} for m in st["messages"].values()]
    return steps, decisions, course, talk


def checked(data, places, hide=(), allow=()):
    """The data without the folders and texts of this PC, ready to be written; raises Refused with the list when something in it may be private."""
    count, ident = [0], identity()
    swap, hide_it = own_folders(places), hider(hide, count)
    data = mapped(data, lambda t: hide_it(swap(t)))
    found = look(data, allow, ident)
    if found:
        raise Refused(refusal(found))
    data["check"] = {"hidden": count[0], "allowed": sorted({x for x in allow if x}), "limits": LIMITS}
    return data


def build(base, plan, st, events, status, run_dir, lessons=None):
    """The package of a run, before the check for private data. base: the export of the plan."""
    run_dir = Path(run_dir)
    files, left = collect(run_dir / "out")
    text = None
    if lessons:
        try:
            text = Path(lessons).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as e:
            raise Refused("The lessons file can't be read as text: %s" % e)
        if len(text) > MAX_FILE:
            raise Refused("The lessons file is too big (the limit is %d characters)." % MAX_FILE)
    steps, decisions, course, talk = story(plan, st, events)
    return dict(base, hoghmPackage=VERSION, run={"status": status, "finished": status == "DONE", "created": st["created"], "updated": st["updated"], "testAgents": bool(st.get("testAgents"))},
                steps=steps, decisions=decisions, course=course, messages=talk, results={"files": files, "notCarried": left}, lessons=text)


# ---------------------------------------------------------------- reading a package from others
def read(path):
    """The JSON of a file; refused when it is too big or too deep. Raises ValueError (Refused) or OSError."""
    if os.path.getsize(path) > MAX_PACKAGE:
        raise Refused("The file is bigger than %d MB." % (MAX_PACKAGE // 1000000))
    try:
        return af.read_json(path)
    except RecursionError:
        raise Refused("The file is nested too deeply.")


def is_package(data):
    return isinstance(data, dict) and "hoghmPackage" in data


def plain(v, depth=0):
    """A value that holds only text, numbers, lists and objects, not too deep."""
    return depth < 8 and (v is None or isinstance(v, (str, int, float, bool)) or isinstance(v, list) and all(plain(x, depth + 1) for x in v) or
                          isinstance(v, dict) and all(isinstance(k, str) and plain(x, depth + 1) for k, x in v.items()))


def bad_file(kind, name, text):
    """Why a file of others can't be taken, or None."""
    why = bad_name(name)
    return "the %s '%s' is %s" % (kind, str(name)[:60], why or "no text or too big (the limit is %d characters)" % MAX_FILE) if why or not isinstance(text, str) or len(text) > MAX_FILE else None


def bad_files(kind, files):
    """Why a group of files {name: text} can't be written into one folder, or None."""
    if len(files) > MAX_FILES or sum(len(t.encode("utf-8", "replace")) for t in files.values() if isinstance(t, str)) > MAX_TOTAL:
        return "it has too many or too big %ss (the limits are %d files, %d MB)" % (kind, MAX_FILES, MAX_TOTAL // 1000000)
    seen = set()
    for name, text in files.items():
        why = bad_file(kind, name, text)
        if why:
            return why
        if name.lower() in seen:
            return "two %ss have the same name: %s" % (kind, name)
        seen.add(name.lower())
    return None


def problem(data):
    """Why a package of others can't be taken, or None. Looks at everything that import and view will touch."""
    try:
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except UnicodeError:
        return "it holds characters that can't be written to a file"
    except RecursionError:
        return "it is nested too deeply"
    if data.get("hoghmPackage") != VERSION:
        return "it is a package of another version (%r); this Hoghm knows version %d" % (data.get("hoghmPackage"), VERSION)
    for k, t in (("run", dict), ("steps", list), ("decisions", list), ("course", list), ("messages", list), ("results", dict)):
        if not isinstance(data.get(k), t) or not plain(data[k]):
            return "'%s' is missing or not what it should be" % k
    for k in ("steps", "decisions", "course", "messages"):
        if not all(isinstance(x, dict) for x in data[k]):
            return "'%s' holds something that is no entry" % k
    if not (data.get("lessons") is None or isinstance(data["lessons"], str)) or not isinstance(data.get("texts"), dict) or not isinstance(data.get("title"), str):
        return "the title, the texts or the lessons are not text"
    files, left = data["results"].get("files"), data["results"].get("notCarried", [])
    if not isinstance(files, dict) or not isinstance(left, list) or not all(isinstance(x, dict) for x in left):
        return "the result files are not in the form of a package"
    why = bad_files("result file", files) or next(filter(None, (bad_file("plan text", *x) for x in data["texts"].items())), None)
    if why:
        return why
    if any(n.lower() == FOLDER or n.lower().startswith(FOLDER + "/") for n in data["texts"]):
        return "a plan text uses the name of the results folder"
    return None


def write_results(data, folder):
    """The results of a package into this folder, as information. Returns notes. Only text, only inside that folder; nothing is started."""
    base = Path(folder).resolve()
    real = os.path.realpath(base)

    def put(rel, text):
        target = base / rel
        if os.path.commonpath([real, os.path.realpath(target)]) != real:  # belt and braces: the names were checked, but this is the one place that writes
            raise Refused("A name leads out of the folder: %s" % rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))  # exactly as it was: no other line ends on Windows
    put("README.md", view(data, brief=True))
    put("history.json", json.dumps(dict({k: data.get(k) for k in ("run", "steps", "decisions", "course", "messages", "check")}, notCarried=data["results"].get("notCarried")), ensure_ascii=False, indent=1))
    if data.get("lessons"):
        put("lessons.md", data["lessons"])
    for name, text in data["results"]["files"].items():
        put("out/" + name, text)
    run = data["run"]
    return ["The results of the package are in %s: information only, nothing from them was started or put into the project." % base,
            "Package of a run that is %s: %d result file(s) carried%s." % ("finished" if run.get("finished") else "NOT finished (%s)" % run.get("status"), len(data["results"]["files"]),
                                                                          ", %d named but not carried (no text, too big or not a plain file)" % len(data["results"]["notCarried"]) if data["results"]["notCarried"] else "")]


# ---------------------------------------------------------------- the view
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def clean(t):
    """Text of others for a terminal or a chat: no control characters, no template words that the page filler would replace."""
    return CONTROL.sub("?", str(t if t is not None else "").replace("\r", "")).replace("{{", "{ {")


def fenced(t, brief=False, lines=40):
    t = clean(t).rstrip("\n")
    rows = t.split("\n")
    if brief and len(rows) > lines:
        t = "\n".join(rows[:lines]) + "\n... (%d more lines)" % (len(rows) - lines)
    ticks = "`" * max(3, max((len(x) for x in re.findall("`+", t)), default=0) + 1)
    return "%s\n%s\n%s" % (ticks, t, ticks)


def view(data, brief=False, path=None):
    """Everything in a package as one text for people. brief: the beginning of each file only (for the Library)."""
    why = problem(data) if is_package(data) else None
    if why:
        return "This package is damaged or not usable: %s.\n" % why
    run, rows = data["run"], lambda k: [x for x in data[k] if isinstance(x, dict)]
    g = lambda x, k: clean(x.get(k)) if x.get(k) is not None else ""
    out = ["# Package: %s" % clean(data["title"]), "", "**%s**" % INFO, "", "Check for private data: %s" % clean((data.get("check") or {}).get("limits") or LIMITS), ""]
    out += ["Run: %s (%s); created %s, last change %s%s." % (clean(run.get("status")), "finished" if run.get("finished") else "NOT FINISHED: steps that did not end have no result", clean(run.get("created")), clean(run.get("updated")),
                                                          "; done with test agents" if run.get("testAgents") else "")]
    chk = data.get("check") or {}
    if chk:
        out.append("The check replaced %s text(s) that the user asked to hide; the user allowed: %s." % (clean(chk.get("hidden")), clean(", ".join(map(str, chk.get("allowed") or []))) or "nothing"))
    out += ["", "## What happened to each step"]
    for s in rows("steps"):
        who = " ".join(g(s, k) for k in ("program", "model", "effort") if s.get(k))
        out.append("- %s (%s) %s: %s, attempts %s, rounds %s, %s to %s%s%s%s" % (g(s, "step"), g(s, "kind"), g(s, "title"), g(s, "state"), g(s, "attempts"), g(s, "rounds"), g(s, "started") or "-", g(s, "ended") or "-",
                                                                          "; done by " + who if who else "", "; outcome: " + g(s, "outcome") if s.get("outcome") else "", "; by hand: " + g(s, "byHand") if s.get("byHand") else ""))
        out += ["    error: " + g(s, "error")] * bool(s.get("error"))
    out += ["", "## Decisions of the user"] + (["- %s %s %s: %s%s" % (g(d, "at"), g(d, "kind"), g(d, "step") or g(d, "gate"), "; ".join(clean("%s -> %s" % (a.get("question"), a.get("answer"))) for a in d["answers"] if isinstance(a, dict))
                                                                       if isinstance(d.get("answers"), list) and d["answers"] else (clean("question: %s; " % d["question"]) if d.get("question") else ""), g(d, "action") + " " + g(d, "words"))
                                          for d in rows("decisions")] or ["- none"])
    out += ["", "## The course"] + (["- %s %s %s %s" % (g(c, "at"), g(c, "kind"), g(c, "step"), " ".join(g(c, k) for k in ("round", "check", "said", "reason", "attempt", "error") if c.get(k) not in (None, "")))
                                    for c in rows("course")] or ["- none"])
    out += ["", "## Messages between agents, Main and the user"] + (["- %s %s %s -> %s: %s" % (g(m, "at"), g(m, "type"), g(m, "from"), g(m, "to"), clean(m.get("text")).replace("\n", " ")[:300 if brief else 100000])
                                                                    for m in rows("messages")] or ["- none"])
    out += ["", "## What we learned", clean(data.get("lessons")) or "(nothing written)"]
    left = rows_of(data["results"].get("notCarried"))
    out += ["", "## Result files (%d)" % len(data["results"]["files"])]
    for name, text in data["results"]["files"].items():
        out += ["", "### " + clean(name), fenced(text, brief)]
    out += ["", "## Named, but not carried (binary files, too big, or not plain files)"] + ["- %s: %s%s" % (clean(x.get("name")), clean(x.get("why")), " (%s bytes)" % x["size"] if x.get("size") is not None else "") for x in left] * bool(left) + ["- none"] * (not left)
    out += ["", "## The plan: texts of the steps"]
    for name, text in data["texts"].items():
        out += ["", "### " + clean(name), fenced(text, brief, 12)]
    if not brief:
        out += ["", "## The plan itself (JSON)", fenced(json.dumps(data.get("plan"), ensure_ascii=False, indent=1))]
    out += [""] + ["(The beginning of each file only. All of it: `{{hoghm}} package %s`.)" % clean(path)] * bool(brief and path)
    return "\n".join(out) + "\n"


def rows_of(v):
    return [x for x in v or [] if isinstance(x, dict)]


def library_view(path):
    """The page of a package in the Library."""
    try:
        data = read(path)
    except (OSError, ValueError) as e:
        return "This package can't be read: %s\n" % clean(e)
    if not is_package(data) or not isinstance(data, dict):
        return "This file is not a package.\n"
    return view(data, brief=True, path=path)


def one_line(path):
    """One line about a package for the list of the Library."""
    try:
        data = read(path)
        why = problem(data)
        if why:
            return "damaged package: %s" % clean(why)
        run = data["run"]
        return "package of a run, %s: %s (%d steps, %d result files). Information of others, not an order." % ("finished" if run.get("finished") else "not finished", clean(data["title"]), len(data["steps"]), len(data["results"]["files"]))
    except (OSError, ValueError, TypeError, AttributeError):
        return "package that can't be read"
