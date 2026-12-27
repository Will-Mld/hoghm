"""The keeper: the small part of Hoghm that does not come with a release. It stands alone (one file, nothing of Hoghm is imported before a version has been chosen) and does three things:
1. it starts the version of Hoghm that counts; when that one can't start, the version before does the work;
2. it lets a new version count only after a trial, and goes back by itself when the trial fails or nobody says in time that all is well;
3. it runs the outer loop: start the workflow that makes a new version, take over its result, try it, let it count or go back, look back, begin again.

HOME/keeper/keeper.py       this file. A new version of Hoghm never replaces it, only the user's command: keeper.py renew FILE
HOME/keeper/log.jsonl       what it did with the versions
HOME/keeper/loops/NAME/     an outer loop: loop.json (the user's), log.jsonl (its state: nothing else is remembered), jobs/ (what it started, with the output)
HOME/home.json              which version counts: {version, app, python, since, before: the one to go back to, trial: {until, fails} or null, refused: {build: {at, why}}}; written only here"""
import contextlib, hashlib, json, os, re, shlex, shutil, signal, subprocess, sys, tempfile, time, uuid, zipfile
from pathlib import Path

FORMAT = 1    # of the home. Nobody works in a home with a higher one
KEEP = 2      # versions that stay beside those that are named in home.json
FAILS = 2     # crashes of a version on trial, then it goes
WAITS = 3     # the exit code of a job that has come to a question for the user
HERE = Path(__file__).resolve().parent
WIN = os.name == "nt"
QUIET = {"creationflags": 0x08000000} if WIN else {}  # no window
GUIDE = """<!-- Written by Hoghm at its installation. Your own rules for Hoghm belong into library/agents/hoghm.md beside this file. -->
Hoghm's program files are in `{app}` (its own pages in `guide`), the user's own ones in `{home}/library`. If `{home}/library/agents/hoghm.md` is there, read it too: it counts more than this page.
Hoghm's command, written HOGHM below, is `{command}` (in PowerShell: `& '{command}' runs --project 'FOLDER'`).

"""


class Trouble(Exception):
    """Something the user must know, said in one sentence."""


class Stop(Exception):
    """The user has stopped the outer loop. Its state is saved."""


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())


# ---------------------------------------------------------------- files that survive a crash
def again_and_again(f, what=PermissionError, seconds=10):
    """Windows says no for a moment when somebody (a virus scanner) looks into a file."""
    until = time.time() + seconds
    while True:
        try:
            return f()
        except what:
            if time.time() > until:
                raise
            time.sleep(0.1)


def text(path, words):
    """Write a small file: whole or not at all, and only when it is different, because somebody may be using it."""
    data = words.replace("\r\n", "\n").replace("\n", "\r\n" if path.suffix == ".cmd" else "\n").encode("utf-8")
    with contextlib.suppress(OSError):
        if path.read_bytes() == data:
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + "." + uuid.uuid4().hex[:8])
    try:
        with open(part, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        again_and_again(lambda: os.replace(part, path))
    finally:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)


def read(path):
    with contextlib.suppress(OSError, ValueError):
        d = json.loads(again_and_again(lambda: path.read_text(encoding="utf-8-sig"), seconds=3))
        return d if isinstance(d, dict) else {}
    return {}


def add_line(path, d):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "ab") as f:
        f.write(json.dumps(d, ensure_ascii=False).encode("utf-8") + b"\n")
        f.flush()
        os.fsync(f.fileno())


def lines(path):
    """The last line may be half written: it did not happen."""
    out = []
    with contextlib.suppress(OSError):
        for x in path.read_bytes().split(b"\n"):
            with contextlib.suppress(ValueError):
                out.append(json.loads(x))
    return [x for x in out if isinstance(x, dict)]


@contextlib.contextmanager
def alone(folder, seconds=60):
    """Only one program at a time changes the home. A lock that a killed program has left counts for two minutes."""
    lock, until = folder / ".lock", time.time() + seconds
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except (FileExistsError, PermissionError):  # Windows says "permission" while the old one is just going away
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 120:
                    lock.unlink(missing_ok=True)
                    continue
            if time.time() > until:
                raise Trouble("Another program is changing the Hoghm home %s. If that isn't so, delete its file .lock." % folder)
            time.sleep(0.1)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.unlink(missing_ok=True)


def hold(path, seconds=0):
    """A file that is locked as long as this program lives, however it ends. None: somebody else holds it. Who wants to keep it waits a little: somebody may just be looking."""
    path.parent.mkdir(parents=True, exist_ok=True)
    until = time.time() + seconds
    while True:
        f = try_hold(path)
        if f or time.time() > until:
            return f
        time.sleep(0.05)


def try_hold(path):
    f = open(path, "a+b")
    try:
        if WIN:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def held(path):
    if not path.exists():
        return False
    f = hold(path)
    if f:
        f.close()
    return f is None


# ---------------------------------------------------------------- which version counts
def load(h):
    """What counts. A damaged file is no reason to stand still: then the state before it counts."""
    for name in ("home.json", "home.json.before"):
        d = read(h / name)
        if isinstance(d.get("app"), str):
            return d
    return {}


def save(h, d):
    old = load(h)
    if old:
        text(h / "home.json.before", json.dumps(old, indent=1, ensure_ascii=False))
    text(h / "home.json", json.dumps(d, indent=1, ensure_ascii=False))


def note(h, event, **more):
    with contextlib.suppress(OSError):  # the log is for people; nothing depends on it
        add_line(h / "keeper" / "log.jsonl", {"at": stamp(), "event": event, **more})


def build(v):
    return Path(v["app"]).name


def there(h, v):
    return bool(v and v.get("app")) and (h / v["app"] / "hoghm.py").is_file() and (h / v["python"]).exists()


def only(v):
    return {k: v[k] for k in ("version", "app", "python", "since") if k in v}


def back(h, why, of=None, by_hand=False):
    """The version before counts again, and the one that counted is not tried again by itself. None: there is nothing to go back to, or another program was faster."""
    with alone(h):
        d = load(h)
        if of and (not d or build(d) != of):
            return None
        if not there(h, d.get("before")):
            return None
        refused = {**(d.get("refused") or {}), build(d): {"at": stamp(), "why": str(why)[:500]}}
        older = [v for v in versions(h) if build(v) not in refused and number(v["version"]) < number(d["before"]["version"])]  # the one that counts now needs one to go back to, too
        new = {"format": FORMAT, **only(d["before"]), "since": stamp(), "before": dict(older[-1], python=d["before"]["python"]) if older else None, "trial": None, "refused": refused}
        save(h, new)
        settle(h, new)
    note(h, "went back", of=build(d), to=build(new), why=str(why)[:2000], byHand=by_hand)
    return new


def versions(h):
    """All whole versions in the home, the oldest first."""
    py = Path(sys.executable)
    with contextlib.suppress(ValueError):
        py = py.relative_to(h)
    found = [{"version": (f.parent / "VERSION").read_text(encoding="utf-8").strip(), "app": "app/" + f.parent.name, "python": py.as_posix()} for f in (h / "app").glob("[!.]*/hoghm.py") if (f.parent / "VERSION").is_file()]
    return sorted(found, key=lambda v: (number(v["version"]), (h / v["app"]).stat().st_mtime))


def rescue(h):
    """Nothing that home.json names is there: take the newest version that is whole."""
    bad, found = load(h).get("refused") or {}, versions(h)
    found = [v for v in found if build(v) not in bad] or found
    return {"format": FORMAT, **found[-1], "since": stamp()} if found else {}


def pick(h):
    """The version that runs now. Silence counts as no: a trial whose time is over has failed."""
    d = load(h)
    if d.get("format", FORMAT) > FORMAT:
        raise Trouble("The Hoghm home %s belongs to a newer Hoghm (%s). Update this one, or choose another home." % (h, d.get("version")))
    t = d.get("trial")
    if t and time.time() > t["until"]:
        d = back(h, "nobody said in time that it is healthy", build(d)) or load(h)
    elif t and t.get("fails", 0) >= FAILS:
        d = back(h, "it crashed %d times while on trial" % t["fails"], build(d)) or load(h)
    if d and not there(h, d):
        d = back(h, "its files are not there any more", build(d)) or load(h)
    if not there(h, d):
        d = rescue(h)
    if not d:
        raise Trouble("There is no usable Hoghm in %s. Install the plugin's ZIP again." % h)
    if not read(h / "home.json").get("app") or not there(h, load(h)):  # lost or damaged: write down again what counts
        with alone(h):
            if not read(h / "home.json").get("app") or not there(h, load(h)):
                save(h, d)
                settle(h, d)
                note(h, "home.json written again", build=build(d))
    return d


def healthy(h, of=None):
    """The trial is over and went well. False: another version counts now, so there is nothing to confirm."""
    with alone(h):
        d = load(h)
        if not d or of and build(d) != of:
            return False
        if d.get("trial") and time.time() > d["trial"]["until"]:
            return False  # too late; the next start goes back
        if d.get("trial"):
            save(h, dict(d, trial=None))
    note(h, "counts", build=build(d))
    return True


def run(h, argv):
    """Start the version that counts, in this same process. If it can't even start, the one before does the work."""
    for turn in range(3):
        d = pick(h)
        if turn and d.get("before") and build(d) == broken:  # proven before, and broken now: perhaps only for a moment, so this one time without it
            d = dict(d["before"])
        app, python = h / d["app"], h / d["python"]
        os.environ["HOGHM_HOME"] = str(h)
        if not same(python, sys.executable):
            return call([str(python), "-X", "utf8", "-B", str(app / "hoghm.py"), *argv])
        sys.path.insert(0, str(app))
        sys.argv = [str(app / "hoghm.py"), *argv]
        try:
            import hoghm
            main = hoghm.main
        except KeyboardInterrupt:
            raise
        except BaseException as e:
            broken, why = build(d), "it can't start: %s: %s" % (type(e).__name__, e)
            sys.path.remove(str(app))
            for name, m in list(sys.modules.items()):
                if str(getattr(m, "__file__", None) or "").startswith(str(app)):
                    del sys.modules[name]
            note(h, "can't start", build=broken, why=why)
            if d.get("trial"):
                back(h, why, broken)
            elif not there(h, d.get("before")):
                raise
            print("Hoghm %s can't start (%s). An older version does the work." % (d["version"], why), file=sys.stderr)
            continue
        try:
            return main(list(argv))
        except (SystemExit, KeyboardInterrupt, BrokenPipeError):
            raise
        except BaseException as e:
            if d.get("trial"):
                with alone(h):
                    now = load(h)
                    if now.get("trial") and build(now) == build(d):
                        now["trial"]["fails"] = now["trial"].get("fails", 0) + 1
                        save(h, now)
                note(h, "crashed", build=build(d), command=list(argv)[:1], why="%s: %s" % (type(e).__name__, str(e)[:500]))
            raise
    raise Trouble("No version of Hoghm in %s can start; see keeper/log.jsonl there." % h)


def call(command):
    """Another program in our place, with our input and output, and on Windows without a window of its own."""
    hidden = 0
    if WIN:
        import ctypes
        hidden = 0 if ctypes.windll.kernel32.GetConsoleWindow() else 0x08000000
    return subprocess.call(command, creationflags=hidden)


def same(a, b):
    with contextlib.suppress(OSError):
        return os.path.samefile(a, b)
    return str(a) == str(b)


# ---------------------------------------------------------------- a new version
def number(words):
    """0.4.0 -> (0, 4, 0), to compare versions."""
    m = re.match(r"\d+(\.\d+)*", str(words))
    return tuple(map(int, m[0].split("."))) if m else (0,)


def build_of(folder):
    """The name of a version's folder, from the file that the packing wrote."""
    b = (folder / "BUILD").read_text(encoding="utf-8").strip() if (folder / "BUILD").is_file() else ""
    if not re.fullmatch(r"[A-Za-z0-9][\w.\-]*", b):
        raise Trouble("%s is not a packed Hoghm." % folder)
    return b


def put_in(source, to):
    """Copy a folder to its place: whole or not at all."""
    if to.is_dir():
        return to
    to.parent.mkdir(parents=True, exist_ok=True)
    part = to.with_name(".part-" + uuid.uuid4().hex[:8])
    try:
        shutil.copytree(source, part, ignore=shutil.ignore_patterns("__pycache__"))

        def move():
            if not to.is_dir():
                os.replace(part, to)
        again_and_again(move, OSError)
    finally:
        shutil.rmtree(part, ignore_errors=True)
    return to


def settle(h, d):
    """What lies beside the versions and names the one that counts: the page for Hoghm's agent. The launchers never change; they lead to the keeper."""
    page = next((f for x in ("guide", "library") if (f := h / d["app"] / x / "agents" / "hoghm.md").is_file()), h / "-")  # library: up to 0.4
    with contextlib.suppress(OSError):
        text(h / "AGENTS.md", GUIDE.format(app=(h / d["app"]).as_posix(), home=h.as_posix(), command=(h / "bin" / ("hoghm.cmd" if WIN else "hoghm")).as_posix()) + page.read_text(encoding="utf-8"))


def launchers(h, python):
    """The few files that others name. They lead to the keeper, and it chooses the version. Its own Python stays the one that it began with."""
    keeper = h / "keeper" / "keeper.py"
    f = h / "keeper" / "python.txt"
    if not f.is_file() or not (h / f.read_text(encoding="utf-8").strip()).exists():
        text(f, str(python) + "\n")
    python = h / f.read_text(encoding="utf-8").strip()
    start = '"%s" -X utf8 -B "%s" run' % (python, keeper)
    for name, more in (("hoghm", ""), ("codex-shared", " _codex")):
        if WIN:  # one line: cmd reads a batch file again after each command, and by then it may be another file
            text(h / "bin" / (name + ".cmd"), '@set "HOGHM_HOME=%s" & %s%s %%* & exit /b\n' % (str(h).replace("%", "%%"), start.replace("%", "%%"), more))
        else:
            text(h / "bin" / name, "#!/bin/sh\npython=%s\n[ -x \"$python\" ] || python=python3  # an update of Python can change its place\nHOGHM_HOME=%s exec \"$python\" -X utf8 -B %s run%s \"$@\"\n"
                 % (*[shlex.quote(str(x)) for x in (python, h, keeper)], more))
            (h / "bin" / name).chmod(0o755)
    text(h / "bin" / "hoghm-air.py", '"""Air starts this for its agent "Hoghm". The keeper chooses the version."""\nimport os, runpy, sys\nfrom pathlib import Path\n\n'
         'home = Path(__file__).resolve().parent.parent\nos.environ["HOGHM_HOME"] = str(home)\nsys.argv = [str(home / "keeper" / "keeper.py"), "run", "_air-chat"]\nrunpy.run_path(sys.argv[0], run_name="__main__")\n')


def move_in(h, source):
    """Put the keeper itself into the home, when there is none yet."""
    f = h / "keeper" / "keeper.py"
    if not f.is_file():
        text(f, Path(source).read_text(encoding="utf-8"))
    return f


def renew(h, source):
    """The user's own command: another keeper. It must pass its own test first; the old one stays beside it."""
    source, f = Path(source).resolve(), h / "keeper" / "keeper.py"
    r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(source), "selftest"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, **QUIET)
    if r.returncode:
        raise Trouble("The new keeper fails its own test, so the old one stays:\n%s" % (r.stdout + r.stderr)[-1500:])
    if f.is_file():
        text(f.with_name("keeper.before.py"), f.read_text(encoding="utf-8"))
    text(f, source.read_text(encoding="utf-8"))
    note(h, "keeper renewed")


def clean_env(**more):
    """For everything that is tried: nothing of the Hoghm that is working now."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HOGHM_", "AIR_")) and k not in ("LD_LIBRARY_PATH", "FONTCONFIG_FILE", "PYTHONPATH", "PYTHONHOME")}
    return dict(env, PYTHONDONTWRITEBYTECODE="1", **more)


SMALL = {"name": "trial", "title": "The trial of a new version", "parallel": 2, "agents": {}, "steps": [
    {"step": "one", "title": "One", "run": ["{python}", "-c", "print(1)"]},
    {"step": "two", "title": "Two", "run": ["{python}", "-c", "print(2)"]},
    {"step": "both", "title": "Both", "after": ["one", "two"], "run": ["{python}", "-c", "import sys; print('red'); sys.exit(1)"], "says": ["green", "red"]},
    {"step": "never", "title": "Only if green", "after": ["both"], "when": "both is green", "run": ["{python}", "-c", "raise SystemExit(5)"]},
    {"step": "ok", "title": "A question", "after": ["both"], "ask": "Go on?"},
    {"step": "end", "title": "The end", "after": ["ok"], "run": ["{python}", "-c", "print('end')"]}]}


def health(h, new, old=None, projects=(), seconds=80):
    """What a version must do before it counts. The keeper asks and judges, the version only answers. Returns the first thing that is wrong, or None.
    It starts; shows its Library; does a small workflow with a question in the middle (stop, answer, go on); the old version can read that run, so going back loses nothing; the new one can read the runs that are there."""
    until = time.time() + seconds
    with tempfile.TemporaryDirectory(prefix="hoghm-trial-", ignore_cleanup_errors=True) as tmp:
        p = Path(tmp).resolve() / "project"
        p.mkdir()

        def ask(v, *args, home=Path(tmp) / "home"):
            r = subprocess.run([str(h / v["python"]), "-X", "utf8", "-B", str(h / v["app"] / "hoghm.py"), *map(str, args)], cwd=p, env=clean_env(HOGHM_HOME=str(home), HOGHM_NO_HELPERS="1"), stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(1, until - time.time()), **QUIET)
            if r.returncode:
                raise Trouble("'%s' ended with %d: %s" % (args[0], r.returncode, (r.stderr or r.stdout).strip()[-400:]))
            return r.stdout

        def states(v, project, home):
            return {x["run"]: x["status"] for x in json.loads(ask(v, "runs", "--project", project, "--json", home=home))}
        try:
            if not ask(new, "guide", "--project", p).strip() or not json.loads(ask(new, "library", "--json", "--project", p)):
                return "it shows no Library"
            (p / "short.json").write_text(json.dumps(SMALL), encoding="utf-8")
            plan = ask(new, "make", p / "short.json").splitlines()[0]
            rd = p / ".hoghm" / "trial-run"
            ask(new, "run", plan, "--project", p, "--run-dir", rd, "--no-wait")
            now = json.loads(ask(new, "where", rd, "--json"))
            if now["status"] != "WAITING_FOR_MAIN" or [x["state"] for x in now["steps"] if x["step"] in ("one", "two", "both", "never", "end")] != ["DONE", "DONE", "DONE", "SKIPPED", "WAITING"]:
                return "a small workflow does not come to its question: %s" % now["status"]
            ask(new, "answer", rd, "ok", "--action", "RESUME", "--words", "yes", "--message-id", "trial")
            ask(new, "resume", rd, "--no-wait")
            if states(new, p, Path(tmp) / "home").get("trial-run") != "DONE":
                return "a small workflow does not come to its end"
            if old:
                with contextlib.suppress(Trouble, ValueError, KeyError, OSError):  # an old version that can't answer at all is no measure
                    seen = states(old, p, Path(tmp) / "home").get("trial-run")
                    if seen != "DONE":
                        return "the version before can't read its runs (it says %s), so there would be no way back" % seen
            for project in [x for x in map(Path, projects) if (x / ".hoghm").is_dir()][:3]:
                bad = [x for x, s in states(new, project, h).items() if s == "DAMAGED"]
                if bad and old:
                    with contextlib.suppress(Trouble, ValueError, KeyError, OSError):
                        before = states(old, project, h)
                        bad = [x for x in bad if before.get(x) != "DAMAGED"]
                if bad and old:
                    return "it can't read runs that the version before can read: %s" % ", ".join(bad[:3])
        except subprocess.TimeoutExpired as e:
            return "it gave no answer in time: %s" % " ".join(map(str, e.cmd[5:7]))
        except (Trouble, ValueError, KeyError, IndexError, OSError) as e:
            return "%s" % e if isinstance(e, Trouble) else "its answer can't be read: %r" % e


def put(h, source, python=None, sha256=None, projects=(), trial=None, force=False):
    """A version comes into the home: a folder, or the plugin's ZIP. It counts only when it is newer and has passed the questions of health().
    trial: so many minutes it is only on trial after that, until somebody calls healthy(). Returns what counts now, and a note when that isn't the new one."""
    with contextlib.ExitStack() as after:
        source = Path(source).resolve()
        if source.is_file():
            if sha256 and hashlib.sha256(source.read_bytes()).hexdigest() != sha256:
                raise Trouble("This ZIP is not the one that was tested: %s" % source)
            t = tempfile.TemporaryDirectory(prefix="hoghm-zip-", ignore_cleanup_errors=True)
            after.callback(t.cleanup)
            d = t.name
            with zipfile.ZipFile(source) as z:
                z.extractall(d)
            source = Path(d) / "hoghm-idea" / "app"
            python = python or (source.parent / "python" if WIN and (source.parent / "python" / "python.exe").is_file() else None)
        (h / "app").mkdir(parents=True, exist_ok=True)
        version, name, now = (source / "VERSION").read_text(encoding="utf-8").strip(), build_of(source), load(h)
        if now.get("format", FORMAT) > FORMAT:
            raise Trouble("The Hoghm home %s belongs to a newer Hoghm (%s). Update this one, or choose another home." % (h, now.get("version")))
        now = pick(h) if now else now  # a trial may be over by now
        if now and there(h, now) and build(now) != name and not force:
            no = (now.get("refused") or {}).get(name)
            if no:
                return told(h, now, "Hoghm %s is not used, because %s (%s). To try it again: hoghm home use %s" % (version, no["why"], no["at"][:10], name))
            if number(now["version"]) > number(version):
                return told(h, now, "The home has the newer Hoghm %s, so %s was not put in." % (now["version"], version))
        app = put_in(source, h / "app" / name)
        with contextlib.suppress(OSError):
            os.utime(app)
        if python:
            python = put_in(Path(python), h / "python" / build_of(Path(python)))
            python = "python/%s/%s" % (python.name, "python.exe" if WIN else "bin/python3")
        else:
            python = now.get("python") if there(h, now) else sys.executable
    launchers(h, python)
    return switch(h, {"version": version, "app": "app/" + name, "python": python}, now, projects, trial)


def switch(h, new, now, projects=(), trial=None, by_hand=False):
    """From `now` to `new`, after the questions. They are asked without the lock: they take seconds, and other programs go on meanwhile."""
    first, again = not there(h, now), bool(now) and build(now) == build(new)
    wrong = None if again else health(h, new, None if first else now, projects)
    note(h, "asked", build=build(new), wrong=wrong)
    with alone(h):
        d = load(h)
        if d and build(d) != build(now or d) and there(h, d) and not by_hand and number(d["version"]) >= number(new["version"]):
            return told(h, d, None if build(d) == build(new) else "Another version came in at the same moment: Hoghm %s." % d["version"])
        refused = dict((d or {}).get("refused") or {})
        if wrong and not first:
            refused[build(new)] = {"at": stamp(), "why": wrong[:500]}
            save(h, dict(d, refused=refused))
            return told(h, d, "Hoghm %s did not pass its trial, so %s still counts: %s" % (new["version"], d["version"], wrong))
        refused.pop(build(new), None)
        if by_hand and not first:
            refused[build(now)] = {"at": stamp(), "why": "you went to another version"}
        state = {"format": FORMAT, **new, "since": d.get("since", stamp()) if again else stamp(), "before": d.get("before") if again else only(now) if not first else None,
                 "trial": {"until": time.time() + trial * 60, "fails": 0} if trial else d.get("trial") if again else None, "refused": refused}
        if {k: d.get(k) for k in state} != state:
            save(h, state)
        settle(h, state)
        clean(h, state)
    if not again:
        note(h, "on trial" if trial else "counts", build=build(new), before=build(now) if not first else None)
    return told(h, state, "There was no other version, so %s counts although a check went wrong: %s" % (new["version"], wrong) if wrong else None)


def use(h, what, projects=()):
    """The user's own choice: another version that is still in the home."""
    now = pick(h)
    if what == "before" and not now.get("before"):
        raise Trouble("There is no version before %s in this home." % now["version"])
    name = build(now["before"]) if what == "before" else what
    found = sorted((d for d in (h / "app").glob("[!.]*") if (d / "VERSION").is_file() and name in (d.name, (d / "VERSION").read_text(encoding="utf-8").strip())), key=lambda d: d.stat().st_mtime)
    if not found:
        raise Trouble("'%s' is not in this home. There are: %s" % (what, ", ".join(sorted(d.name for d in (h / "app").glob("[!.]*")))))
    if found[-1].name == build(now):
        return told(h, now, "It counts already.")
    v = now["before"] if now.get("before") and build(now["before"]) == found[-1].name else {"version": (found[-1] / "VERSION").read_text(encoding="utf-8").strip(), "app": "app/" + found[-1].name, "python": now["python"]}
    return switch(h, {k: v[k] for k in ("version", "app", "python")}, now, projects, by_hand=True)


def told(h, d, words=None):
    return {"home": str(h), "version": d["version"], "app": str(h / d["app"]), "python": str(h / d["python"]), "note": words, "before": (d.get("before") or {}).get("version"), "onTrial": bool(d.get("trial"))}


def clean(h, now):
    """Old versions go; the newest few stay, and all that somebody names. A run that still works with an old one holds its files open on Windows; there the folder stays for the next time."""
    words = ""
    with contextlib.suppress(OSError):
        words = (Path.home() / ".jetbrains" / "acp.json").read_text(encoding="utf-8-sig").replace("\\\\", "/").replace("\\", "/")
    keep = [now["app"], now["python"], *((now["before"]["app"], now["before"]["python"]) if now.get("before") else ())]
    with contextlib.suppress(OSError):
        keep.append((h / "keeper" / "python.txt").read_text(encoding="utf-8").strip())
    for kind in ("app", "python"):
        found = [d for d in (h / kind).glob("[!.]*") if d.is_dir() and not any((str(k).replace("\\", "/") + "/").startswith("%s/%s/" % (kind, d.name)) for k in keep)]
        for d in sorted(found, key=lambda d: d.stat().st_mtime, reverse=True)[KEEP:]:
            if "/%s/%s/" % (kind, d.name) in words or time.time() - d.stat().st_mtime < 30 * 86400:  # Air's list names it, or a long run may still use it
                continue
            with contextlib.suppress(OSError):
                os.replace(d, d.with_name(".old-" + uuid.uuid4().hex[:8]))
        for d in (h / kind).glob(".old-*"):
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- the outer loop
class Loop:
    """One round: the workflow that makes a new version (agents, tests, the user's choice and OK; it runs with the version that counts) -> take over its result -> trial -> it counts, or back -> look back.
    Every finished part is one line in log.jsonl; after a crash or a restart of the machine the finished parts are not done again. No agent works here, and nothing here is judged by the new version.
    loop.json: {"project": FOLDER, "inner": [COMMAND], "innerMinutes": 600, "offer": FILE, "healthy": [{"name", "command", "minutes"}], "assess": [COMMAND], "protected": [PATH], "mayAdd": REGULAR EXPRESSION for new files among the protected ones (without it: none), "rounds": 10}
    The inner command ends with 0 (it is over; then the offer counts, if there is one) or 3 (it waits for the user); "COMMAND answered" ends with 0 when the user has answered. All commands get the folder .release/round.json of the project."""

    def __init__(self, h, name):
        self.h, self.name, self.dir = h, name, h / "keeper" / "loops" / name
        self.conf = read(self.dir / "loop.json")
        if not self.conf:
            raise Trouble("There is no outer loop '%s' (%s)." % (name, self.dir / "loop.json"))
        self.project = Path(self.conf["project"])
        self.done = {x["key"]: x["result"] for x in lines(self.dir / "log.jsonl") if x.get("event") == "done"}

    def say(self, event, **more):
        add_line(self.dir / "log.jsonl", {"at": stamp(), "event": event, **more})

    def once(self, key, f):
        if key not in self.done:
            result = f()
            self.say("done", key=key, result=result)
            self.done[key] = result
        return self.done[key]

    def pause(self, seconds=2):
        if (self.dir / "stop").exists():
            raise Stop()
        time.sleep(seconds)

    def job(self, key, command, minutes):
        """Start a command and wait for it. It doesn't depend on this program: when this one is killed, the job goes on, and its result is found later. If the job itself was lost (the machine was switched off), it starts again."""
        def work():
            base, began = self.dir / "jobs" / key.replace("/", "-"), time.time()
            for attempt in range(5):
                if not held(base.with_suffix(".lock")) and not read(base.with_suffix(".json")):
                    if attempt or base.with_suffix(".lock").exists():
                        self.say("job lost", key=key)
                    how = {"creationflags": 0x08000000 | 0x00000200} if WIN else {"start_new_session": True}  # no window, its own group
                    base.parent.mkdir(parents=True, exist_ok=True)
                    with open(base.with_suffix(".err"), "ab") as err:
                        subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve()), "_job", str(base), str(minutes), str(self.project), *map(str, command)], stdin=subprocess.DEVNULL, stdout=err, stderr=err, env=clean_env(), **how)
                    until = time.time() + 30
                    while time.time() < until and not held(base.with_suffix(".lock")) and not read(base.with_suffix(".json")):
                        self.pause(0.1)
                while held(base.with_suffix(".lock")):
                    self.pause()
                result = read(base.with_suffix(".json"))
                if result:
                    return {"code": result["code"], "seconds": result["seconds"], "output": str(base.with_suffix(".txt"))}
            return {"code": -1, "seconds": round(time.time() - began), "output": str(base.with_suffix(".txt")), "lost": True}
        return self.once(key, work)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.project), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True, **QUIET).stdout

    def offered(self, begin, inner):
        """What has the workflow made? Looked at from outside: the same ZIP, with the user's words, made from what is in Git, and the tests that judge it were not bent."""
        if inner["code"]:
            return {"no": "the workflow did not come to its end (exit code %s, see %s)" % (inner["code"], inner["output"])}
        o = read(self.project / self.conf["offer"])
        if o.get("round") != begin["id"]:
            return {"no": "the workflow ended without a new version"}
        if not str(o.get("words") or "").strip():
            return {"no": "the user's OK is missing"}
        z = Path(o["zip"])
        if not z.is_file() or hashlib.sha256(z.read_bytes()).hexdigest() != o["sha256"]:
            return {"no": "the ZIP is not the one that was tested"}
        changed = [x.split("\t", 1) for x in self.git("diff", "--name-status", "--no-renames", begin["base"], o["commit"], "--", *self.conf.get("protected") or []).splitlines()] if self.conf.get("protected") else []
        bent = [name for how, name in changed if how != "A" or not self.conf.get("mayAdd") or not re.fullmatch(self.conf["mayAdd"], name)]
        if bent:
            return {"no": "files that judge the work were changed: %s" % ", ".join(bent[:5])}
        with zipfile.ZipFile(z) as f:
            for x in f.namelist():
                name = x.partition("hoghm-idea/app/")[2]
                if name and not x.endswith("/") and name != "BUILD":
                    r = subprocess.run(["git", "-C", str(self.project), "show", "%s:%s" % (o["commit"], name)], capture_output=True, **QUIET)
                    if r.returncode or r.stdout != f.read(x):
                        return {"no": "the ZIP has another %s than Git" % name}
        return {k: o[k] for k in ("zip", "sha256", "version", "commit", "words")}

    def one_round(self, n):
        k = "round-%d/" % n
        if k + "end" in self.done:
            return self.done[k + "result"]
        begin = self.once(k + "begin", lambda: {"round": n, "id": uuid.uuid4().hex[:12], "at": stamp(), "base": self.git("rev-parse", "HEAD").strip(), "counts": told(self.h, pick(self.h))})
        text(self.project / ".release" / "round.json", json.dumps(dict(begin, home=str(self.h)), indent=1, ensure_ascii=False))
        turn = 0
        while True:
            inner = self.job(k + "inner-%d" % turn, self.conf["inner"], self.conf.get("innerMinutes", 600))
            if inner["code"] != WAITS:
                break

            def wait():
                said = Path(inner["output"]).read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:]
                self.say("waits for the user", round=n, text=(said or [""])[0][:500])  # the last line of the job says for what
                while subprocess.run([*map(str, self.conf["inner"]), "answered"], cwd=self.project, env=clean_env(), stdin=subprocess.DEVNULL, capture_output=True, **QUIET).returncode:
                    self.pause(self.conf.get("look", 10))
                return {"at": stamp()}
            self.once(k + "answer-%d" % turn, wait)
            turn += 1
        def look():
            try:
                return self.offered(begin, inner)
            except (subprocess.CalledProcessError, OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as e:
                return {"no": "its result can't be read: %r" % e}
        o = self.once(k + "offer", look)
        if "no" in o:
            result = {"new": None, "counts": begin["counts"]["version"], "why": o["no"]}
        else:
            checks = self.conf.get("healthy") or []
            trial = sum(c.get("minutes", 10) for c in checks) + 10

            def change():
                try:
                    return put(self.h, o["zip"], sha256=o["sha256"], projects=[self.project], trial=trial)
                except (Trouble, OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
                    return told(self.h, pick(self.h), "it could not be put in: %s" % e)
            now = self.once(k + "switch", change)
            wrong = None if now["version"] == o["version"] else now["note"] or "another version counts"
            for i, c in enumerate(checks):
                if not wrong:
                    r = self.job(k + "healthy-%d" % i, c["command"], c.get("minutes", 10))
                    if r["code"]:
                        wrong = "%s: no (exit code %s, see %s)" % (c["name"], r["code"], r["output"])
            name = Path(now["app"]).name
            if not wrong and not self.once(k + "counts", lambda: healthy(self.h, name) or build(load(self.h)) == name and not load(self.h).get("trial")):
                wrong = "its time on trial was over"
            if wrong and now["version"] == o["version"]:
                self.once(k + "back", lambda: told(self.h, back(self.h, wrong, name) or pick(self.h)))
            result = {"new": o["version"], "counts": pick(self.h)["version"], "why": wrong}
        result = self.once(k + "result", lambda: dict(result, at=stamp()))
        text(self.project / ".release" / "result.json", json.dumps({**begin, **result}, indent=1, ensure_ascii=False))
        if self.conf.get("assess"):
            self.job(k + "assess", [*self.conf["assess"], str(self.dir / "log.jsonl")], 10)
        self.once(k + "end", lambda: {})
        return result

    def start(self):
        if not self.conf.get("protected"):
            raise Trouble("loop.json doesn't name the files that judge the work (\"protected\"). Without them the work could change its own judge.")
        mine = hold(self.dir / "running.lock", 3)
        if not mine:
            raise Trouble("This outer loop is running already.")
        (self.dir / "stop").unlink(missing_ok=True)
        self.say("started", pid=os.getpid())
        empty = 0
        try:
            for n in range(1, self.conf.get("rounds", 10) + 1):
                result = self.one_round(n)
                empty = 0 if result["new"] else empty + 1
                print("Round %d: %s" % (n, "Hoghm %s counts now" % result["new"] if result["new"] and not result["why"] else "Hoghm %s still counts: %s" % (result["counts"], result["why"])), flush=True)
                if empty == 2:
                    self.say("over", why="two rounds without a new version")
                    print("Two rounds in a row without a new version: the loop stops.")
                    return 0
            self.say("over", why="all rounds are done")
            return 0
        except Stop:
            self.say("stopped")
            print("Stopped. What was started goes on; 'loop start' continues here.")
            return 0
        finally:
            mine.close()

    def where(self):
        """One sentence for the user, from the log alone."""
        log = lines(self.dir / "log.jsonl")
        keys = [x["key"] for x in log if x["event"] == "done"]
        n = 1 + len([k for k in keys if k.endswith("/end")])
        running = sorted(f.stem for f in (self.dir / "jobs").glob("*.lock") if held(f))
        last = log[-1] if log else {}
        words = "it waits for your answer. " + last.get("text", "") if last.get("event") == "waits for the user" else "at work: %s" % ", ".join(running) if running else "done so far: %s" % (", ".join(k.split("/")[1] for k in keys if k.startswith("round-%d/" % n)) or "nothing")
        return {"loop": self.name, "alive": held(self.dir / "running.lock"), "round": n, "now": words if last.get("event") != "over" else "over: " + last["why"], "results": [x["result"] for x in log if x["event"] == "done" and x["key"].endswith("/result")]}


def a_job(base, minutes, cwd, command):
    """The wrapper of one job: it lives in its own group, holds a lock as long as it lives, and writes the result down."""
    base = Path(base)
    mine = hold(base.with_suffix(".lock"), 3)
    if not mine or read(base.with_suffix(".json")):
        return 0
    began = time.time()
    with open(base.with_suffix(".txt"), "ab") as out:
        try:
            p = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
            try:
                code = p.wait(float(minutes) * 60)
            except subprocess.TimeoutExpired:
                out.write(b"\nThe time was over.\n")
                code = 124
                if WIN:
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, **QUIET)
                else:  # this wrapper leads the group, so it goes last
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    os.killpg(0, signal.SIGTERM)
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        p.wait(20)
                    p.kill()
        except OSError as e:
            out.write(("The command can't start: %s\n" % e).encode("utf-8"))
            code = 127
    text(base.with_suffix(".json"), json.dumps({"code": code, "seconds": round(time.time() - began)}))
    mine.close()
    return 0


# ---------------------------------------------------------------- its own test, and the command
def selftest():
    """Two toy versions: the good one works, the broken one comes and goes. Small on purpose: it must run on any PC in seconds."""
    with tempfile.TemporaryDirectory(prefix="hoghm-keeper-", ignore_cleanup_errors=True) as tmp:
        h = Path(tmp) / "home"
        for version, code in (("1.0", "def main(argv): print('one', *argv); return 0"), ("2.0", "def main(argv): print('two', *argv); return 0"), ("3.0", "import not_there")):
            app = h / "app" / ("app-" + version)
            (app / "guide" / "agents").mkdir(parents=True)
            for name, words in (("hoghm.py", code + "\n"), ("VERSION", version), ("BUILD", "app-" + version), ("guide/agents/hoghm.md", "words")):
                (app / name).write_text(words)
        v = lambda n: {"version": n, "app": "app/app-" + n, "python": sys.executable}
        me = lambda *a: subprocess.run([sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve()), "--home", str(h), *a], capture_output=True, text=True, encoding="utf-8", **QUIET).stdout.strip()
        save(h, {"format": FORMAT, **v("2.0"), "before": v("1.0"), "trial": None})
        tests = [(me("run", "x"), "two x")]
        save(h, {"format": FORMAT, **v("3.0"), "before": v("2.0"), "trial": {"until": time.time() + 60, "fails": 0}})
        tests += [(me("run", "y"), "two y"), (load(h)["version"], "2.0"), (list(load(h)["refused"]), ["app-3.0"])]
        save(h, {"format": FORMAT, **v("2.0"), "before": v("1.0"), "trial": {"until": time.time() - 1, "fails": 0}})
        tests += [(me("run"), "one"), (load(h)["version"], "1.0")]
        (h / "home.json").write_text("{ broken")
        tests += [(me("run"), "two")]  # home.json.before: the state before the last change, and its trial is over
        for got, wanted in tests[:-1]:
            if got != wanted:
                print("WRONG: %r, not %r" % (got, wanted))
                return 1
        if tests[-1][0] not in ("one", "two"):
            print("WRONG: a damaged home.json stops everything: %r" % tests[-1][0])
            return 1
    print("The keeper is fine: %d of %d." % (len(tests), len(tests)))
    return 0


def main(argv):
    for s in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            s.reconfigure(encoding="utf-8", errors="replace")
    h = os.environ.get("HOGHM_HOME") or (HERE.parent if HERE.name == "keeper" else Path.home() / ".hoghm")
    if argv[:1] == ["--home"]:
        h, argv = argv[1], argv[2:]
    h, what, rest = Path(h).expanduser().absolute(), (argv or ["state"])[0], argv[1:]
    if what == "run":
        return run(h, rest)
    if what == "_job":
        return a_job(rest[0], rest[1], rest[2], rest[3:])
    if what == "selftest":
        return selftest()
    opts, words = {"project": []}, []
    while rest:
        x = rest.pop(0)
        if x in ("--json", "--again"):
            opts[x[2:]] = True
        elif x in ("--python", "--sha256", "--trial", "--project"):
            opts[x[2:]] = opts["project"] + [rest.pop(0)] if x == "--project" else rest.pop(0)
        else:
            words.append(x)
    if what == "put":
        d = put(h, words[0], opts.get("python"), opts.get("sha256"), opts["project"], float(opts["trial"]) if opts.get("trial") else None, opts.get("again", False))
    elif what == "use":
        d = use(h, words[0], opts["project"])
    elif what == "healthy":
        return 0 if healthy(h, words[0] if words else None) else 1
    elif what == "back":
        d = back(h, " ".join(words) or "you wanted it", by_hand=True)
        if not d:
            raise Trouble("There is no version to go back to.")
        d = told(h, d)
    elif what == "renew":
        renew(h, words[0])
        return 0
    elif what == "state":
        d = told(h, pick(h))
    elif what == "loop" and words[:1] == ["start"]:
        return Loop(h, words[1]).start()
    elif what == "loop" and words[:1] == ["stop"]:
        text(Loop(h, words[1]).dir / "stop", "stop\n")
        return 0
    elif what == "loop" and words[:1] == ["where"]:
        d = Loop(h, words[1]).where()
        print(json.dumps(d, ensure_ascii=False, indent=1) if opts.get("json") else "%s, round %d: %s%s" % (d["loop"], d["round"], d["now"], "" if d["alive"] or d["now"].startswith("over") else " (the loop itself is not running; 'loop start' continues)"))
        return 0
    else:
        raise Trouble("keeper.py [--home FOLDER] run ... | put SOURCE | use before|VERSION | back | healthy | state | renew FILE | selftest | loop start|stop|where NAME")
    print(json.dumps(d, ensure_ascii=False) if opts.get("json") else "Hoghm %s in %s%s%s" % (d["version"], d["home"], " (on trial)" if d["onTrial"] else "", "\n" + d["note"] if d["note"] else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Trouble as e:
        print(e, file=sys.stderr)
        sys.exit(2)
