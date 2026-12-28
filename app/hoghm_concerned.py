"""Who is concerned by a change: the callers of a method, from IDEA's own index, and whether somebody has looked at each of them. No model.
A plan uses it in its 'run' steps, with {hoghm} for this folder and {out} for the results of the run:
  {python} {hoghm}/hoghm_concerned.py begin NAME --out {out} [--question FILE]     before the change: asks IDEA, and keeps the files as they are now
  {python} {hoghm}/hoghm_concerned.py check --out {out}                            after it: 0 when every caller was changed or somebody has said why it stays
  {python} {hoghm}/hoghm_concerned.py try --out {out} -- COMMAND ...               runs a command or a .py file, and remembers each try that failed: its reason and its changes
The user says "it is fine" with: hoghm.py concerned RUN --fine CALLER --words "why".
What the panel shows stands in RUN/concerned.json. How IDEA is asked: RUN/ide/ask-ID.json, and the plugin writes RUN/ide/answer-ID.json. Only names and places go this way."""
import argparse, json, os, shutil, subprocess, sys, time, uuid
from pathlib import Path

import agent_flow as af

SKIP = {"node_modules", "build", "target", "out", "dist", "__pycache__"}
MOST_FILES, MOST_BYTES = 3000, 400_000
WAIT = 90  # seconds for IDEA; it may still be reading the project


class Trouble(Exception):
    pass


def short(name):
    return ".".join(name.split(".")[-2:])


def saved(run):
    try:
        return af.read_json(Path(run) / "concerned.json")
    except (OSError, ValueError):
        raise Trouble("This run has no list of concerned places yet: 'begin' comes first.")


def save(run, x):
    af.write_json(Path(run) / "concerned.json", x)


# ---------------------------------------------------------------- IDEA
def ask_ide(run, name, wait=WAIT):
    """The method and its callers, from the index of the IDEA in which this project is open."""
    folder, ident = Path(run) / "ide", uuid.uuid4().hex[:12]
    folder.mkdir(exist_ok=True)
    ask, answer = folder / ("ask-%s.json" % ident), folder / ("answer-%s.json" % ident)
    af.write_json(ask, {"ask": "callers", "name": name})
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
    raise Trouble("IDEA has not answered. Open this project in IDEA with the Hoghm plugin, and try this step again.")


# ---------------------------------------------------------------- the files before the change
def sources(project):
    """The text files of the project, without hidden and generated folders."""
    project, found = Path(project), []
    for top, folders, files in os.walk(project):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in SKIP)
        for f in sorted(files):
            p = Path(top) / f
            if not f.startswith(".") and not p.is_symlink() and p.stat().st_size <= MOST_BYTES:
                found.append(p.relative_to(project))
        if len(found) > MOST_FILES:
            return None
    return found


def keep(project, to, names):
    for n in names:
        f = Path(project) / n
        if f.is_file():
            (to / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, to / n)


def changed(project, before, names):
    out = []
    for n in sorted({Path(x).as_posix() for x in names} | {f.relative_to(before).as_posix() for f in before.rglob("*") if f.is_file()}):
        a, b = before / n, Path(project) / n
        if (a.read_bytes() if a.is_file() else None) != (b.read_bytes() if b.is_file() else None):
            out.append(n)
    return out


# ---------------------------------------------------------------- the three commands
def begin(run, project, name, question):
    x = ask_ide(run, name)
    folder = Path(run) / "concerned"
    shutil.rmtree(folder, ignore_errors=True)
    names = sources(project)
    whole = names is not None
    if not whole:  # a very large project: only what is concerned
        names = sorted({x["target"]["file"], *(c["file"] for c in x["callers"])})
    keep(project, folder / "before", names)
    save(run, {"version": 1, "name": x["target"]["name"], "file": x["target"]["file"], "line": x["target"]["line"], "code": x["target"]["code"], "project": str(project), "ide": x.get("ide"),
               "whole": whole, "targetChanged": False, "checked": False, "at": af.now(), "question": question,
               "callers": [dict(c, before=c["code"], state="untouched", why=None) for c in x["callers"]], "fine": [], "tries": []})
    own, tests = [c for c in x["callers"] if not c["test"]], [c for c in x["callers"] if c["test"]]
    print("Asked: the index of %s. No model.\n\nYou change:  %s   %s:%s" % (x.get("ide"), short(x["target"]["name"]), x["target"]["file"], x["target"]["line"]))
    print("\nIt is called at %d places outside the tests:" % len(own))
    for c in own:
        print("  %-24s %s:%s%s" % (short(c["name"]), c["file"], c["line"], "   its result is used by " + ", ".join(short(u["name"]) for u in c["usedBy"]) if c["usedBy"] else ""))
    if tests:
        print("\nTests that call it: " + ", ".join(short(c["name"]) for c in tests))


def look(old, new, fine):
    """The callers as they stand now. A caller is looked at when it has changed, or one that uses its result, or when somebody has said why it stays as it is."""
    before = {}
    for c in old:
        before[c["name"]] = c["before"]
        for u in c["usedBy"]:
            before.setdefault(u["name"], u.get("before", u["code"]))
    out = []
    for c in new:
        was = before.get(c["name"])
        done = [short(u["name"]) for u in [c, *c["usedBy"]] if before.get(u["name"]) != u["code"]]
        said = next((f for f in reversed(fine) if f["name"] == c["name"] and f["code"] == c["code"]), None)
        state = "changed" if done else "fine" if said else "open"
        out.append(dict(c, before=was, state=state, why="changed: " + ", ".join(dict.fromkeys(done)) if done else said["words"] if said else None,
                        usedBy=[dict(u, before=before.get(u["name"])) for u in c["usedBy"]]))
    return out


def check(run):
    x = saved(run)
    y = ask_ide(run, x["name"])
    x.update(file=y["target"]["file"], line=y["target"]["line"], targetChanged=y["target"]["code"] != x["code"], checked=True, at=af.now(), callers=look(x["callers"], y["callers"], x["fine"]))
    x["changedFiles"] = changed(x["project"], Path(run) / "concerned" / "before", (sources(x["project"]) or []) if x["whole"] else [])
    save(run, x)
    own = [c for c in x["callers"] if not c["test"]]
    left = [short(c["name"]) for c in own if c["state"] == "open"]
    print("%s has %s. Its callers:" % (short(x["name"]), "changed" if x["targetChanged"] else "not changed"))
    for c in own:
        print("  %-24s %-40s %s:%s" % (short(c["name"]), {"open": "NOBODY HAS LOOKED AT IT", "fine": "fine: %s" % c["why"]}.get(c["state"], c["why"]), c["file"], c["line"]))
    if left and x["targetChanged"]:
        print("\nNobody has looked at %s yet. Does it still fit the new meaning of %s?" % (", ".join(left), short(x["name"])))
        return 1
    print("\nEvery caller has been looked at." if x["targetChanged"] else "\nNothing to look at.")
    return 0


def attempt(run, command):
    x = saved(run)
    if command[0].endswith(".py"):
        command = [sys.executable, "-B", *command]
    p = subprocess.run(command, cwd=x["project"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    text = p.stdout.strip()
    print(text)
    if not p.returncode:
        x["done"] = True
        save(run, x)
        return 0
    number, before = len(x["tries"]) + 1, Path(run) / "concerned" / "before"
    files = changed(x["project"], before, (sources(x["project"]) or []) if x["whole"] else [])
    keep(x["project"], Path(run) / "concerned" / ("try-%d" % number), files)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    failed = [l for l in lines if "FAILED" in l or l.startswith(("FAIL", "ERROR"))][:6] or lines[-3:]
    x["tries"].append({"number": number, "failed": failed, "files": files})
    x["done"] = False
    save(run, x)
    print("\nTry %d has failed." % number)
    if x.get("question") and number > 1 and set(x["tries"][-1]["failed"]) != set(x["tries"][-2]["failed"]):
        print("\n%s\n\n%s" % (x["question"]["why"], x["question"]["text"]))
    return 1


def fine(run, name, words):
    """The user has looked at a caller and says why it stays. It counts as long as this code stays as it is."""
    x = saved(run)
    c = next((c for c in x["callers"] if c["name"] == name), None)
    if not c:
        raise Trouble("'%s' is not on the list of this run." % name)
    if not words or not words.strip():
        raise Trouble("Say why it is fine.")
    x["fine"].append({"name": name, "code": c["code"], "words": " ".join(words.split()), "at": af.now()})
    if c["state"] in ("open", "untouched"):
        c.update(state="fine", why=x["fine"][-1]["words"])
    save(run, x)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=("begin", "check", "try"))
    a.add_argument("name", nargs="?")
    a.add_argument("--out", required=True, type=Path)
    a.add_argument("--question", type=Path)
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[argv.index("--") + 1:] if "--" in argv else []
    a = a.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    run = a.out.resolve().parent
    try:
        if a.what == "begin":
            if not a.name:
                raise Trouble("Say which method changes, for example shop.core.Prices.of")
            begin(run, Path.cwd(), a.name, af.read_json(a.question) if a.question else None)
            return 0
        if a.what == "check":
            return check(run)
        if not command:
            raise Trouble("Say what to run, after --")
        return attempt(run, command)
    except (Trouble, OSError, ValueError, KeyError) as e:
        print("It can't go on: %s" % e)
        return 2


if __name__ == "__main__":
    sys.exit(main())
