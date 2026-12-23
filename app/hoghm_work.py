"""Workspaces: everything that belongs to one piece of work, in one folder. The demos and the examples of the Library are workspaces, and so is the folder in which Main makes a plan.

workspace.json {workspace: 1, name, title, about, needs}; TASK.md: the wish in the user's words; CONTEXT.md: what Main must know and has learned; plan/; talk.json: how the wish became the plan;
project/: the files that the agents work with (without it they work in the user's project); results/: what came out, in a workspace that was taken in from a file.

An opened one lies in PROJECT/.hoghm/work/NAME, a demo in PROJECT/.hoghm/demo/TIME. Where it has files of its own, its folder project is the project of its runs: agents may not write
below the .hoghm of their project, and so their rights and the notes about changed files are the same as everywhere.
A workspace of somebody else is data: all names and sizes are looked at before anything is written, its files stay in the new folder, and nothing is started."""
import contextlib, hashlib, itertools, json, os, re, shutil, subprocess, sys, threading, time
from pathlib import Path

import agent_flow as af
import hoghm_air as air
import hoghm_bus as bus
import hoghm_library as library
import hoghm_package as package
import hoghm_parts as parts

HERE = Path(__file__).resolve().parent
CARD, TASK, CONTEXT, TALK = "workspace.json", "TASK.md", "CONTEXT.md", "talk.json"
FOLDERS, PLAN, SHORT = ("plan", "project", "results"), "plan/plan.scenario.json", "plan/short.json"
PLAYED = "plan/played/"  # what the test agents say in a demo. Only Hoghm's own demos have it
DEMOS = ("checkers", "puzzle", "island")  # the first one counts when nobody chooses
SKIP = (".hoghm", ".git", "__pycache__", "node_modules")
MAIN, GUIDE = "main.json", "GUIDE.md"  # these two belong to this PC and are never saved into a file
CHAT = "Codex + messages"
LONGEST = 20000  # of a text that goes into a run's first event


class Trouble(Exception):
    """Something the user must know, said in one or two sentences."""


def controller():
    """The module with the controller. It imports this one, so it can't stand at the top."""
    import hoghm
    return hoghm


# ---------------------------------------------------------------- what is in a workspace
def read(path, kind, empty):
    """A JSON file of a workspace. What is missing or damaged counts as empty: a plan can do without it."""
    with contextlib.suppress(OSError, ValueError):
        x = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return x if isinstance(x, kind) else empty
    return empty


def words(path):
    with contextlib.suppress(OSError):
        return Path(path).read_text(encoding="utf-8-sig", errors="replace").strip()
    return ""


def card(w):
    """{name, title, about, needs} of a workspace, or of an example in the form of 0.5: only a short.json. Where there is no card, the plan says the title."""
    w, x = Path(w), {}
    for f in (w / CARD, w / PLAN, w / SHORT, w / "short.json"):
        x = {**{k: v for k, v in read(f, dict, {}).items() if k in ("title", "about", "needs") or f.name == CARD and k == "name" if isinstance(v, str)}, **x}
    return {"name": x.get("name") or w.name, "title": x.get("title") or w.name, "about": x.get("about", ""), "needs": x.get("needs", "")}


def works_in(w, project=None):
    """The folder in which the agents of this workspace work. project: the user's, for a workspace that lies outside of it."""
    mine = Path(w) / "project"
    return mine if mine.is_dir() else parts.seat(mine) if parts.seat(mine) != mine else Path(project or w)


def facts(w, project=None):
    w, x = Path(w), card(w)
    talk = [{"who": t["who"], "text": t["text"]} for t in read(w / TALK, list, []) if isinstance(t, dict) and t.get("who") in ("you", "main") and isinstance(t.get("text"), str)]
    return {"folder": str(w), "group": in_a_group(w), "title": x["title"], "about": x["about"], "needs": x["needs"], "plan": str(w / PLAN), "project": str(works_in(w, project)), "task": words(w / TASK), "talk": talk}


def in_a_group(w):
    """Do agents of this workspace's plan work as chats in Air? Then Air shows them together in one group, when Main starts the plan."""
    made, short = read(Path(w) / PLAN, dict, None), read(Path(w) / SHORT, dict, {})
    if made:
        return any(isinstance(a, dict) and a.get("where") == "air" for a in ((made.get("policies") or {}).get("agents") or {}).values())
    agents = short.get("agents") if isinstance(short.get("agents"), dict) else {}
    return any(isinstance(a, dict) and a.get("agent") == "codex" and not a.get("mcp") and a.get("where", "air") == "air" for a in agents.values())


def of(plan_path):
    """The workspace that a plan lies in, as a run keeps it: {folder, title, task, talk}, or None."""
    p = Path(plan_path).resolve()
    w = p.parent.parent
    if p.parent.name != "plan" or not ((w / CARD).is_file() or (w / TASK).is_file()):
        return None
    x = facts(w)
    return {"folder": x["folder"], "title": x["title"], "task": x["task"][:LONGEST], "talk": x["talk"] if len(json.dumps(x["talk"])) < LONGEST else []}


def of_run(run_dir, st):
    """The workspace of a run: noted when the run was made, or later, when a small one was made around it."""
    return st.get("workspace") or (read(Path(run_dir) / CARD, dict, None) if run_dir else None)


def demos():
    return [dict({k: v for k, v in card(HERE / "demo" / n).items() if k != "needs"}, group=in_a_group(HERE / "demo" / n)) for n in DEMOS]


# ---------------------------------------------------------------- open
def room(base, name):
    """A new folder NAME in base, or NAME-2, NAME-3 ...: never one that is there."""
    base.mkdir(parents=True, exist_ok=True)
    for i in itertools.count(1):
        with contextlib.suppress(FileExistsError):
            d = base / (name if i == 1 else "%s-%d" % (name, i))
            d.mkdir()
            return d


def inside_of(source):
    """{name in the workspace: file} of a workspace that lies in a folder. Only what belongs to one; links and strange names are refused, and so is too much."""
    found = {n: source / n for n in (CARD, TASK, CONTEXT, TALK) if (source / n).is_file()}
    if not (source / "plan").is_dir() and (source / "short.json").is_file():  # an example in the form of 0.5
        found[SHORT] = source / "short.json"
    for top in FOLDERS:
        for root, dirs, names in os.walk(source / top):
            dirs[:] = sorted(d for d in dirs if d not in SKIP)
            found.update({(Path(root) / n).relative_to(source).as_posix(): Path(root) / n for n in [*names, *(d for d in dirs if (Path(root) / d).is_symlink())]})
    bad = next((n for n, f in found.items() if f.is_symlink() or not f.is_file() or package.bad_name(n)), None)
    if bad:
        raise Trouble("This workspace can't be opened: '%s' is a link or has a name that can't be used everywhere." % bad)
    if len(found) > package.MAX_FILES or sum(f.stat().st_size for f in found.values()) > package.MAX_TOTAL:
        raise Trouble("This workspace can't be opened: it has too many or too big files (the limits are %d files, %d MB)." % (package.MAX_FILES, package.MAX_TOTAL // 1000000))
    return found


def own(source):
    """Is this one of the workspaces that come with Hoghm?"""
    return Path(source).resolve().parent in ((HERE / "demo").resolve(), (parts.LIBRARY / "examples").resolve())


def is_text(name):
    """Is this a text for Main and the agents? In such a text {project} and {workspace} stand for folders. The project's own files are never changed."""
    return name in (TASK, CONTEXT) or name.startswith("plan/") and name.lower().endswith((".md", ".txt", ".json"))


def fill(w, files):
    """Write {name: bytes} into the new folder w, with its real folders in the texts. With forward slashes: Windows takes them too, and they need no care in JSON."""
    for name, data in sorted(files.items(), key=lambda x: not x[0].startswith("project/")):  # these first: they decide where the agents work
        if is_text(name):
            with contextlib.suppress(UnicodeError):
                text = data.decode("utf-8")
                for word, folder in places(w).items():
                    text = text.replace(word, json.dumps(Path(folder).as_posix(), ensure_ascii=False)[1:-1] if name.endswith(".json") else Path(folder).as_posix())
                data = text.encode("utf-8")
        (w / name).parent.mkdir(parents=True, exist_ok=True)
        (w / name).write_bytes(data)


def places(w, run=None):
    """{word: folder}: the folders of a workspace. A saved one has the words in its texts, an opened one the folders."""
    return {"{project}": works_in(w), "{workspace}": Path(w), "{run}": Path(run or Path(w) / "results")}


def checked_plan(w):
    """Make the plan if there is only the short one, and check it. Returns notes for the user."""
    import hoghm_make
    h, notes = controller(), []
    if not (w / PLAN).is_file():
        if not (w / SHORT).is_file():
            raise Trouble("There is no plan in this workspace.")
        try:
            notes += hoghm_make.make(w / SHORT, h.check_plan)[2]
        except hoghm_make.BadPlan as e:
            raise Trouble(str(e))
    x = h.check_data(w / PLAN, works_in(w))
    if x["errors"]:
        raise Trouble("The plan of this workspace is refused:\n- " + "\n- ".join(x["errors"]))
    return list(dict.fromkeys(notes + x["warnings"]))


def new(base, name, write):
    """A new workspace: write(folder) fills it and returns notes. What can't be used leaves nothing behind."""
    name = re.sub(r"[^\w.\-]+", "-", str(name)).strip("-.")[:60]
    w = room(base, "work" if package.bad_name(name) else name)
    if base.parent.name == ".hoghm":
        controller().keep_out_of_git(base.parent)
    try:
        notes = write(w) + checked_plan(w)
    except BaseException as e:
        shutil.rmtree(w, ignore_errors=True)
        if isinstance(e, (OSError, ValueError, controller().Problem)):
            raise Trouble(str(e))
        raise
    return dict(facts(w), notes=notes)


def copied(source, base, name=None):
    """A copy of a workspace that lies in a folder."""
    source = Path(source).resolve()
    files = inside_of(source)
    back = package.own_folders(places(source)) if not own(source) else lambda t: t  # an opened one has its own folders in its texts
    x = new(base, name or card(source)["name"], lambda w: fill(w, {n: back(f.read_text(encoding="utf-8")).encode("utf-8") if is_text(n) else f.read_bytes()
                                                                     for n, f in files.items() if own(source) or not n.startswith(PLAYED)}) or [])
    return dict(x, notes=[]) if own(source) else x  # the notes are for the maker of a plan; of Hoghm's own the makers have read them


def taken_in(file, base):
    """A workspace from a file that 'workspace save' has written, or the plan of an older file: an exported plan, or a package of a run."""
    h = controller()
    try:
        data = package.read(file)
    except (OSError, ValueError) as e:
        raise Trouble("The file can't be read: %s" % e)
    if not isinstance(data, dict) or data.get("hoghmPlan") != 1 or not isinstance(data.get("title"), str):
        raise Trouble("This file is no workspace and no plan that Hoghm has saved: %s" % file)
    x = data.get("workspace")
    why = package.problem(data) if package.is_package(data) else None
    if x is not None and not why:
        files = x.get("files") if isinstance(x, dict) else None
        if not isinstance(files, dict) or not all(isinstance(x.get(k, ""), str) for k in ("name", "title", "about", "needs")):
            why = "its workspace is not in the right form"
        else:
            strange = next((n for n in files if n not in (TASK, CONTEXT, TALK) and not str(n).startswith(tuple(f + "/" for f in FOLDERS)) or str(n).startswith(PLAYED)), None)
            why = package.bad_files("file", files) or strange and "the file '%s' does not belong to a workspace" % str(strange)[:60]
    if why:
        raise Trouble("This file is refused: %s." % why)

    def write(w):
        if x is None:
            notes = h.import_plan(file, w / "plan")[1]
            if (w / "plan" / package.FOLDER).is_dir():
                os.replace(w / "plan" / package.FOLDER, w / "results")
            fill(w, {CARD: json.dumps({"workspace": 1, "name": w.name, "title": data["title"], "about": "", "needs": ""}, ensure_ascii=False, indent=1).encode("utf-8")})
            return [n.replace(str(w / "plan" / package.FOLDER), str(w / "results")) for n in notes]
        fill(w, {CARD: json.dumps({"workspace": 1, "name": w.name, **{k: x.get(k, "") for k in ("title", "about", "needs")}}, ensure_ascii=False, indent=1).encode("utf-8"),
                 **{n: t.encode("utf-8") for n, t in files.items()}})
        notes = package.write_results(data, w / "results") if package.is_package(data) else []
        return notes + (h.programs_in(read(w / PLAN, dict, {})) if (w / PLAN).is_file() else [])
    return new(base, (x or {}).get("name") or data["title"], write)


def open_it(what, project):
    """Open a workspace by its name (a demo or an example of the Library), its folder, or a saved file: a new copy in the project, with a checked plan. No model, nothing is started."""
    project = Path(project or os.getcwd()).resolve()
    if not project.is_dir():
        raise Trouble("The project folder is not there: %s" % project)
    base, example = project / ".hoghm" / "work", library.names("examples", project).get(str(what))
    if what in DEMOS or example:
        return copied(HERE / "demo" / what if what in DEMOS else example.parent, base)
    path = Path(what).expanduser()
    if not path.exists():
        raise Trouble("There is no workspace '%s'. Give the name of a demo (%s) or of an example (%s), a folder, or a file." % (what, ", ".join(DEMOS), ", ".join(library.names("examples", project)) or "none"))
    return copied(path, base) if path.is_dir() else taken_in(path, base)


def demo(home, name=None):
    """A fresh copy of a demo in home/demo/TIME."""
    if name and name not in DEMOS:
        raise Trouble("There is no demo '%s'. There are: %s." % (name, ", ".join(DEMOS)))
    return copied(HERE / "demo" / (name or DEMOS[0]), Path(home).resolve() / "demo", time.strftime("%Y%m%d-%H%M%S"))


# ---------------------------------------------------------------- save
def around(run_dir, plan, st):
    """A small workspace around the plan of a run that belongs to none. The run knows it from then on."""
    run_dir, name = Path(run_dir), plan.sd["scenarioId"]
    home, first = run_dir / "plan" / ("v%d" % st["planVersion"]), Path(st.get("planFile") or run_dir / "none")

    def write(w):
        shutil.copytree(home, w / "plan")
        os.replace(w / "plan" / "scenario.json", w / PLAN)
        for n in ("short.json", "made.json"):  # so that Main can change the plan in the way it was made
            if st["planVersion"] == 1 and first.name == Path(PLAN).name and first.with_name(n).is_file():
                shutil.copyfile(first.with_name(n), w / "plan" / n)
        af.write_json(w / CARD, {"workspace": 1, "name": w.name, "title": plan.sd["title"], "about": "", "needs": ""})
        return []
    w = Path(new(parts.seat(st["project"]) / ".hoghm" / "work", name, write)["folder"])
    af.write_json(run_dir / CARD, of(w / PLAN))
    return w


def belongs(what, make=True):
    """(workspace, run) of a folder that the user names. make: a run without a workspace gets a small one."""
    p, h = Path(what).resolve(), controller()
    if (p / "events.jsonl").is_file():
        try:
            plan, st = h.load_run(p)
        except h.Problem as e:
            raise Trouble(str(e))
        x = of_run(p, st)
        w = Path(x["folder"]) if x and Path(x["folder"]).is_dir() else around(p, plan, st) if make else None
        return w, p
    if (p / CARD).is_file() or (p / TASK).is_file():
        return p, None
    raise Trouble("This is neither the folder of a run nor of a workspace: %s" % p)


def runs(w, project=None):
    """[(folder, plan, state)] of the runs that belong to a workspace, the newest first."""
    h, found = controller(), []
    for f in {*parts.run_files(parts.seat(w / "project")), *parts.run_files(works_in(w, project))}:
        with contextlib.suppress(h.Problem, OSError, ValueError, KeyError, TypeError):
            with open(f, encoding="utf-8") as first:
                x = of_run(f.parent, json.loads(first.readline()))
            if x and Path(x["folder"]) == Path(w):
                found.append((f.parent, *h.load_run(f.parent)))
    return sorted(found, key=lambda x: x[2]["created"], reverse=True)


def save(what, out, hide=(), allow=()):
    """A workspace as one file: wish, context, plan, its own project files, and of its newest run the results, messages and decisions. Returns notes."""
    h, (w, run) = controller(), belongs(what)
    done = (run, *h.load_run(run)) if run else next((r for r in runs(w) if r[2].get("planApproved", True)), None)
    try:
        plan = h.export_plan(w / PLAN, works_in(w))
        data, (files, left) = h.package_of(done[0], works_in(w), *done[1:]) if done else plan, ({}, [])
        files.update({n: (w / n).read_text(encoding="utf-8") for n in (TASK, CONTEXT, TALK) if (w / n).is_file()})
        for top in FOLDERS if not done else FOLDERS[:2]:  # the newest results are in the package
            got, lost = package.collect(w / top, SKIP + (("played",) if top == "plan" else ()))
            if top == "project" and any(x["why"] in ("too many files", "the package would be too big") for x in lost):
                got, lost = {}, [{"name": "", "why": "too many or too big files"}]
            files.update({top + "/" + n: t for n, t in got.items()})
            left += [dict(x, name=(top + "/" + x["name"]).rstrip("/")) for x in lost]
        files.update({"plan/" + n: t for n, t in plan["texts"].items()})  # with the skills and instructions that the steps get
        data = dict(data, workspace={**card(w), "files": files, "notCarried": left})
        data = package.checked(data, places(w, done and done[0]), hide, allow)
    except (h.Problem, package.Refused, OSError, UnicodeError) as e:
        raise Trouble(str(e))
    why = package.bad_files("file", files)
    if why:
        raise Trouble("This workspace can't be saved as a file: %s." % why)
    af.write_json(out, data)
    return (["Not in the file: " + "; ".join("%s (%s)" % (x["name"], x["why"]) for x in left)] if left else []) + [
        package.LIMITS, "The check replaced %d text(s). Look at the file before you give it away." % data["check"]["hidden"]]


# ---------------------------------------------------------------- the Main chat
def default_model():
    """What a chat "Codex + messages" uses when nobody has chosen in Air: the settings of its Codex home. Nothing else of that file is looked at."""
    text = ("\n" + words(Path(air.codex_home() or os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml")).split("\n[")[0]
    found = dict(re.findall(r'^(model|model_reasoning_effort)\s*=\s*"([^"\n]+)"', text, re.M))
    return found.get("model", "gpt-6.2-sol"), found.get("model_reasoning_effort", "low" if "model" not in found else None)


def steps_of(plan):
    """The plan as short lines for Main."""
    h, out = controller(), []

    def behind(n):  # the steps right before it; what only starts, joins or repeats says nothing to a reader
        return [y for x in plan.before[n] for y in ([x] if plan.nodes[x]["kind"] in h.WORK | {"gate"} else behind(x))]
    for n in plan.order:
        d = plan.nodes[n]
        if d["kind"] in h.WORK or d["kind"] == "gate":
            back = next((x for x in plan.nodes if plan.back[x] and n in plan.before[x]), None)
            out.append("- %s: %s (%s)%s%s%s" % (n, d["title"], "the user decides" if d["kind"] == "gate" else h.who_does(plan, n), "; only if " + h.condition_text(d["condition"]) if d.get("condition") else "",
                                                "; after " + ", ".join(dict.fromkeys(behind(n))) if behind(n) else "",
                                                "; if it says no, back to %s, at most %d times" % (", ".join(plan.back[back]), plan.at_most(back)) if back else ""))
    return "\n".join(out)


def first_words(w, project, x):
    """What a new Main chat is told. project: the user's; x: facts about the workspace."""
    h = controller()
    try:
        plan = h.Plan(h.read_plan(x["plan"], x["project"])[0])
    except h.Problem as e:
        raise Trouble(str(e))
    guide = h.filled((parts.GUIDE / "START.md").read_text(encoding="utf-8"), project)
    af.write_text(w / GUIDE, guide)
    line = lambda *a: h.filled("{{hoghm}} ", project) + subprocess.list2cmdline(list(map(str, a)))  # noqa: E731
    known = runs(w, x["project"])
    waits = next((d for d, _, st in known if not st.get("planApproved", True) and not st["over"]), None)
    start = line("air-run", x["plan"], "--project", x["project"], *(("--instead", waits) if waits else ()))
    context = words(w / CONTEXT)
    return "\n\n".join(filter(None, [
        "%s\nYou are the Main chat for this piece of work: you speak with the user, and Hoghm runs the plan with other agents. Your guide follows; it holds for this whole chat (it is also in %s).\n\n<guide>\n%s\n</guide>" % (x["title"], w / GUIDE, guide.strip()),
        "Your workspace is the folder %s. What is in it:" % w,
        "TASK.md, the user's wish:\n%s" % (x["task"] or "(Nobody has written it down. Ask the user what this plan is for, and write the answer there.)"),
        "CONTEXT.md, what you must know, and what earlier Main chats have learned:\n%s" % (context or "(Nothing yet.)"),
        "plan/short.json and plan/plan.scenario.json, the plan. It is made and checked. Its steps:\n%s" % steps_of(plan),
        "The agents work in %s." % x["project"],
        "Runs of this plan so far, the newest first:\n" + "\n".join("- %s: %s" % (d, h.STATUS_WORDS[h.status_of(st)]) for d, _, st in known[:5]) if known else "This plan has not run yet.",
        "When the user has said yes in a later message, start it with this command, outside the sandbox: %s" % start,
        "In this turn start nothing, change nothing, and don't read files or run commands: everything you need for it is here. Say hello to the user in the language of the wish and in plain short words, without the names of files, commands or steps: "
        "the wish in your own words (one or two sentences)%s; the plan in three to six lines: who does what, what happens at the same time, what is repeated, where the user decides; "
        "the one or two questions whose answers matter most for this plan, if there are any. End by asking whether you should start." % (", and what is done already and is still open" if context and known else "")]))


def main_chat(what, project=None, again=False, look=False, seconds=180):
    """The Main chat of a workspace or of a run: {session, agent, listed, said}. It is a chat of Codex in the place where Air's chats "Codex + messages" are, in the user's project, so Air
    finds it there like one of its own. again: a fresh one, which reads what the old one has written down. look: only look; then "air" as what asks only about Air.
    old: Air starts another version of the messages program than the one of this Hoghm."""
    import hoghm_care
    import hoghm_helpers as helpers
    h, (relay, listed) = controller(), hoghm_care.relay_entry()
    old = listed and hoghm_care.relay_old(relay)
    if look and what == "air":
        return {"session": None, "agent": air.dynamic(CHAT), "listed": listed, "old": old, "said": None}
    w, run = belongs(what, make=listed and not look)
    mine = read(w / MAIN, dict, {}) if w else {}
    say = lambda x: {"session": x.get("session"), "agent": air.dynamic(CHAT), "listed": listed, "old": old, "said": x.get("said")}  # noqa: E731
    if mine.get("session") and not again or look or not listed:
        return say(mine)
    command, key = bus.agent_command("codex"), "main-" + hashlib.sha256(str(w).encode("utf-8")).hexdigest()[:12]
    if not command:
        raise Trouble("There is no Codex on this PC. %s" % helpers.GET["codex"])
    try:
        helpers.begin_talk(key)
    except helpers.Busy:
        raise Trouble("This Main chat is just being made. Look again in a minute.")
    try:
        x, (model, effort) = facts(w, h.load_run(run)[1]["project"] if run else project or os.getcwd()), default_model()
        project = parts.seat(x["project"]).resolve()
        text, until, stop = first_words(w, project, x), time.time() + seconds, threading.Event()
        with open(w / "main.log", "a", encoding="utf-8") as f:
            log = lambda m: f.write("%s %s\n" % (af.now(), m)) and f.flush()  # noqa: E731
            acp = af.Acp(command, dict(h.agent_env("codex", model, effort, beside_air=True), INITIAL_AGENT_MODE="read-only"), str(project), h.project_rights(project, w, log, reading=True), log)
            try:
                chat, _, problem, hello = h.open_session(acp, "codex", {"cwd": str(project), "mcpServers": []}, None, model, effort, until, stop, log)
                acp.request("session/prompt", {"sessionId": chat, "prompt": [{"type": "text", "text": text}]}, until, stop)
                if ((hello.get("agentCapabilities") or {}).get("sessionCapabilities") or {}).get("title") is not None:
                    with contextlib.suppress(af.AgentError, TimeoutError):  # without it the chat has its first line as its title, and that is the same words
                        acp.request("session/set_title", {"sessionId": chat, "title": card(w)["title"]}, time.time() + 10, stop)
                said = acp.last_words(0).strip()
            except TimeoutError:
                raise Trouble("Main did not answer within %d seconds. Try it again." % seconds)
            except af.AgentError as e:
                raise Trouble("Codex is not signed in for chats in Air. Open a chat \"%s\" there and sign in." % CHAT if "authentication required" in str(e).lower() else "Main could not be made: %s" % e)
            finally:
                acp.kill()
        if problem or not said:
            raise Trouble("Main could not be made: %s" % (problem or "it said nothing"))
        mine = {"session": chat, "said": said, "at": af.now(), "before": [*mine.get("before", []), *filter(None, [mine.get("session")])]}
        af.write_json(w / MAIN, mine)
        return say(mine)
    finally:
        helpers.end_talk(key)


def started_by(run_dir):
    """A chat in Air has started or continued a run of a workspace: from now on it is the Main chat of that workspace, whoever made it."""
    chat, h = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID"), controller()
    x = of_run(run_dir, h.load_run(run_dir)[1])
    if chat and x and Path(x["folder"]).is_dir():
        mine = read(Path(x["folder"]) / MAIN, dict, {})
        if mine.get("session") != chat:
            af.write_json(Path(x["folder"]) / MAIN, {"session": chat, "said": None, "at": af.now(), "before": [*mine.get("before", []), *filter(None, [mine.get("session")])]})


# ---------------------------------------------------------------- commands
def command(a):
    with contextlib.redirect_stdout(sys.stderr):  # what a check notes on the way is not the answer
        if a.cmd == "main":
            x = main_chat(a.run_dir, a.project, a.new, a.show)
        elif a.what == "open":
            x = open_it(a.run_dir, a.project)
        elif not a.out:
            raise Trouble("Say where the file should go: --out FILE")
        else:
            notes = save(a.run_dir, a.out, a.hide, a.allow)
    if a.cmd == "main":
        print(json.dumps(x, ensure_ascii=False) if a.json else x["said"] or (
            "The Main chat is %s." % x["session"] if x["session"] else "There is no Main chat for it yet." if x["listed"] else "Air has no chat type \"%s\" yet. Repair it with: fix air-chat" % CHAT))
    elif a.what == "open":
        print(json.dumps(x, ensure_ascii=False) if a.json else "\n".join(["Workspace: %s" % x["folder"], "Plan: %s" % x["plan"], "The agents work in: %s" % x["project"], *("Note: " + n for n in x["notes"])]))
    else:
        print(json.dumps({"file": str(Path(a.out).resolve()), "notes": notes}, ensure_ascii=False) if a.json else "\n".join(["Saved: %s" % Path(a.out).resolve(), *notes]))
    return 0
