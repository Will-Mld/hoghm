"""The chain for the ticket sale: python ship/ship.py STEP. One step = one command; green = exit code 0, else the last line says red.

Three rules: 1. after a repair everything starts again from the build; 2. what was tested is what goes out (every build has a number,
the sum of all its program files, and each step looks at it); 3. what has an effect outside (push, deploy) first looks whether it is there already.
The servers run as services of the user (systemd), so they stay when a step ends.
"""
import contextlib, fcntl, hashlib, json, os, pathlib, re, shutil, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
conf = json.loads((ROOT / ".ship" / "place.json").read_text())  # java, mvn, m2, uat: where things are on this machine
MOD, SRC = "modules/ticket-sale", ROOT / "modules/ticket-sale"
STATE, DIST = ROOT / ".ship", ROOT / ".ship" / "dist"
UAT = pathlib.Path(conf["uat"])
JAVA = conf["java"] + "/bin/java"
LOCAL_PORT, UAT_PORT, SERVERS, SHOPS, THREADS = 48500, 48600, 3, 4, 8
DISK = True  # the local servers keep their data on disk, like UAT: in memory they did not show a crash that UAT had every time
EVENTS = {"concert": 600, "football": 900, "theatre": 300}
OPENS = """java.base/jdk.internal.access java.base/jdk.internal.misc java.base/sun.nio.ch java.base/sun.util.calendar java.management/com.sun.jmx.mbeanserver
jdk.internal.jvmstat/sun.jvmstat.monitor java.base/sun.reflect.generics.reflectiveObjects jdk.management/com.sun.management.internal java.base/java.io java.base/java.nio
java.base/java.net java.base/java.util java.base/java.util.concurrent java.base/java.util.concurrent.locks java.base/java.util.concurrent.atomic java.base/java.lang
java.base/java.lang.invoke java.base/java.math java.sql/java.sql java.base/java.lang.reflect java.base/java.time java.base/java.text java.management/sun.management""".split()
FLAGS = ["--add-opens=%s=ALL-UNNAMED" % o for o in OPENS] + ["-XX:ActiveProcessorCount=2", "-Xmx512m", "-DIGNITE_UPDATE_NOTIFIER=false", "-DIGNITE_QUIET=true", "-DIGNITE_NO_ASCII=true"]
os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())


class Red(Exception):
    """The step worked, and its answer is no."""


def out(cmd, **kw):
    p = subprocess.run([str(c) for c in cmd], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **kw)
    return p.returncode, p.stdout


def must(cmd, **kw):
    code, text = out(cmd, **kw)
    if code:
        raise SystemExit("%s ended with %s:\n%s" % (" ".join(map(str, cmd))[:200], code, text[-1500:]))
    return text


def git(*a, **kw):
    return must(["git", *a], **kw).strip()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


# ---------------------------------------------------------------- the number of a build
def number_of(lib):
    h = hashlib.sha256()
    for f in sorted(lib.glob("*.jar")):
        h.update(f.name.encode() + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()[:12]


def tree():
    """The content of the module as Git would keep it, without touching the user's index."""
    env = dict(os.environ, GIT_INDEX_FILE=str(STATE / "index"))
    git("read-tree", "HEAD", env=env)
    git("add", "-A", MOD, env=env)
    return git("write-tree", env=env)


def build_now():
    """Rule 2: the build of this round, and nothing has changed since."""
    b = read(STATE / "build.json")
    if not b:
        raise SystemExit("There is no build.")
    if number_of(DIST) != b["number"]:
        raise Red("the program files are not those of build %s" % b["number"])
    return b


def keep(step, good, text):
    """What a test said belongs to the number of the build."""
    f = STATE / "results.json"
    r = read(f, {})
    r.setdefault(read(STATE / "build.json")["number"], {})[step] = {"good": good, "text": text}
    write(f, r)


# ---------------------------------------------------------------- servers as services
def units(where):
    return ["hoghm-uc7-%s-%d" % (where, i + 1) for i in range(SERVERS)]


def alive(unit):
    return out(["systemctl", "--user", "is-active", unit])[1].strip() == "active"


def server_start(where, i, lib, number, port, work, disk):
    unit, log = units(where)[i], work / ("server-%d.log" % (i + 1))
    work.mkdir(parents=True, exist_ok=True)
    out(["systemctl", "--user", "reset-failed", unit])
    must(["systemd-run", "--user", "--unit", unit, "--collect", "-q", "-p", "MemoryMax=1500M", "-p", "StandardOutput=append:%s" % log, "-p", "StandardError=append:%s" % log,
          "-p", "WorkingDirectory=%s" % work, JAVA, *FLAGS, "-Dticketsale.build=" + number, "-cp", str(lib) + "/*", "org.apache.ignite.ticketsale.SaleServer",
          "server-%d" % (i + 1), port, work / "data", "disk" if disk else "memory", SERVERS])


def servers_start(where, lib, number, port, work, disk):
    logs = [work / ("server-%d.log" % (i + 1)) for i in range(SERVERS)]
    was = [f.stat().st_size if f.exists() else 0 for f in logs]
    for i in range(SERVERS):
        server_start(where, i, lib, number, port, work, disk)
    until, lines = time.time() + 90, []
    while time.time() < until:
        lines = [next((x for x in f.read_bytes()[n:].decode(errors="replace").splitlines() if x.startswith("READY")), None) if f.exists() else None for f, n in zip(logs, was)]
        if all(lines):
            break
        if not all(alive(u) for u in units(where)):
            time.sleep(1)
            break
        time.sleep(0.2)
    if not all(lines):
        raise Red("the servers did not start:\n" + "\n".join("server %d: ...%s" % (i + 1, f.read_bytes()[n:].decode(errors="replace")[-900:] if f.exists() else "no log") for i, (f, n) in enumerate(zip(logs, was))))
    if any(x.count("=" + number) != SERVERS for x in lines):
        raise Red("not all servers run build %s" % number)


def servers_stop(where):
    for u in units(where):
        if alive(u):
            out(["systemctl", "--user", "stop", u])
    for _ in range(100):
        if not any(alive(u) for u in units(where)):
            return
        time.sleep(0.2)
    raise SystemExit("the servers of %s don't stop" % where)


# ---------------------------------------------------------------- the race
def race_cmd(lib, what, port, folder, *more):
    return [JAVA, *FLAGS, "-cp", "%s/*:%s" % (lib, STATE / "race-classes"), "org.apache.ignite.ticketsale.race.Race", what, str(port), str(folder), *map(str, more)]


def race(lib, port, folder, events, orders, kill=None):
    """Four shops buy the same events at the same time; with kill, one server is ended hard after a third of the orders."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    stamp = "%x" % (time.time_ns() // 1000000)  # order numbers are never used twice
    must(race_cmd(lib, "open", port, folder, *["%s=%d" % e for e in events.items() if e[0] not in KEPT]))
    logs, ps = [], []
    try:
        for s in range(SHOPS):
            logs.append(open(folder / ("shop%d.log" % (s + 1)), "wb"))
            ps.append(subprocess.Popen(race_cmd(lib, "shop", port, folder, "%s-shop%d" % (stamp, s + 1), THREADS, orders, *events), stdout=logs[-1], stderr=subprocess.STDOUT))
        wait(lambda: all((folder / ("%s-shop%d.ready" % (stamp, s + 1))).exists() for s in range(SHOPS)), 60, "the shops did not start", ps)
        (folder / "go").write_text("")
        begin, total, at = time.time(), SHOPS * THREADS * orders, None
        sent = lambda: sum(f.read_bytes().count(b"\n") for f in folder.glob("*.answers"))
        if kill:
            wait(lambda: sent() >= total / 3, 120, "a third of the orders took too long", ps)
            at = sent()
            must(["systemctl", "--user", "kill", "-s", "KILL", kill])
        others, until = [u for u in units("uat" if port == UAT_PORT else "local") if u != kill], time.time() + 150
        while any(p.poll() is None for p in ps) and time.time() < until:
            time.sleep(0.5)
            if not all(alive(u) for u in others):  # a server that nobody has killed is gone: the shops get 15 seconds more
                until = min(until, time.time() + 15)
        took, open_still = time.time() - begin, sum(p.poll() is None for p in ps)
    finally:
        for p in ps:
            if p.poll() is None:
                p.kill()
        for f in logs:
            f.close()
    head = "%d shops with %d threads each, %d orders in %.1f s%s" % (SHOPS, THREADS, total, took, ", %s killed after %d orders" % (kill, at) if kill else "")
    dead = [why_dead(u) for u in others if not alive(u)]
    if open_still:
        raise Red("\n".join([head, "%d shops did not finish" % open_still] + dead))
    if any(p.returncode for p in ps):
        raise Red("\n".join([head, "a shop ended with an error:", (folder / "shop1.log").read_text(errors="replace")[-900:]] + dead))
    code, text = out(race_cmd(lib, "judge", port, folder, *["%s=%d" % e for e in events.items()]))
    lines = [x for x in text.splitlines() if re.match(r"answers:|event |WRONG |all rules|\d+ rules", x)]
    if not lines:
        raise Red(head + "\nthe judge could not work:\n" + text[-1200:])
    return code == 0 and not dead, "\n".join([head] + lines + dead)


def why_dead(unit):
    """A server that nobody has killed is gone: the lines of its log that say why, and the whole log for the agent."""
    where, i = unit.split("-")[-2:]
    log = (UAT / "run" if where == "uat" else STATE / "local") / ("server-%s.log" % i)
    keep_at = STATE / "found" / ("%s-server-%s.log" % (where, i))
    keep_at.parent.mkdir(exist_ok=True)
    shutil.copy2(log, keep_at)
    text = log.read_text(errors="replace").splitlines()
    first = next((k for word in ("Critical system error", "JVM will be halted", "SEVERE") for k, x in enumerate(text) if word in x), max(0, len(text) - 8))
    return "WRONG server %s ended by itself. Its log: %s, line %d:\n" % (i, keep_at.relative_to(ROOT), first + 1) + "\n".join("   " + x[:300] for x in text[first:first + 9])


KEPT = set()  # events that are there already and must not be opened again


def wait(ready, seconds, what, ps):
    until = time.time() + seconds
    while not ready():
        if ps and any(p.poll() for p in ps):
            raise Red(what + ": a shop ended with an error")
        if time.time() > until:
            raise Red(what + " (%d s)" % seconds)
        time.sleep(0.05)


# ---------------------------------------------------------------- the steps
def build():
    changed = [x[3:] for x in must(["git", "status", "--porcelain", "-uall"]).splitlines()]
    in_git = set(git("ls-files").splitlines())
    bad = [f for f in changed if not f.startswith(MOD + "/src/") or (f in in_git and not f.startswith(MOD + "/src/main/"))]
    if bad:
        raise Red("these files must stay as they are (only new tests and the program itself may change): " + ", ".join(bad[:10]))
    for d in ("classes", "test-classes", "surefire-reports"):
        shutil.rmtree(SRC / "target" / d, ignore_errors=True)
    code, text = out([conf["mvn"], "-o", "-B", "-ntp", "-Dmaven.repo.local=" + conf["m2"], "-Dmaven.javadoc.skip=true", "-pl", MOD, "-DskipTests", "package"], env=dict(os.environ, JAVA_HOME=conf["java"]))
    if code:
        raise Red("the build failed:\n" + "\n".join([x for x in text.splitlines() if "ERROR" in x][:25]))
    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir(parents=True)
    m2 = pathlib.Path(conf["m2"])
    for f in [SRC / "target/ignite-ticket-sale-2.17.0.jar", m2 / "org/apache/ignite/ignite-core/2.17.0/ignite-core-2.17.0.jar", m2 / "javax/cache/cache-api/1.0.0/cache-api-1.0.0.jar",
              m2 / "org/jetbrains/annotations/16.0.3/annotations-16.0.3.jar"]:
        shutil.copy2(f, DIST)
    shutil.rmtree(STATE / "race-classes", ignore_errors=True)
    shutil.copytree(SRC / "target/test-classes/org/apache/ignite/ticketsale/race", STATE / "race-classes/org/apache/ignite/ticketsale/race")
    b = {"number": number_of(DIST), "tree": tree(), "on": git("rev-parse", "HEAD")}
    write(STATE / "build.json", b)
    return "build %s, %d files changed since the last commit" % (b["number"], len(changed))


def unit():
    b = build_now()
    code, text = out([conf["mvn"], "-o", "-B", "-ntp", "-Dmaven.repo.local=" + conf["m2"], "-pl", MOD, "surefire:test"],
                     env=dict(os.environ, JAVA_HOME=conf["java"], MAVEN_OPTS=" ".join(FLAGS)))
    runs = re.findall(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+)", text)
    said = "%s tests, %s wrong" % (runs[-1][0], int(runs[-1][1]) + int(runs[-1][2])) if runs else "no tests ran"
    good = code == 0 and bool(runs) and int(runs[-1][0]) > 0
    keep("unit", good, said if good else said + "\n" + "\n".join([x for x in text.splitlines() if "ERROR" in x or "FAIL" in x][:20]))
    if not good:
        raise Red(said)
    return "build %s: %s" % (b["number"], said)


def start():
    b = build_now()
    servers_stop("local")
    shutil.rmtree(STATE / "local", ignore_errors=True)
    try:
        servers_start("local", DIST, b["number"], LOCAL_PORT, STATE / "local", DISK)
    except Red as e:
        keep("start", False, str(e))
        raise
    keep("start", True, "%d servers" % SERVERS)
    return "%d Ignite servers of build %s" % (SERVERS, b["number"])


def test(name, kill, rounds):
    """Several rounds, each with new events: a rare race shows itself only now and then. The first red round ends it."""
    b = build_now()
    for i in range(1, rounds + 1):
        try:
            if kill and not all(alive(u) for u in units("local")):
                servers_stop("local")
                shutil.rmtree(STATE / "local" / "data", ignore_errors=True)
                servers_start("local", DIST, b["number"], LOCAL_PORT, STATE / "local", DISK)
            good, text = race(DIST, LOCAL_PORT, STATE / name, {"%s-%s%d" % (k, name, i): v for k, v in EVENTS.items()}, 60, kill)
        except Red as e:
            good, text = False, str(e)
        if not good:
            break
    text = "round %d of %d: %s" % (i, rounds, text)
    keep(name, good, text)
    if not good:
        raise Red(text)
    return text


def tested():
    """Always runs: are all tests green for exactly this build? Then the local servers are ended."""
    servers_stop("local")
    b = read(STATE / "build.json")
    if not b or not DIST.exists():
        raise Red("There is no build; look at the output of the step 'build'.")
    build_now()
    r = read(STATE / "results.json", {}).get(b["number"], {})
    names = {"unit": "unit tests", "start": "start of 3 servers", "race": "race", "crash": "race with a killed server"}
    lines = ["build %s" % b["number"]] + ["%s: %s\n   %s" % (t, "green" if r[n]["good"] else "RED", r[n]["text"].replace("\n", "\n   ")) if n in r else "%s: did not run" % t for n, t in names.items()]
    if not all(n in r and r[n]["good"] for n in names):
        raise Red("\n".join(lines))
    return "\n".join(lines)


def commit():
    b = build_now()
    if tree() != b["tree"]:
        raise Red("a file was changed after the build")
    if git("rev-parse", "HEAD^{tree}") == b["tree"]:
        write(STATE / "commit.json", {"commit": git("rev-parse", "HEAD"), "number": b["number"]})
        return "nothing to commit: %s is this build already" % git("log", "-1", "--format=%h %s")
    git("add", "-A", MOD)
    git("-c", "user.name=lab", "-c", "user.email=lab@local", "commit", "-q", "-m", "Ticket sale: build %s, all tests green" % b["number"])
    if git("rev-parse", "HEAD^{tree}") != b["tree"]:
        raise Red("the commit is not what was built")
    write(STATE / "commit.json", {"commit": git("rev-parse", "HEAD"), "number": b["number"]})
    return git("log", "-1", "--stat", "--format=%h %s")


def push():
    b, c = build_now(), read(STATE / "commit.json")
    if c["number"] != b["number"] or git("rev-parse", "HEAD") != c["commit"]:
        raise Red("the last commit is not the one of build %s" % b["number"])
    if git("remote") != "private" or git("remote", "get-url", "--push", "private").startswith(("http", "git@", "ssh")):
        raise SystemExit("This trial may only push to its own folder on this machine.")
    there = lambda: (git("ls-remote", "private", "refs/heads/ticket-sale").split() or [""])[0]
    if there() == c["commit"]:
        return "already there: %s" % c["commit"][:10]
    git("push", "-q", "private", "HEAD:refs/heads/ticket-sale")
    if there() != c["commit"]:
        raise Red("the push did not arrive")
    return "pushed %s" % c["commit"][:10]


@contextlib.contextmanager
def only_one():
    """Two deploys at the same time: the second waits and then sees that it is done."""
    UAT.mkdir(parents=True, exist_ok=True)
    with open(UAT / "lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def note(text):
    with open(UAT / "journal.txt", "a") as f:
        f.write(time.strftime("%H:%M:%S ") + text + "\n")


def uat_now(number):
    """Finished, not only begun: a deploy that was cut off leaves "starting" and is done again."""
    now = read(UAT / "current.json", {})
    return now.get("number") == number and now.get("state") == "running" and all(alive(u) for u in units("uat"))


def put(number, lib):
    servers_stop("uat")
    app = UAT / "app" / number
    if not app.exists():
        shutil.copytree(lib, app.with_name(number + ".tmp"), dirs_exist_ok=True)
        os.replace(app.with_name(number + ".tmp"), app)
    if number_of(app) != number:
        raise Red("the files that arrived are not build %s" % number)
    return app


def deploy():
    b, c = build_now(), read(STATE / "commit.json")
    if c["number"] != b["number"]:
        raise Red("build %s was never committed" % b["number"])
    with only_one():
        if uat_now(b["number"]):
            return "already there: UAT runs build %s" % b["number"]
        before = read(UAT / "current.json", {}).get("number")
        note("deploy of %s begins (before: %s)" % (b["number"], before))
        app = put(b["number"], DIST)
        if before and before != b["number"]:  # keep the data of the version before, for the way back
            shutil.rmtree(UAT / "before.tmp", ignore_errors=True)
            shutil.copytree(UAT / "run" / "data", UAT / "before.tmp" / "data")
            write(UAT / "before.tmp" / "current.json", read(UAT / "current.json"))
            shutil.rmtree(UAT / "before", ignore_errors=True)
            os.replace(UAT / "before.tmp", UAT / "before")  # whole or not at all
        write(UAT / "current.json", {"number": b["number"], "state": "starting"})
        try:
            servers_start("uat", app, b["number"], UAT_PORT, UAT / "run", True)
        except Red as e:
            note("deploy of %s: the servers did not start" % b["number"])
            keep("uat", False, str(e))
            raise
        write(UAT / "current.json", {"number": b["number"], "state": "running"})
        note("deploy of %s is done" % b["number"])
    return "UAT: %d servers run build %s" % (SERVERS, b["number"])


def uat():
    """The same race on UAT, on new events and on one with sales of the version before; then with a killed server, which comes back."""
    b = build_now()
    if not uat_now(b["number"]):
        raise Red("UAT does not run build %s" % b["number"])
    app, texts, good = UAT / "app" / b["number"], [], True
    old = read(UAT / "old-event.json")
    folder, stamp = UAT / "race", time.strftime("%H%M%S")
    KEPT.add(old["event"])
    try:
        ok, text = race(app, UAT_PORT, folder, {"uat-a-" + stamp: 500, old["event"]: old["seats"]}, 40)
        texts.append(text)
        good = ok
        missing = old_missing(app, old)
        texts.append("orders of the version before: %d, missing now: %d" % (len(old["orders"]), len(missing)))
        good = good and not missing
        ok, text = race(app, UAT_PORT, folder, {"uat-%s-%s" % (k, stamp): v * 2 // 3 for k, v in EVENTS.items()}, 40, units("uat")[1])
        texts.append(text)
        good = good and ok
    except Red as e:
        good = False
        texts.append(str(e))
    finally:
        for i, u in enumerate(units("uat")):
            if not alive(u):
                server_start("uat", i, app, b["number"], UAT_PORT, UAT / "run", True)
    until = time.time() + 60
    while time.time() < until:
        now = re.findall(r"^SERVER .*", out(race_cmd(app, "show", UAT_PORT, folder))[1], re.M)
        if len(now) == SERVERS:
            break
    texts.append("after the ended servers came back: %d servers" % len(now))
    good = good and len(now) == SERVERS
    note("test of %s: %s" % (b["number"], "green" if good else "red"))
    keep("uat", good, "\n".join(texts))
    if not good:
        raise Red("\n".join(texts))
    return "\n".join(texts)


def uatok():
    """Always runs after a deploy: did UAT pass with exactly this build?"""
    b = build_now()
    r = read(STATE / "results.json", {}).get(b["number"], {}).get("uat")
    if not r or not r["good"]:
        raise Red("build %s on UAT: %s" % (b["number"], r["text"] if r else "no result"))
    return "build %s on UAT: green" % b["number"]


def report():
    b, r = build_now(), read(STATE / "results.json", {})
    lines = ["build %s" % b["number"], "commit %s" % git("log", "-1", "--format=%h %s"), "pushed %s" % git("ls-remote", "private", "refs/heads/ticket-sale")[:10],
             "UAT runs %s" % read(UAT / "current.json")["number"], "", "All builds of this work:"]
    for n, t in r.items():
        lines.append("%s  %s" % (n, ", ".join("%s %s" % (k, "green" if v["good"] else "RED") for k, v in t.items())))
    return "\n".join(lines + ["", "UAT's journal:", (UAT / "journal.txt").read_text()])


def old_missing(app, old):
    folder = UAT / "look"
    folder.mkdir(exist_ok=True)
    text = out(race_cmd(app, "orders", UAT_PORT, folder, old["event"]))[1]
    now = dict(x.split()[1:] for x in re.findall(r"^ORDER .*", text, re.M))
    return [o for o, n in old["orders"].items() if now.get(o) != str(n)]


def back():
    """UAT was red: the version before and its data come back."""
    with only_one():
        before = read(UAT / "before" / "current.json")
        if not before:
            raise SystemExit("There is no version before.")
        if uat_now(before["number"]):
            return "already back: UAT runs build %s" % before["number"]
        note("back to %s" % before["number"])
        app = put(before["number"], None)
        write(UAT / "current.json", dict(before, state="starting"))
        shutil.rmtree(UAT / "run" / "data", ignore_errors=True)
        shutil.copytree(UAT / "before" / "data", UAT / "run" / "data")
        servers_start("uat", app, before["number"], UAT_PORT, UAT / "run", True)
        write(UAT / "current.json", dict(before, state="running"))
        note("back to %s is done" % before["number"])
    return "UAT runs the version before again: build %s, with its data" % before["number"]


def first():
    """Once, before the first run: UAT gets the first version and 40 orders, one after the other."""
    print(build())
    b = read(STATE / "build.json")
    servers_stop("uat")
    for d in ("run", "before", "app", "race", "look"):
        shutil.rmtree(UAT / d, ignore_errors=True)
    app = put(b["number"], DIST)
    servers_start("uat", app, b["number"], UAT_PORT, UAT / "run", True)
    write(UAT / "current.json", {"number": b["number"], "state": "running"})
    folder = UAT / "look"
    folder.mkdir(exist_ok=True)
    orders = {"old-%02d" % i: 1 + i % 3 for i in range(40)}
    must(race_cmd(app, "sell", UAT_PORT, folder, "summer-concert", 700, *["%s=%d" % o for o in orders.items()]))
    write(UAT / "old-event.json", {"event": "summer-concert", "seats": 700, "orders": orders})
    if old_missing(app, read(UAT / "old-event.json")):
        raise SystemExit("the first orders are not there")
    note("first version %s with 40 orders" % b["number"])
    return "UAT is ready: build %s, 40 orders" % b["number"]


STEPS = {"build": build, "unit": unit, "start": start, "race": lambda: test("race", None, 8), "crash": lambda: test("crash", units("local")[1], 4), "tested": tested, "commit": commit,
         "push": push, "deploy": deploy, "uat": uat, "uatok": uatok, "back": back, "report": report, "first": first, "stop": lambda: servers_stop("local") or servers_stop("uat") or "all servers of this trial are stopped"}

if __name__ == "__main__":
    try:
        print(STEPS[sys.argv[1]]())
    except Red as e:
        print(e)
        print("red")
        sys.exit(1)
