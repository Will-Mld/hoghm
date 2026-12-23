"""One command for each step of the plan beside this file, which makes a new version of Hoghm: python tools/release/release.py STEP
Green = exit code 0; a test that says no ends with 1 and the last line "red", one that can't be done here with 1 and "untested". Any other trouble is neither: then the step fails and the user decides.
Rules: after a repair everything starts again from the build; every result belongs to the number of one ZIP; what was not tested is said, never counted as green;
the tests get nothing from the Hoghm that runs this plan (its home, its run, its temp folder, Air's passes). Who judges the work is not changed by the work: see FIXED.
.release/round.json comes from the outer loop (hoghm_keeper.py): the round, its first commit, the home and the version that counts. Installing and going back are not done here but there."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path

import marketplace

ROOT = Path(__file__).resolve().parent.parent.parent
STATE = ROOT / ".release"
VERSION = "app/VERSION"
DIST, LOGS = STATE / "dist", STATE / "logs"
FIXED = ("tests/", "idea-plugin-tests/", "tools/release/", ".gitignore")  # who judges the work. The agents change nothing here; they may add tests of their own
UNSEEN = ("tests", "idea-plugin-tests", "tools/release", "idea-plugin/src")  # here nothing may lie that Git ignores: it would be used, and nobody would see it
MAY_ADD = re.compile(r"tests/test_\w+\.py")  # nothing else: Python would take a new tools/release/zipfile.py for its own one
NAMES = {"market": "Marketplace: the page, and JetBrains' verifier", "ideatest": "Panel in a separate IDEA", "here": "All tests on this system", "other": "All tests on the other system", "talk": "Real Codex, played Air", "accept": "Every new requirement"}


class Red(Exception):
    """The step worked, and its answer is no."""
    word = "red"


class Untested(Red):
    """It can't be done on this machine. That is no green."""
    word = "untested"


def place():
    """What differs from PC to PC: ide, embed (the ZIP of the small Python), ideatest (command), tests {here, other: {name, command} or {name, why}}, codex (signed-in folder),
    lab (the folder of the recorded real runs, real-runs.json), author [name, address] for Git, verifier {jar, ides} = JetBrains' Plugin Verifier and the IDEAs that it checks against."""
    return json.loads((STATE / "place.json").read_text(encoding="utf-8"))


def clean(**more):
    """The environment for everything that is tested. HOGHM_HOME above all: with it the tests would work in the user's real home."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HOGHM_", "AIR_")) and k not in ("LD_LIBRARY_PATH", "FONTCONFIG_FILE", "CODEX_HOME", "CODEX_CONFIG", "CODEX_PATH")}
    short = STATE / "tmp" if os.name == "nt" else Path("/tmp/hoghm-release-%d" % os.getuid())  # its own, and short: a socket's path has at most 107 bytes
    short.mkdir(parents=True, exist_ok=True)
    env.update({k: str(short) for k in ("TMPDIR", "TEMP", "TMP")})
    if os.name != "nt":
        env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())  # an IDEA without a window may not have it; systemd-run needs it
    return {**env, "PYTHONDONTWRITEBYTECODE": "1", **more}


def out(cmd, log=None, cwd=ROOT, **env):
    """(exit code, what it printed). The whole text goes into a log that the reviewer can read."""
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, env=clean(**env), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    if log:
        LOGS.mkdir(parents=True, exist_ok=True)
        (LOGS / (log + ".txt")).write_text(p.stdout, encoding="utf-8")
    return p.returncode, p.stdout


def round_now():
    r = read(STATE / "round.json")
    if not r:
        raise SystemExit("There is no round: the outer loop writes .release/round.json.")
    return r


def must(cmd, **kw):
    code, text = out(cmd, **kw)
    if code:
        raise SystemExit("%s ended with %s:\n%s" % (" ".join(map(str, cmd))[:200], code, text[-2000:]))
    return text


def git(*a):
    name, mail = place().get("author") or ("Hoghm", "hoghm@localhost")
    return must(["git", "-c", "user.name=" + name, "-c", "user.email=" + mail, *a]).strip()


def version_at(commit):
    """The version in a commit. Up to the first 0.7.5 the file lay in the folder above."""
    return git("show", commit + ":" + (VERSION if git("ls-tree", "--name-only", commit, "--", VERSION) else "VERSION"))


def local(f):
    """True for a page that .gitignore keeps out of Git (the working notes in docs): it stays on this PC as a file."""
    return subprocess.run(["git", "check-ignore", "-q", "--", str(f)], cwd=ROOT, capture_output=True).returncode == 0


def save(message, *files):
    """The only way into Git here: first the check for private and secret things, over the files and over the message. Red: nothing is saved."""
    if files:
        git("add", "--", *files)
    if not git("diff", "--cached", "--name-only"):
        return False
    note = STATE / "message.txt"
    note.write_text(message + "\n", encoding="utf-8")
    for what in ([], ["--text", note]):
        code, text = out([sys.executable, "-X", "utf8", "-B", "tools/release/private.py", *what])
        if code:
            raise Red("Nothing went into Git. The check for private and secret things says:\n" + text.strip())
    git("commit", "-q", "-F", note)
    return True


def plain(text):
    """Folders of this PC don't belong into a page."""
    return text.replace(str(ROOT), ".").replace(str(Path.home()), "~")


def write(f, data):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def read(f, default=None):
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def build_now():
    """The ZIP of this round, unchanged."""
    b = read(STATE / "build.json")
    if not b or not Path(b["zip"]).is_file():
        raise SystemExit("There is no build.")
    if sha(Path(b["zip"])) != b["sha256"]:
        raise Red("the ZIP is not the one that was built (%s)" % b["number"])
    return b


def judged(step, good, text, began):
    """One file for each result: two tests may end at the same moment."""
    write(STATE / "results" / build_now()["number"] / (step + ".json"), {"good": good, "text": text, "seconds": round(time.time() - began)})
    if good is not True:
        raise (Red if good is False else Untested)(text)
    return text


def unzipped(b, d):
    with zipfile.ZipFile(b["zip"]) as z:
        z.extractall(d)
    return Path(d) / "hoghm-idea"


# ---------------------------------------------------------------- the steps
def begin():
    """The round gets its own branch and its version number. Done twice it does no harm."""
    r = round_now()
    name, mail = place().get("author") or ("Hoghm", "hoghm@localhost")
    (STATE / "author.txt").write_text("%s <%s>\n" % (name, mail), encoding="utf-8")
    code, text = out([sys.executable, "-X", "utf8", "-B", "tools/release/private.py", "--text", STATE / "author.txt"])
    if code:  # else every commit of this round would be refused, and no agent could repair that
        raise SystemExit("The author in .release/place.json can't stand in Git: %s\nTake the address that hides yours, like 12345+NAME@users.noreply.github.com." % text.strip())
    branch, mine = git("branch", "--show-current"), "round-" + r["id"]
    if branch != mine:
        if must(["git", "status", "--porcelain"]).strip():
            raise SystemExit("There are changes that are not saved in Git; a round begins from a saved state.")
        write(STATE / "branch.json", {"round": r["id"], "main": branch})
        git("switch", "-q", "-c", mine, r["base"])
    old = max(([int(x) for x in re.findall(r"\d+", v)[:3]] for v in (version_at(r["base"]), r["counts"]["version"])))
    version = r.get("version") or "%d.%d.%d" % (old[0], old[1], old[2] + 1)
    if (ROOT / VERSION).read_text().strip() != version:
        (ROOT / VERSION).write_text(version + "\n", newline="\n")
        save("Round %d begins: %s" % (r["round"], version), VERSION)
    write(STATE / "version.json", {"round": r["id"], "version": version})
    return "Round %d: Hoghm %s is to be made. %s counts now. Branch %s, begun at %s." % (r["round"], version, r["counts"]["version"], mine, r["base"][:10])


def commit(folder):
    """What the agents have made goes into Git, on the round's own branch: only if it has left alone what judges it, and after the check for private things. After a repair this comes again."""
    r, words = round_now(), Path(folder)
    (STATE / "build.json").unlink(missing_ok=True)  # an older ZIP is no longer the one that counts

    def no(text):
        write(STATE / "commit.json", {"round": r["id"], "good": False, "text": text})
        raise Red(text)
    hidden = [x for x in must(["git", "-c", "core.quotepath=false", "ls-files", "--others", "--ignored", "--exclude-standard", "--", *UNSEEN]).splitlines() if "__pycache__/" not in x and not x.startswith("idea-plugin-tests/evidence/")]
    if hidden:
        no("Git ignores these files, but they would be used: " + ", ".join(hidden[:10]))
    git("add", "-A")
    bent = [x.split("\t", 1)[1] for x in git("diff", "--cached", "--name-status", "--no-renames", r.get("judges") or r["base"], "--", *FIXED).splitlines() if x[0] != "A" or not MAY_ADD.fullmatch(x.split("\t", 1)[1])]
    if bent or (ROOT / VERSION).read_text().strip() != read(STATE / "version.json")["version"]:
        no("these files must stay as they are: " + ", ".join(bent[:10] or [VERSION]))
    say = next((x for x in (words / "repair.md", words / "notes.md") if x.is_file()), None)
    try:
        new = save("Hoghm %s, round %d: %s\n\n%s" % (read(STATE / "version.json")["version"], r["round"], "repair" if say and say.name == "repair.md" else "what Main has chosen", plain(say.read_text(encoding="utf-8")).strip() if say else ""))
        code, found = out([sys.executable, "-X", "utf8", "-B", "tools/release/private.py", "--since", r["base"]])
    except Red as e:
        no(str(e))
    if code:  # somebody has committed past this plan
        no("Something private or secret is in Git already, in this round's branch. Main must look: a later commit doesn't take it out of the history.\n" + found.strip())
    text = "%s %s: %s\nThe check for private and secret things, over all files, messages and names of this round: %s" % (
        "Saved in Git as" if new else "Nothing new to save since", git("rev-parse", "--short", "HEAD"), git("diff", "--shortstat", r["base"], "HEAD") or "no change", found.strip())
    write(STATE / "commit.json", {"round": r["id"], "good": True, "text": text})
    return text


def build():
    began, conf, r = time.time(), place(), round_now()
    (STATE / "build.json").unlink(missing_ok=True)
    version = (ROOT / VERSION).read_text().strip()
    shutil.rmtree(DIST, ignore_errors=True)

    def no(text):
        write(STATE / "build-red.json", {"round": r["id"], "text": text})
        raise Red(text)
    code, said = out([sys.executable, "-X", "utf8", "-B", "idea-plugin/pack.py", DIST / "pack", "--python", conf["embed"]], "pack")
    if code:
        no("the build failed while packing:\n" + said[-2500:])
    code, text = out([sys.executable, "-X", "utf8", "-B", "idea-plugin/build.py", version, "--app", DIST / "pack/app", "--python", DIST / "pack/python"], "build", HOGHM_IDE=conf["ide"])
    if code:
        no("the build failed:\n" + text[-2500:])
    z = shutil.copy2(ROOT / "idea-plugin/dist" / ("hoghm-idea-%s.zip" % version), DIST)
    b = {"version": version, "zip": str(z), "sha256": sha(Path(z)), "number": sha(Path(z))[:12], "commit": git("rev-parse", "HEAD"), "app": (DIST / "pack/app/BUILD").read_text().strip(), "seconds": round(time.time() - began)}
    write(STATE / "build.json", b)
    return "%s\nZIP %s of Hoghm %s, commit %s\n%s" % (said.strip(), b["number"], version, b["commit"][:10], "\n".join(x for x in text.splitlines() if "checks" in x.lower())[-600:])


def market():
    """The page of the Marketplace, and JetBrains' own verifier. Also: is something private in the ZIP? The small Python inside is the unchanged one of python.org (pack.py checks its sum)."""
    began, conf, b = time.time(), place(), build_now()
    wrong, todo, _ = marketplace.page(b["zip"], b["version"])
    with tempfile.TemporaryDirectory(dir=clean()["TMPDIR"]) as d:
        own = Path(d) / "own.zip"
        with zipfile.ZipFile(b["zip"]) as a, zipfile.ZipFile(own, "w") as c:
            for x in a.infolist():
                if not x.filename.startswith("hoghm-idea/python/"):
                    c.writestr(x, a.read(x))
        code, text = out([sys.executable, "-X", "utf8", "-B", "tools/release/private.py", "--zip", own])
    if code:
        wrong += ["private or secret: " + x for x in text.strip().splitlines()]
    shutil.rmtree(LOGS / "verifier", ignore_errors=True)
    good, said = marketplace.verifier(b["zip"], conf.get("verifier") or {}, LOGS / "verifier")
    lines = ["The page: " + ("fine" if not wrong else "%d things are wrong" % len(wrong))] + ["   " + x for x in wrong] + [said] + ["For the user before an upload: " + x for x in todo]
    return judged("market", False if wrong or good is False else good, "\n".join(lines), began)


def ideatest():
    began, conf, b = time.time(), place(), build_now()
    code, text = out([str(x).replace("{zip}", b["zip"]) for x in conf["ideatest"]], "ideatest", cwd=ROOT / "idea-plugin-tests", HOGHM_IDE=conf["ide"])
    m = re.search(r"(\d+) passed, (\d+) failed", text)
    good = bool(m) and m[2] == "0" and int(m[1]) > 100
    return judged("ideatest", good, "\n".join([m[0] if m else "no result (exit code %d)" % code] + [x[:400] for x in text.splitlines() if x.startswith("FAIL")][:20]), began)


def suite(step):
    """All tests, in a copy made from Git, so nothing that lies around can help them."""
    began, t, b = time.time(), place()["tests"][step], build_now()
    if "why" in t:
        return judged(step, None, "%s: NOT TESTED. %s" % (t["name"], t["why"]), began)
    with tempfile.TemporaryDirectory(prefix="t-", dir=clean()["TMPDIR"]) as d:
        here, tmp = Path(d) / "w", Path(d) / "t"  # beside each other: some tests copy the whole program
        must(["git", "clone", "-q", "--no-checkout", ROOT, here])
        must(["git", "-C", here, "-c", "core.autocrlf=false", "checkout", "-q", "--detach", b["commit"]])
        tmp.mkdir()
        names = ["tests." + f.stem for f in sorted((here / "tests").glob("test_*.py"))]
        code, text = out([x.replace("{python}", sys.executable) for x in t["command"]] + names, step, cwd=here, HOGHM_NO_HELPERS="1", **{k: str(tmp) for k in ("TMPDIR", "TEMP", "TMP")}, **t.get("env", {}))
    ran, end = re.findall(r"^Ran (\d+) tests? in ([\d.]+)s", text, re.M), re.findall(r"^(OK|FAILED).*$", text, re.M)
    last = next((x for x in reversed(text.splitlines()) if x.startswith(("OK", "FAILED"))), "no result")
    good = code == 0 and bool(ran) and int(ran[-1][0]) > 300 and bool(end) and end[-1] == "OK"
    return judged(step, good, "\n".join(["%s: %s tests, %s" % (t["name"], ran[-1][0] if ran else "no", last)] + [x[:300] for x in text.splitlines() if x.startswith(("FAIL:", "ERROR:"))][:20]), began)


def talk():
    began, conf = time.time(), place()
    build_now()
    code, text = out([sys.executable, "-X", "utf8", "-B", "tools/release/talk.py", DIST / "pack", STATE / "talk", conf["codex"]], "talk")
    return judged("talk", code == 0, "\n".join(x[:400] for x in text.splitlines() if x.startswith(("OK", "WRONG"))) or text[-1500:], began)


def wanted():
    """The list of what this version must be able to do, if there is one: [(number, requirement, how it is shown)]."""
    f = ROOT / "docs" / ("ACCEPTANCE-%s.md" % (ROOT / VERSION).read_text().strip())
    rows = [[c.strip() for c in x.strip().strip("|").split("|")] for x in f.read_text(encoding="utf-8").splitlines() if re.match(r"\|\s*\d+\s*\|", x)] if f.is_file() else []
    return [(int(x[0]), x[1], re.findall(r"`([^`]+)`", x[-1])) for x in rows]


REAL_MINUTES = 90  # for all checks with real agents together; the step has 120


def real_result(b, name):
    """Of this ZIP, and with real agents: a played one never counts."""
    x = read(STATE / "results" / b["number"] / ("real-%s.json" % name)) or {}
    return dict(x, good=x.get("good") is True and not x.get("played"), why=x.get("why") or "no result" if not x.get("played") else "played, not real")


def real_start(b, names):
    """real.py, in the background, for the checks that have no good result for this ZIP yet (so a repeated step does not pay twice)."""
    todo = [n for n in names if not real_result(b, n)["good"]]
    if not todo:
        return None
    conf = place()
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / "accept-real.txt", "w", encoding="utf-8") as log:
        p = subprocess.Popen([sys.executable, "-X", "utf8", "-B", "tools/release/real.py", b["zip"], STATE / "real", STATE / "results" / b["number"], *todo, *(y for k in ("codex", "lab") if conf.get(k) for y in ("--" + k, conf[k]))],
                             cwd=ROOT, env=clean(), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
    return p, todo, time.time()


def real_end(b, started):
    """Waits for real.py at most REAL_MINUTES in all. What has no result of its own then is not good, and says why."""
    if not started:
        return
    p, todo, at = started
    try:
        p.wait(max(1, at + REAL_MINUTES * 60 - time.time()))
    except subprocess.TimeoutExpired:
        p.terminate()  # it stops its runs and helpers itself
        try:
            p.wait(120)
        except subprocess.TimeoutExpired:
            p.kill()
    for n in todo:
        f = STATE / "results" / b["number"] / ("real-%s.json" % n)
        if not f.is_file() or f.stat().st_mtime < at:
            write(f, {"good": False, "why": "no result within %d minutes (exit code %s); see %s" % (REAL_MINUTES, p.returncode, LOGS / "accept-real.txt"), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})


def accept():
    """Goes through that list, one line after the other. A line is shown by tests (`test_x.Class.test_y`), by checks of the panel (`panel: the first words of the check`), by work with real agents (`real: NAME`:
    tools/release/real.py runs them meanwhile, for this ZIP), and by another step of this plan for this ZIP (`step: NAME`); `user: why` = only the user can see it. A line that nothing shows is red: else it would be forgotten."""
    began, b, rows = time.time(), build_now(), wanted()
    tests = sorted({x for _, _, how in rows for x in how if re.fullmatch(r"test_[\w.]+", x)})
    real = real_start(b, sorted({x[6:] for _, _, how in rows for x in how if x.startswith("real: ")}))
    ran = {}
    with tempfile.TemporaryDirectory(prefix="t-", dir=clean()["TMPDIR"]) as d:
        here, tmp = Path(d) / "w", Path(d) / "t"
        must(["git", "clone", "-q", "--no-checkout", ROOT, here])
        must(["git", "-C", here, "checkout", "-q", "--detach", b["commit"]])
        tmp.mkdir()
        for x in tests:
            code, text = out([sys.executable, "-B", "-m", "unittest", "tests." + x], "accept-" + x, cwd=here, HOGHM_NO_HELPERS="1", **{k: str(tmp) for k in ("TMPDIR", "TEMP", "TMP")})
            n = re.findall(r"^Ran (\d+) test", text, re.M)
            ran[x] = code == 0 and bool(n) and int(n[-1]) > 0 and not re.search(r"^OK \(.*skipped=%s\)" % n[-1], text, re.M)
    real_end(b, real)
    seen = (LOGS / "ideatest.txt").read_text(encoding="utf-8").splitlines() if (read(STATE / "results" / b["number"] / "ideatest.json") or {}).get("good") else []

    def shown(x):
        kind, _, what = x.partition(": ")
        if kind == "user":
            return None
        if kind == "panel":
            return any(y.startswith("PASS " + what) for y in seen)
        if kind == "step":
            return bool((read(STATE / "results" / b["number"] / (what + ".json")) or {}).get("good"))
        return real_result(b, what)["good"] if kind == "real" else ran.get(x, False)
    why = lambda x: " (%s)" % real_result(b, x[6:])["why"][:300] if x.startswith("real: ") else ""  # noqa: E731
    lines, bad, left = [], 0, 0
    for n, text, how in rows:
        found = {x: shown(x) for x in how}
        no, open_ = [x for x, y in found.items() if y is False], [x[6:] for x, y in found.items() if y is None]
        bad, left = bad + bool(no or not how), left + bool(open_)
        lines.append("%2d %-8s %s%s" % (n, "FAILED" if no or not how else "passed" if any(found.values()) else "open", text,
                                        " -- not shown: " + (", ".join(x + why(x) for x in no) or "nothing is named") if no or not how else " -- only the user can see: " + "; ".join(open_) if open_ else ""))
    return judged("accept", not bad, "\n".join(["%d requirements: %d shown, %d not, %d of them have a part that only the user can see" % (len(rows), len(rows) - bad, bad, left) if rows else "This version has no list of new requirements."] + lines), began)


def check_plan(file):
    """The plan beside this file, without its first half: for work that somebody has made already, of any size. It begins with the commit that round.json names; the rest is the same, so both can't drift apart."""
    d = read(ROOT / "tools/release/short.json")
    gone = ("used", "code", "choices", "choose", "change")
    d.update(name="hoghm-check", title="A new version of Hoghm is made: document, commit, test, review, offer", steps=[s for s in d["steps"] if s["step"] not in gone])
    for s in d["steps"]:
        s.update({k: list(dict.fromkeys("begin" if x in gone else x for x in s[k])) for k in ("after", "reads") if k in s})
        if s["step"] == "tested":
            s["after"].append("accept")
    i = next(i for i, s in enumerate(d["steps"]) if s["step"] == "talk")
    d["steps"].insert(i + 1, {"step": "accept", "title": "Every new requirement, one by one", "after": ["talk", "market"], "when": "talk is green", "minutes": 120, "says": ["green", "red"],
                              "run": ["{python}", "-B", "tools/release/release.py", "accept"]})
    write(Path(file), d)
    return "Plan: %s" % file


def tested():
    """Runs in any case: is everything that can be tested here green for exactly this ZIP?"""
    c, b = read(STATE / "commit.json") or {}, read(STATE / "build.json")
    if c.get("round") != round_now()["id"] or not c.get("good"):
        raise Red(c.get("text") or "Nothing of this round is in Git.")
    if not b:
        red = read(STATE / "build-red.json") or {}
        raise Red("%s\nThere is no ZIP: %s\nThe whole output: %s" % (c["text"], red["text"] if red.get("round") == round_now()["id"] else "the step 'build' did not run", LOGS))
    build_now()
    names = {n: t for n, t in NAMES.items() if n != "accept" or wanted()}
    r = {n: x for n in names if (x := read(STATE / "results" / b["number"] / (n + ".json")))}
    lines = [c["text"], "ZIP %s of Hoghm %s (%s), commit %s" % (b["number"], b["version"], b["app"], b["commit"][:10])]
    for n, title in names.items():
        x = r.get(n)
        lines.append("%s: %s" % (title, "did not run" if not x else "NOT TESTED" if x["good"] is None else "%s, %d s" % ("green" if x["good"] else "RED", x["seconds"])))
        lines += ["   " + y for y in x["text"].splitlines()] if x else []
    lines.append("The whole output of each test: %s" % LOGS)
    if not all(n in r and r[n]["good"] is not False for n in names):
        raise Red("\n".join(lines))
    return "\n".join(lines)


def evidence(folder):
    """The results and the agents' words in one file; saved in Git, unless .gitignore keeps docs out."""
    b, words = build_now(), tested()
    f = ROOT / "docs/releases" / ("%s-%s.md" % (b["version"], b["number"]))
    f.parent.mkdir(parents=True, exist_ok=True)
    said = [(t, (Path(folder) / n)) for t, n in (("What is new", "notes.md"), ("Final review", "review.md"))]
    f.write_text("# Release %s, ZIP %s\n\nsha256 `%s`\n\n```\n%s\n```\n" % (b["version"], b["number"], b["sha256"], plain(words)) +
                 "".join("\n## %s\n%s\n" % (t, plain(p.read_text(encoding="utf-8")).strip()) for t, p in said if p.is_file()), encoding="utf-8", newline="\n")
    if not local(f):
        save("Release %s: evidence for ZIP %s" % (b["version"], b["number"]), str(f))
    return "saved in %s, %s\nThe ZIP to install: %s" % (f.relative_to(ROOT), git("rev-parse", "--short", "HEAD"), b["zip"])


def kit():
    """Everything that the user needs for an upload, in one folder. The ZIP is not signed: the key stays with the user."""
    b = build_now()
    wrong, todo, form = marketplace.page(b["zip"], b["version"], links=False)
    if wrong:
        raise Red("\n".join(wrong))
    d = DIST / "marketplace"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    z = shutil.copy2(b["zip"], d / ("hoghm-idea-%s-unsigned.zip" % b["version"]))
    (d / "SHA256.txt").write_text("%s  %s\n" % (b["sha256"], Path(z).name))
    (d / "description.html").write_text(form["description"], encoding="utf-8")
    (d / "change-notes.html").write_text(form["changes"], encoding="utf-8")
    for x in marketplace.NOTICES + ("README.md", "CHANGELOG.md"):
        if (ROOT / x).is_file():
            shutil.copy2(ROOT / x, d)
    if (LOGS / "verifier").is_dir():
        shutil.copytree(LOGS / "verifier", d / "verifier")
    lines = ["# %s %s for JetBrains Marketplace" % (form["name"], b["version"]), "", "**Nothing has been uploaded.** The ZIP is not signed yet.", "",
             "- Tags: " + ", ".join(form["tags"]), *("- Link, %s: %s" % (k, v or "still empty") for k, v in form["links"].items()), "", "## What only you can do", *("- " + x for x in todo)]
    (d / "READ-FIRST.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "%s\nFolder: %s" % ("\n".join(lines[2:]), d)


def trial():
    """The new version in a home of its own does a small real job: a real agent, a command, a question. Nothing of the version that counts is touched."""
    began, conf, b = time.time(), place(), build_now()
    d = STATE / "trial"
    shop = d / "shop"
    do = lambda *a: out([d / "home/bin" / ("hoghm.cmd" if os.name == "nt" else "hoghm"), *a], cwd=shop, CODEX_HOME=conf["codex"])
    if (d / "home/home.json").is_file() and shop.is_dir():
        do("helpers", "stop")  # of a trial that was cut off
    shutil.rmtree(d, ignore_errors=True)
    shop.mkdir(parents=True)
    (shop / "prices.txt").write_text("plum 3\napple 2\npear 4\n")
    shutil.copyfile(ROOT / "tools/release/trial.json", shop / "short.json")
    with tempfile.TemporaryDirectory(dir=clean()["TMPDIR"]) as z:
        app = unzipped(b, z) / "app"
        must([sys.executable, "-X", "utf8", "-B", app / "hoghm.py", "home", "install", "--json"], HOGHM_HOME=str(d / "home"))
    now = read(d / "home/home.json")
    if now["app"] != "app/" + b["app"]:
        raise Red("the home of the trial has another version: %s" % now["app"])
    code, text = do("make", shop / "short.json")
    if code:
        raise Red("the plan can't be made: " + text[-600:])
    run = shop / ".hoghm/run"
    steps = [do("run", text.splitlines()[0], "--project", shop, "--run-dir", run, "--start-now", "--no-wait")]
    steps.append(do("answer", run, "ok", "--action", "RESUME", "--words", "yes", "--message-id", "trial"))
    steps.append(do("resume", run, "--no-wait"))
    code, text = do("where", run, "--json")
    do("helpers", "stop")  # their program would live on after every round
    said = json.loads(text) if not code else {"status": text[-300:]}
    good = said["status"] == "DONE" and (shop / "sum.txt").is_file() and (shop / "sum.txt").read_text().strip() == "9"
    words = "A small real job in a home of its own: %s, %d s" % (said["status"], time.time() - began)
    if not good:
        raise Red("\n".join([words] + [t[-700:] for _, t in steps]))
    return words


def offer(folder):
    """After the user's OK: what the outer loop may take. It checks everything again by itself."""
    r, b = round_now(), build_now()
    run = Path(folder).resolve().parent
    yes = [e for e in map(json.loads, (run / "events.jsonl").read_text(encoding="utf-8").splitlines()) if e["event"] == "gate-answered" and e["node"] == "ok" and e["action"] == "RESUME"]
    if not yes:
        raise SystemExit("There is no OK in this run.")
    write(STATE / "offer.json", {"round": r["id"], "zip": b["zip"], "sha256": b["sha256"], "version": b["version"], "commit": b["commit"], "words": yes[-1]["words"], "run": str(run)})
    return "Offered to the outer loop: Hoghm %s, ZIP %s. The user's words: %s" % (b["version"], b["number"], yes[-1]["words"])


def panel():
    """For the outer loop, when the new version is on trial: does the panel of this ZIP work with the Hoghm that counts in the home now? It opens a project, starts a small workflow and sees its end."""
    r, conf, o = round_now(), place(), read(STATE / "offer.json")
    app = Path(r["home"]) / read(Path(r["home"]) / "home.json")["app"]
    d = STATE / "panel"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    write(d / "short.json", {"name": "small", "title": "Does the panel work?", "agents": {}, "steps": [
        {"step": "one", "title": "One", "run": ["{python}", "-c", "print(1)"]}, {"step": "ok", "title": "A question", "after": ["one"], "ask": "Go on?"}, {"step": "end", "title": "The end", "after": ["ok"], "run": ["{python}", "-c", "print(2)"]}]})
    plan = must([sys.executable, "-X", "utf8", "-B", app / "hoghm.py", "make", d / "short.json"]).splitlines()[0]
    code, text = out([str(x).replace("{zip}", o["zip"]) for x in conf["ideatest"]], "panel", cwd=ROOT / "idea-plugin-tests", HOGHM_IDE=conf["ide"], HOGHM_FLOW=str(app), HOGHM_PROJECT=str(d), HOGHM_PLAN=plan, HOGHM_WORDS="yes", HOGHM_MINUTES="5")
    m = re.search(r"(\d+) passed, (\d+) failed", text)
    if not m or m[2] != "0" or "answered in the panel" not in text:
        raise Red(text[-1500:])
    return "The panel works with %s: %s" % (app.name, m[0])


def assess(log):
    """The round is over, whatever its end: what took how long, what was red, where the user was needed. One page in Git; the next round begins with reading it."""
    r, b = read(STATE / "result.json"), read(STATE / "build.json") or {}
    main = (read(STATE / "branch.json") or {}).get("main") if (read(STATE / "branch.json") or {}).get("round") == r["id"] else None
    good = r["new"] and not r["why"]
    lines = ["# Round %d, %s" % (r["round"], r["at"][:16].replace("T", " ")), "", "**Hoghm %s counts now.**%s" % (r["counts"] if isinstance(r["counts"], str) else r["counts"]["version"], "" if good else " No new version: %s" % plain(str(r["why"]))), ""]
    i = read(STATE / "inner.json") or {}
    if i.get("round") == r["id"] and Path(i["run"], "events.jsonl").is_file():
        ev = [json.loads(x) for x in Path(i["run"], "events.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        at = lambda e: time.mktime(time.strptime(e["at"][:19], "%Y-%m-%dT%H:%M:%S"))
        began, rows, user = {}, [], []
        for e in ev:
            n = e.get("node")
            if e["event"] in ("node-started", "gate-opened"):
                began[n] = at(e)
            elif e["event"] in ("node-done", "node-failed") and n in began and not n.startswith("hoghm-"):
                rows.append("| %s | %d s | %s |" % (n, at(e) - began[n], e.get("outcome") or ("failed: " + str(e.get("error"))[:200].replace("\n", " ") if e["event"] == "node-failed" else "done")))
            elif e["event"] == "gate-answered":
                user.append("- %s, %s: %s" % (n, "after %d s" % (at(e) - began[n]) if n in began else "", " ".join(e["words"].split())[:400]))
        lines += ["| Step | Took | End |", "|---|---|---|", *rows, "", "**The user was asked**", *(user or ["- never"]), ""]
        said = [e for e in ev if e["event"] == "message"]
        lines += ["**Messages:** %d between the agents, %d pieces of advice from the supervisor, %d questions to the user." % (sum(e.get("from") != "supervisor" and e.get("to") != "main" for e in said), sum(e.get("from") == "supervisor" for e in said), sum(e.get("to") == "main" and e["type"] == "QUESTION" for e in said)), ""]
        lost = sum(e["event"] == "controller-started" for e in ev) - 1
        lines += ["**Started again in the middle:** %d times." % lost, ""]
        for n, t in (("choices.md", "What could be chosen"), ("review.md", "Final review"), ("repair.md", "Last repair")):
            if Path(i["run"], "out", n).is_file():
                lines += ["## " + t, Path(i["run"], "out", n).read_text(encoding="utf-8").strip(), ""]
    if main:
        if must(["git", "status", "--porcelain", "--untracked-files=no"]).strip() or must(["git", "ls-files", "--others", "--exclude-standard"]).strip():
            git("add", "-A")
            try:
                if good:
                    raise Red("It came after the tests.")  # main gets only what was tested
                save("Round %d: what was left" % r["round"])
            except Red as e:  # it stays on this PC, as a file that Git can read again
                left = STATE / "left" / ("round-%s.patch" % r["id"])
                left.parent.mkdir(parents=True, exist_ok=True)
                left.write_bytes(subprocess.run(["git", "diff", "--cached", "--binary"], cwd=ROOT, capture_output=True, check=True).stdout)
                git("reset", "-q", "--hard")
                lines += ["**What was left is not in Git**, it is in .release/left. " + str(e), ""]
        mine = git("branch", "--show-current")
        if mine != main:
            git("switch", "-q", main)
        if good:
            tip = "round-" + r["id"]
            late = [x for x in git("-c", "core.quotepath=false", "diff", "--name-only", "--no-renames", b["commit"], tip).splitlines() if not x.startswith("docs/releases/")]
            code, text = out([sys.executable, "-X", "utf8", "-B", "tools/release/private.py", "--since", r["base"], tip])
            if late or code:  # main gets what was tested, and nothing that came later
                lines += ["**Commits that came after the tests are not in main**, they are in the branch %s: %s" % (tip, ", ".join(late[:10]) or text.strip()), ""]
                tip = b["commit"]
            git("merge", "-q", "--ff-only", tip)
            if not git("tag", "-l", "hoghm-" + r["new"]):
                git("tag", "hoghm-" + r["new"], b["commit"])
            if place().get("panel"):  # the next round works with the new panel, too
                shutil.copyfile(read(STATE / "offer.json")["zip"], place()["panel"] + ".new")
                os.replace(place()["panel"] + ".new", place()["panel"])
    f = ROOT / "docs/rounds" / ("%s-round-%d.md" % (r["at"][:10], r["round"]))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(plain("\n".join(lines)) + "\n", encoding="utf-8", newline="\n")  # what goes into Git has the line ends of the repository, also on Windows
    try:
        if not local(f):
            save("Round %d: looked back" % r["round"], str(f))
    except Red as e:  # the page names something private: it stays beside Git
        git("rm", "-q", "--cached", "--", str(f))
        beside = STATE / "left" / f.name
        beside.parent.mkdir(parents=True, exist_ok=True)
        os.replace(f, beside)
        print(e, file=sys.stderr)
        f = beside
    if main:
        git("bundle", "create", str(STATE / "main.bundle"), main, "--tags")  # for the official repository on the user's PC; see ABOUT.md
    return str(f)


if __name__ == "__main__":
    step = sys.argv[1]
    todo = {"here": lambda: suite("here"), "other": lambda: suite("other"), "evidence": lambda: evidence(sys.argv[2]), "commit": lambda: commit(sys.argv[2]), "offer": lambda: offer(sys.argv[2]), "check-plan": lambda: check_plan(sys.argv[2]), "assess": lambda: assess(sys.argv[2]),
            **{f.__name__: f for f in (begin, build, market, ideatest, talk, accept, tested, trial, kit, panel)}}
    try:
        print(todo[step](), flush=True)
    except Red as e:
        print("%s\n%s" % (e, e.word), flush=True)
        sys.exit(1)
