"""Looking after Hoghm itself: put runs out of the list, delete them, check what Hoghm needs on this PC, and repair the few things that a program can repair.
Nothing here asks a model. The panel and the Hoghm agent use the same functions."""
import contextlib, json, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path

import agent_flow as af
import hoghm_air as air
import hoghm_bus as bus
import hoghm_home

HERE = Path(__file__).resolve().parent
HIDDEN = "hidden"  # this empty file in a run's folder keeps it out of the list
RELAY = ("agent-relay.mjs", "lib/hub.mjs", "lib/relay.mjs", "lib/tools.mjs")
FIXES = {"helpers": "starts the helpers' program again, with the program files that are there now",
         "air-hoghm": "adds the agent \"Hoghm\" to Air's own list (a backup is made): then you ask me in Air, in one chat for all projects; IDEA must be restarted once",
         "old-files": "deletes the program files of Hoghm 0.3, which nothing uses any more",
         "air-chat": "adds the chat type \"Codex + messages\" to Air's own list, or renews its program (a backup is made); IDEA must be restarted once"}


class Trouble(Exception):
    """Something the user must know, said in one sentence."""


def version():
    try:
        return (HERE / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


# ---------------------------------------------------------------- the list of runs
def run_folder(run_dir):
    """The folder of a run, and only that: nothing else may ever be hidden or deleted here."""
    d = Path(run_dir).resolve()
    if d.parent.name != ".hoghm" or not (d / "events.jsonl").is_file():
        raise Trouble("This is not the folder of a run: %s" % d)
    return d


def at_rest(d):
    import hoghm
    owner = hoghm.lock_owner(d)
    if owner != "gone":
        raise Trouble("%s is still running%s. Stop it first." % (d.name, " on the other system (Windows or WSL)" if owner == "other-os" else ""))
    return d


def hide(run_dirs, yes=True):
    """Put runs out of the list, or (yes=False) back into it. Nothing is deleted."""
    found = [at_rest(run_folder(x)) if yes else run_folder(x) for x in run_dirs]  # all are looked at before the first one changes
    for d in found:
        if yes:
            (d / HIDDEN).touch()
        else:
            (d / HIDDEN).unlink(missing_ok=True)
    return "%d run%s %s." % (len(found), "s" * (len(found) != 1), "hidden" if yes else "in the list again")


def size(d):
    files = [f for f in Path(d).rglob("*") if f.is_file() and not f.is_symlink()]
    return len(files), sum(f.stat().st_size for f in files)


def whole(d):
    """What belongs to a run: its folder; for a demo also the fresh copy of its files that was made for it."""
    demo = d.parent.parent.parent  # .hoghm/demo/STAMP/project/.hoghm/RUN
    return demo if d.parent.parent.name == "project" and demo.parent.name == "demo" and demo.parent.parent.name == ".hoghm" else d


def delete(run_dirs):
    """Delete runs for good. All are looked at before the first one goes."""
    found = list(dict.fromkeys(whole(at_rest(run_folder(x))) for x in run_dirs))
    gone, kept = [], []
    for d in found:
        aside = d.parent / (".deleting-" + uuid.uuid4().hex[:8])
        for wait in (0, .2, .5, 1, 2, 0):  # all or nothing: while a program holds a file open, Windows refuses this and the run stays whole. A reader is often gone a moment later
            try:
                os.replace(d, aside)
                break
            except OSError:
                time.sleep(wait)
        else:
            kept.append(d.name)
            continue
        shutil.rmtree(aside, ignore_errors=True)
        gone.append(d.name)
    said = "%d run%s deleted." % (len(gone), "s" * (len(gone) != 1))
    return said + (" Not deleted, because another program has a file of it open: %s." % ", ".join(kept) if kept else "")


# ---------------------------------------------------------------- is everything there?
def relay_entry():
    """(the messages program that Air starts for "Codex + messages", is it there?) or (None, False). Only this path is taken from the file, nothing else of it is read out."""
    f = air.relay_program()
    return f, bool(f) and f.is_file()


def relay_old(f):
    """Is the messages program that Air starts another one than ours?"""
    with contextlib.suppress(OSError):
        return any((f.parent / x).read_bytes().replace(b"\r\n", b"\n") != (HERE / "agent-relay" / x).read_bytes().replace(b"\r\n", b"\n") for x in RELAY)
    return False


def line(name, ok, text, fix=None):
    return {"name": name, "ok": ok, "text": text, "fix": fix}


def programs():
    """The lines of check() about the agent programs and about Air. It only looks: it writes nothing and starts nothing."""
    out, h = [], hoghm_home.home()
    say = lambda *a: out.append(line(*a))  # noqa: E731
    here = [k for k in bus.REAL if bus.agent_command(k)]
    say("Agent programs", bool(here), "here: %s. Whether they are signed in shows at their first step" % ", ".join(here) if here else
        "none is here. Start a Codex chat in Air once (Air then brings Codex along), or install Claude Code; and sign in there")
    f, there = relay_entry()
    if there and relay_old(f):
        say("Chats in Air", False, "\"Codex + messages\" is set up (%s), but it is not the version that belongs to this Hoghm" % f, "air-chat")
    elif there:
        say("Chats in Air", True, "\"Codex + messages\" is set up (%s)" % f)
    else:
        say("Chats in Air", None if not f else False, "\"Codex + messages\" is not set up in Air; plans can still run without Air" if not f else "Air's entry \"Codex + messages\" points to a program that is gone: %s" % f, "air-chat")
    mine, there = hoghm_entry(), h / "bin" / "hoghm-air.py"
    if mine and mine.is_file() and mine == there:
        say("Hoghm in Air", True, "the agent \"Hoghm\" is set up; its one chat is in every project's list")
    elif there.is_file():
        say("Hoghm in Air", False if mine else None, "Air's agent \"Hoghm\" belongs to another home: %s" % mine if mine else "the agent \"Hoghm\" is not in Air's list yet; until then you ask me in the panel", "air-hoghm")
    else:
        say("Hoghm in Air", None, "not possible: this Hoghm is not installed in its home")
    return out


def old_files():
    """What Hoghm 0.3 has left on this PC: its own copies of the program and of Python, and the names of its talk. Never what something still needs."""
    h, folder = hoghm_home.home(), air.relay_home().parent
    if not (h / "home.json").is_file():  # this PC still works in the old way
        return []
    with contextlib.suppress(OSError):
        named = air.air_list().read_text(encoding="utf-8-sig").replace("\\\\", "/").replace("\\", "/").casefold() if air.air_list().is_file() else ""
        found = [d for d in folder.glob("*") if re.fullmatch(r"app-0\.3\.\d+-[0-9a-f]{8}|python-\d+(\.\d+)*", d.name) and d.is_dir()]
        if any(re.match("app-", d.name) for d in found):  # without them the Python beside them can be somebody else's
            found = [d for d in found if d.as_posix().casefold() not in named]
        else:
            found = []
        return found + [h / x for x in ("console.json", "talking-hoghm") if (h / x).exists() and (h / "helpers" / "chats.json").is_file()]
    return []


def drop_old_files():
    gone, kept = 0, []
    for d in old_files():
        aside = d.with_name(".deleting-" + uuid.uuid4().hex[:8])
        try:
            os.replace(d, aside)  # Windows refuses this while a program works with it
        except OSError:
            kept.append(str(d))
            continue
        shutil.rmtree(aside, ignore_errors=True) if aside.is_dir() else aside.unlink(missing_ok=True)
        gone += 1
    return "%s%s" % ("The files of Hoghm 0.3 are deleted." if gone else "There is nothing to delete." if not kept else "", " Still in use, so not deleted: %s." % ", ".join(kept) if kept else "")


def check(project):
    """[{name, ok, text, fix}]: ok True, False or None (only a note); fix = a name for fix(), or None."""
    import hoghm
    import hoghm_helpers as helpers
    project, out = Path(project).resolve(), []
    say = lambda *a: out.append(line(*a))  # noqa: E731
    say("Hoghm", True, "version %s in %s" % (version(), HERE))
    h, gone = hoghm_home.home(), hoghm_home.show()["missing"]
    say("Hoghm home", not gone, "%s%s%s" % (h, "".join("; also %s" % p for p in hoghm_home.also()), "; NOT THERE: %s" % ", ".join(gone) if gone else ""))
    say("Python", sys.version_info >= (3, 10), "%d.%d.%d, %s" % (*sys.version_info[:3], sys.executable))
    missing = [x for x in ("guide/START.md", "guide/agents/hoghm.json", "demo/checkers/project", "hoghm_bus.py") if not (HERE / x).exists()]
    say("Files", not missing, "all there" if not missing else "missing: %s. Install Hoghm again" % ", ".join(missing))
    try:
        probe = project / ".hoghm" / (".probe-" + uuid.uuid4().hex[:8])
        probe.parent.mkdir(exist_ok=True)
        probe.write_text("x")
        probe.unlink()
        free = shutil.disk_usage(project).free / 2 ** 30
        say("Project folder", free > 1, "can be written; %.0f GB free" % free)
    except OSError as e:
        say("Project folder", False, "can't be written: %s" % e)
    out += programs()
    if not helpers.alive():
        say("Helpers", None, "asleep; they start with the next run or question")
    elif helpers.old_program():
        say("Helpers", False, "still work with older program files", "helpers")
    else:
        say("Helpers", True, "awake")
    old = old_files()
    if old:
        say("Old files", None, "%d MB of Hoghm 0.3 are still here, nothing uses them: %s" % (sum(size(d)[1] if d.is_dir() else d.stat().st_size for d in old) / 1e6, ", ".join(str(d) for d in old)), "old-files")
    runs = hoghm.runs_of(project)
    bad = [x["run"] for x in runs if x["status"] == "DAMAGED"]
    say("Runs", not bad, "%d, of them %d hidden%s" % (len(runs), sum(x["hidden"] for x in runs), "; can't be read: " + ", ".join(bad) if bad else ""))
    return out


def fix(name, project):
    import hoghm_helpers as helpers
    if name == "helpers":
        helpers.stop() if helpers.alive() else None
        until = time.time() + 25
        while helpers.alive() and time.time() < until:
            time.sleep(0.2)
        if helpers.alive():
            raise Trouble("The helpers' program doesn't end; somebody may still wait for an answer. Try again in a minute.")
        helpers.ensure(project)
        return "The helpers' program is started again."
    if name == "old-files":
        return drop_old_files()
    if name == "air-chat":
        return air_chat()
    if name == "air-hoghm":
        return air_hoghm()
    raise Trouble("There is no repair '%s'. There are: %s." % (name, ", ".join(FIXES)))


def hoghm_entry():
    """The program that Air starts for its agent "Hoghm", or None. Only this path is taken from the file."""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        args = json.loads(air.air_list().read_text(encoding="utf-8-sig"))["agent_servers"]["Hoghm"]["args"]
        return next((Path(x) for x in args if isinstance(x, str) and x.endswith("hoghm-air.py")), None)
    return None


def air_hoghm():
    """Air's own list gets the agent "Hoghm". Everything else in the list stays as it is."""
    f, there, python = air.air_list(), hoghm_home.home() / "bin" / "hoghm-air.py", hoghm_home.show()["python"]
    if not there.is_file():
        raise Trouble("This Hoghm is not installed in its home %s yet." % hoghm_home.home())
    if hoghm_entry() == there:
        return "Nothing to do: the agent \"Hoghm\" is in Air's list already."
    try:
        old = f.read_text(encoding="utf-8-sig") if f.is_file() else ""
        d = json.loads(old) if old.strip() else {}
        if not isinstance(d, dict) or not isinstance(d.setdefault("agent_servers", {}), dict):
            raise ValueError("it has an unexpected form")
    except (OSError, ValueError) as e:
        raise Trouble("Air's list %s can't be changed: %s. Nothing is changed." % (f, e))
    d["agent_servers"]["Hoghm"] = {"command": python, "args": ["-X", "utf8", "-B", str(there)], "env": {}, "use_idea_mcp": False, "use_custom_mcp": False}
    if old:
        f.with_name("%s.%s.bak" % (f.name, time.strftime("%Y%m%d-%H%M%S"))).write_text(old, encoding="utf-8")
    af.write_json(f, d)
    return "The agent \"Hoghm\" is in Air's list now%s. Please restart IDEA once." % (" (a backup is beside it)" if old else "")


def air_chat():
    """Air's own list gets one more chat type. The messages program lives outside the versions of Hoghm, because the list names its path."""
    f, there = relay_entry()
    if there and not relay_old(f):
        return "Nothing to do: \"Codex + messages\" is set up already."
    if there:  # the same place: Air's list and the waiting messages stay as they are
        for x in RELAY:
            (f.parent / x).parent.mkdir(exist_ok=True)
            if (f.parent / x).is_file():
                shutil.copyfile(f.parent / x, str(f.parent / x) + ".before")
            shutil.copyfile(HERE / "agent-relay" / x, f.parent / x)
        return "The messages program is renewed (%s). Please restart IDEA once." % f.parent
    node = air.node()
    if not node:
        raise Trouble("Node.js was not found. It comes with Air: start any Codex chat in Air once, then try again.")
    source, target = HERE / "agent-relay", air.relay_home()
    if not (source / "agent-relay.mjs").is_file():
        raise Trouble("The messages program is not part of this Hoghm (%s)." % source)
    shutil.copytree(source, target, dirs_exist_ok=True)
    r = subprocess.run([node, str(target / "install-air.mjs"), "codex"], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=air.NO_WINDOW)
    said = " ".join((r.stdout + r.stderr).decode("utf-8", "replace").split())
    if r.returncode:
        raise Trouble(said[-300:] or "It did not work.")
    return said[-300:]


def say_check(found):
    return "\n".join("%-5s %-15s %s%s" % ({True: "ok", False: "BAD", None: "note"}[x["ok"]], x["name"], x["text"], "  (repair: fix %s)" % x["fix"] if x["fix"] else "") for x in found)


def command(a):
    """hide, unhide, delete, doctor and fix on the command line."""
    import hoghm
    try:
        if a.cmd in ("hide", "unhide"):
            print(hide(a.run_dirs, a.cmd == "hide"))
        elif a.cmd == "delete":
            found = [size(whole(at_rest(run_folder(x)))) for x in a.run_dirs]
            what = "%d run%s, %d files, %.1f MB" % (len(found), "s" * (len(found) != 1), sum(n for n, _ in found), sum(b for _, b in found) / 1e6)
            if not a.yes:
                print("This would delete for good: %s. To do it, add --yes. The chats in Air and the files in the project stay." % what)
                return 0
            print(delete(a.run_dirs))
        elif a.cmd == "doctor":
            found = check(a.project or os.getcwd())
            print(json.dumps(found, ensure_ascii=False) if a.json else say_check(found))
        elif a.cmd == "fix":
            print(fix(a.what, Path(a.project or os.getcwd()).resolve()))
    except Trouble as e:
        raise hoghm.Problem(str(e))
    return 0
