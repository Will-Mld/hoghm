"""A plan from the talk with Hoghm: the user says what is wanted, Hoghm's agent writes the short plan into its answer, and this program makes it.

The agent writes no file and starts nothing. Its answer has a block:
    PLAN:
    { the short plan }
    END PLAN
or "PLAN instead RUN:" for a plan that takes the place of one that has not started. From that a workspace is made, the plan is checked, and it is offered: it stands under
Workflows and waits for the user's OK, like every other plan."""
import datetime, json, re, subprocess, sys
from pathlib import Path

import agent_flow as af
import hoghm_air as air
import hoghm_work as work

HERE = Path(__file__).resolve().parent
BLOCK = re.compile(r"(?ms)^[ \t]*`*PLAN(?: instead (\S+))?:`*[ \t]*\r?$\n(.*?)^[ \t]*`*END PLAN`*[ \t]*\r?$")
OPEN = re.compile(r"(?m)^[ \t]*`*PLAN(?: instead \S+)?:`*[ \t]*\r?$")
FIXES = 3        # times that the agent may correct a refused plan
TALK_HOURS = 2   # older questions belong to another wish


class Trouble(Exception):
    """Why the plan can't be made; the agent hears it and corrects it."""


def taken(text):
    """(the answer without its plan, the short plan or None, the run whose place it takes)."""
    found = list(BLOCK.finditer(text))
    if not found:
        if OPEN.search(text):
            raise Trouble("The plan has no line END PLAN after it.")
        return text, None, None
    if len(found) > 1:
        raise Trouble("An answer can hold one plan only.")
    m, body = found[0], re.sub(r"(?m)^[ \t]*```\w*[ \t]*\r?$", "", found[0].group(2)).strip()
    try:
        short = json.loads(body)
    except ValueError as e:
        raise Trouble("The plan is no valid JSON: %s" % e)
    if not isinstance(short, dict):
        raise Trouble("The plan must be one JSON object.")
    before, after = (re.sub(r"(?m)^[ \t]*```\w*[ \t]*\r?$", "", x) if x.count("```") % 2 else x for x in (text[:m.start()], text[m.end():]))
    return (before.rstrip() + "\n\n" + after.strip()).strip(), short, m.group(1)


def wish(project, said, now, old=""):
    """The user's own words, as the task of the workspace. said: the earlier talk (as history gives it); what came before the last plan belongs to that one."""
    words, limit = [], datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=TALK_HOURS)
    for x in reversed(said):
        if str(x.get("projectDir")) != str(project) or any(str(c.get("line", "")).startswith("plan ") for c in x["commands"]) or datetime.datetime.fromisoformat(x["at"]) < limit:
            break
        words.append(x["question"].strip())
    return "\n\n".join([old.strip()] * bool(old.strip()) + words[::-1] + [now.strip()]) + "\n"


def waiting(project, run):
    """The folder of a run whose plan has not started yet."""
    import hoghm
    x = next((x for x in hoghm.runs_of(project) if x["run"] == run), None)
    if not x:
        raise Trouble("There is no workflow '%s' in this project." % run)
    if hoghm.load_run(x["runDir"])[1].get("planApproved", True):
        raise Trouble("The workflow '%s' has started already, so another plan can't take its place. Write PLAN: without instead." % run)
    return x["runDir"]


def make(project, short, words, instead=None):
    """A workspace with the checked plan: {folder, name, title, instead}. Nothing is started, and a refused plan leaves nothing behind."""
    import hoghm
    old = waiting(project, instead) if instead else None
    if old:
        x = work.of_run(old, hoghm.load_run(old)[1])
        if x and x.get("task"):
            words = x["task"].strip() + "\n\n" + words

    def write(w):
        af.write_text(w / work.TASK, words)
        (w / "plan").mkdir()
        af.write_json(w / work.SHORT, short)
        return []
    try:
        x = work.new(Path(project) / ".hoghm" / "work", short.get("name") if isinstance(short.get("name"), str) else "work", write)
    except work.Trouble as e:
        raise Trouble(str(e))
    return {"folder": x["folder"], "name": Path(x["folder"]).name, "title": x["title"], "instead": old}


def offered(project, made):
    """The run of this workspace, or None. A program that was cut off may have left the old plan beside it: that one is put away now."""
    import hoghm
    there = work.runs(Path(made["folder"]), project)
    if not there:
        return None
    if made.get("instead") and not hoghm.load_run(made["instead"])[1].get("planApproved", True):
        hoghm.put_away(made["instead"], Path(there[0][0]).name)
    return str(there[0][0])


def offer(project, made):
    """Put the plan under Workflows, where it waits for the user's OK. Returns (done, what was said, the run's folder). Asked again after a crash, it finds the run that is there."""
    import hoghm
    why = "Hoghm gave no reason."
    try:
        run = offered(project, made)
        if not run:
            args = [sys.executable, "-X", "utf8", "-B", str(HERE / "hoghm.py"), "run", str(Path(made["folder"]) / work.PLAN), "--project", str(project), "--no-wait"]
            try:
                r = subprocess.run(args + (["--instead", made["instead"]] if made.get("instead") else []), stdin=subprocess.DEVNULL, capture_output=True, timeout=90, creationflags=air.NO_WINDOW)
                why = " ".join((r.stdout + r.stderr).decode("utf-8", "replace").split())[-300:] or why
            except (OSError, subprocess.SubprocessError) as e:
                why = str(e)[-300:]
            run = offered(project, made)  # it can be there although the program was too slow
    except (hoghm.Problem, OSError, ValueError, KeyError) as e:
        return False, str(e)[-300:], None
    return (True, "\"%s\" is under Workflows. Nothing works before you press Start there." % made["title"], run) if run else (False, why, None)
