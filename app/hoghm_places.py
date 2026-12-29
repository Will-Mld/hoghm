"""Checks of the Library: a change concerns other places; was each of them changed too, or has somebody said why it can stay? No model.
A plan names such a check in a step: "check": "concerned-places", "of": ["change"]. The controller keeps the files as they are before the first of these steps.
What finds the places stands in the check's card: IDEA's index, or a program (see guide/pages/checks.md).
How IDEA is asked: RUN/ide/ask-ID.json, and the plugin writes RUN/ide/answer-ID.json. Only names and places go this way, never text of the code.
In RUN/places/STEP: before (the files), places.json (what is known). What the panel draws: RUN/show/STEP.json (see guide/pages/show.md)."""
import argparse, fnmatch, json, os, shutil, subprocess, sys, tempfile, threading, time, uuid
from pathlib import Path

import agent_flow as af
import hoghm_debug as debug

HERE = Path(__file__).resolve().parent
SKIP = {"node_modules", "build", "target", "out", "dist", "__pycache__"}
MOST_FILES, MOST_BYTES = 20000, 1_000_000
LONGEST = 180  # seconds for the tests under the debugger
WAIT = 90  # seconds for IDEA; it may still be reading the project
CARD = {"about", "when", "finds", "files", "question", "good to know", "always"}
GUARD = threading.RLock()


class Trouble(Exception):
    pass


def short(name):
    return ".".join(name.split(".")[-2:])


def bad_card(x):
    """What is wrong with a check of the Library, or None."""
    if not isinstance(x, dict) or x.keys() - CARD:
        return "a check has only the fields %s" % ", ".join(sorted(CARD))
    finds = x.get("finds")
    if not isinstance(finds, dict) or len(finds) != 1 or not (finds.get("ide") == "callers" or isinstance(finds.get("run"), list) and finds["run"] and all(isinstance(v, str) and v for v in finds["run"])):
        return "'finds' must be {\"ide\": \"callers\"} or {\"run\": [a command]}"
    if not isinstance(x.get("files", []), list) or not all(isinstance(v, str) and v for v in x.get("files", [])):
        return "'files' must be a list of patterns such as \"*.java\""
    return next(("'%s' must be a text" % k for k in ("about", "when", "question") if not isinstance(x.get(k, ""), str)), None)


# ---------------------------------------------------------------- what is known
def home(run, step):
    return Path(run) / "places" / step


def saved(run, step):
    try:
        return af.read_json(home(run, step) / "places.json")
    except (OSError, ValueError):
        raise Trouble("Hoghm has not kept the files as they were before the work, so it can't compare them.")


def save(run, step, x):
    x["at"] = af.now()
    af.write_json(home(run, step) / "places.json", x)
    af.write_json(Path(run) / "show" / (step + ".json"), show(step, x))


def ask_ide(run, question, wait=WAIT):
    """An answer from the index of the IDEA in which this project is open."""
    folder, ident = Path(run) / "ide", uuid.uuid4().hex[:12]
    folder.mkdir(exist_ok=True)
    ask, answer = folder / ("ask-%s.json" % ident), folder / ("answer-%s.json" % ident)
    af.write_json(ask, question)
    until = time.time() + wait
    try:
        while time.time() < until:
            if answer.is_file():
                x = af.read_json(answer)
                if not x.get("ok"):
                    raise Trouble("IDEA says: %s" % x.get("why"))
                return x
            time.sleep(0.2)
    finally:
        ask.unlink(missing_ok=True)
    raise Trouble("IDEA has not answered. If a dialog is open in IDEA, for example about a file that was changed twice, answer it. If the project is not open there, open it in IDEA with the Hoghm plugin. Then check again.")


# ---------------------------------------------------------------- the files before the work
def sources(project, patterns):
    """The files that the check is about, without hidden and generated folders."""
    project, found = Path(project), []
    for top, folders, files in os.walk(project):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in SKIP)
        for f in sorted(files):
            p = Path(top) / f
            if any(fnmatch.fnmatch(f, x) for x in patterns) and not p.is_symlink() and p.stat().st_size <= MOST_BYTES:
                found.append(p.relative_to(project))
        if len(found) > MOST_FILES:
            raise Trouble("The project has more than %d files of this kind. Name fewer of them in 'files' of the check." % MOST_FILES)
    return found


def any_source(project, patterns):
    """Is there one such file at all? It looks at the first 5000 only."""
    seen = 0
    for top, folders, files in os.walk(project):
        folders[:] = [f for f in folders if not f.startswith(".") and f not in SKIP]
        if any(fnmatch.fnmatch(f, x) for f in files for x in patterns):
            return True
        seen += len(files)
        if seen > 5000:
            return False
    return False


def keep(project, to, names):
    for n in names:
        f = Path(project) / n
        if f.is_file():
            (to / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, to / n)


def changed_files(run, step, x):
    before, out = home(run, step) / "before", []
    for n in sorted({p.as_posix() for p in sources(x["project"], x["files"])} | {f.relative_to(before).as_posix() for f in before.rglob("*") if f.is_file()}):
        a, b = before / n, Path(x["project"]) / n
        if (a.read_bytes() if a.is_file() else None) != (b.read_bytes() if b.is_file() else None):
            out.append(n)
    return out


def before(run, project, step, card, names=(), question=None):
    """Keeps the files. names: the methods that will change, when that is known; then the places can be named already now."""
    with GUARD:
        folder = home(run, step)
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        x = {"version": 1, "project": str(project), "files": card.get("files") or ["*.java"], "finds": card.get("finds") or {"ide": "callers"}, "ask": card.get("question") or "Does it still fit?",
             "names": list(names), "question": question, "changed": [], "members": [], "places": [], "said": [], "tries": [], "checked": False, "done": False, "ide": None}
        keep(project, folder / "before", sources(project, x["files"]))
        save(run, step, x)
        return x


# ---------------------------------------------------------------- finding and judging
def found_by_program(run, step, x):
    command = [c.replace("{python}", sys.executable).replace("{hoghm}", str(HERE)).replace("{project}", x["project"]) for c in x["finds"]["run"]]
    env = dict(os.environ, HOGHM_BEFORE=str(home(run, step) / "before"), HOGHM_CHANGED=json.dumps(x["changed"]), PYTHONIOENCODING="utf-8")
    p = subprocess.run(command, cwd=x["project"], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=300)
    try:
        y = json.loads(p.stdout) if p.returncode == 0 else None
        assert isinstance(y["places"], list) and all(isinstance(c["name"], str) and isinstance(c["file"], str) for c in y["places"])
    except (ValueError, TypeError, KeyError, AssertionError):
        raise Trouble("The program that finds the places has not given a proper answer (exit code %s): %s" % (p.returncode, (p.stderr or p.stdout)[-300:].strip()))
    y.setdefault("members", [])
    names = set()
    for c in [*y["members"], *y["places"]]:
        c.setdefault("line", 1), c.setdefault("test", False), c.setdefault("usedBy", []), c.setdefault("of", [m["name"] for m in y["members"]])
        if "file" in c and "code" not in c:
            lines = lambda f: f.read_text(encoding="utf-8", errors="replace").splitlines() if f.is_file() else []
            now = lines(Path(x["project"]) / c["file"])
            c["code"] = now[c["line"] - 1].strip() if 0 < c["line"] <= len(now) else ""
            if c.pop("changed", c["code"] not in [t.strip() for t in lines(home(run, step) / "before" / c["file"])]):
                names.add(c["name"])
        elif c.pop("changed", False):
            names.add(c["name"])
        c.setdefault("code", "")
    return dict(y, changedNames=sorted(names))


def refresh(run, step, wait=WAIT):
    """Finds the places as they stand now, and what is known about each of them."""
    with GUARD:
        x = saved(run, step)
        x["changed"] = changed_files(run, step, x)
        if not x["changed"] and not x["names"]:
            x.update(members=[], places=[])
        else:
            y = None
            while y is None:  # IDEA first saves what the user has typed; then other files may have changed than we thought
                y = found_by_program(run, step, x) if "run" in x["finds"] else ask_ide(run, {"ask": "concerned", "before": str(home(run, step) / "before"), "files": x["changed"], "names": x["names"]}, wait)
                now = changed_files(run, step, x)
                if set(now) - set(x["changed"]):
                    x["changed"], y = now, None
            x["members"] = y["members"]
            x.update(places=[judged(x, c, set(y["changedNames"])) for c in y["places"]], ide=y.get("ide"), java=y.get("java"))
        x["checked"] = True
        save(run, step, x)
        return x


def judged(x, c, changed):
    """A place is changed when it, or one that uses its result, has changed. What somebody has said about it counts as long as this code stays as it is."""
    did = [short(u["name"]) for u in [c, *c["usedBy"]] if u["name"] in changed]
    codes = {m["name"]: m["code"] for m in x["members"]}
    about = next((s for s in reversed(x["said"]) if s["name"] == c["name"] and s["code"] == c["code"]), None)
    same = [next((s for s in reversed(x["said"]) if s["name"] == m and s["meaning"] and s["code"] == codes.get(m)), None) for m in c["of"]]
    if did:
        return dict(c, state="changed", why="changed too: " + ", ".join(dict.fromkeys(did)), by=None)
    if about:
        return dict(c, state="fine", why=about["words"], by=about["by"])
    if same and all(same):
        return dict(c, state="fine", why="%s means the same as before: %s" % (short(same[0]["name"]), same[0]["words"]), by=same[0]["by"])
    return dict(c, state="open", why=None, by=None)


def own(x):
    return [c for c in x["places"] if not c["test"]]


def left(x):
    """The places that are open: something that they use has changed, and nobody has done or said anything."""
    return [c for c in own(x) if c["state"] == "open"] if x["changed"] else []


def say(run, step, name, words, by=None):
    """Somebody says why a place can stay, or that a changed method still means the same. by: the step of an agent; None: the user."""
    with GUARD:
        x = saved(run, step)
        c, m = next((c for c in x["places"] if c["name"] == name), None), next((m for m in x["members"] if m["name"] == name), None)
        if not c and not m:
            raise Trouble("'%s' is not on the list of this check." % name)
        if not isinstance(words, str) or not words.strip():
            raise Trouble("Say why.")
        x["said"].append({"name": name, "code": (c or m)["code"], "meaning": bool(m), "words": " ".join(words.split())[:600], "by": by, "at": af.now()})
        x["places"] = [p if p["state"] == "changed" else judged(x, p, set()) for p in x["places"]]
        save(run, step, x)
        return x


def listing(x):
    """The same as text: for an agent, for the output of the step and for a terminal."""
    if not x["changed"] and not x["places"]:
        return "Nothing has changed in %s." % ", ".join(x["files"])
    out = ["Changed: %s" % (", ".join("%s (%s)" % (short(m["name"]), m.get("what") or "changed") for m in x["members"]) or "nothing that other code uses")] if x["changed"] else []
    if own(x):
        out.append("Used at %d place%s outside the tests:" % (len(own(x)), "" if len(own(x)) == 1 else "s"))
    for c in own(x):
        state = {"open": "NOT CHANGED: %s" % x["ask"], "fine": "fine, says %s: %s" % ("the agent of '%s'" % c["by"] if c["by"] else "the user", c["why"])}.get(c["state"], c["why"]) if x["changed"] else ""
        out.append("  %s  %s:%s  %s" % (c["name"], c["file"], c["line"], state))
        if c["state"] == "open" or not x["changed"]:
            out += ["      its result is used by %s  %s:%s" % (u["name"], u["file"], u["line"]) for u in c["usedBy"]]
        out += ["      " + r for r in ran(x, c)] if c["state"] == "open" else []
    return "\n".join(out)


# ---------------------------------------------------------------- the tests under the debugger
def watch(run, step, command):
    """Runs a command whose Java programs report to our watcher, and saves what the open places have returned there. Whether the command says yes or no doesn't matter here."""
    x = saved(run, step)
    names = sorted({u["name"] for c in left(x) for u in [c, *c["usedBy"]]})
    java = Path(x.get("java") or os.environ.get("JAVA_HOME") or "/nowhere") / "bin" / ("java.exe" if os.name == "nt" else "java")
    if not names or not java.is_file():
        return None if not names else "There is no Java for the debugger here."
    with tempfile.TemporaryDirectory(prefix="hoghm-watch-") as t:
        w = af.start_process([str(java), "-Xmx96m", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1", "-XX:ReservedCodeCacheSize=24m", "-XX:CompressedClassSpaceSize=32m", "--add-modules", "jdk.jdi", str(HERE / "HoghmWatch.java"), *names], cwd=t, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", **({"creationflags": 0x08000000} if os.name == "nt" else {}))
        try:
            said = []
            for l in w.stdout:  # Java may print warnings first
                if l.startswith("LISTENING "):
                    break
                said.append(l)
            else:
                return "The debugger could not start: %s" % "".join(said)[-300:].strip()
            agent = "-agentlib:jdwp=transport=dt_socket,server=n,suspend=y,address=127.0.0.1:" + l.split()[1]
            env = dict(os.environ, JAVA_TOOL_OPTIONS=(os.environ.get("JAVA_TOOL_OPTIONS", "") + " " + agent).strip())
            with open(Path(t) / "tests.txt", "w+b") as out:  # a file: a pipe would stay open as long as any program of the tests lives
                tests = subprocess.Popen(command, cwd=x["project"], env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
                try:
                    tests.wait(LONGEST)
                except subprocess.TimeoutExpired:
                    w.kill()  # without the watcher the Java programs run on and end
                    try:
                        tests.wait(20)
                    except subprocess.TimeoutExpired:
                        af.kill_tree_pid(tests.pid)
                    return "The tests did not end within %d seconds under the debugger, so there are no values. The debugger said: %s" % (LONGEST, w.stdout.read()[-300:].strip() or "nothing")
                out.seek(0)
                told = out.read().decode("utf-8", "replace").strip()
            said, _ = w.communicate("END\n", timeout=30)
            seen = json.loads([l for l in said.splitlines() if l.startswith("{")][-1])
            if not seen and tests.returncode:  # then "no test runs it" would be a guess
                return "The tests did not run under the debugger, so there are no values. They ended with %d: %s" % (tests.returncode, told[-400:])
            if "programs 0" in said:
                return "No Java program of the tests has connected to the debugger, so there are no values."
            x["ran"] = seen
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as e:
            return "The debugger has not answered: %s" % e
        finally:
            if w.poll() is None:
                w.kill()
    with GUARD:
        save(run, step, x)
    return None


def stop_at(run, step, name):
    """Starts the tests once more for IDEA's debugger. Returns the port at which the Java program waits that uses this class."""
    x = saved(run, step)
    if not x.get("watch"):
        raise Trouble("The plan doesn't say how the tests run ('watch' of the check).")
    how = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}
    p = af.start_process([sys.executable, "-B", str(HERE / "hoghm_debug.py"), x["project"], ",".join(debug.classes_of(name)), "--", *x["watch"]], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **how)
    word, _, rest = p.stdout.readline().decode("utf-8", "replace").strip().partition(" ")
    if word == "READY":
        return int(rest)
    p.wait(20)
    raise Trouble("No test uses %s, so the debugger can't stop there. The tests said: %s" % (short(name), json.loads(rest) if rest else "nothing"))


def ran(x, c):
    """What the run under the debugger has shown about an open place, one line for each method."""
    if x.get("ran") is None:
        return []
    out = []
    for u in [c, *c["usedBy"]]:
        r = x["ran"].get(u["name"])
        out.append("%s: no test runs it" % short(u["name"]) if not r else "%s returned %s%s" % (short(u["name"]), ", ".join(dict.fromkeys(r["returned"])) or "nothing", " in " + r["from"] if r.get("from") else ""))
    return out


# ---------------------------------------------------------------- what the panel draws
def show(step, x):
    trying = bool(x["question"] or x["tries"])  # then the tests decide, and the places are only listed
    open_ = [] if trying else left(x)
    used = list(dict.fromkeys(short(m) for c in open_ or own(x) for m in c["of"]))  # only what these places really use
    names = used or [short(m["name"]) for m in x["members"]] or [short(n) for n in x["names"]]
    what = ", ".join(names[:3]) + (" and %d more" % (len(names) - 3) if len(names) > 3 else "")
    q = x["question"] if len(x["tries"]) > 1 and not x["done"] else None
    where = "places/%s/" % step
    blocks = []
    if q:
        title = q["text"]
        blocks += [{"text": q["why"], "kind": "hint"}, {"choices": q["ways"]}]
    elif x["done"] and x["tries"]:
        title = "It works now, after %d failed tr%s" % (len(x["tries"]), "y" if len(x["tries"]) == 1 else "ies")
    elif x["tries"]:
        title = "Try %d has failed" % len(x["tries"])
    elif len(open_) == 1:
        title = "%s uses %s, but was not changed. %s" % (short(open_[0]["name"]), what, x["ask"])
    elif open_:
        title = "%d places use what has changed, but were not changed. %s" % (len(open_), x["ask"])
    elif x["checked"] and x["changed"]:
        title = "Every place that uses %s was changed or explained" % what if own(x) else "Nothing else uses what has changed"
    else:
        title = "Who uses %s" % what if names else "Nothing has changed yet"
    for t in x["tries"]:
        blocks.append({"row": {"mood": "bad", "text": "Try %d" % t["number"], "compare": [{"file": f, "left": where + "before/" + f, "right": where + "try-%d/%s" % (t["number"], f), "names": ["Before", "Try %d" % t["number"]]} for f in t["files"]]}})
        blocks.append({"text": "\n".join(t["failed"]), "kind": "mono"})
    now = lambda f: [{"file": f, "left": where + "before/" + f, "names": ["Before", "Now"]}] if f in x["changed"] else []
    def place(c):
        isopen, listed = c in open_, trying or not x["changed"]
        row = {"mood": "bad" if isopen else "rests" if listed else "untested" if c["by"] else "good", "text": short(c["name"]), "file": c["file"], "line": c["line"],
               "note": "not changed" if isopen else "" if listed else "the agent says: " + c["why"] if c["by"] else "you say: " + c["why"] if c["state"] == "fine" else c["why"]}
        if isopen:
            row["say"] = {"id": c["name"], "label": "It is fine…", "ask": "Why can %s stay as it is?" % short(c["name"])}
            row["stop"] = c["name"] if x.get("watch") else ""
        elif c["state"] == "changed" and not listed:
            row["compare"] = next((now(u["file"]) for u in [c, *c["usedBy"]] if now(u["file"])), [])
        blocks.append({"row": row})
        if isopen:
            blocks.extend([{"row": {"in": 1, "text": short(u["name"]), "file": u["file"], "line": u["line"], "note": "uses its result", "stop": u["name"] if x.get("watch") else ""}} for u in c["usedBy"]])
            if ran(x, c):
                blocks.append({"text": "In the tests, under the debugger: " + "; ".join(ran(x, c)), "kind": "hint", "in": 1})

    for c in open_:  # what waits for the user stands on top, also in a narrow panel
        place(c)
    if x["members"]:
        blocks.append({"text": "What has changed:" if x["changed"] else "What will change:", "kind": "hint"})
    for m in x["members"][:12]:
        blocks.append({"row": {"mood": "rests", "text": short(m["name"]), "file": m.get("file"), "line": m.get("line"), "note": m.get("what") or "changed", "compare": now(m.get("file"))}} if x["changed"] else
                      {"row": {"mood": "rests", "text": short(m["name"]), "file": m.get("file"), "line": m.get("line"), "note": "will change"}})
    rest = [c for c in own(x) if c not in open_]
    if rest:
        blocks.append({"text": "Also used here:" if open_ else "Used here:", "kind": "hint"})
    for c in sorted(rest, key=lambda c: c["by"] is None):
        place(c)
    if x["ide"]:
        blocks.append({"text": "Found with the index of " + x["ide"], "kind": "hint"})
    words = "Look at %s: %s has changed. %s Change it, or say with flow_places why it is fine." % (", ".join(short(c["name"]) for c in open_), what, x["ask"]) if open_ else ""
    return {"version": 1, "title": title, "waits": bool(open_ or x["tries"] and not x["done"]), "words": words, "blocks": blocks}


# ---------------------------------------------------------------- the commands of a step
def check(run, step, command):
    x = refresh(run, step)
    if command and left(x):
        x["watch"] = command
        save(run, step, x)
        problem = watch(run, step, command)
        x = saved(run, step)
        print(problem + "\n" if problem else "", end="")
    print(listing(x))
    if left(x):
        print("\n%d open. Change the place, or say why it can stay." % len(left(x)))
        return 1
    x["done"] = True
    save(run, step, x)
    return 0


def attempt(run, step, command):
    x = saved(run, step)
    if command[0].endswith(".py"):
        command = [sys.executable, "-B", *command]
    p = subprocess.run(command, cwd=x["project"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    text = p.stdout.strip()
    print(text)
    x["changed"], x["done"] = changed_files(run, step, x), not p.returncode
    if x["done"]:
        save(run, step, x)
        return 0
    number = len(x["tries"]) + 1
    keep(x["project"], home(run, step) / ("try-%d" % number), x["changed"])
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    failed = [l for l in lines if "FAILED" in l or l.startswith(("FAIL", "ERROR"))][:6] or lines[-3:]
    x["tries"].append({"number": number, "failed": failed, "files": x["changed"]})
    save(run, step, x)
    print("\nTry %d has failed." % number)
    if x["question"] and number > 1:
        print("\n%s\n\n%s" % (x["question"]["why"], x["question"]["text"]))
    return 1


def of_run(run):
    """The checks of a run that have begun."""
    return sorted(f.parent.name for f in (Path(run) / "places").glob("*/places.json"))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=("before", "check", "try"))
    a.add_argument("names", nargs="*", help="with before: the methods that will change, for example shop.core.Prices.of")
    a.add_argument("--out", required=True, type=Path)
    a.add_argument("--step", required=True, help="the step of the check: its places are kept under this name")
    a.add_argument("--question", type=Path)
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[argv.index("--") + 1:] if "--" in argv else []
    a = a.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    run = a.out.resolve().parent
    try:
        if a.what == "before":
            before(run, Path.cwd(), a.step, {}, a.names, af.read_json(a.question) if a.question else None)
            print(listing(refresh(run, a.step)))
            return 0
        if a.what == "check":
            return check(run, a.step, command)
        if not command:
            raise Trouble("Say what to run, after --")
        return attempt(run, a.step, command)
    except (Trouble, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        print("It can't go on: %s" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
