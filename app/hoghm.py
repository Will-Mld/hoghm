#!/usr/bin/env python3
"""Hoghm: runs a plan of the form ScenarioDefinition.

The controller is a program, not a model. Inside a step the agent is free. Between steps the controller holds three things:
the order from the plan, the done check, and the gates (only Main opens them). It is also the message bus between the agents and Main.
Every event goes to events.jsonl first; the state is always what these events add up to. Standard library only.
"""
import argparse, contextlib, hashlib, html, json, os, queue, re, shutil, subprocess, sys, tempfile, threading, time, uuid
from pathlib import Path

sys.modules.setdefault("hoghm", sys.modules[__name__])  # started as a program this file is "__main__"; the other parts that import it must get this one, not a second copy
import agent_flow as af
import hoghm_bus as bus
import hoghm_edits as edits
import hoghm_home
import hoghm_air as air
import hoghm_context as context
import hoghm_package as package
import hoghm_parts as parts
import hoghm_places as places
import hoghm_work
from hoghm_bus import cut
from hoghm_flow import WORD, condition_text, parse_condition

HERE = Path(__file__).resolve().parent
CHECKER = Path(os.environ.get("HOGHM_CHECKER") or HERE.parent / "scenario-checker")
INSTANT = {"fan-out", "fan-in", "checkpoint", "terminal", "condition", "branch"}
WORK = {"agent", "tool", "deterministic-check"}
SUPPORTED = INSTANT | WORK | {"gate", "loop"}
PASSED = ("DONE", "SKIPPED")  # the plan goes on after such a step
ACTIONS = {"RESUME", "REWORK", "STOP"}
PLACE = re.compile(r"\{\{\s*([A-Za-z0-9_.:\-]+)\s*\}\}")
SAFE = re.compile(r"[A-Za-z][A-Za-z0-9._\-]{0,79}")
AGENT_TIMEOUT, TOOL_TIMEOUT = 1800, 600
OVER = ("DONE", "ENDED_BY_MAIN")
STATUS_WORDS = {"RUNNING": "running", "WAITING_FOR_MAIN": "waits for Main", "PAUSED": "paused", "STOPPED": "stopped", "DONE": "done", "ENDED_BY_MAIN": "ended by Main",
                "PLANNED": "planned", "DAMAGED": "damaged"}  # for people
MAX_MESSAGES, MAX_TO_MAIN, MAX_SYNC = 10, 10, 100  # per attempt of a step
REMINDERS = 2  # new turns in a row for an agent that stopped too early, before its step fails
WITH = ("mcp", "skills", "instructions")  # what an agent or a step of the plan can name
GREETING = {"protocolVersion": 1, "clientCapabilities": {}, "clientInfo": {"name": "hoghm", "version": "1"}}
LATE_GROUP = 60      # seconds after the end of a run in which the user can still allow its group in Air
ANSWER_TIME = 600    # seconds in which the user can answer Air's question about moving a chat into the group
ANSWER_LOOK = float(os.environ.get("HOGHM_ANSWER_LOOK") or 5)  # seconds between two looks whether they did
MAX_HEARD = 40      # how often the supervisor is woken in one run
MAX_ADVICE = 3      # messages that it may send each time
HELPER_LIMIT = 1200  # seconds: then an agent goes on without the helper's answer
HELPER_AGAIN = 10  # seconds: then a question that could not be saved is tried again
PATIENCE = 10   # seconds: an agent that ended its turn early may be waiting for news of another one that still works


class Problem(Exception):
    """Something the user must know, said in one sentence."""


class NotYet(Problem):
    """An agent can send this again at once, better."""


def patient(do):
    """On Windows a reader or a virus scanner can hold a file for a moment. Try again for up to 5 seconds."""
    for i in range(100):
        try:
            return do()
        except PermissionError:
            if i == 99:
                raise
            time.sleep(0.05)


# ---------------------------------------------------------------- conditions
def holds(text, st):
    """A condition about a step that was skipped, or has no outcome, doesn't hold."""
    said = lambda n: st["nodes"][n].get("outcome")
    return all(said(n) is not None and (said(n) in words) != no for n, no, words in parse_condition(text))


# ---------------------------------------------------------------- the plan
class Plan:
    def __init__(self, sd):
        self.sd = sd
        self.nodes = {n["nodeId"]: n for n in sd["nodes"]}
        self.gates = {g["gateId"]: g for g in sd.get("gates") or []}
        self.roles = {r["roleId"]: r for r in sd.get("roles") or []}
        self.tools = {t["toolId"]: t for t in sd.get("tools") or []}
        self.artifacts = {a["artifactId"]: a for a in sd.get("artifacts") or []}
        self.before = {n: [] for n in self.nodes}
        self.after = {n: [] for n in self.nodes}
        self.back = {n: [] for n in self.nodes}  # loop step -> the steps that work again
        self.only_if = {}  # (from, to) -> condition of that edge
        for e in sd["edges"]:
            if e["type"] == "loop-back":
                self.back[e["from"]].append(e["to"])
                continue
            if e.get("condition"):
                self.only_if[e["from"], e["to"]] = e["condition"]
            if e["from"] not in self.before[e["to"]]:
                self.before[e["to"]].append(e["from"])
                self.after[e["from"]].append(e["to"])
        self.maker = {o: n for n, d in self.nodes.items() for o in d.get("outputs") or []}
        self.max_parallel = (sd.get("policies") or {}).get("maxParallel", 2)
        self.max_messages = (sd.get("policies") or {}).get("maxMessages", MAX_MESSAGES)
        self.concerns = (sd.get("policies") or {}).get("checks") if isinstance((sd.get("policies") or {}).get("checks"), dict) else {}  # step: {"card": ..., "of": [steps]}
        self.supervisor = (sd.get("policies") or {}).get("supervisor")  # a helper that hears what the agents write to each other
        self.order = self._sort()

    def outcomes(self, n):
        """The words with which a step can end, or None. A gate: the choices of its question."""
        d = self.nodes[n]
        if d["kind"] == "gate":
            return next((q["choices"] for q in self.gates[d["gateRef"]].get("questions") or [] if q["answerMode"] == "choice"), None)
        return ((self.sd.get("policies") or {}).get("outcomes") or {}).get(n)

    def asks(self, gid):
        """What the plan says about a question: {"why", "pick": the step whose numbered list the user can tick}."""
        return ((self.sd.get("policies") or {}).get("asks") or {}).get(gid) or {}

    def at_most(self, loop):
        """How many times a loop goes back. maxIterations counts the first time too."""
        return self.nodes[loop]["loop"]["maxIterations"] - 1

    def checks(self, loop):
        """The steps whose outcome decides whether a loop is over."""
        return [ref for ref, _, _ in parse_condition(self.nodes[loop]["loop"]["stopCondition"])]

    def gates_in(self, names):
        return [self.nodes[n]["gateRef"] for n in self.order if n in names and self.nodes[n]["kind"] in ("gate", "loop") and self.nodes[n].get("gateRef")]

    def reset_by(self, redo):
        """The steps that start again when these do, in the order of the plan."""
        names = set(redo).union(*[self.downstream(r) for r in redo])
        return [n for n in self.order if n in names]

    def around(self, n):
        """The loops that this step is inside of: when something in there starts again, these loops still count the same round."""
        return [x for x in self.order if self.back[x] and x != n and n in self.upstream(x) and n in self.reset_by(self.back[x])]

    def given(self, n, what):
        """What an agent step gets with it: 'mcp' (names of the plan's tool servers), 'skills' or 'instructions'. First its agent's, then its own."""
        ref, policies = self.roles[self.nodes[n]["roleRef"]].get("policyRef"), self.sd.get("policies") or {}
        both = ((policies["agents"][ref.split(".", 1)[1]].get(what) or []) if ref else []) + ((policies.get("with") or {}).get(n, {}).get(what) or [])
        return list(dict.fromkeys(both))

    def checks_of(self, n):
        """The checks that look at the work of this step."""
        return [c for c, x in self.concerns.items() if n in x["of"]]

    def servers(self, n):
        return self.given(n, "mcp")

    def session(self, n):
        """The session in which the agent of a step works: the same text for all who share it, None = a new one for every attempt."""
        want = ((self.sd.get("policies") or {}).get("sessions") or {}).get(n, "same")
        return {"same": "step:" + n, "new": None}.get(want, "name:" + want)

    def _sort(self):
        """Steps in an order where every step comes after the steps it needs. Shorter than the plan = there is a circle."""
        left = {n: len(b) for n, b in self.before.items()}
        ready, out = [n for n in self.nodes if not left[n]], []
        while ready:
            n = ready.pop(0)
            out.append(n)
            for m in self.after[n]:
                left[m] -= 1
                if not left[m]:
                    ready.append(m)
        return out

    def _walk(self, start, links):
        seen, todo = set(), list(links[start])
        while todo:
            n = todo.pop()
            if n not in seen:
                seen.add(n)
                todo += links[n]
        return seen

    def upstream(self, n):
        return self._walk(n, self.before)

    def downstream(self, n):
        return self._walk(n, self.after)

    def agent(self, n):
        """adapter, model, effort of an agent step."""
        role = self.roles[self.nodes[n]["roleRef"]]
        cfg = {}
        if role.get("policyRef"):
            cfg = self.sd["policies"]["agents"][role["policyRef"].split(".", 1)[1]]
        return role.get("adapter"), cfg.get("model"), cfg.get("effort")

    def card(self, n):
        """The name of the Library's agent that does this step, for example "reviewer", or None."""
        d = self.nodes[n]
        ref = self.roles[d["roleRef"]].get("policyRef") if d["kind"] == "agent" else None
        return ((self.sd.get("policies") or {}).get("agents") or {}).get(ref[7:], {}).get("card") if ref and ref.startswith("agents.") else None

    def location(self, n):
        role = self.roles[self.nodes[n]["roleRef"]]
        ref = role.get("policyRef")
        cfg = self.sd.get("policies", {}).get("agents", {}).get(ref[7:], {}) if ref and ref.startswith("agents.") else {}
        return cfg.get("where", "direct")

    def budget(self, n, key, default):
        return (self.nodes[n].get("budget") or {}).get(key, default)


def basic_errors(sd):
    """The shape the controller needs. Runs always, also where ScenarioRunner's own checker is not available."""
    errs = []
    if not isinstance(sd, dict):
        return ["The plan must be a JSON object."]
    need = {"nodes": ("nodeId", "kind", "phase", "title"), "edges": ("edgeId", "from", "to", "type"), "gates": ("gateId", "allowedControlActions"),
            "roles": ("roleId", "kind"), "tools": ("toolId",), "artifacts": ("artifactId", "path")}
    for key, fields in need.items():
        items = sd.get(key, [])
        if not isinstance(items, list) or (key == "nodes" and not items):
            errs.append("'%s' must be a list%s." % (key, " with at least one step" if key == "nodes" else ""))
            continue
        seen = set()
        for i, it in enumerate(items):
            bad = [f for f in fields if not isinstance(it, dict) or not it.get(f)]
            if bad:
                errs.append("%s number %d has no %s." % (key, i + 1, ", ".join(bad)))
            elif not isinstance(it[fields[0]], str) or not SAFE.fullmatch(it[fields[0]]):
                errs.append("%s: '%s' is not a usable name (a letter first, then letters, digits, '.', '_' or '-')." % (key, it[fields[0]]))
            elif it[fields[0]].lower() in seen:
                errs.append("%s: '%s' is used twice." % (key, it[fields[0]]))
            else:
                seen.add(it[fields[0]].lower())
    if not isinstance(sd.get("title"), str) or not SAFE.fullmatch(str(sd.get("scenarioId"))):
        errs.append("The plan needs a 'title' and a usable 'scenarioId'.")
    for key in ("policies", "parameters"):
        if not isinstance(sd.get(key, {}), dict):
            errs.append("'%s' must be an object." % key)
    if errs:
        return errs
    ids = {n["nodeId"] for n in sd["nodes"]}
    for e in sd.get("edges", []):
        errs += ["Edge '%s' names the unknown step '%s'." % (e["edgeId"], e[k]) for k in ("from", "to") if e[k] not in ids]
    for key, name in (("roleRef", "roles"), ("toolRef", "tools"), ("gateRef", "gates")):
        known = {x[need[name][0]] for x in sd.get(name, [])}
        errs += ["Step '%s' names the unknown %s '%s'." % (n["nodeId"], name[:-1], n[key]) for n in sd["nodes"] if n.get(key) and n[key] not in known]
    known = {a["artifactId"] for a in sd.get("artifacts", [])}
    for n in sd["nodes"]:
        errs += ["Step '%s' names the unknown artifact '%s'." % (n["nodeId"], o) for o in n.get("outputs") or [] if o not in known]
    if sd.get("entryNodeId") not in ids:
        errs.append("'entryNodeId' must name a step.")
    return errs


def scenario_runner_errors(sd):
    """ScenarioRunner's own checker. Returns None when it can't run here (it needs the jsonschema package)."""
    if not (CHECKER / "scripts" / "validate_scenario_contracts.py").is_file():
        return None
    sys.path.insert(0, str(CHECKER))
    old, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # the release folder stays untouched
    try:
        from scripts import validate_scenario_contracts as v
        return v.schema_errors(sd, v.load("schemas/scenario-definition.schema.json")) or v.semantic_errors(sd)
    except ImportError:
        return None
    finally:
        sys.path.remove(str(CHECKER))
        sys.dont_write_bytecode = old


def inside(path, base):
    """Also when one of them is written with a link in it, as /tmp on a Mac."""
    for name in (os.path.abspath, os.path.realpath):
        p, b = os.path.normcase(name(path)), os.path.normcase(name(base))
        if p == b or p.startswith(b.rstrip(os.sep) + os.sep):
            return True
    return False


def without_mark(text):
    """A task without the line that says that `make` has written the file."""
    return re.sub(r"\A<!--.*?-->\s*", "", text)


def plain_path(p):
    """A relative path that stays inside its folder, on Windows and on Linux."""
    return isinstance(p, str) and bool(p) and not re.match(r"^([A-Za-z]:|[\\/])", p) and ".." not in re.split(r"[\\/]", p)


def check_plan(sd, plan_dir, project=None):
    """Returns (errors, warnings), each a list of sentences. A plan with errors never starts."""
    errs, warn = basic_errors(sd), []
    if errs:
        return errs, warn
    sr = scenario_runner_errors(sd)
    if sr is None and CHECKER.is_dir():  # where it was never installed, this would only worry the reader
        warn.append("ScenarioRunner's checker can't run here (it needs the Python package jsonschema), so only Hoghm's own checks ran.")
    if sr:
        return ["ScenarioRunner's checker: " + e for e in sr], warn
    E, plan = errs.append, Plan(sd)
    # what this stage can't do is refused, never skipped silently
    for n in plan.nodes.values():
        if n["kind"] not in SUPPORTED:
            E("Step '%s' is of the kind '%s'. Hoghm can't run it yet." % (n["nodeId"], n["kind"]))
        if n.get("conditionalBreak") and n["kind"] in SUPPORTED:
            E("Step '%s' has 'conditionalBreak', which Hoghm can't use yet." % n["nodeId"])
        if bool(n.get("loop")) != (n["kind"] == "loop"):
            E("Step '%s': the kind 'loop' and the field 'loop' belong together." % n["nodeId"])
        unused = [f for f in ("permissions", "procedureRefs", "resultSchemaRef", "knowledgeActions", "coordination", "controlLifecycle") if n.get(f)]
        if unused:
            warn.append("Step '%s': not used yet: %s." % (n["nodeId"], ", ".join(unused)))
    for e in sd["edges"]:
        if e["type"] == "loop-back" and plan.nodes[e["from"]]["kind"] != "loop":
            E("Edge '%s': only a step of the kind 'loop' can go back." % e["edgeId"])
        elif e["type"] == "branch" and not e.get("condition"):
            E("Edge '%s' is a branch without a condition." % e["edgeId"])
    unused = [f for f in ("pointers", "ledgers", "budgets", "branches", "logicalSlices", "knowledge", "coordination", "controlLifecycle") if sd.get(f)]
    unused += ["policies." + k for k in sd.get("policies") or {} if k not in ("maxParallel", "agents", "maxMessages", "outcomes", "mcp", "with", "sessions", "supervisor", "asks", "checks")]
    if unused:
        warn.append("Not used yet: %s." % ", ".join(unused))
    if check_with(sd, plan, E):
        return errs, warn
    if len(plan.order) < len(plan.nodes):
        E("The plan has a circle: %s." % ", ".join(sorted(set(plan.nodes) - set(plan.order))))
        return errs, warn
    for n in plan.nodes:
        if not plan.before[n] and n != sd["entryNodeId"]:
            E("Nothing leads to step '%s'." % n)
    check_flow(plan, E, warn.append)
    mp = plan.max_parallel
    if not isinstance(mp, int) or isinstance(mp, bool) or mp < 1:
        E("policies.maxParallel must be a whole number of 1 or more.")
    mm = plan.max_messages
    if not isinstance(mm, int) or isinstance(mm, bool) or mm < 0:
        E("policies.maxMessages must be a whole number of 0 or more (0 = the agents don't write to each other).")
    if plan.supervisor is not None:
        import hoghm_helpers as helpers
        if not isinstance(plan.supervisor, str) or plan.supervisor in plan.nodes:
            E("policies.supervisor must be the name of a helper, not of a step.")
        elif project and plan.supervisor not in helpers.on_call(project, plan.supervisor):
            E("The supervisor '%s' is not there: it needs a card in a Library, with \"listens\": true." % plan.supervisor)
    for n in plan.nodes:
        if n.lower() in ("main", "controller", "all"):
            E("A step can't have the name '%s': messages use it." % n)
    # files
    paths = {}
    for a in plan.artifacts.values():
        if not plain_path(a["path"]):
            E("Artifact '%s': the path must stay inside its folder: %s" % (a["artifactId"], a["path"]))
            continue
        key = os.path.normpath(a["path"].replace("\\", "/")).replace("\\", "/").lower()
        if any(key.startswith(old + "/") or old.startswith(key + "/") for old in paths):
            E("Artifact '%s': its path conflicts with another artifact path." % a["artifactId"])
        if key in paths:
            E("Artifacts '%s' and '%s' have the same path." % (paths[key], a["artifactId"]))
        paths[key] = a["artifactId"]
        if a["artifactId"] not in plan.maker and project and not (Path(project) / a["path"]).is_file():
            E("No step makes artifact '%s', and the project has no file %s." % (a["artifactId"], a["path"]))
    made = {}
    for n, d in plan.nodes.items():
        if d.get("outputs") and d["kind"] not in WORK:
            E("Step '%s' of the kind '%s' can't make files." % (n, d["kind"]))
        for o in d.get("outputs") or []:
            if o in made:
                E("Steps '%s' and '%s' both make artifact '%s'." % (made[o], n, o))
            made[o] = n
    # steps
    kinds, ags = bus.REAL + bus.TEST, (sd.get("policies") or {}).get("agents") or {}
    for name, cfg in (ags.items() if isinstance(ags, dict) else []):
        bad = [k for k, v in cfg.items() if k not in WITH and (k not in ("model", "effort", "where", "card") or not isinstance(v, str))] if isinstance(cfg, dict) else ["(not an object)"]
        if bad:
            E("policies.agents.%s: only the texts 'model', 'effort', 'where' and 'card' and the lists 'mcp', 'skills' and 'instructions' are known, not %s." % (name, ", ".join(bad)))
        if isinstance(cfg, dict) and cfg.get("where", "direct") not in ("air", "direct"):
            E("policies.agents.%s.where must be air or direct." % name)
    for n, d in plan.nodes.items():
        b = d.get("budget") or {}
        for k, v in b.items():
            if k not in ("timeoutSeconds", "retries"):
                E("Step '%s': unknown budget field '%s'. Known: timeoutSeconds, retries." % (n, k))
            elif isinstance(v, bool) or not isinstance(v, (int, float) if k == "timeoutSeconds" else int) or v < 0 or (k == "timeoutSeconds" and v == 0):
                E("Step '%s': budget.%s is not a usable number." % (n, k))
        names = set()
        for i in d.get("inputs") or []:
            names.add(i["name"])
            if i["sourceType"] == "artifact":
                if i["sourceRef"] in plan.maker and plan.maker[i["sourceRef"]] not in plan.upstream(n):
                    E("Step '%s' reads artifact '%s', but step '%s' that makes it does not come before it." % (n, i["sourceRef"], plan.maker[i["sourceRef"]]))
            elif i["sourceType"] == "node-output":
                if i["sourceRef"] not in plan.upstream(n):
                    E("Step '%s' reads the output of '%s', which does not come before it." % (n, i["sourceRef"]))
            elif i["sourceType"] == "parameter":
                if i["sourceRef"] not in (sd.get("parameters") or {}):
                    E("Step '%s' uses the unknown parameter '%s'." % (n, i["sourceRef"]))
            else:
                E("Step '%s': input '%s' comes from '%s', which Hoghm can't use yet." % (n, i["name"], i["sourceType"]))
        if d["kind"] == "agent":
            role = plan.roles.get(d.get("roleRef"))
            if not role or role["kind"] != "agent-cli":
                E("Agent step '%s' needs a role of the kind 'agent-cli'." % n)
            else:
                if role.get("adapter") not in kinds:
                    E("Step '%s': unknown agent '%s'. Known: %s." % (n, role.get("adapter"), ", ".join(sorted(kinds))))
                location = plan.location(n)
                if location not in ("air", "direct"):
                    E("Step '%s': where must be air or direct." % n)
                elif location == "air" and role.get("adapter") not in ("codex", "agy", "copilot"):
                    E("Step '%s': this agent cannot work in Air." % n)
                elif location == "air" and role.get("adapter") in ("agy", "copilot"):
                    warn.append("Step '%s': %s is not tried in Air yet." % (n, role.get("adapter")))
                ref = role.get("policyRef")
                if ref and not (ref.startswith("agents.") and isinstance(ags, dict) and ref[7:] in ags):
                    E("Role '%s': there is no policies.%s." % (role["roleId"], ref))
            if not d.get("outputs"):
                E("Agent step '%s' makes no file. Without one the controller can't see that it is done." % n)
            t = d.get("promptTemplate")
            if not plain_path(t) or not (Path(plan_dir) / t).is_file():
                E("Agent step '%s': there is no prompt file '%s' next to the plan." % (n, t))
            else:
                for ref in PLACE.findall((Path(plan_dir) / t).read_text(encoding="utf-8")):
                    if ref not in names and not (ref.startswith("out:") and ref[4:] in (d.get("outputs") or [])):
                        E("Prompt of step '%s': {{%s}} is neither an input name nor out:<artifact> of this step." % (n, ref))
        if d["kind"] in ("tool", "deterministic-check"):
            t = plan.tools.get(d.get("toolRef"))
            if not t or not t.get("command"):
                E("Step '%s' needs a tool with a command." % n)
            elif t.get("effect") == "external-write" and not any(plan.nodes[p]["kind"] == "gate" for p in plan.before[n]):
                warn.append("Step '%s' changes something outside this PC and has no gate right before it." % n)
        if d["kind"] == "agent" and plan.roles.get(d.get("roleRef"), {}).get("policyRef") and not any("policies.agents" in x for x in errs):
            needed = [(x.get("env") if isinstance(x, dict) else None) for x in (plan.sd["policies"]["mcp"][name] for name in plan.servers(n))]
            missing = [v for names_of in needed if isinstance(names_of, list) for v in names_of if isinstance(v, str) and v not in os.environ]
            if plan.servers(n) and plan.location(n) == "air":
                E("Step '%s': a chat in Air gets its tool servers from Air's own settings. Let this agent work directly (where: direct), or take 'mcp' away." % n)
            if missing:
                warn.append("Step '%s': the environment variable %s for its tool server is not set here." % (n, ", ".join(missing)))
    if not errs:
        check_parts(plan, plan_dir, project, E, warn.append)
        check_sessions(plan, E)
    # gates
    users = {}
    for n, d in plan.nodes.items():
        if d["kind"] in ("gate", "loop") and d.get("gateRef"):
            if d["gateRef"] in users:
                E("Gate '%s' is used by two steps." % d["gateRef"])
            users[d["gateRef"]] = n
        elif d["kind"] == "gate":
            E("Gate step '%s' names no gate." % n)
    for gid, n in users.items():
        g = plan.gates[gid]
        allowed = set(g["allowedControlActions"])
        if "RESUME" not in allowed:
            E("Gate '%s' can never be passed: RESUME is not allowed." % gid)
        if allowed - ACTIONS:
            warn.append("Gate '%s': not possible yet: %s." % (gid, ", ".join(sorted(allowed - ACTIONS))))
        for q in g.get("questions") or []:
            if q["answerMode"] not in ("free-form", "choice"):
                E("Gate '%s': the answer mode '%s' is not possible yet." % (gid, q["answerMode"]))
            if q["answerMode"] == "choice" and not q.get("choices"):
                E("Gate '%s': question '%s' has no choices." % (gid, q["questionId"]))
            for b in q.get("bindings") or []:
                if b["useAs"] in ("artifact-reference", "graph-amendment-proposal"):
                    E("Gate '%s': an answer used as '%s' is not possible yet." % (gid, b["useAs"]))
                if b["targetId"] not in plan.downstream(n):
                    E("Gate '%s': the answer goes to '%s', which is not an agent step after this gate." % (gid, b["targetId"]))
        for r in g.get("requiredArtifactRefs") or []:
            if r in plan.maker and plan.maker[r] not in plan.upstream(n):
                E("Gate '%s' needs artifact '%s', which is not made before it." % (gid, r))
    return errs, warn


def check_with(sd, plan, E):
    """The form of everything that a step can get with it. Returns whether something is wrong: then the other checks can't read it."""
    policies, bad = sd.get("policies") or {}, []
    agents = policies.get("agents") or {}
    lists = [("policies.agents.%s" % k, v) for k, v in agents.items() if isinstance(v, dict)] if isinstance(agents, dict) else []
    for field in ("with", "sessions"):
        x = policies.get(field, {})
        if not isinstance(x, dict) or not all(k in plan.nodes and plan.nodes[k]["kind"] == "agent" for k in x):
            bad.append("policies.%s must be an object whose names are agent steps of the plan." % field)
    if not bad:
        for n, x in (policies.get("with") or {}).items():
            if not isinstance(x, dict) or set(x) - set(WITH):
                bad.append("policies.with.%s: only the lists 'mcp', 'skills' and 'instructions' are known." % n)
            else:
                lists.append(("policies.with.%s" % n, x))
        for n, x in (policies.get("sessions") or {}).items():
            if not isinstance(x, str) or not SAFE.fullmatch(x) or x not in ("same", "new") and x.lower() in ("same", "new"):
                bad.append("policies.sessions.%s must be same, new, or a name that several steps share." % n)
    checks = policies.get("checks") or {}
    for c, x in checks.items() if isinstance(checks, dict) else [("", None)]:
        if not isinstance(x, dict) or c not in plan.nodes or not isinstance(x.get("of"), list) or not x["of"] or not all(plan.nodes.get(n, {}).get("kind") == "agent" for n in x["of"]) or places.bad_card(x.get("card")):
            bad.append("policies.checks.%s must name a check of the Library and, in 'of', agent steps of the plan." % c)
    asks = policies.get("asks") or {}
    for gid, x in asks.items() if isinstance(asks, dict) else [("", None)]:
        if gid not in plan.gates or not isinstance(x, dict) or set(x) - {"why", "pick"} or not all(isinstance(v, str) and v.strip() for v in x.values()):
            bad.append("policies.asks must be an object: a gate of the plan and its 'why' (a text) and 'pick' (a step).")
        elif "pick" in x and not (gate_node(plan, gid) and x["pick"] in plan.upstream(gate_node(plan, gid)) and plan.nodes[x["pick"]]["kind"] == "agent"):
            bad.append("policies.asks.%s: 'pick' must be an agent step before the question." % gid)
    for where, x in lists:
        for k in WITH:
            if not isinstance(x.get(k, []), list) or not all(isinstance(v, str) and v.strip() for v in x.get(k, [])):
                bad.append("%s.%s must be a list of texts." % (where, k))
            elif k == "mcp" and not all(v in (policies.get("mcp") or {}) for v in x.get(k, [])):
                bad.append("%s.mcp must be a list of names from policies.mcp." % where)
    for x in bad:
        E(x)
    return bool(bad)


def check_parts(plan, plan_dir, project, E, W):
    """Is every skill and every instruction file there? Without the project we can't know it yet."""
    slugs = {}
    for n in [n for n in plan.order if plan.nodes[n]["kind"] == "agent"]:
        for kind in parts.KINDS:
            for name in plan.given(n, kind):
                if slugs.setdefault((kind, parts.slug(name).lower()), name) != name:
                    E("Step '%s': the names '%s' and '%s' are too much alike." % (n, name, slugs[kind, parts.slug(name).lower()]))
                found = parts.find(kind, name, plan_dir, project)
                what = "skill '%s' (a folder with SKILL.md)" % name if kind == "skills" else "instruction file '%s'" % name
                if not found:
                    (E if project else W)("Step '%s': the %s was not found%s." % (n, what, "" if project else " here; maybe it is in the project"))
                elif kind == "skills" and parts.too_big(found):
                    E("Step '%s': the %s is too big (%s)." % (n, what, parts.too_big(found)))


def check_sessions(plan, E):
    """Steps that share a session are one agent: the same program and model, and never two of them at the same time."""
    shared = {}
    for n in [n for n in plan.order if plan.nodes[n]["kind"] == "agent"]:
        if (plan.session(n) or "").startswith("name:"):
            shared.setdefault(plan.session(n)[5:], []).append(n)
    for name, steps in shared.items():
        for i, a in enumerate(steps):
            for b in steps[i + 1:]:
                if (plan.agent(a), plan.location(a)) != (plan.agent(b), plan.location(b)):
                    E("Steps '%s' and '%s' share the session '%s', so they need the same agent, model and effort." % (a, b, name))
                if a not in plan.upstream(b):
                    E("Steps '%s' and '%s' share the session '%s' but could run at the same time. One must come after the other." % (a, b, name))


def check_flow(plan, E, W):
    """Outcomes, conditions, loops and tool servers."""
    policies = plan.sd.get("policies") or {}
    outcomes, servers = policies.get("outcomes") or {}, policies.get("mcp") or {}
    if not isinstance(outcomes, dict) or not isinstance(servers, dict):
        return E("policies.outcomes and policies.mcp must be objects.")
    for n, words in outcomes.items():
        if n not in plan.nodes or plan.nodes[n]["kind"] not in WORK:
            E("policies.outcomes: '%s' is not a working step." % n)
        elif not isinstance(words, list) or len(words) < 2 or not all(isinstance(w, str) and WORD.fullmatch(w) for w in words) or len({w.casefold() for w in words}) < len(words):
            E("policies.outcomes.%s must be a list of at least two different words." % n)

    def condition(where, text, step, allow_self=False):
        try:
            terms = parse_condition(text)
        except ValueError:
            return E("%s: Hoghm can't read the condition '%s'. Write it like: STEP is WORD, or STEP is [\"WORD\", \"WORD\"], joined with 'and'." % (where, text))
        for ref, _, words in terms:
            if ref not in plan.nodes or (not (allow_self and ref == step) and ref not in plan.upstream(step)):
                E("%s: the condition asks about '%s', which does not come before it." % (where, ref))
            elif not plan.outcomes(ref):
                E("%s: step '%s' has no outcome to ask about. Give it words in policies.outcomes, or choices if it is a gate." % (where, ref))
            elif set(words) - set(plan.outcomes(ref)):
                E("%s: step '%s' never ends with %s, only with %s." % (where, ref, ", ".join(sorted(set(words) - set(plan.outcomes(ref)))), ", ".join(plan.outcomes(ref))))
    for (a, b), text in plan.only_if.items():
        condition("Edge from '%s' to '%s'" % (a, b), text, a, allow_self=True)
    for n, d in plan.nodes.items():
        if d["kind"] == "loop" and d.get("loop"):
            most, stop = d["loop"].get("maxIterations"), d["loop"].get("stopCondition")
            if not isinstance(most, int) or isinstance(most, bool) or not 2 <= most <= 50:
                E("Loop '%s': maxIterations must be a whole number from 2 to 50 (the first time counts too)." % n)
            condition("Loop '%s'" % n, str(stop), n)
            if not plan.back[n]:
                E("Loop '%s' has no loop-back edge, so nothing would work again." % n)
            for t in plan.back[n]:
                if t not in plan.upstream(n) or plan.nodes[t]["kind"] not in WORK:
                    E("Loop '%s' goes back to '%s', which is not a working step before it." % (n, t))
            inside_loop = set(plan.reset_by(plan.back[n])) & plan.upstream(n)
            early = [x for t in inside_loop for x in plan.after[t] if x != n and x not in plan.upstream(n)]
            if early:
                W("Step %s starts before loop '%s' is over, and starts again after each round." % (", ".join("'%s'" % x for x in sorted(set(early))), n))
        elif d.get("condition"):
            condition("Step '%s'" % n, d["condition"], n)
    for name, x in servers.items():
        command, url = (x.get("command"), x.get("url")) if isinstance(x, dict) else (None, None)
        if not SAFE.fullmatch(name) or name.lower() in ("flow", "agents"):
            E("policies.mcp: '%s' is not a usable name for a tool server." % name)
        elif set(x if isinstance(x, dict) else {"?"}) - {"command", "url", "type", "env"} or bool(command) == bool(url):
            E("policies.mcp.%s needs either 'command' (a list) or 'url' (with 'type': http or sse), and may have 'env'." % name)
        elif command and not (isinstance(command, list) and all(isinstance(c, str) and c for c in command)):
            E("policies.mcp.%s.command must be a list of texts." % name)
        elif url and (not re.match(r"https?://", str(url)) or x.get("type", "http") not in ("http", "sse")):
            E("policies.mcp.%s: the url must start with http:// or https://, the type is http or sse." % name)
        elif not isinstance(x.get("env", []), list) or not all(isinstance(v, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", v) for v in x.get("env", [])):
            E("policies.mcp.%s.env must be a list of NAMES of environment variables. Values and passwords never stand in a plan." % name)


def folder_digest(folder):
    h = hashlib.sha256()
    for f in sorted(p for p in Path(folder).rglob("*") if p.is_file()):
        h.update(f.relative_to(folder).as_posix().encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    return "sha256:" + h.hexdigest()


# ---------------------------------------------------------------- events and state
class EventLog:
    """events.jsonl: one event per line, only added to. A line without its end was never finished and doesn't count."""

    def __init__(self, path):
        self.path = Path(path)

    def read(self):
        raw = self.path.read_bytes()
        whole = raw[:raw.rfind(b"\n") + 1]
        events = []
        for i, line in enumerate(whole.splitlines()):
            try:
                ev = json.loads(line)
                assert ev["seq"] == i + 1
            except (ValueError, KeyError, TypeError, AssertionError):
                raise Problem("The event file is damaged at line %d: %s" % (i + 1, self.path))
            events.append(ev)
        return events, raw[len(whole):]

    def open(self):
        """Read everything, put an unfinished last line aside, then be ready to add."""
        events, tail = self.read()
        if tail:
            self.path.with_name("events.unfinished-%d" % time.time_ns()).write_bytes(tail)
            with open(self.path, "r+b") as f:
                f.truncate(f.seek(0, 2) - len(tail))
                f.flush()
                os.fsync(f.fileno())
        return events

    def add(self, ev):
        with patient(lambda: open(self.path, "ab")) as f:
            f.write((json.dumps(ev, ensure_ascii=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())


def fresh_node():
    return {"state": "WAITING", "attempt": 0, "failures": 0, "started": None, "ended": None, "error": None, "process": None, "note": None, "files": {},
            "result": None, "progress": None, "outcome": None, "rounds": 0, "since": 0, "reminded": 0, "session": None}


def start_over(st, names, redo, gates, note, keep=()):
    """These steps wait again. 'note' is what the steps in 'redo' are told. keep: the loops that go on counting their rounds."""
    if note.get("words") and not note.get("clash"):  # what Main said when sending work back also counts for the steps after it, such as a check, and in later rounds
        st.setdefault("ruled", []).append({"words": note["words"], "steps": list(names)})
    for r in names:
        x = st["nodes"][r]
        x.update(state="WAITING", failures=0, started=None, ended=None, error=None, process=None, files={}, result=None, progress=None, outcome=None,
                 rounds=x.get("rounds", 0) if r in keep else 0, since=st["seq"])  # since: the event with which this round began
        x["note"] = dict(note, attempt=x["attempt"]) if r in redo else None
    for gid in gates:
        st["gates"][gid].update(round=st["gates"][gid]["round"] + 1, answer=None)
    close_questions(st, names)


def close_questions(st, names, keep_main=False):
    """Questions of steps that don't work on them any more. keep_main: a blocking question to Main stays open, its answer goes to the next attempt."""
    for m in st["messages"].values():
        if m["open"] and m["type"] == "QUESTION" and m["from"] in names and not (keep_main and m["to"] == "main" and m["blocking"]):
            m["open"] = False


def delivered(st, ids, how, at):
    for i in ids or []:
        st["messages"][i]["delivered"] = {"how": how, "at": at}


def outdated(st, m):
    """Does this message belong to a round that is over? Then both sides have started over since: the new agents must not take it for news.
    What Main said stays, and so does the talk with a step whose work still counts."""
    sides = [st["nodes"][x]["since"] for x in (m["from"], m["to"]) if x in st["nodes"]]
    return m["from"] != "main" and bool(sides) and int(m["id"][1:]) <= min(sides)


def blocking(st, n, to=None):
    """Open questions that step n can't go on without."""
    return [m for m in st["messages"].values() if m["open"] and m["type"] == "QUESTION" and m["blocking"] and m["from"] == n and to in (None, m["to"])]


def mail(st, n):
    """What step n must still get."""
    return [m for m in st["messages"].values() if m["to"] == n and not m["delivered"] and not outdated(st, m)]


def apply(st, ev):
    """The only place where the state changes. Same events -> same state."""
    k, at = ev["event"], ev["at"]
    if k == "run-created":
        st.update(run=ev["run"], created=at, project=ev["project"], planVersion=ev["planVersion"], planDigest=ev["planDigest"], testAgents=ev["testAgents"], besideAir=ev.get("besideAir", False),  # an older run goes on where its chats are
                  over=None, stopped=False, paused=False, seen=[], messages={}, nodes={n: fresh_node() for n in ev["nodes"]},
                  gates={g: {"round": 1, "answer": None} for g in ev["gates"]},
                  workspace=ev.get("workspace"), planFile=ev.get("planFile"), air=ev.get("air"), planApproved=not (ev.get("review") or ev.get("air")), changed=ev.get("changed") or [], mainTold=[], mainQueued=[], airInput=[], airGroup=None, airMoved=[])
    st["seq"], st["updated"] = ev["seq"], at
    if ev.get("msg"):
        st["seen"].append(ev["msg"])
    n = st["nodes"].get(ev.get("node"))
    if k in ("controller-started", "run-stopped"):
        st["stopped"] = k == "run-stopped"
        st["stopReason"] = ev.get("reason") if st["stopped"] else None
        cut_off = [name for name, x in st["nodes"].items() if x["state"] in ("RUNNING", "ASKING")]
        for name in cut_off:  # work that was cut off starts again as a new attempt
            st["nodes"][name].update(state="WAITING", ended=at, process=None, error="cut off")
        close_questions(st, cut_off, keep_main=True)
    elif k == "air-main":
        st["air"] = ev["air"]
        st["mainTold"] = []
        st["mainQueued"] = []
    elif k == "air-group-requested":
        st["airGroup"] = {"name": ev["name"], "id": None, "requestedAt": at}
    elif k == "air-group-found":
        st["airGroup"]["id"] = ev["group"]
    elif k == "air-group-move-requested":
        if ev["session"] not in st.setdefault("airMoved", []):
            st["airMoved"].append(ev["session"])
        st["airGroup"]["moving"] = ev["session"]
    elif k == "air-group-move-ended":
        st["airGroup"].update(settled=True, refused=not ev["moved"], moving=None)  # no more questions about this group after a no, or without an answer
    elif k == "air-group-none":
        st["airGroup"].update(settled=True, refused=ev["refused"])
    elif k == "air-session":
        n["air"] = {"session": ev["session"], "chat": ev["chat"], "title": ev["title"], "attempt": ev["attempt"], "thread": ev.get("thread"), "agent": ev.get("agent")}
        if ev["session"] not in st.setdefault("airSessions", []):
            st["airSessions"].append(ev["session"])  # every chat of the run, also of steps that are done
    elif k == "main-tell-queued":
        st.setdefault("mainQueued", []).append(ev["item"])
    elif k == "main-told":
        st["mainTold"].append(ev["item"])
    elif k == "air-input":
        st.setdefault("airInput", []).append(ev["relayId"])
    elif k == "plan-approved":
        st["planApproved"] = True
    elif k == "plan-declined":
        st.update(over="ENDED_BY_MAIN", replacedBy=ev.get("by"))
    elif k == "session":  # the agent has got its first words there
        n["session"] = {"id": ev["session"], "how": ev["how"], "home": ev.get("home")}
        if ev["key"]:
            old = st.setdefault("sessions", {}).get(ev["key"]) or {}
            known = old["steps"] if old.get("id") == ev["session"] else []
            st["sessions"][ev["key"]] = {"id": ev["session"], "chat": ev.get("chat"), "steps": known + [x for x in [ev["node"]] if x not in known]}
    elif k == "node-started":
        n.update(state="RUNNING", attempt=ev["attempt"], started=at, ended=None, error=None, process=None, result=None, progress=None, air=None, outcome=None, byHand=None, reminded=0, session=None)
        delivered(st, ev.get("messages"), "in the prompt", at)
    elif k == "process-started":
        n["process"] = {"pid": ev["pid"], "ident": ev["ident"]}
    elif k == "node-done":
        n.update(state="DONE", started=n["started"] or at, ended=at, error=None, process=None, files=ev.get("files") or {}, failures=0, outcome=ev.get("outcome"), byHand=ev.get("byHand"))
        close_questions(st, [ev["node"]])
        st.setdefault("ends", []).append([ev["seq"], ev["node"], ev.get("outcome")])
    elif k == "node-skipped":
        n.update(state="SKIPPED", started=None, ended=at, error=None, process=None, files={}, result=None, progress=None, outcome=None)
    elif k == "loop-back":
        n["rounds"] = ev["round"]
        start_over(st, ev["reset"], ev["redo"], ev["resetGates"], {"loop": {f: ev[f] for f in ("round", "atMost", "check", "said", "report")}}, ev["keepRounds"])
    elif k == "node-failed":
        st.setdefault("ends", []).append([ev["seq"], ev["node"], "failed: " + str(ev["error"])[:300]])
        n.update(state="WAITING" if ev["again"] else "FAILED", ended=at, error=ev["error"], process=None, failures=n["failures"] + 1)
        mine = (n.get("session") or {}).get("id")  # after a failure nobody goes on there: the next attempt gets a fresh agent and the whole task
        st["sessions"] = {key: x for key, x in st.get("sessions", {}).items() if x["id"] != mine and key != ev.get("key") and ev["node"] not in x["steps"]}  # also if it died while opening the old one
        close_questions(st, [ev["node"]], keep_main=ev["again"])
    elif k == "message":
        st["messages"]["m%d" % ev["seq"]] = {"id": "m%d" % ev["seq"], "type": ev["type"], "from": ev["from"], "to": ev["to"], "attempt": ev.get("attempt"), "text": ev["text"],
                                            "blocking": bool(ev.get("blocking")), "helper": bool(ev.get("helper")), "replyTo": ev.get("replyTo"), "at": at, "delivered": {"how": "to the helper", "at": at} if ev.get("helper") and ev["type"] == "QUESTION" else {"how": "to the controller", "at": at} if ev["to"] == "controller" else None,
                                            "open": ev["type"] in ("QUESTION", "PROPOSAL"), **{f: ev[f] for f in ("clash", "why", "answers") if ev.get(f)}}
        if ev.get("replyTo"):
            st["messages"][ev["replyTo"]]["open"] = False
    elif k == "supervisor-hears":
        st["heard"] = {"id": ev["id"], "upTo": ev["upTo"], "text": ev["text"], "to": ev["to"], "times": (st.get("heard") or {}).get("times", 0) + 1}
    elif k == "supervisor-done":
        st["heard"].update(id=None, text=None, problem=ev.get("problem"))
    elif k == "message-delivered":
        n["reminded"] = 0
        delivered(st, ev["messages"], ev["how"], at)
    elif k == "node-turn":  # the agent goes on in the same chat, with new messages or with a reminder
        n.update(state="RUNNING", reminded=ev.get("reminder", 0))
        delivered(st, ev["messages"], "new turn", at)
    elif k == "node-asks":
        n.update(state="ASKING")
    elif k == "node-result":
        n["result"] = {"status": ev["status"], "text": ev["text"]}
    elif k == "progress":
        n["progress"] = {"text": ev["text"], "at": at}
    elif k == "gate-opened":
        n.update(state="OPEN", started=at, ended=None)
    elif k == "gate-answered":
        g = st["gates"][ev["gate"]]
        g["answer"] = {f: ev.get(f) for f in ("action", "words", "messageId", "answers", "at")}
        if ev["action"] == "RESUME":
            n.update(state="DONE", ended=at, outcome=ev.get("outcome"))
        elif ev["action"] == "STOP":
            st["over"] = "ENDED_BY_MAIN"
            n.update(state="DONE", ended=at)
        else:
            start_over(st, ev["reset"], ev["redo"], ev["resetGates"], {"gate": ev["gate"], "words": ev["words"], **({"report": ev["report"]} if ev.get("report") else {})}, ev.get("keepRounds") or ())
    elif k == "node-again":
        start_over(st, ev["reset"], ev["redo"], ev["resetGates"], {f: ev.get(f) for f in ("words", "failedTitle", "failedReason", "failedLog", "clash")}, ev.get("keepRounds") or ())
        if ev.get("closes"):
            st["messages"][ev["closes"]]["open"] = False
    elif k == "files-unclear":
        st["unclear"] = (st.get("unclear") or [])[-9:] + [{"steps": ev["steps"], "files": ev["files"], "more": ev["more"], "at": at}]
    elif k == "node-retry":
        n.update(state="WAITING", failures=0, error=None, started=None, ended=None, rounds=0)
    elif k in ("paused", "resumed"):
        st["paused"] = k == "paused"
    elif k == "run-done":
        st["over"] = "DONE"
    elif k == "run-ended":  # for good, at a step that keeps failing
        st.update(over="ENDED_BY_MAIN", endedAt=ev["node"])
    return st


def advice(text):
    """[(step, words)] in the answer of a supervisor: lines 'TO STEP: words'. A line without TO belongs to the one before; everything else is for nobody."""
    out = []
    for line in text.splitlines():
        m = re.fullmatch(r"\s*TO ([A-Za-z][\w.-]{0,63}):\s*(.*)", line)
        if m:
            out.append([m[1], m[2]])
        elif out:
            out[-1][1] += "\n" + line
    return [(to, words.strip()) for to, words in out if words.strip()]


def clashes(st):
    """Open questions about a file that two steps changed. Nothing new starts until Main has decided."""
    return [m for m in st["messages"].values() if m["open"] and m.get("clash")]


def status_of(st):
    states = {x["state"] for x in st["nodes"].values()}
    if st["over"]:
        return st["over"]
    if st["stopped"]:
        return "STOPPED"
    if st["paused"]:
        return "PAUSED"
    if not st.get("planApproved", True):
        return "WAITING_FOR_MAIN"
    if "RUNNING" not in states and (states & {"OPEN", "FAILED"} or any(blocking(st, n, "main") for n in st["nodes"]) or clashes(st)):
        return "WAITING_FOR_MAIN"
    return "RUNNING"


def status_word(plan, st):
    """The status for people."""
    if status_of(st) == "WAITING_FOR_MAIN" and not st.get("planApproved", True):
        return "waits for your OK"
    return {"bad": "done, but the last check said no", "untested": "done, not tested"}.get(end_of(plan, st), STATUS_WORDS[status_of(st)])


def is_check(plan, n):
    """A step that says whether the work is good: a command, or a step with a word like FAIL or REWORK."""
    d = plan.nodes[n]
    return d["kind"] == "deterministic-check" or d["kind"] in WORK and any(str(w).lower() in BAD_WORDS for w in plan.outcomes(n) or [])


def end_of(plan, st):
    """How a run that is done has ended: good; bad (its last check says no); untested (a check didn't work, and nothing later has checked the work). None: not done."""
    if st["over"] != "DONE":
        return None
    x = st["nodes"]
    passed = [n for n in plan.order if is_check(plan, n) and x[n]["state"] == "DONE"]
    last = [n for n in passed if not set(plan.downstream(n)) & set(passed)]
    said = {str(x[n].get("outcome")).lower() for n in last if bad_end(plan, n, x[n])}
    if said - {"untested"}:
        return "bad"
    left = [n for n in plan.order if is_check(plan, n) and x[n]["state"] == "SKIPPED" and any(x[w]["state"] == "DONE" and not set(plan.downstream(w)) & set(passed) for w in last_work(plan, n))]
    return "untested" if said or left else "good"


def load_run(run_dir, for_writing=False):
    """(plan, state) of a run, from its own copy of the plan and its events."""
    run_dir = Path(run_dir).resolve()
    log = EventLog(run_dir / "events.jsonl")
    if not log.path.is_file():
        raise Problem("This is not a Hoghm run: %s" % run_dir)
    events = log.open() if for_writing else log.read()[0]
    if not events or events[0]["event"] != "run-created":
        raise Problem("This run was never started completely. Start a new one: %s" % run_dir)
    st = {}
    for ev in events:
        apply(st, ev)
    folder = run_dir / "plan" / ("v%d" % st["planVersion"])
    if folder_digest(folder) != st["planDigest"]:
        raise Problem("The run's own copy of the plan was changed by hand: %s" % folder)
    return Plan(af.read_json(folder / "scenario.json")), st


# ---------------------------------------------------------------- the controller
def project_rights(project, run_dir, log, servers=(), reading=False, note=None):
    """Agents may read and change the whole project. The run folder, wherever it is, they may only read (the reports of checks are there), except out/.
    reading: they may change nothing at all. note: gets every change that is allowed."""
    def decide(params):
        tc = params.get("toolCall") or {}
        ours = bus.is_our_tool(tc) or bus.is_plan_tool(tc, servers)
        raw = tc.get("rawInput") if isinstance(tc.get("rawInput"), dict) else {}
        paths = [l["path"] for l in tc.get("locations") or [] if isinstance(l, dict) and l.get("path")]
        paths += [raw[k] for k in ("path", "file_path", "filePath", "file", "target_file") if isinstance(raw.get(k), str)]
        paths = [p if os.path.isabs(p) else os.path.join(str(project), p) for p in map(edits.plain, paths)]
        kind, ours_alone = tc.get("kind"), Path(project) / ".hoghm"  # other runs, the helpers' questions: only Hoghm writes there
        ok = bool(paths) and kind in ("read", "search", "edit", "delete", "move") and all(inside(p, project) or inside(p, run_dir) for p in paths)
        if ok and kind not in ("read", "search"):
            ok = not reading and all(not (inside(p, run_dir) or inside(p, ours_alone)) or inside(p, run_dir / "out") for p in paths)
        ok = ok or ours
        log("permission %s: %s %s %s" % ("ALLOWED" if ok else "DECLINED", kind, tc.get("title", ""), paths))
        if ok and note and paths and kind in edits.CHANGES:
            try:
                note(tc)
            except Exception as e:  # noting it must not change the answer
                log("not noted: %r" % e)
        pick = next((o for o in params.get("options") or [] if o.get("kind") == ("allow_once" if ok else "reject_once")), None)
        return {"outcome": "selected", "optionId": pick["optionId"]} if pick else {"outcome": "cancelled"}
    return decide


def check_access(run, reads, writes):
    """Probe from the caller's sandbox without changing any existing file."""
    _, state = load_run(run)
    run = Path(run).resolve()
    project = Path(state["project"]).resolve()
    errors = []
    for action, names in (("read", reads), ("write", writes)):
        for name in names:
            try:
                path = (project / name).resolve()
                if not (inside(path, project) or inside(path, run / "out")) or (
                    action == "write" and (inside(path, project / ".hoghm") or inside(path, run)) and not inside(path, run / "out")
                ):
                    raise ValueError("path is outside the allowed workspace for this check")
                if path.exists() and not (path.is_file() or path.is_dir()):
                    raise ValueError("expected a regular file or directory")
                if action == "read":
                    with os.scandir(path) if path.is_dir() else path.open("rb"):  # a folder is readable when it can be listed
                        pass
                    print("Read access: %s" % path)
                    continue
                parent = path if path.is_dir() else path.parent
                if not path.is_dir():
                    try:
                        fd = os.open(path, os.O_WRONLY)
                    except FileNotFoundError:
                        pass  # The parent check is enough for a new file.
                    else:
                        os.close(fd)
                while not parent.exists():
                    parent = parent.parent
                with tempfile.TemporaryFile(dir=parent):
                    pass
                print("Write access: %s (creation checked in %s)" % (path, parent))
            except (OSError, ValueError, RuntimeError) as e:
                errors.append("%s %s: %s" % (action, name, e))
    if errors:
        raise Problem("Access check failed:\n" + "\n".join(errors))


def agent_env(kind, model, effort, beside_air=False):
    """beside_air: Codex keeps this chat where Air's chats with messages are (on a PC that has such a place)."""
    env = dict(os.environ, NO_BROWSER="1")
    if kind == "codex":
        if beside_air and not env.get("CODEX_HOME") and air.codex_home():
            env["CODEX_HOME"] = air.codex_home()
        cfg = {"model_reasoning_effort": effort or "low", "notify": []}
        env["CODEX_CONFIG"] = json.dumps(dict(cfg, model=model) if model else cfg)
    return env


def home_of(kind, env):
    """The folder where this agent program keeps its chats."""
    if kind == "codex":
        return env.get("CODEX_HOME") or str(Path.home() / ".codex")
    if kind == "claude":
        return env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return None


def session_file(kind, chat, home=None):
    """The file of a chat, found by its name only (it is never read here), or None."""
    if not isinstance(chat, str) or not re.fullmatch(r"[\w-]{8,100}", chat):
        return None
    if kind == "codex":
        homes, ways = [home, os.environ.get("CODEX_HOME"), air.codex_home(), str(Path.home() / ".codex")], ["sessions/*/*/*/rollout-*-%s.jsonl*", "archived_sessions/rollout-*-%s.jsonl*"]
    elif kind == "claude":
        homes, ways = [home, os.environ.get("CLAUDE_CONFIG_DIR"), str(Path.home() / ".claude")], ["projects/*/%s.jsonl"]
    else:
        return None
    for h in dict.fromkeys(x for x in homes if x):
        for way in ways:
            found = sorted(Path(h).glob(way % chat))
            if found:
                return str(found[-1])
    return None


def session_of(run_dir, step):
    """Where the chat of a step is, or Main's: {agent, id, file, air: {session, agent} when Air can show it now, else None, note: why not, in one sentence}."""
    plan, st = load_run(run_dir)
    out = {"agent": None, "id": None, "file": None, "air": None, "note": None}
    if step == "main":
        m = (st.get("air") or {}).get("mainChat")
        if not m:
            return dict(out, note="This run was not started from a Main chat in Air.")
        return dict(out, agent="codex", id=m.get("thread"), file=session_file("codex", m.get("thread")), air={"session": m["session"], "agent": m.get("agent") or air.dynamic("Codex + messages")})
    if step not in plan.nodes:
        raise Problem("There is no step '%s' in this run." % step)
    d, x = plan.nodes[step], st["nodes"][step]
    if d["kind"] != "agent":
        return dict(out, note="The user decides here; there is no chat." if d["kind"] == "gate" else "A command has no chat; what it has printed is in its output file.")
    kind = plan.agent(step)[0]
    out["agent"] = "test agent" if st["testAgents"] or kind.startswith("fake") else kind
    if out["agent"] == "test agent":
        return dict(out, note="A test agent played this step; it keeps no chat.")
    if not x["session"]:
        return dict(out, note="This step has not started a chat yet.")
    out["file"] = session_file(kind, x["air"].get("thread") if x.get("air") else x["session"]["id"], x["session"].get("home"))
    file = "The file has all of it." if out["file"] else "Its file was not found on this PC." if kind in ("codex", "claude") else "Hoghm doesn't know where %s keeps its chats." % kind
    if x.get("air"):
        return dict(out, id=x["air"].get("thread"), air={"session": x["air"]["session"], "agent": x["air"].get("agent") or air.dynamic("Codex + messages")}, note=None if out["file"] else file)
    # Tried with real Codex: while the step works, a second program in the same Codex home is refused (thread_active_writer), and the step goes on unharmed; after it, the second one goes on in the chat.
    home, airs = x["session"].get("home"), air.codex_home() or str(Path.home() / ".codex")
    if kind != "codex" or not home or os.path.normcase(os.path.abspath(home)) != os.path.normcase(os.path.abspath(airs)):
        return dict(out, id=x["session"]["id"], note="Hoghm has started this chat itself, outside Air's Codex home, so Air can't show it. " + file)
    if x["state"] in ("RUNNING", "ASKING"):
        return dict(out, id=x["session"]["id"], note="Air can show this chat when its step doesn't work: now its agent has it open, and Codex lets only one program write into a chat. " + file)
    return dict(out, id=x["session"]["id"], air={"session": x["session"]["id"], "agent": air.dynamic("Codex + messages")}, note=None if out["file"] else file)


def nobody(_):
    """The rights of a program that only copies a chat: none."""
    return {"outcome": "cancelled"}


def in_use(error):
    """Does this error say that another program has the chat open? Codex lets only one program write into a chat; Air opens it for writing when the user looks at it."""
    return "thread_active_writer" in str(error) or "in use by another" in str(error)


def copy_chat(start, old, cwd, until, stop, log):
    """A chat that another program has open can be copied: the copy knows everything, the original stays as it is.
    The program that makes the copy must end before another one can open it."""
    acp = start()
    try:
        hello = acp.request("initialize", GREETING, until, stop)
        if (((hello.get("agentCapabilities") or {}).get("sessionCapabilities") or {}).get("fork")) is None:
            raise af.AgentError("this agent program can't copy a chat")
        new = acp.request("session/fork", {"sessionId": old, "cwd": cwd, "mcpServers": []}, min(until, time.time() + 90), stop)["sessionId"]
        log("chat %s is open in another program; it goes on in the copy %s" % (old, new))
        return new
    finally:
        acp.kill()


def open_session(acp, kind, given, old, model, effort, until, stop, log, start=None):
    """Greet an agent program and open a session in it: the old one if there is one and it still can, else a new one.
    start: starts another program of this agent; then a chat that is in use elsewhere goes on in a copy (the returned session is another one, and the agent goes on).
    Returns (session, whether the agent goes on in the old one, problem, the program's greeting)."""
    hello = acp.request("initialize", GREETING, until, stop)
    can, new, again = hello.get("agentCapabilities") or {}, None, False
    way = "session/resume" if (can.get("sessionCapabilities") or {}).get("resume") is not None else "session/load" if can.get("loadSession") else None
    if old and way:
        try:
            new = acp.request(way, dict(given, sessionId=old), min(until, time.time() + 90), stop) or {}
            again = True
        except (af.AgentError, TimeoutError) as e:
            if stop.is_set() or acp.closed.is_set():
                raise
            why = e
            if start and in_use(e):
                try:
                    old = copy_chat(start, old, given["cwd"], until, stop, log)
                    new, again = acp.request(way, dict(given, sessionId=old), min(until, time.time() + 90), stop) or {}, True
                except (af.AgentError, TimeoutError, OSError, KeyError) as e2:
                    if stop.is_set() or acp.closed.is_set():
                        raise
                    why = "%s; a copy: %s" % (e, e2)
            if not again:
                log("the old session can't be opened, so a new one starts: %s" % why)
    elif old:
        log("this agent program can't open an old session, so a new one starts")
    if not again:
        new = acp.request("session/new", given, until, stop)
    chat = old if again else new["sessionId"]
    log("chat %s%s" % (chat, " goes on" if again else ""))
    options = [o for o in new.get("configOptions") or [] if isinstance(o, dict)]
    for o in options:
        log("offers %s: %s" % (o.get("id"), cut(", ".join(str(x.get("value")) for x in o.get("options") or [] if isinstance(x, dict)), 600)))
    if kind != "codex":
        how_hard = next((o for o in (o.get("id") for o in options) if o in ("thought_level", "reasoning_effort", "effort")), "thought_level")
        for cid, val in (("model", model), (how_hard, effort)):
            if val:
                try:
                    acp.request("session/set_config_option", {"sessionId": chat, "configId": cid, "value": val}, until, stop)
                except af.AgentError as e:
                    return chat, again, "the agent does not accept %s=%s: %s" % (cid, val, e), hello
    return chat, again, None, hello


class Job:
    """One working step. The controller thread owns it; the worker thread only reads the orders and the stop flag."""

    def __init__(self, attempt):
        self.attempt, self.stop, self.orders, self.thread = attempt, threading.Event(), queue.Queue(), None
        self.token = uuid.uuid4().hex  # the agent's tools show it: so the controller knows who calls
        self.idle = False       # the agent's turn is over and it waits for an order
        self.since = 0.0        # when that turn ended
        self.finishing = False  # the agent is told that nothing more comes
        self.steer = False      # it can take a message in the middle of its work
        self.sent_back = False  # its last question to Main had no reason and was given back to it
        self.handed = set()     # messages that are on their way into the running turn
        self.code = 0           # exit code of a command
        self.old = None         # the session in which the agent goes on, and what it is told there
        self.chat_before, self.again = None, None
        self.notes = None       # which project files it changes


class Controller:
    """One thread (run) reads messages, decides and writes events. Worker threads only do one step each and report back."""

    def __init__(self, run_dir, wait=True, force=False, stop_with=None, air_info=None, no_group=False):
        """stop_with: the number of a process (IDEA). When it ends, the run stops cleanly and can be resumed later."""
        self.dir, self.wait, self.force = Path(run_dir).resolve(), wait, force
        self.starter = stop_with and (stop_with, af.proc_identity(stop_with))
        self.looked = time.time()
        self.events = EventLog(self.dir / "events.jsonl")
        self.results, self.working = queue.Queue(), {}  # step -> Job
        self.wake, self.bus, self.refused = threading.Event(), None, 0
        self.air_info, self.no_group, self.relay = air_info, no_group, None
        self.air_beat, self.air_check, self.air_lost = 0, 0, None
        self.air_stop_reason = None
        self.air_replies = {}
        self.group_checked = 0
        self.group_request = None  # Air's question about making the group
        self.group_polling = False
        self.moving, self.moved, self.move_until = None, True, 0  # the chat that is just being moved into the group
        self.group_until = time.monotonic() + 600
        self.on_call, self.helper_asked, self.helpers_seen, self.unsaved = None, {}, -60, {}
        self.servers = None  # the plan's tool servers: {name: what is wrong with it, or None}; None: not tried yet; "now": just being tried
        self.files_seen, self.files_watched, self.together = None, True, set()  # what Git saw when steps began to work at the same time, and which steps

    def air_call(self, args, **kw):
        return air.call(args, session=self.air_info["mainChat"]["session"], **kw)

    def report(self, *what):
        self.results.put(what)
        self.wake.set()

    # -- events
    def emit(self, kind, **kw):
        ev = {"seq": self.st["seq"] + 1, "at": af.now(), "event": kind, **kw}
        self.events.add(ev)  # first the disk, then the memory
        apply(self.st, ev)
        self.show()

    def show(self):
        """state.json and flow.html are only for readers. A problem here must never stop the run."""
        try:
            af.write_json(self.dir / "state.json", dict(self.st, status=status_of(self.st)))
            af.write_json(self.dir / "view.json", view(self.plan, self.st, self.dir))
            af.write_text(self.dir / "flow.html", picture(self.plan, self.st))
        except OSError as e:
            print("Could not write the picture: %s" % e, file=sys.stderr)

    # -- one controller per run
    def take_lock(self):
        take_lock(self.dir, "Another controller is working on this run.", self.force)

    # -- main loop
    def run(self):
        self.take_lock()
        try:
            self.plan, self.st = load_run(self.dir, for_writing=True)
            group = self.st.get("airGroup")
            if group and not group.get("id"):
                from datetime import datetime
                try:
                    started = datetime.fromisoformat(group.get("requestedAt", self.st["created"]).replace("Z", "+00:00")).timestamp()
                    self.group_until = time.monotonic() + max(0, 600 - (time.time() - started))
                except (ValueError, TypeError):
                    self.group_until = time.monotonic()
            if not Path(self.st["project"]).is_dir():
                raise Problem("The project folder is not there: %s" % self.st["project"])
            if self.st["over"]:
                self.show()
                return status_of(self.st)
            old_air = [(name, node.get("air")) for name, node in self.st["nodes"].items()
                       if node["state"] in ("RUNNING", "ASKING") and node.get("air")]
            self.end_old_processes()
            for f in self.dir.iterdir():  # half-written files of a controller that was killed in that moment
                if re.fullmatch(r"(state\.json|view\.json|flow\.html)\.tmp\d+", f.name):
                    patient(lambda f=f: f.unlink(missing_ok=True))
            self.emit("controller-started", pid=os.getpid())
            if self.air_info:
                if self.st.get("air") != self.air_info:
                    self.emit("air-main", air=self.air_info)
                self.relay = air.Relay(self.air_info["controller"], air.project_key(parts.seat(self.st["project"])), self.plan.sd["title"])
                try:
                    self.relay.register()
                except OSError:
                    pass
                for name, old in old_air:
                    self.emit("air-attempt-ended", node=name, chat=old["chat"], reason="cut off")
                    try:
                        self.relay.send(old["chat"], "This attempt is over. End your turn and change nothing more.")
                    except OSError:
                        pass
            self.look_again()
            try:
                self.bus = bus.Bus(self.called, self.dir)
            except PermissionError as e:
                raise Problem(str(e))
            if not only_test_agents(self.plan, self.st):
                self.helpers_there(self.st["project"])
            while True:
                self.read_messages()
                self.read_results()
                if self.relay:
                    self.read_air()
                    self.group_tick()
                    if not (self.st["over"] or self.st["stopped"]) and (self.air_stop_reason or self.check_air_closed()):
                        self.halt(list(self.working))
                        self.emit("run-stopped", reason=self.air_stop_reason or "Air is closed")
                    self.tell_main()
                if self.st["over"] or self.st["stopped"]:
                    break
                if self.starter_gone():
                    self.read_results()
                    self.halt(list(self.working))
                    self.emit("run-stopped", reason="the program that started the controller has ended")
                    break
                if not self.st["paused"] and self.air_lost is None and self.st.get("planApproved", True) and not clashes(self.st) and self.servers_tried():
                    self.start_ready()
                self.ask_helpers()
                self.supervise()
                self.talk()
                if all(x["state"] in PASSED for x in self.st["nodes"].values()) and not clashes(self.st):
                    self.emit("run-done")
                    if self.relay:
                        self.tell_main()
                    break
                if not self.wait and self.servers != "now" and all(j.idle for j in self.working.values()) and not any(q["open"] and q["helper"] for q in self.st["messages"].values()) and not (self.st.get("heard") or {}).get("id"):
                    break  # nothing to do before Main answers
                self.wake.wait(0.3)  # a step reports, or it is time to look for messages
                self.wake.clear()
            return status_of(self.st)
        finally:
            self.halt(list(self.working))
            if self.bus:
                self.bus.close()
            if self.relay:
                try:
                    self.relay.close()
                except OSError:
                    pass
            patient(lambda: (self.dir / "controller.json").unlink(missing_ok=True))
            self.late_group()

    def read_air(self):
        now = time.monotonic()
        if now - self.air_beat >= 4:
            try:
                self.relay.register()
            except OSError:
                pass
            self.air_beat = now
        for path, m in self.relay.receive():
            try:
                self.take_air(path, m)
            except OSError:
                continue  # leave the message in the inbox and retry its reply
            if self.st["over"] or self.st["stopped"]:
                break

    def agent_log(self, node, text):
        job = self.working.get(node)
        if not job:
            return
        try:
            with (self.dir / "logs" / ("%s-%d.log" % (node, job.attempt))).open("a", encoding="utf-8") as f:
                f.write("%s %s\n" % (af.now(), text[:200]))
        except OSError:
            pass

    def take_air(self, path, m):
        sender, rid, words = m.get("from"), m.get("id"), m.get("text")
        if not isinstance(sender, str) or not isinstance(words, str):
            self.relay.acknowledge(path, m)
            return
        if sender == self.air_info["mainChat"]["chat"]:
            if rid in self.st.get("airInput", []):
                self.relay.acknowledge(path, m)
                return
            ids = {q["questionId"] for g in self.plan.gates.values() for q in g.get("questions") or []}
            parsed = air.parse_main(words, ids)
            reason = None
            if not parsed:
                reason = "Use PLAN OK, PLAN NO, ANSWER, GATE, AGAIN, RETRY, TELL, PAUSE, GO ON, STOP or WHERE."
            elif parsed[0] == "CTRL" and parsed[1]["command"] == "where":
                import contextlib, io
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    say_where(self.dir)
                self.relay.send(sender, output.getvalue().rstrip())
            else:
                kind, body = parsed
                body["messageId"] = "air:" + rid
                if kind == "GATE":
                    allowed = {q["questionId"] for q in self.plan.gates.get(body["gate"], {}).get("questions") or []}
                    body["answers"] = {k: v for k, v in body["answers"].items() if k in allowed}
                mid = "m-air-" + hashlib.sha256(rid.encode()).hexdigest()[:32]
                if mid not in self.st["seen"]:
                    send(self.dir, kind, body, mid=mid)
                    self.read_messages()
                reason = self.air_replies.get(mid)
            if reason:
                self.relay.send(sender, "Refused: " + reason)
            self.emit("air-input", relayId=rid)
        else:
            pair = next(((n, j) for n, j in self.working.items() if getattr(j, "chat", None) == sender and not j.finishing), None)
            job = pair[1] if pair else None
            if pair:
                self.agent_log(pair[0], "in: " + words)
            if not job:
                self.refused += 1
                if self.refused <= 20:
                    self.emit("call-refused", reason="unknown or old Air attempt", tool="message_agent")
            else:
                parsed = air.parse_agent(words)
                if not parsed:
                    reply = "Use DONE, FAILED, BLOCKED, QUESTION, INFO, ANSWER, PROGRESS, PROPOSAL or WHERE."
                    self.relay.send(sender, reply)
                    self.agent_log(pair[0], "out: " + reply)
                else:
                    tool, args = parsed
                    req = {"id": "t-" + hashlib.md5(rid.encode()).hexdigest(), "token": job.token, "tool": tool, "args": args}
                    try:
                        result = self.tool(req)
                        reply = result if tool == "flow_where" else None
                    except NotYet as e:
                        reply = str(e)
                    except Problem as e:
                        reply = "Refused: " + str(e)
                    except Exception as e:
                        reply = "Refused: The controller can't read this call: %r" % e
                    if reply:
                        self.relay.send(sender, reply)
                        self.agent_log(pair[0], "out: " + reply)
        self.relay.acknowledge(path, m)
        return


    def tell_main(self):
        to = self.air_info["mainChat"]["chat"]
        controller = self.air_info["controller"]
        items = view(self.plan, self.st, self.dir)["forMain"]
        beside = lambda item, words=(): "".join(x + "\n" for x in context.beside_lines(item, words=words))
        if self.st.get("replacedBy"):
            return  # Main has offered another plan in its place, and knows it
        if self.st["over"] or self.st["stopped"]:
            files = [str(self.out(o)) for n in self.plan.order for o in self.plan.nodes[n].get("outputs") or [] if self.out(o).is_file()]
            items = [{"end": self.st["over"] or "STOPPED", "files": files}]
        for item in items:
            if item.get("plan"):
                key = "plan"
                content = ('A new Hoghm plan waits for the user\'s OK: "%s".\n%s\n'
                           'Show the user this list in short and ask: Start this plan? The picture is in the Hoghm panel. End your turn. '
                           'When the user has answered, send one message to %s with the tool message_agent:\n'
                           'PLAN OK: <the user\'s words>\nor PLAN NO: <the user\'s words>\n'
                           'If the user wants something else in the plan, change it, make it again and offer it with: air-run PLAN --project DIR --instead "%s"') % (item["title"], "\n".join(context.offer_lines(item)), controller, self.dir)
            elif "gate" in item:
                key = "gate:%s:%s" % (item["gate"], item["round"])
                content = "The user decides now: %s.\n" % item["title"]
                words = [("RESUME", "CONTINUE"), ("REWORK", "AGAIN")]
                content += beside(item, words) + "First show the user in short what it is about, then ask exactly this:\n" + ("\n".join(q["text"] + (" [" + ", ".join(q["choices"]) + "]" if q.get("choices") else "") for q in item["questions"]) or item["title"])
                content += "\nIf the user says no, use AGAIN or STOP, not CONTINUE."
                content += "\nEnd your turn. When the user has answered, send one message to %s with the tool message_agent:" % controller
                gate, round_no, actions = item["gate"], item["round"], item["actions"]
                content += "\nUse the round number from the question the user answered."
                if "RESUME" in actions:
                    content += "\nGATE %s CONTINUE %d: <the user\'s words>" % (gate, round_no)
                if "REWORK" in actions:
                    content += "\nTo repeat the work before it: GATE %s AGAIN %d: <what should change>." % (gate, round_no)
                if "STOP" in actions:
                    content += "\nTo end the run: GATE %s STOP %d: <the user\'s words>" % (gate, round_no)
                if len(item["questions"]) > 1:
                    content += "\nFor several questions, put each answer on a line: question-id = answer."
                fixed = [q for q in item["questions"] if q.get("choices")]
                if fixed and "RESUME" in actions:
                    content += "\nWith CONTINUE, put below the words one line for each question with fixed answers, the answer exactly as written here:\n" + "\n".join("%s = %s" % (q["id"], " | ".join(q["choices"])) for q in fixed)
            elif "failed" in item:
                key = "failed:%s:%s" % (item["failed"], item["attempts"])
                logfile = self.dir / "logs" / ("%s-%d.log" % (item["failed"], item["attempts"]))
                reason = "\n".join(line for line in (item["error"] or "").splitlines() if line.strip() and not re.fullmatch(r"[-–—\s]+", line))
                content = ('Step "%s" failed: %s\nLog: %s\n%sThe user decides what happens now. Show the user the reason in short, '
                           'say what you would suggest, and ask. End your turn. When the user has answered, send one message to %s with the tool message_agent:') % (item["title"], reason, logfile, beside(dict(item, effects=[e for e in item["effects"] if e["answer"] != "BY-HAND"]), [(x, "%s %s" % (x, item["failed"])) for x in ("RETRY", "AGAIN")] + [("STOP", "GATE %s STOP" % item["failed"])]), controller)
                if item["again"]:
                    own = self.plan.nodes[item["failed"]]["kind"] == "agent"
                    content += "\nAGAIN %s: <what should change> (%s)" % (item["failed"], "this step is done again with these words" if own else
                                                                         "the work before it, %s, is done again with these words, then this step" % ", ".join(item["again"]))
                content += "\nRETRY %s (only this step, unchanged)\nSTOP (stop now; the run can go on later)\nGATE %s STOP: <the user's words> (end the run for good)" % (item["failed"], item["failed"])
            elif "end" in item:
                key = "end:" + item["end"]
                phrase = {"DONE": "is " + status_word(self.plan, self.st), "ENDED_BY_MAIN": "was ended by Main", "STOPPED": "was stopped"}[item["end"]]
                content = 'The run "%s" %s.\nResult files:\n%s\nShow the user one line per step and the result files. No answer to me is needed.' % (self.plan.sd["title"], phrase, "\n".join(item["files"]) or "none")
                if item["end"] == "STOPPED":
                    if reason := self.st.get("stopReason"):
                        content += "\nReason: " + reason + "."
                    content += "\nOpen a fresh chat with messages in this project in Air and run outside the sandbox: " + af.typed(
                        [sys.executable, "-X", "utf8", "-B", str(HERE / "hoghm.py"), "air-resume", str(self.dir)])
            else:
                mid = item.get("question") or item.get("proposal")
                key = "message:" + mid
                title = self.plan.nodes[item["step"]]["title"] if item["step"] in self.plan.nodes else item["step"]
                if item.get("clash") is not None:
                    opening = "Two steps have changed the same file, and the controller waits:"
                elif item.get("question"):
                    opening = 'The agent of step "%s" asks the user%s:' % (title, " and waits" if item["blocking"] else "")
                else:
                    opening = 'The agent of step "%s" suggests a change of the plan:\nNothing changes by itself.' % title
                content = '%s\n"%s"\n%sSay in short what it is about and ask the user exactly this. End your turn. When the user has answered, send one message to %s with the tool message_agent:\nANSWER %s: <the user\'s words>' % (opening, item["text"], beside(item), controller, mid)
                if item.get("clash") is not None:
                    content += "\nBegin the words with CONTINUE or with AGAIN and the step, for example: ANSWER %s: CONTINUE: <the user's words>" % mid
            if key in self.st.get("mainTold", []):
                continue
            if key not in self.st.get("mainQueued", []):
                self.emit("main-tell-queued", item=key)
            try:
                self.relay.send(to, content)
            except OSError:
                continue
            self.emit("main-told", item=key)

    def group_tick(self):
        if self.no_group:
            return
        group = self.st.get("airGroup")
        if group is None:
            name = "%s %s" % (self.plan.sd["title"], time.strftime("%d %b %H:%M", time.localtime()))
            self.emit("air-group-requested", name=name)
            def create():
                code, out, err = self.air_call(["group", "create", name], log=self.dir / "logs" / "air.log", timeout=10)
                request = re.search(r"(?m)^request:\s*(\S+)", out + "\n" + err)
                self.group_request = request.group(1) if request else None
                if "CONFIRMATION_DENIED" in out + err:
                    self.report(None, "air-group-none", 0, True)
            threading.Thread(target=create, daemon=True).start()
            group, self.group_checked = self.st["airGroup"], time.monotonic()  # look for it later, not at the same moment
        if not group.get("id") and not group.get("refused") and not self.group_polling and time.monotonic() < self.group_until and time.monotonic() - self.group_checked >= 5:
            self.group_checked = time.monotonic()
            self.group_polling = True
            def look():
                found = self.find_group(group["name"])
                if not found and self.group_request and self.said_no(self.group_request):
                    self.report(None, "air-group-none", 0, True)
                self.report(None, "air-group-list", 0, found)
            threading.Thread(target=look, daemon=True).start()
        if not group.get("id") and not group.get("settled") and time.monotonic() >= self.group_until:
            self.emit("air-group-none", refused=False)  # nobody has answered: nothing says any more that Air asks
        if group.get("id") and not group.get("refused") and not self.moving:  # one after the other: "Allow for This Session" doesn't cover a question that waits already
            session = group.get("moving") or next((x for x in self.st.get("airSessions", []) if x not in self.st.get("airMoved", [])), None)  # after a crash first the one whose question may still wait: Air knows the same move again; also the chats of steps that were done before the user allowed the group
            if session:
                self.emit("air-group-move-requested", session=session, group=group["id"])
                def move():
                    self.moved = self.move_chat(session, group["id"])
                    self.report(None, "air-group-move", 0, session, self.moved)
                self.moving, self.move_until = threading.Thread(target=move, daemon=True), time.monotonic() + ANSWER_TIME
                self.moving.start()

    def find_group(self, name):
        code, out, _ = self.air_call(["group", "list"], log=self.dir / "logs" / "air.log", timeout=10)
        rows = [line.split("\t", 3) for line in out.splitlines()] if not code else []
        return next((row[0] for row in rows if len(row) == 4 and row[3] == name), None)

    def move_chat(self, session, group):
        """Moves one chat into the group. When Air asks the user, this waits for the answer. False: the user said no, or nobody answered."""
        log = self.dir / "logs" / "air.log"
        code, out, err = self.air_call(["group", "move", session, "--to", group], log=log, timeout=10)
        said = out + "\n" + err
        if "CONFIRMATION_PENDING" not in said:
            return "CONFIRMATION_DENIED" not in said  # any other refusal is about this one chat
        request = re.search(r"(?m)^request:\s*(\S+)", said)
        while time.monotonic() < self.move_until and self.dir.is_dir():
            time.sleep(ANSWER_LOOK)
            code, out, _ = self.air_call(["group", "sessions", "--group", group], log=log, timeout=10)
            if not code and session in re.split(r"\s+", out):
                return True
            if request and self.said_no(request.group(1)):
                return False
        return False

    def said_no(self, request):
        """The user said no to this question of Air, or Air doesn't know it any more (after a restart of IDEA)."""
        code, out, err = self.air_call(["group", "request", request], log=self.dir / "logs" / "air.log", timeout=10)
        return bool(re.search(r"(?i)denied|UNKNOWN_REQUEST", out + err))

    def late_group(self):
        """A short run can be over before the user has allowed its group. The run is closed, so nothing is written into it here."""
        group = (getattr(self, "st", None) or {}).get("airGroup")  # no state: the run could not even be read
        if not group or self.no_group or not self.relay or self.st["over"] != "DONE":
            return
        if group.get("refused"):
            return
        if self.moving:
            self.move_until = min(self.move_until, time.monotonic() + LATE_GROUP)
            self.moving.join(LATE_GROUP + 30)
            if not self.moved:
                return
        found, until = group.get("id"), time.monotonic() + LATE_GROUP
        while not found and time.monotonic() < until and self.dir.is_dir():
            found = self.find_group(group["name"])
            time.sleep(0 if found else 5)
        for session in self.st.get("airSessions", []) if found else []:
            if session not in self.st.get("airMoved", []):
                self.move_until = time.monotonic() + LATE_GROUP
                if not self.move_chat(session, found):
                    return

    def check_air_closed(self):
        now = time.monotonic()
        if now - self.air_check >= 20:
            self.air_check = now
            def check():
                result = self.air_call(["whoami"], log=self.dir / "logs" / "air.log", timeout=5)
                self.report(None, "air-check", 0, result[0], air.interruption(result))
            threading.Thread(target=check, daemon=True).start()
        return self.air_lost is not None and now - self.air_lost >= 60

    def starter_gone(self):
        if not self.starter or time.time() - self.looked < 1:
            return False
        self.looked = time.time()
        return not self.starter[1] or af.proc_identity(self.starter[0]) != self.starter[1]

    def halt(self, names):
        """End running steps. What they still report is dropped."""
        for n in names:
            self.working[n].stop.set()
        ended = {n: self.working.pop(n) for n in names}
        for job in ended.values():
            job.thread.join(30)
        keep = []
        while not self.results.empty():
            r = self.results.get()
            if r[0] not in names:
                keep.append(r)
        for r in keep:
            self.results.put(r)
        for job in ended.values():
            job.notes.end()
        for n, job in ended.items():  # its result is dropped, but what it did to the files stays
            self.files_after(n, job.attempt, job.notes)

    def end_old_processes(self):
        """After a crash an agent may still run. End it only if it is surely the one we started."""
        old = [(n, x["process"]) for n, x in self.st["nodes"].items() if x["state"] in ("RUNNING", "ASKING") and x["process"] and x["process"]["ident"]]
        for n, p in old:
            if af.same_process(p["pid"], p["ident"]):
                af.kill_tree_pid(p["pid"])
                self.emit("old-process-ended", node=n, pid=p["pid"])
        for n, p in old:  # what they still write must be there before the files are looked at
            af.wait_gone(p["pid"], p["ident"])

    # -- two steps, one file
    def files_before(self, n):
        """Another step works already: remember what Git sees now, to list later what nobody has reported."""
        if self.working and self.files_seen is None and self.files_watched:
            self.files_seen, self.together = edits.changed_files(self.st["project"]), set(self.working)
            self.files_watched = self.files_seen is not None
        self.together.add(n)

    def files_after(self, n, attempt, notes, at=None):
        """A step has ended. Is everything that the steps changed at the same time still there? If not, Main decides before anything new starts."""
        try:
            notes.end(at)
            known = {k for m in self.st["messages"].values() if m.get("clash") for k in m["clash"]["keys"]}
            until = time.monotonic() + 1
            while True:
                found, unclear = edits.look(self.dir, self.st["project"], n, attempt, known)
                if time.monotonic() >= until or not any(how is None and r.mine and r.step in self.working and not self.working[r.step].idle for c in found for r, how in c["rivals"]):
                    break
                time.sleep(0.2)  # an agent that still works may have done it a moment ago, and its report is on the way
            if self.files_seen is not None and not self.working:  # nobody works any more, so everybody has reported
                now, seen, self.files_seen = edits.changed_files(self.st["project"]), self.files_seen, None
                self.files_watched = now is not None
                told = {key for f in (self.dir / "edits").glob("*.jsonl") for key in edits.Attempt(f).edits}
                unclear += [{"path": p, "why": "no agent reported this change"} for p in sorted(set(now or {}) | set(seen)) if now is not None and now.get(p, "") != seen.get(p, "") and edits.same(p) not in told and not inside(p, self.dir)]
            said = {(f["path"], f["why"]) for x in self.st.get("unclear") or [] for f in x["files"]}
            unclear = [f for f in unclear if (f["path"], f["why"]) not in said]
            if unclear:
                self.emit("files-unclear", steps=sorted(self.together | {n}), files=unclear[:30], more=max(0, len(unclear) - 30))
            if found:
                self.ask_about(n, attempt, found)
            notes.checked()
        except Exception as e:  # a mistake here must not end the run
            try:
                self.emit("files-not-checked", node=n, error=repr(e)[:500])
            except OSError:
                pass

    def look_again(self):
        """After a crash: the steps that were cut off have also left changes behind."""
        left = []
        for f in sorted((self.dir / "edits").glob("*.jsonl")):
            try:
                a = edits.Attempt(f)
            except (OSError, ValueError):
                continue
            if not a.was_checked and a.step in self.plan.nodes:
                left.append((a, edits.Notes(self.dir, self.st["project"], a.step, a.attempt)))
        for a, notes in left:
            if not a.ended:
                notes.cut_off()
        for a, notes in left:
            self.files_after(a.step, a.attempt, notes, a.ended)

    def ask_about(self, n, attempt, found):
        def name(a):
            return "'%s' (%s)" % (self.plan.nodes[a.step]["title"], a.step) if a.mine and a.step in self.plan.nodes else "step '%s' of another run, %s," % (a.step, a.run.name)
        what = {"lost": "is not there any more", "back": "was undone: what it had taken out is there again", "gone": "is lost: the file does not exist any more",
                "unknown": "may be lost: both changed the file, and Hoghm could not see the text", "moved": "is still in the file, but under another condition or loop, so it does something else now",
                "renamed": "is half undone: it gave this file the new name %s, but the old name is there again, with other work in it"}
        how = {"edit": "changed the file after it", "moment": "changed the file at the same moment", "said": "says that it changed the file too", "command": "ran a command with the name of this file", None: "worked at the same time"}  # None: the file is gone, or the step was cut off
        short, long = [], ["# Two steps, one file", "", "These steps worked at the same time. Nothing new starts until Main has decided.", ""]
        for c in found:
            rivals = "; ".join("%s %s" % (name(a), how[h]) for a, h in c["rivals"])
            line = next((x for x in c["lines"] if len(x) > 2), "")
            said = what[c["what"]].replace("%s", os.path.relpath(c["to"], self.st["project"]) if c.get("to") and inside(c["to"], self.st["project"]) else str(c.get("to")))
            short.append("- %s: the change of %s %s; %s.%s" % (os.path.relpath(c["path"], self.st["project"]) if inside(c["path"], self.st["project"]) else c["path"], name(c["owner"]), said, rivals,
                                                               " %s, for example: %s" % ("Missing" if c["what"] == "lost" else "Moved", cut(line, 120)) if line and c["what"] in ("lost", "moved") else ""))
            long += ["## %s" % c["path"], "- The change of %s, %s, %s." % (name(c["owner"]), c["at"], said), "- %s." % rivals]
            long += ["- The file as that step left it: %s" % c["copy"]] if c["copy"] else ["- Hoghm has no copy of that step's version."]
            if c["lines"]:
                long += ["- %s:" % {"lost": "Lines that are missing now", "moved": "Lines that stand under another condition or loop now"}.get(c["what"], "Lines that are there again"), "", "```"] + [cut(x, 400) for x in c["lines"][:60]] + ["```"]
                long += ["(%d more lines)" % (len(c["lines"]) - 60)] * (len(c["lines"]) > 60)
            long.append("")
        report = self.dir / "edits" / ("clash-%s-%d.md" % (n, attempt))
        af.write_text(report, "\n".join(long))
        steps = sorted({a.step for c in found for a in [c["owner"]] + [r for r, _ in c["rivals"]] if a.mine})
        own = list(dict.fromkeys(c["owner"].step for c in found if c["owner"].mine))
        ask = "CONTINUE: it is fine as it is." + (" AGAIN %s: this step works once more and puts its change in again; you can add words after the step's name and a colon." % own[0] if own else "")
        about = "Two steps worked at the same time and one change got lost. Nothing new starts until this is decided.\n%s" % "\n".join(short)
        self.emit("message", type="QUESTION", to="main", blocking=True, text="%s\nAnswer with one of these:\n%s" % (about, ask),
                  clash={"keys": [k for c in found for k in c["keys"]], "steps": steps, "own": own, "about": about, "report": str(report)}, **{"from": "controller"})

    def settle(self, mid, q, b):
        """Main's answer about such a file."""
        step, words = clash_answer(q, b["words"])
        if not step:
            return self.emit("message", msg=mid, type="ANSWER", to="controller", text=b["words"], messageId=b.get("messageId"), replyTo=q["id"], **{"from": "main"})
        reset = self.plan.reset_by([step])
        self.halt([r for r in self.working if r in reset])
        self.emit("node-again", msg=mid, node=step, redo=[step], words=words or "Put your lost change in again.", messageId=b.get("messageId"), reset=reset, resetGates=self.plan.gates_in(reset),
                  keepRounds=self.plan.around(step), closes=q["id"], clash={f: q["clash"][f] for f in ("report", "steps")})

    # -- messages from Main
    def read_messages(self):
        for f in sorted((self.dir / "inbox").glob("*.json")):
            mid = f.stem
            if mid not in self.st["seen"]:
                try:
                    m = af.read_json(f)
                    if not isinstance(m, dict) or m.get("id") != mid or m.get("from") != "main":
                        raise Problem("not a message from Main")
                    self.take(m)
                except (Problem, ValueError, KeyError, TypeError, AttributeError) as e:
                    reason = str(e) if isinstance(e, Problem) else "unreadable: %r" % e
                    self.emit("message-refused", msg=mid, reason=reason)
                    self.air_replies[mid] = reason
            af.replace_retry(f, self.dir / "messages" / f.name)
            if self.st["over"] or self.st["stopped"]:
                return

    def take(self, m):
        mid, body = m["id"], m.get("body") or {}
        if m["type"] == "PLAN":
            if self.st.get("planApproved", True):
                raise Problem("the plan is not waiting for approval")
            if not isinstance(body.get("words"), str) or not body["words"].strip() or not body.get("messageId"):
                raise Problem("the plan answer needs Main's words and a message id")
            if body.get("action") not in ("OK", "NO"):
                raise Problem("the plan answer must be OK or NO")
            return self.emit("plan-approved" if body["action"] == "OK" else "plan-declined", msg=mid, words=body["words"], messageId=body["messageId"], **({"by": body["by"]} if body.get("by") else {}))
        if m["type"] == "GATE":
            return self.take_answer(mid, body)
        if m["type"] in ("INFO", "QUESTION", "ANSWER"):
            return self.take_words(mid, m["type"], body)
        if m["type"] != "CTRL":
            raise Problem("the message type '%s' is not known yet" % m["type"])
        what = body.get("command")
        if what == "pause":
            self.emit("paused", msg=mid)
        elif what == "resume":
            self.emit("resumed", msg=mid)
        elif what == "stop":
            self.read_results()  # work that is already finished counts
            self.halt(list(self.working))
            self.emit("run-stopped", msg=mid)
        elif what == "open":
            node = body.get("node")
            info = (self.st.get("air") or {}).get("mainChat") if node == "main" else self.st["nodes"].get(node, {}).get("air")
            if not self.relay or not info:
                raise Problem("there is no connected Air chat for '%s'" % node)
            self.emit("air-open-requested", msg=mid, node=node)
            def opening():
                code, out, err = self.air_call(["session", "open", info["session"]], log=self.dir / "logs" / "air.log", timeout=8)
                self.report(None, "air-opened", 0, mid, node, (err or out or "Air could not open the chat.") if code else None)
            threading.Thread(target=opening, daemon=True).start()
        elif what == "again":
            node, words, message_id = body.get("node"), body.get("words"), body.get("messageId")
            redo = check_again(self.plan, self.st, node, words, message_id)
            failed = self.st["nodes"][node]
            reset = self.plan.reset_by(redo)
            self.halt([r for r in self.working if r in reset])
            self.emit("node-again", msg=mid, node=node, redo=redo, words=words, messageId=message_id, reset=reset, resetGates=self.plan.gates_in(reset), keepRounds=self.plan.around(node),
                      failedTitle=self.plan.nodes[node]["title"], failedReason=failed["error"],
                      failedLog=str(self.dir / "logs" / ("%s-%d.log" % (node, failed["attempt"]))))
        elif what in ("end", "by-hand"):
            node, words = body.get("node"), body.get("words")
            check_end(self.plan, self.st, what, node, words)
            attempt, files, outcome = self.st["nodes"][node]["attempt"], {}, None
            if what == "by-hand":
                problem, files = self.files_of(node)
                if problem:
                    raise Problem("%s. Put your result there first" % problem)
                outcome = self.verdict(node)
            self.halt([n for n in self.working if n == node])
            if what == "end":
                self.emit("node-failed", msg=mid, node=node, attempt=attempt, error="ended by the user: " + words, again=False, key=self.plan.session(node))
            else:
                self.emit("node-done", msg=mid, node=node, attempt=attempt, files=files, byHand=words, **({"outcome": outcome} if outcome else {}))
        elif what == "retry":
            x = self.st["nodes"].get(body.get("node"))
            if not x or x["state"] != "FAILED":
                raise Problem("only a failed step can be retried, '%s' is not one" % body.get("node"))
            self.emit("node-retry", msg=mid, node=body["node"])
        else:
            raise Problem("the command '%s' is not known" % what)

    def take_answer(self, mid, b):
        gid = b.get("gate")
        answers = check_answer(self.plan, self.st, b, self.dir)
        if answers is None:
            self.halt(list(self.working))
            return self.emit("run-ended", msg=mid, node=gid, words=b["words"], messageId=b["messageId"])
        node, extra = gate_node(self.plan, gid), {}
        if b["action"] == "REWORK":
            redo = b.get("redo") or default_redo(self.plan, node)
            reset = self.plan.reset_by(redo)
            self.halt([n for n in self.working if n in reset])
            extra = {"redo": sorted(redo), "reset": reset, "resetGates": self.plan.gates_in(reset), "keepRounds": self.plan.around(node)}
            if self.plan.back[node]:
                extra["report"] = [str(p) for c in self.plan.checks(node) for p in self.said_where(c)]
        elif b["action"] == "RESUME" and self.plan.nodes[node]["kind"] == "gate" and self.plan.outcomes(node):
            extra = {"outcome": next((answers[q["questionId"]] for q in self.plan.gates[gid]["questions"] if q["answerMode"] == "choice" and q["questionId"] in answers), None)}
        if b["action"] == "STOP":
            self.halt(list(self.working))
        self.emit("gate-answered", msg=mid, node=node, gate=gid, action=b["action"], words=b["words"], messageId=b["messageId"], answers=answers, **extra)

    def take_words(self, mid, kind, b):
        """Main writes to an agent."""
        check_words(self.plan, self.st, kind, b)
        q = self.st["messages"].get(b.get("replyTo"))
        if q and q.get("clash"):
            return self.settle(mid, q, b)
        self.emit("message", msg=mid, type=kind, to=q["from"] if q else b["to"], text=b["words"], messageId=b.get("messageId"), replyTo=q and q["id"], **{"from": "main"})

    # -- messages of the agents
    def called(self, req):
        """Runs in a thread of the bus: hand the call to the controller thread and wait for its answer."""
        try:
            answer = self.places(req)
        except Exception as e:  # the agent must get an answer in any case
            answer = {"error": "The places can't be found now: %s Go on with your work; the check after you looks again." % e} if req.get("tool") == "flow_places" else None
        if answer:
            return answer
        box = queue.Queue()
        self.report(None, "tool", 0, req, box)
        try:
            return box.get(timeout=25)
        except queue.Empty:
            return {"error": "The workflow controller is busy. Nothing is known about this message."}

    def places(self, req):
        """flow_places, and the look at the open places when an agent says that it is done. Runs in a thread of the bus, because IDEA may need some seconds. None: the controller goes on."""
        tool, args = req.get("tool"), req.get("args") if isinstance(req.get("args"), dict) else {}
        if tool != "flow_places" and not (tool == "flow_done" and args.get("status") == "done"):
            return None
        n, j = next(((n, j) for n, j in list(self.working.items()) if j.token == req.get("token") and not j.finishing), (None, None))
        checks = self.plan.checks_of(n) if n else []
        if tool == "flow_done" and (not checks or getattr(j, "told_places", 0) >= 2 or self.files_of(n)[0]):
            return None
        if not checks:
            return {"error": "No check of the plan is about your step."}
        fine = args.get("fine") or [] if tool == "flow_places" else []
        text, open_ = [], 0
        for c in checks:
            x = places.refresh(self.dir, c, 22)
            wrong = []
            for f in fine:
                try:
                    x = places.say(self.dir, c, f["name"], f["because"], n)
                except places.Trouble as e:
                    wrong.append(str(e))
            text += wrong + [places.listing(x)]
            open_ += len(places.left(x))
        if tool == "flow_done" and not open_:
            return None
        if tool == "flow_done":
            j.told_places = getattr(j, "told_places", 0) + 1
            return {"error": "The step is not done yet. These places use what you have changed:\n%s\nFor each open one: change it, or call flow_places with 'fine' and the reason. Then call flow_done again." % "\n".join(text)}
        return {"text": "\n".join(text) + ("\n%d open." % open_ if open_ else "\nNothing is open.")}

    def tool(self, req):
        """One call of an agent's tool. Returns the text for the agent."""
        n = next((n for n, j in self.working.items() if j.token == req.get("token") and not j.finishing), None)
        rid, args = req.get("id"), req.get("args")
        if not n:
            self.refused += 1
            if self.refused <= 20:  # write it down, but nobody can fill the disk this way
                self.emit("call-refused", reason="unknown or old attempt", tool=cut(req.get("tool"), 40))
            raise Problem("This attempt of the step is over. Nothing was saved.")
        if not isinstance(rid, str) or not re.fullmatch(r"t-[0-9a-f]{32}", rid) or not isinstance(args, dict):
            raise Problem("This is not a proper call.")
        if rid in self.st["seen"]:
            return "Saved already."
        do = {"flow_where": self.tool_where, "flow_send": self.tool_send, "flow_done": self.tool_done, "flow_propose": self.tool_propose}.get(req.get("tool"))
        if not do:
            raise Problem("There is no tool '%s'." % req.get("tool"))
        return do(n, self.working[n], rid, args)

    def words(self, args, limit=bus.TEXT_LIMIT):
        t = args.get("text")
        if not isinstance(t, str) or not t.strip():
            raise Problem("The text is empty.")
        if len(t) > limit:
            raise Problem("The text has %d characters, the limit is %d. Write the details to a file in the project and send its path." % (len(t), limit))
        return t.strip()

    def sent(self, n, j, to_main):
        """Messages of this attempt that count for the limit. Answers are free: somebody waits for them."""
        return sum(m["from"] == n and m["attempt"] == j.attempt and (m["to"] == "main") == to_main and not m["replyTo"] for m in self.st["messages"].values())

    def tool_where(self, n, j, rid, args):
        st, plan = self.st, self.plan
        return json.dumps({"you": {"step": n, "title": plan.nodes[n]["title"], "attempt": j.attempt}, "run": status_of(st), "stateSeq": st["seq"],
                           "steps": [{"step": x, "title": plan.nodes[x]["title"], "by": who_does(plan, x), "state": st["nodes"][x]["state"], "progress": (st["nodes"][x]["progress"] or {}).get("text"),
                                      "files": [str(self.out(o)) for o in plan.nodes[x].get("outputs") or []] if st["nodes"][x]["state"] == "DONE" else []} for x in plan.order],
                           "afterYou": plan.after[n], "youCanWriteTo": ["main"] + [x for x in self.working if x != n and plan.nodes[x]["kind"] == "agent"],
                           "helpersYouCanAsk": self.helpers(),
                           "openQuestions": [{k: m[k] for k in ("id", "from", "to", "text")} for m in st["messages"].values() if m["open"] and m["type"] == "QUESTION" and n in (m["from"], m["to"])],
                           "messagesLeft": max(0, plan.max_messages - self.sent(n, j, False))}, ensure_ascii=False)

    def tool_send(self, n, j, rid, args):
        kind, to, text = args.get("type"), args.get("to"), self.words(args, bus.SYNC_LIMIT if args.get("type") == "SYNC" else bus.TEXT_LIMIT)
        if kind == "SYNC":
            j.syncs = getattr(j, "syncs", 0) + 1
            if j.syncs > MAX_SYNC:
                raise Problem("That is enough progress for one step. Go on with the work.")
            self.emit("progress", msg=rid, node=n, text=text)
            return "Shown on the status page."
        if kind == "ANSWER":
            mine = [m for m in self.st["messages"].values() if m["open"] and m["type"] == "QUESTION" and m["to"] == n]
            fit = [m for m in mine if isinstance(args.get("replyTo") or "", str) and m["id"] == args.get("replyTo") or (not args.get("replyTo") and to in (None, "", m["from"]))]
            if len(fit) != 1:
                raise Problem("Say which question you answer (replyTo). Open questions to you: %s." % (", ".join("%s from %s" % (m["id"], m["from"]) for m in mine) or "none"))
            self.emit("message", msg=rid, type="ANSWER", to=fit[0]["from"], text=text, attempt=j.attempt, replyTo=fit[0]["id"], **{"from": n})
            return "Sent to %s." % fit[0]["from"]
        if kind not in ("INFO", "QUESTION"):
            raise Problem("Agents can send INFO, QUESTION, ANSWER and SYNC, not '%s'. Only Main and the controller can send others." % cut(kind, 40))
        if to == "main":
            if self.sent(n, j, True) >= MAX_TO_MAIN:
                raise Problem("Limit reached: %d messages to Main in this attempt. Finish your step, or report it with flow_done as blocked." % MAX_TO_MAIN)
            if kind == "QUESTION" and not self.reasons(args) and not j.sent_back:
                j.sent_back = True  # once for each question: then it goes through as it is
                raise NotYet("Not sent yet. The user sees only your question, not your work. Send it again %s say what you found and why you can't decide it yourself, and for each possible answer what happens then." % (
                    "with these lines below it: 'WHY: ...' to" if j.air else "with 'why' to"))
            j.sent_back = False
        else:
            if not isinstance(to, str):
                raise Problem("There is no agent step '%s'. flow_where shows the names." % cut(to, 40))
            if to not in self.plan.nodes and to in self.helpers():
                if kind != "QUESTION":
                    raise Problem("'%s' is a helper: it answers a QUESTION and does nothing with an INFO." % to)
                if self.sent(n, j, False) >= self.plan.max_messages:
                    raise Problem("Limit reached: %d messages to other agents in this attempt." % self.plan.max_messages)
                return self.saved_question(n, j, rid, args, to, helper=True)
            x = self.working.get(to)
            if to == n:
                raise Problem("That is your own step.")
            if to not in self.plan.nodes or self.plan.nodes[to]["kind"] != "agent":
                raise Problem("There is no agent step '%s'. flow_where shows the names." % cut(to, 40))
            state = self.st["nodes"][to]["state"]
            if not x or x.finishing:
                if state in ("DONE", "FAILED", "SKIPPED") or x:
                    raise Problem("The agent of '%s' has ended its work%s. Ask Main if you need more." % (
                        to, ". Its files: " + ", ".join(str(self.out(o)) for o in self.plan.nodes[to]["outputs"]) if state == "DONE" else ""))
                if kind == "QUESTION":
                    raise Problem("Step '%s' has not started yet, so nobody can answer. You can send INFO (it gets it at its start), or ask Main." % to)
            if self.sent(n, j, False) >= self.plan.max_messages:
                raise Problem("Limit reached: %d messages to other agents in this attempt. Finish your step without more talk, or ask Main." % self.plan.max_messages)
        if kind == "QUESTION":
            return self.saved_question(n, j, rid, args, to)
        self.emit("message", msg=rid, type=kind, to=to, text=text, attempt=j.attempt, **{"from": n})
        return "Saved as m%d." % self.st["seq"]

    @staticmethod
    def reasons(args):
        """What an agent says beside its question: {"why", "answers": [{answer, then}]}, only what is there."""
        why, answers = args.get("why"), args.get("answers") or []
        if why is not None and not isinstance(why, str) or not isinstance(answers, list) or not all(isinstance(a, dict) and all(isinstance(a.get(k), str) and a[k].strip() for k in ("answer", "then")) for a in answers):
            raise Problem("'why' must be a text, and 'answers' a list of {\"answer\": ..., \"then\": what happens with this answer}.")
        out = {"why": cut((why or "").strip(), bus.TEXT_LIMIT), "answers": [{"answer": cut(" ".join(a["answer"].split()), 100), "then": cut(a["then"].strip(), 500)} for a in answers[:6]]}
        return {k: v for k, v in out.items() if v}

    def saved_question(self, n, j, rid, args, to, **kw):
        block = args.get("blocking") is True
        self.emit("message", msg=rid, type="QUESTION", to=to, text=self.words(args), attempt=j.attempt, blocking=block, **self.reasons(args), **kw, **{"from": n})
        return "Saved as m%d. %s" % (self.st["seq"], "End your turn now, without your result: the answer starts a new turn. Don't wait or poll." if block else
                                     "Go on with your work. The answer arrives by itself as a new message, if it comes before your step is done.")

    def helpers(self):
        """{name: what it is for} of the helpers that can be asked without a step of their own."""
        if self.on_call is None:
            import hoghm_helpers as helpers
            self.on_call = {k: x.get("about", "") for k, x in helpers.on_call(self.st["project"], self.plan.supervisor).items()}
        return self.on_call

    def ask_helpers(self):
        """Hand the open questions to the helpers' program, and bring its answers. The question is saved here first, so a crash on either side loses nothing."""
        waiting = [q for q in self.st["messages"].values() if q["open"] and q["helper"] and q["type"] == "QUESTION"]
        if not waiting:
            return
        import hoghm_helpers as helpers
        project, now = self.st["project"], time.monotonic()
        self.helpers_there(project)
        for q in waiting:
            rid = helpers.name_of(self.dir, q["id"])
            since, unsaved = self.handed(rid, lambda: helpers.put(project, q["to"], {"from": "step", "run": self.dir.name, "step": q["from"]}, bus.with_why(q), rid))
            a = None if unsaved or since is None else helpers.fetch(rid)
            if not a and not unsaved and (since is None or now - since < HELPER_LIMIT):
                continue
            problem = unsaved or (a["problem"] if a else "no answer in %d minutes" % (HELPER_LIMIT // 60))
            self.emit("message", type="ANSWER", to=q["from"], replyTo=q["id"], helper=True, **(
                {"from": "controller", "text": "No answer to %s (%s): the helper '%s' could not answer: %s. Go on without it, or ask Main." % (q["id"], bus.one_line(q["text"]), q["to"], problem)} if problem else {"from": q["to"], "text": a["text"]}))
            helpers.fetched(rid)

    def helpers_there(self, project):
        """The helpers' program runs. If it can't be started now (a full disk), the run goes on; it is tried again."""
        if time.monotonic() - self.helpers_seen > 10:
            self.helpers_seen = time.monotonic()
            import hoghm_helpers as helpers
            with contextlib.suppress(OSError):
                helpers.ensure(project)

    def handed(self, rid, put):
        """(since when the helpers' program has this question, or None; why it can't get it). A question that can't be saved (a full disk) doesn't end the run:
        it is tried again every 10 seconds, and when that has not worked for HELPER_LIMIT, its asker is told."""
        now = time.monotonic()
        if rid in self.helper_asked:
            return self.helper_asked[rid], None
        first, last = self.unsaved.get(rid, (now, -60))
        if now - last < HELPER_AGAIN:
            return None, None
        try:
            put()
        except OSError as e:
            self.unsaved[rid] = (first, now)
            return None, ("it could not be saved: %s" % e if now - first >= HELPER_LIMIT else None)
        self.unsaved.pop(rid, None)
        self.helper_asked[rid] = now
        return now, None

    def supervise(self):
        """The supervisor has no step. It hears what the agents write to each other and which step went wrong, and may send advice. Nobody waits for it.
        What it hears is saved first, so a crash on either side loses nothing."""
        sup = self.plan.supervisor
        if not sup:
            return
        import hoghm_helpers as helpers
        st, now, heard = self.st, time.monotonic(), self.st.get("heard") or {"id": None, "upTo": 0, "times": 0}
        if not heard["id"]:
            if heard["times"] >= MAX_HEARD:
                return
            news, wakes = self.news(heard["upTo"])
            if not wakes:
                return
            self.emit("supervisor-hears", id=helpers.name_of(self.dir, "s%d" % (st["seq"] + 1)), upTo=st["seq"], to=sup, text="\n".join(news))
            heard = st["heard"]
        rid = heard["id"]
        self.helpers_there(st["project"])
        since, unsaved = self.handed(rid, lambda: helpers.put(st["project"], heard["to"], {"from": "run", "run": self.dir.name}, heard["text"], rid))
        a = None if unsaved or since is None else helpers.fetch(rid)
        if not a and not unsaved and (since is None or now - since < HELPER_LIMIT):
            return
        problem = unsaved or (a["problem"] if a else "no answer in %d minutes" % (HELPER_LIMIT // 60))
        for to, words in [] if problem else advice(a["text"])[:MAX_ADVICE]:
            x = st["nodes"].get(to)
            if not (x and self.plan.nodes[to]["kind"] == "agent" and x["state"] in ("WAITING", "RUNNING", "ASKING")):
                to, words = "main", words if to == "main" else "(about '%s', which can't hear it now) %s" % (to, words)
            self.emit("message", type="INFO", to=to, text=words[:bus.TEXT_LIMIT], helper=True, **{"from": heard["to"]})
        self.emit("supervisor-done", problem=problem)
        helpers.fetched(rid)

    def news(self, since):
        """(lines about what has happened after this event, is it worth waking somebody). What a supervisor wrote itself is no news for it."""
        st, found = self.st, []
        for m in st["messages"].values():
            if int(m["id"][1:]) > since and m["from"] not in (self.plan.supervisor, "controller") and m["to"] != self.plan.supervisor:
                found.append((int(m["id"][1:]), True, "%s, %s from %s to %s%s:\n%s" % (m["id"], m["type"], m["from"], m["to"], " (answer to %s)" % m["replyTo"] if m["replyTo"] else "", bus.quoted(m["text"][:2000]))))
        for seq, n, word in st.get("ends") or []:
            if seq > since and self.plan.nodes[n]["kind"] in WORK:
                words = self.plan.outcomes(n)
                bad = str(word).startswith("failed: ") or bool(words) and word is not None and word != words[0]
                found.append((seq, bad, "Step '%s' (%s) has ended%s.%s" % (n, self.plan.nodes[n]["title"], ": " + str(word) if word else "", " Its output: %s" % self.newest_log(n) if bad else "")))
        out, size = [], 0
        for _, _, line in sorted(found, reverse=True):  # the newest ones, if it is too much
            size += len(line)
            if size > 12000:
                out.append("(older news is left out)")
                break
            out.append(line)
        now = ["%s: %s" % (n, st["nodes"][n]["state"].lower()) for n in self.plan.order if self.plan.nodes[n]["kind"] == "agent"]
        return out[::-1] + ["The agents' steps now: " + ", ".join(now)], any(x[1] for x in found)

    def newest_log(self, n):
        return self.dir / "logs" / ("%s-%d.log" % (n, self.st["nodes"][n]["attempt"]))

    def tool_done(self, n, j, rid, args):
        status, text = args.get("status"), args.get("text")
        if status not in ("done", "failed", "blocked"):
            raise Problem("The status must be done, failed or blocked.")
        text = self.words(args) if status != "done" or text else ""
        if status == "done":
            problem = self.files_of(n)[0]
            if problem:
                raise Problem("The step is not done yet: %s" % problem)
            if blocking(self.st, n):
                raise Problem("You still wait for the answer to %s. End your turn; the answer starts a new one." % ", ".join(m["id"] for m in blocking(self.st, n)))
        for path in re.findall(r"(?im)^[\s*-]*CHANGED\b:?[ \t]+(\S.*?)[ \t]*$", text) if j.air else []:  # Hoghm can't see what a chat in Air does
            j.notes.said(path)
        self.emit("node-result", msg=rid, node=n, attempt=j.attempt, status=status, text=text)
        return "All expected files are there. End your turn now." if status == "done" else "Saved. Main sees your reason. End your turn now."

    def tool_propose(self, n, j, rid, args):
        text = self.words(args)
        if self.sent(n, j, True) >= MAX_TO_MAIN:
            raise Problem("Limit reached: %d messages to Main in this attempt." % MAX_TO_MAIN)
        self.emit("message", msg=rid, type="PROPOSAL", to="main", text=text, attempt=j.attempt, **{"from": n})
        return "Saved as m%d. Main decides. Go on with the plan as it is." % self.st["seq"]

    def letter(self, messages, is_air=False):
        return "\n\n".join(bus.for_agent(m, self.st["messages"].get(m["replyTo"]), air=is_air) for m in messages)

    def talk(self):
        """Bring the messages to the agents, then let the steps finish whose agent has nothing more to wait for."""
        while True:
            for n, j in self.working.items():
                new = [] if self.st["paused"] or j.finishing else [m for m in mail(self.st, n) if m["id"] not in j.handed]
                if new and j.idle:
                    ids = [m["id"] for m in new]
                    if getattr(j, "air", False):
                        j.handed.update(ids)
                    else:
                        self.emit("node-turn", node=n, attempt=j.attempt, messages=ids)
                    j.idle = False
                    j.orders.put(("turn", ids if getattr(j, "air", False) else None, self.letter(new, getattr(j, "air", False))))
                elif new and j.steer:
                    j.handed.update(m["id"] for m in new)
                    j.orders.put(("steer", [m["id"] for m in new], self.letter(new, getattr(j, "air", False))))
            self.remind()  # first: a reminded agent can still answer, so nobody loses a question because of one early end
            if not self.close_question():
                break
        for n, j in self.working.items():
            if j.idle and not mail(self.st, n):
                if not blocking(self.st, n):
                    if self.hopes(n, j):
                        continue
                    j.idle, j.finishing = False, True
                    j.orders.put(("finish", None, None))
                elif self.st["nodes"][n]["state"] != "ASKING":
                    self.emit("node-asks", node=n)

    def hopes(self, n, j):
        """It has ended its turn without its files, but another agent works on and may still write to it: a short wait costs less than a reminder."""
        if time.monotonic() - j.since >= PATIENCE or (self.st["nodes"][n]["result"] or {}).get("status") in ("failed", "blocked"):
            return False
        if not any(o is not j and not o.idle and not o.finishing and self.plan.nodes[x]["kind"] == "agent" for x, o in self.working.items()):
            return False
        try:
            return bool(self.files_of(n)[0])
        except OSError:
            return False

    def remind(self):
        """An agent that ends its turn without its files and waits for nothing has forgotten something, for example a message that came together with another one.
        Its step is not lost yet: it gets a new turn that says what is missing. Real messages start the count again."""
        for n, j in self.working.items():
            x = self.st["nodes"][n]
            if not j.idle or mail(self.st, n) or blocking(self.st, n) or x["reminded"] >= REMINDERS or (x["result"] or {}).get("status") in ("failed", "blocked") or self.hopes(n, j):
                continue
            try:
                problem = self.files_of(n)[0]
            except OSError:
                continue  # the step's own thread looks again and reports it
            if problem:
                mine = [m for m in self.st["messages"].values() if m["to"] == n and not outdated(self.st, m)]
                last, asked = max((m for m in mine if m["delivered"]), key=lambda m: m["delivered"]["at"], default=None), [m for m in mine if m["open"]]
                self.emit("node-turn", node=n, attempt=j.attempt, messages=[], reminder=x["reminded"] + 1, reason=problem)
                j.idle = False
                j.orders.put(("turn", None, bus.reminder(x["reminded"], REMINDERS, problem, last, asked, getattr(j, "air", False))))

    def close_question(self):
        """A question that its agent will not answer any more must not stop the one who asked."""
        for q in self.st["messages"].values():
            if not q["open"] or q["type"] != "QUESTION" or q["to"] == "main" or q["helper"]:
                continue
            n, j, why = q["to"], self.working.get(q["to"]), None
            if (not j or j.finishing) and self.st["nodes"][n]["state"] != "WAITING":
                why = "has ended its work"
            elif j and j.idle and q["delivered"] and not mail(self.st, n):
                if not blocking(self.st, n):
                    if self.hopes(n, j):
                        continue  # it gets a reminder first
                    why = "ended its turn without an answer"
                elif self.circle(n, q["from"]):
                    why = "waits for an answer itself, so nobody could go on"
            if why:
                self.emit("message", type="ANSWER", to=q["from"], replyTo=q["id"], text="No answer to %s (%s): the agent of step '%s' %s. Go on without it, or ask Main." % (
                    q["id"], bus.one_line(q["text"]), n, why), **{"from": "controller"})
                return True
        return False

    def circle(self, n, start):
        """Does n wait, directly or through others, for start, while all of them stand still?"""
        seen, todo = set(), [n]
        while todo:
            x = todo.pop()
            j = self.working.get(x)
            if x in seen or not j or not j.idle or mail(self.st, x):
                continue
            if x == start:
                return True
            seen.add(x)
            todo += [q["to"] for q in blocking(self.st, x)]
        return False

    # -- steps
    def servers_tried(self):
        """Does every tool server of the plan work? Asked after the OK and before the first step, and again when a step whose server didn't work shall start once more."""
        if self.servers is None:
            names = [] if self.st["testAgents"] else sorted({x for n in self.plan.order if self.plan.nodes[n]["kind"] == "agent" and self.st["nodes"][n]["state"] == "WAITING" for x in self.plan.servers(n)})
            self.servers = "now" if names else {}
            if names:
                threading.Thread(target=lambda: self.report(None, "servers", 0, {x: parts.try_server(self.tool_server(x), self.st["project"])[1] for x in names}), daemon=True).start()
        return self.servers != "now"

    def without_server(self):
        """The steps that need a server that doesn't work have failed; the others go on."""
        for n in self.plan.order:
            bad = ["the tool server '%s' does not work: %s" % (x, self.servers[x]) for x in self.plan.servers(n) if self.servers.get(x)] if self.plan.nodes[n]["kind"] == "agent" else []
            if bad and self.st["nodes"][n]["state"] == "WAITING":
                attempt = self.st["nodes"][n]["attempt"] + 1
                af.write_text(self.dir / "logs" / ("%s-%d.log" % (n, attempt)), "%s %s\n" % (af.now(), "\n".join(bad)))
                self.emit("node-started", node=n, attempt=attempt, messages=[])
                self.emit("node-failed", node=n, attempt=attempt, error="; ".join(bad), again=False)

    def start_ready(self):
        again = True
        while again:
            again = False
            for n in self.plan.order:
                before = self.plan.before[n]
                if clashes(self.st):  # also one that was found a moment ago
                    return
                note = self.st["nodes"][n]["note"] or {}
                if note.get("clash") and any(r != n and r in self.working and not self.working[r].idle for r in note["clash"]["steps"]):
                    continue  # it puts its change in again when the other one has finished, or it would get lost again
                if self.st["nodes"][n]["state"] != "WAITING" or blocking(self.st, n, "main") or any(self.st["nodes"][b]["state"] not in PASSED for b in before):
                    continue
                d = self.plan.nodes[n]
                kind, only_if = d["kind"], d.get("condition")
                taken = [b for b in before if self.st["nodes"][b]["state"] == "DONE" and (
                    (b, n) not in self.plan.only_if or holds(self.plan.only_if[b, n], self.st))]
                if before and not taken or kind != "loop" and only_if and not holds(only_if, self.st):
                    self.put_away(n)
                    self.emit("node-skipped", node=n, reason="not true: " + condition_text(only_if) if taken else "nothing before it was done")
                    again = True
                elif kind == "loop":
                    again = self.turn(n)
                    if again:
                        break  # many steps changed: look at all of them again
                elif kind in INSTANT:
                    self.emit("node-done", node=n)
                    again = True
                elif kind == "gate":
                    self.emit("gate-opened", node=n, gate=self.plan.nodes[n]["gateRef"], round=self.st["gates"][self.plan.nodes[n]["gateRef"]]["round"])
                elif kind == "agent" and any(self.servers.get(x) for x in self.plan.servers(n)):
                    self.servers = None  # somebody may have repaired it
                    return
                elif len(self.working) < self.plan.max_parallel:
                    self.start(n)

    def turn(self, n):
        """A loop: go on, go back, or ask Main when it went back often enough. True = other steps may start now."""
        d, x = self.plan.nodes[n], self.st["nodes"][n]
        if holds(d["loop"]["stopCondition"], self.st):
            self.emit("node-done", node=n)
            return True
        checks = self.plan.checks(n)
        said = ", ".join("'%s' said %s" % (self.plan.nodes[c]["title"], self.st["nodes"][c]["outcome"] or "nothing (skipped)") for c in checks)
        if x["rounds"] < self.plan.at_most(n):
            redo = self.plan.back[n]
            reset = self.plan.reset_by(redo)
            self.halt([r for r in self.working if r in reset])
            report = [str(p) for c in checks for p in self.said_where(c)]
            self.emit("loop-back", node=n, round=x["rounds"] + 1, atMost=self.plan.at_most(n), check=", ".join(checks), said=said, report=report, redo=redo, reset=reset,
                      resetGates=self.plan.gates_in(reset), keepRounds=[n] + self.plan.around(n))
            return True
        if d.get("gateRef"):
            self.emit("gate-opened", node=n, gate=d["gateRef"], round=self.st["gates"][d["gateRef"]]["round"])
        else:
            self.emit("node-failed", node=n, attempt=x["attempt"], error="after %d more rounds still: %s" % (x["rounds"], said), again=False)
        return False

    def said_where(self, n):
        """The files in which a step says why: its results, or the output of its command."""
        files = [self.out(o) for o in self.plan.nodes[n].get("outputs") or []]
        return [f for f in files + [self.dir / "logs" / ("%s-%d.out.txt" % (n, self.st["nodes"][n]["attempt"]))] if f.is_file()]

    def put_away(self, n):
        """An old file must never look like new work; it is kept."""
        attempt = self.st["nodes"][n]["attempt"]
        for o in self.plan.nodes[n].get("outputs") or [] if attempt else []:
            if self.out(o).exists():
                keep = self.dir / "old" / ("%s-%d" % (n, attempt)) / self.plan.artifacts[o]["path"]
                keep.parent.mkdir(parents=True, exist_ok=True)
                af.replace_retry(self.out(o), keep)

    def out(self, artifact):
        a = self.plan.artifacts[artifact]
        return (self.dir / "out" if artifact in self.plan.maker else Path(self.st["project"])) / a["path"]

    def start(self, n):
        x, d = self.st["nodes"][n], self.plan.nodes[n]
        attempt = x["attempt"] + 1
        prompt, problem, job = None, None, Job(attempt)
        job.air = d["kind"] == "agent" and not self.st["testAgents"] and self.plan.location(n) == "air"
        try:
            self.put_away(n)
            for o in d.get("outputs") or []:
                self.out(o).parent.mkdir(parents=True, exist_ok=True)
            missing = [str(p) for i in self.inputs(n) for p in i[1] if not p.is_file()]
            if missing:
                raise Problem("input file is missing: " + ", ".join(missing))
            if d["kind"] == "agent":
                prompt = self.prompt(n, attempt)
                af.write_text(self.dir / "logs" / ("%s-%d.prompt.md" % (n, attempt)), prompt)
                old = self.st.get("sessions", {}).get(self.plan.session(n))
                if old:
                    job.old, job.chat_before, job.again = old["id"], old.get("chat"), self.prompt(n, attempt, old)
                    af.write_text(self.dir / "logs" / ("%s-%d.again.md" % (n, attempt)), job.again)
        except (Problem, OSError) as e:
            problem = str(e)
        self.emit("node-started", node=n, attempt=attempt, messages=[m["id"] for m in mail(self.st, n)])
        if problem:
            return self.emit("node-failed", node=n, attempt=attempt, error=problem, again=False)
        self.files_before(n)
        job.notes = edits.Notes(self.dir, self.st["project"], n, attempt, self.st["nodes"][n]["started"])
        job.thread = threading.Thread(target=self.work, args=(n, attempt, prompt, job), daemon=True)
        self.working[n] = job
        job.thread.start()

    def inputs(self, n):
        """[(name, files, value)] of a step."""
        out = []
        for i in self.plan.nodes[n].get("inputs") or []:
            ref = i["sourceRef"]
            maker = {"artifact": self.plan.maker.get(ref), "node-output": ref}.get(i["sourceType"])
            if maker and self.st["nodes"][maker]["state"] == "SKIPPED":
                out.append((i["name"], [], "(nothing: the step '%s' was skipped)" % self.plan.nodes[maker]["title"]))
            elif i["sourceType"] == "artifact":
                out.append((i["name"], [self.out(ref)], None))
            elif i["sourceType"] == "node-output":
                out.append((i["name"], [self.out(o) for o in self.plan.nodes[ref].get("outputs") or []] if self.plan.nodes[ref]["kind"] == "agent" else self.said_where(ref), None))
            else:
                v = self.plan.sd["parameters"][ref]
                out.append((i["name"], [], v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)))
        return out

    def prompt(self, n, attempt, old=None):
        """What the agent of a step is told: the whole task. old: the session in which it goes on; if it has had this task there before, the text is short."""
        d, told = self.plan.nodes[n], bool(old) and n in old["steps"]
        earlier = self.dir / "old" / ("%s-%d" % (n, attempt - 1))
        text = ["%s · %s" % (d["title"], self.plan.sd["title"]), ""]  # the first line becomes the name of the session
        if told:
            text.append("You go on in the same session. You have worked on this step here before, and the task is the same. Its whole text is in %s: read it again if you are not sure." % (
                self.dir / "logs" / ("%s-%d.prompt.md" % (n, attempt))))
            if self.st["nodes"][n]["error"] == "cut off":
                text.append("Your work was cut off because the workflow stopped. Look at what is already there, then finish the step.")
            elif not self.st["nodes"][n]["note"]:
                text.append("The step starts again because work before it was done again. Its inputs may have changed: read them again.")
            if not self.st["nodes"][n]["note"] and earlier.is_dir():
                text.append("What you had made before is in: %s" % earlier)
            text.append("")
        else:
            if old:
                text += ["You go on in the same session. Here you have worked on: %s. This is the next step." % ", ".join("'%s'" % self.plan.nodes[x]["title"] for x in old["steps"] if x in self.plan.nodes), ""]
            given = {name: value if value is not None else "\n".join(map(str, files)) for name, files, value in self.inputs(n)}
            given.update({"out:" + o: str(self.out(o)) for o in d["outputs"]})
            template = (self.dir / "plan" / ("v%d" % self.st["planVersion"]) / d["promptTemplate"]).read_text(encoding="utf-8")
            text += [PLACE.sub(lambda m: given[m.group(1)], without_mark(template)).rstrip(), ""]
        text += ["--- From the controller ---", "You work on step '%s' (%s) of the plan '%s'." % (n, d["title"], self.plan.sd["title"])]
        text += self.reading(n) if not told else []
        for name, files, value in self.inputs(n):
            text.append("Input %s: %s" % (name, value if value is not None else ", ".join(map(str, files))))
        for gid, g in self.st["gates"].items():
            for q in self.plan.gates[gid].get("questions") or []:
                if g["answer"] and any(b["targetId"] == n for b in q["bindings"]) and q["questionId"] in (g["answer"]["answers"] or {}):
                    text.append("Main was asked: %s\nMain's answer: %s" % (q["prompt"], g["answer"]["answers"][q["questionId"]]))
        note = self.st["nodes"][n]["note"]
        if note and note.get("loop"):
            loop = note["loop"]
            text.append("You do this step again, round %d of at most %d: %s. Read why: %s. Repair what it names and keep what was right." % (
                loop["round"] + 1, loop["atMost"] + 1, loop["said"], ", ".join(loop["report"]) or "there is no report"))
            text.append("Your earlier result is in: %s" % (self.dir / "old" / ("%s-%d" % (n, note["attempt"]))))
        elif note:
            text.append("Main asks you to do this step again: %s" % note["words"])
            if note.get("clash"):
                text.append("Why: another step worked at the same time, and your change in a project file got lost. Read %s: it names the file, what is missing and, if there is one, a copy of your version. "
                            "Put your change in again, keep what the other step has made, and don't do the rest of your work twice." % note["clash"]["report"])
            if note.get("report"):
                text.append("The last check says why: %s" % ", ".join(note["report"]))
            text.append("Your earlier result is in: %s" % (self.dir / "old" / ("%s-%d" % (n, note["attempt"]))))
            if note.get("failedTitle"):
                text.append("The step '%s' failed after your work: %s\nLog: %s" % (note["failedTitle"], note["failedReason"], note["failedLog"]))
        ruled = [r["words"] for r in self.st.get("ruled") or [] if n in r["steps"] and r["words"] != (note or {}).get("words")]
        if ruled:
            text.append("What Main said earlier, when work before or in this step was sent back. It counts more than the task above:\n" + "\n".join("- " + w for w in ruled))
        words = self.plan.outcomes(n)
        if words:
            text.append("The plan goes on depending on your judgement. The first line of %s must be exactly one of these words: %s. Give your reasons below it. "
                        "Judge only the work. If something else is in the way (no access, no memory, a locked file, no network), don't choose a word: say that the step failed, with the reason."
                        % (self.out(d["outputs"][0]), ", ".join(words)))
        if self.plan.servers(n):
            text.append("You have the tools of these MCP servers for this step: %s. If one doesn't work, write down its name and the exact error." % ", ".join(self.plan.servers(n)))
        answer = {m["replyTo"]: m for m in self.st["messages"].values() if m["replyTo"]}
        mine = [] if told else [m for m in self.st["messages"].values() if n in (m["from"], m["to"])]
        past = [m for m in mine if not outdated(self.st, answer.get(m["id"], m))]  # a question counts as long as its answer does
        before = [m for m in past if int(m["id"][1:]) <= self.st["nodes"][n]["since"]]
        if len(past) < len(mine):
            text.append("This step has worked before, in an earlier round. That round is over: what the agents wrote to each other in it doesn't count any more and is not shown.")
        if before:
            text.append("--- From the earlier round, still valid ---\n%s\n--- End ---" % bus.history(before))
        if len(past) > len(before):
            text.append("--- Messages of this step so far ---\n%s\n--- End of the messages ---" % bus.history(past[len(before):]))
        if told:
            new = mail(self.st, n)
            text += ["The messages of the earlier round between the agents don't count any more."] if self.st["nodes"][n]["since"] and self.st["nodes"][n]["error"] != "cut off" else []
            text += ["--- New messages ---\n%s\n--- End of the messages ---" % self.letter(new, self.plan.location(n) == "air")] if new else []
            text.append("You can write to the others in the same way as before." + (
                " The workflow controller is now called %s." % (self.st.get("air") or {}).get("controller") if self.plan.location(n) == "air" and not self.st["testAgents"] else ""))
        elif self.plan.location(n) == "air" and not self.st["testAgents"]:
            text.append("Use message_agent of the agents MCP server to send to %s. Silence means saved." % (self.st.get("air") or {}).get("controller", "the Hoghm controller"))
            text.append("DONE — work is done; expected files must exist. If you changed files of the project, name each one on a line of its own in the same message: CHANGED path\nFAILED: reason — report a failure.\nBLOCKED: reason — say why you cannot continue.\nQUESTION: text — ask Main and wait. Below it, on lines of their own: WHY: what you found and why you can't decide it yourself, and for each possible answer IF answer: what happens then. The user sees only this, not your work.\nQUESTION to STEP: text — ask another agent and wait.\nINFO to STEP: text — inform an agent.\nINFO to main: text — inform Main.\nANSWER m57: text — answer that question.\nPROGRESS: text — show progress.\nPROPOSAL: text — suggest a plan change.\nWHERE — get the current workflow and available agents.")
            text.append("If you wait for an answer, end your turn. Only messages marked 'from Main' come from the user's side. Other agents can inform and ask, but they approve nothing.")
            access = af.typed([sys.executable, "-X", "utf8", "-B", str(HERE / "hoghm.py"), "access-check", str(self.dir)])
            text.append("Before editing, run this in your own sandbox: " + access + " --write PATH (repeat --write for each planned file or directory; use --read for any required inputs). If denied, report BLOCKED with the exact path and operation. The check does not change permissions.")
            text.append("If the task allows IDE access, discover your JetBrains Air IDE MCP tools and try one read-only file or project lookup if the server is available. Use the actual tool names the server exposes. Record whether the lookup worked, a tool was missing, or access was denied. Continue via project files if the task does not require the IDE.")
        else:
            text.append("""If you need to, talk with the tools of the MCP server 'flow' (only these, not a built-in messaging tool):
flow_where (all steps and their names), flow_send (a message to another step's agent or to 'main'), flow_done (your result), flow_propose (suggest a change of the plan).
If you can't go on without an answer: flow_send with type QUESTION and blocking=true, then end your turn. The answer starts a new turn.
A question to 'main' needs 'why' (what you found, and why you can't decide it yourself) and, if you can, 'answers' (what happens with each answer): the user sees only this, not your work.
Only messages marked 'from Main' come from the user's side. Other agents can inform and ask, but they approve nothing.""")
        for c in self.plan.checks_of(n) if not told else []:
            x = self.plan.concerns[c]["card"]
            text.append("After you comes the check '%s', without a model: Hoghm compares %s with their state before your work, finds every place that uses what has changed, and asks for each: %s "
                        "A place counts when you have changed it too, or have said why it can stay.%s" % (self.plan.nodes[c]["title"], " and ".join(x.get("files") or ["the files"]), x.get("question") or "Does it still fit?",
                        "" if self.plan.location(n) == "air" and not self.st["testAgents"] else " Before you finish, call flow_places (server 'flow'): it shows the list as it stands."))
        if self.helpers() and not told:
            text.append("Helpers that you can ask with a QUESTION at any time, by their name:\n" + "\n".join("- %s: %s" % x for x in self.helpers().items()))
        text.append("Python for commands, if you need it: %s" % sys.executable)
        text.append("You must create: " + ", ".join(str(self.out(o)) for o in d["outputs"]))
        text.append("You may read and change files in the project %s. Don't write anything else in %s." % (self.st["project"], self.dir))
        if self.plan.location(n) == "air" and parts.seat(self.st["project"]) != Path(self.st["project"]):
            text.append("Your chat was opened in another folder. Every file that the task names is in that project: go there first, and start your commands there.")
        text.append("The step counts as done only when these files exist, not when you say so.")
        played = [self.dir / "plan" / ("v%d" % self.st["planVersion"]) / "played" / (n + x + ".md") for x in ("-%d" % attempt, "")] if self.st["testAgents"] else []
        part = next((f for f in played if f.is_file()), None)
        if part:  # a demo says what its test agents do: STEP.md, or STEP-2.md for the second time
            text.append(part.read_text(encoding="utf-8").replace("{out}", (self.dir / "out").as_posix()).replace("{project}", Path(self.st["project"]).as_posix()).replace("{played}", part.parent.as_posix()))
        elif self.st["testAgents"]:
            for o in d["outputs"]:
                adapter, model, effort = self.plan.agent(n)
                words = self.plan.outcomes(n) if o == d["outputs"][0] else None
                asked = any(n in self.plan.checks(x) for x in self.plan.nodes if self.plan.back[x])
                said = (words[-1 if asked and attempt == 1 else 0] + "\n\n" if words else "") + "# Test result of %s\n\nMade by the test agent instead of %s (%s, %s). Attempt %d.\n" % (n, adapter, model, effort, attempt)
                text.append("FAKE: json " + json.dumps({"write": str(self.out(o)), "text": said, "sleep": 1}))
        return "\n".join(text) + "\n"

    def reading(self, n):
        """What the plan gives the agent to read first. The run has its own copies."""
        home, out = self.dir / "plan" / ("v%d" % self.st["planVersion"]), []
        files = [parts.find("instructions", x, home) for x in self.plan.given(n, "instructions")]
        if files:
            out.append("Read these instructions completely before you start. They hold for this whole step: %s" % ", ".join(map(str, files)))
        skills = [(x, parts.find("skills", x, home)) for x in self.plan.given(n, "skills")]
        if skills:
            out.append("Use these skills for this step. Read each SKILL.md before you start, and the files that it names when you need them; their paths count from the skill's own folder:\n" + "\n".join(
                "- %s: %s%s" % (x, f / "SKILL.md", " (%s)" % parts.about(f) if parts.about(f) else "") for x, f in skills))
        return out

    def files_of(self, n):
        """(problem, {artifact: digest}) of the files a step must make."""
        files = {}
        for o in self.plan.nodes[n].get("outputs") or []:
            f = self.out(o)
            if not f.is_file() or not f.stat().st_size:
                return "expected file is %s: %s" % ("empty" if f.is_file() else "missing", f), {}
            files[o] = "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest()
        if files and self.plan.nodes[n]["kind"] == "agent" and self.plan.outcomes(n) and not self.verdict(n):
            return "the first line of %s must be one of these words: %s" % (self.out(next(iter(files))), ", ".join(self.plan.outcomes(n))), {}
        return None, files

    def verdict(self, n, code=0):
        """The word with which the step ended, or None. An agent writes it in the first line of its first file; a command says it with its exit code.
        A command with its own words uses code 1 for a word other than the first and prints it on the last line."""
        words = self.plan.outcomes(n)
        if not words:
            return None
        if self.plan.nodes[n]["kind"] != "agent":
            if code == 0 or words == ["PASS", "FAIL"]:
                return words[code != 0]
            last = next((line for line in reversed(self.output(n)) if line.strip()), "")
            return next((w for w in words[1:] if last.strip(" \t\r\n#*_`.:").casefold() == w.casefold()), None)
        with open(self.out(self.plan.nodes[n]["outputs"][0]), encoding="utf-8", errors="replace") as f:
            first = next((line for line in f if line.strip()), "")
        first = first.lstrip("\ufeff").strip(" \t\r\n#*_`.:").casefold()
        return next((w for w in words if w.casefold() == first), None)

    def output(self, n):
        """What the command of this attempt has printed, line by line."""
        path = self.dir / "logs" / ("%s-%d.out.txt" % (n, self.st["nodes"][n]["attempt"]))
        return path.read_text(encoding="utf-8", errors="replace").splitlines(True) if path.is_file() else []

    def before_checks(self, n):
        """Before the first step that a check is about, the files are kept as they are."""
        for c in self.plan.checks_of(n):
            with places.GUARD:
                if not places.home(self.dir, c).exists():
                    places.before(self.dir, self.st["project"], c, self.plan.concerns[c]["card"])

    def work(self, n, attempt, prompt, job):
        """Runs in its own thread. It reports; it never touches the state."""
        path = self.dir / "logs" / ("%s-%d.log" % (n, attempt))
        guard = threading.Lock()

        def log(msg):
            with guard, open(path, "a", encoding="utf-8") as f:
                f.write("%s %s\n" % (af.now(), msg))
        try:
            outcome = None
            self.before_checks(n)
            problem, files = (self.ask_air(n, attempt, job, log) if job.air else self.ask_agent(n, attempt, prompt, job, log)) if prompt is not None else self.run_tool(n, attempt, job, log), {}
            if not problem:
                problem, files = self.files_of(n)
            if not problem:
                outcome = self.verdict(n, job.code)
                if outcome is None and self.plan.outcomes(n) and self.plan.nodes[n]["kind"] != "agent":
                    problem = "exit code %s, but the last line of its output is not '%s', so this is no decision: %s" % (job.code, "' or '".join(self.plan.outcomes(n)[1:]), "".join(self.output(n))[-300:].strip())
            if job.air:
                log("Air attempt ended: " + (problem or "done"))
        except air.Interrupted as e:
            log("Air attempt interrupted: " + str(e))
            self.report(n, "air-interrupted", attempt, str(e))
            return
        except Exception as e:  # a mistake here fails the step, not the run
            problem, files = "controller error: %r" % e, {}
            if job.air:
                log("Air attempt ended: " + problem)
        self.report(n, "end", attempt, problem, files, outcome)

    def ask_air(self, n, attempt, job, log):
        """One Air session per attempt; the controller still owns all state decisions."""
        if not self.relay or not self.air_info:
            return "Continue this run from its Main chat in Air"
        def send_agent(words, to=None):
            sent = self.relay.send(to or chat, words)
            log("out: " + words[:200])
            return sent
        adapter, model, effort = self.plan.agent(n)
        log("Air agent %s model %s effort %s" % (adapter, model, effort))
        title = self.plan.nodes[n]["title"]
        air_log = self.dir / "logs" / "air.log"
        before = air.entry(job.chat_before) if job.chat_before else None
        again = bool(before) and time.time() * 1000 - before.get("seen", 0) < 60000
        if again:  # the chat of the last attempt is still there
            resource, chat, found = job.old, job.chat_before, {k: (self.st["nodes"][n].get("air") or {}).get(k) for k in ("thread", "agent")}
            send_agent("%s\nRead %s and do exactly what it says." % (title, self.dir / "logs" / ("%s-%d.again.md" % (n, attempt))))
        else:
            if job.old:
                log("the old chat is not connected any more, so a new one starts")
            problem, resource, chat, found = self.new_air_chat(n, attempt, job, log, adapter, model, effort, title, send_agent)
            if problem:
                return problem
        log("Air session %s chat %s" % (resource, chat))
        self.report(n, "air-session", attempt, chat, resource, title, {k: v for k, v in found.items() if v})
        self.report(n, "session", attempt, resource, "again" if again else "new", chat, None)
        self.report(n, "air-restarted", attempt)
        limit = self.plan.budget(n, "timeoutSeconds", AGENT_TIMEOUT)
        spent, last, idle_count, last_idle, in_turn = 0.0, time.monotonic(), 0, 0.0, True
        missing_since = None
        deliveries = {}
        try:
            while not job.stop.is_set():
                now = time.monotonic()
                if in_turn and self.air_lost is None:
                    spent += now - last
                last = now
                if spent >= limit:
                    send_agent("This attempt is over. End your turn and change nothing more.")
                    return "not finished after %s s" % limit
                for message, ids in list(deliveries.items()):
                    if not (air.hub() / "inbox" / chat / (message + ".json")).exists():
                        self.report(n, "delivered", attempt, ids)
                        del deliveries[message]
                try:
                    action, ids, words = job.orders.get_nowait()
                except queue.Empty:
                    action = None
                if action == "finish":
                    return None
                elif action in ("turn", "steer"):
                    try:
                        message = send_agent(words)
                    except OSError:
                        job.orders.put((action, ids, words))
                        job.stop.wait(.5)
                        continue
                    if ids:
                        deliveries[message] = ids
                    in_turn, idle_count = True, 0
                entry = air.entry(chat)
                missing_since = (missing_since or now) if not entry else None
                stale = time.time() * 1000 - entry.get("seen", 0) > 60000 if entry else now - missing_since >= 60
                if stale and self.air_lost is None:
                    result = self.air_call(["whoami"], log=air_log, timeout=5, stop=job.stop)
                    if problem := air.interruption(result):
                        raise air.Interrupted(problem)
                    if result[0] in (-2, -1, 4):
                        self.report(None, "air-check", 0, result[0])
                    else:
                        return "the chat is not connected in Air any more"
                if not entry or stale:
                    job.stop.wait(.25)
                    continue
                inbox = air.hub() / "inbox" / chat
                empty = not inbox.is_dir() or not any(inbox.glob("*.json"))
                if entry.get("status") == "idle" and empty:
                    if now - last_idle >= 1:
                        idle_count += 1
                        last_idle = now
                    if idle_count >= 2 and in_turn:
                        in_turn = False
                        log("Air turn ended")
                        self.report(n, "turn-ended", attempt)
                else:
                    idle_count = 0
                job.stop.wait(.25)
            send_agent("This attempt is over. End your turn and change nothing more.")
            return "stopped"
        except OSError as e:
            return "Air messaging failed: %s" % e

    def new_air_chat(self, n, attempt, job, log, adapter, model, effort, title, send_agent):
        """Start a chat in Air and wait until it is on the message bus. Returns (problem, session, chat, {thread: the agent's own id of the chat, agent})."""
        agent = self.air_info.get("agent") if adapter == "codex" and "messages" in self.air_info.get("agent", "").lower() else air.dynamic({"codex": "Codex + messages", "agy": "Antigravity + messages", "copilot": "Copilot + messages"}[adapter])
        prompt_file = self.dir / "logs" / ("%s-%d.prompt.md" % (n, attempt))
        first = "%s\nRead %s and do exactly what it says." % (title, prompt_file)
        args = ["--json", "session", "start", "--agent", agent]
        if model:
            args += ["--model", model]
        if effort:
            args += ["--effort", effort]
        log("first message: " + first[:200])
        air_log = self.dir / "logs" / "air.log"
        code, out, err = air.start_session(
            self.air_call, args + [first], job.stop, air_log,
            lambda retry: self.report(n, "air-launch-retry", attempt, retry))
        if code:
            return "Air could not start the agent: " + (err or out or str(code)), None, None, None
        try:
            result = json.loads(out)
            local = (result.get("session") or result).get("localSessionId")
            if not isinstance(local, str) or not local:
                raise ValueError("no localSessionId")
        except (ValueError, AttributeError, TypeError) as e:
            return "Air returned an unreadable session: %s" % e, None, None, None
        end = time.monotonic() + 90
        resource = chat = thread = None
        while time.monotonic() < end and not job.stop.is_set():
            result = self.air_call(["--json", "session", "list"], log=air_log, timeout=10, stop=job.stop)
            if problem := air.interruption(result):
                raise air.Interrupted(problem)
            code, out, _ = result
            try:
                rows = json.loads(out).get("items", []) if not code else []
            except (ValueError, AttributeError):
                rows = []
            for row in rows:
                resource = row.get("resource", "")
                meta = ((row.get("_meta") or {}).get("x-air-ij") or {})
                if (resource == local or resource.endswith("/" + local) or row.get("localSessionId") == local) and meta.get("agentSessionId"):
                    chat, thread = air.name_for(adapter, meta["agentSessionId"]), meta["agentSessionId"]
                    break
            if chat and air.entry(chat):
                break
            chat = None
            job.stop.wait(1.5)
        if job.stop.is_set():
            if chat:
                send_agent("This attempt is over. End your turn and change nothing more.", chat)
            return "stopped", None, None, None
        if not chat:
            return "The Air chat did not connect to the message bus within 90 seconds.", None, None, None
        return None, resource, chat, {"thread": thread, "agent": agent}

    def ask_agent(self, n, attempt, prompt, job, log):
        """One chat with an agent: the first prompt, then a new turn for every order of the controller thread, until 'finish'."""
        stop = job.stop
        adapter, model, effort = self.plan.agent(n)
        limit = self.plan.budget(n, "timeoutSeconds", AGENT_TIMEOUT)
        kind = "fake" if self.st["testAgents"] else adapter
        command = bus.agent_command(kind)
        if not command:
            return "there is no program for the agent '%s' on this PC (for codex: start such a chat in Air once; for the others: install the program)" % kind
        if kind == "agy":
            bus.agy_apart()
        env = agent_env(kind, model, effort, self.st.get("besideAir"))
        log("agent %s model=%s effort=%s" % (kind, model, effort))
        until = time.time() + limit
        acp = af.Acp(command, env, self.st["project"], project_rights(self.st["project"], self.dir, log, self.plan.servers(n), note=job.notes.asked), log, watch=job.notes.tool)
        self.report(n, "process", attempt, acp.p.pid, af.proc_identity(acp.p.pid))
        chat = None
        try:
            given = {"cwd": self.st["project"], "mcpServers": [self.bus.server(job.token)] + [self.tool_server(x) for x in self.plan.servers(n)]}
            chat, again, problem, hello = open_session(acp, kind, given, job.old, model, effort, until, stop, log, start=lambda: af.Acp(command, env, self.st["project"], nobody, log))
            if problem:
                return problem
            metas = (hello.get("_meta"), (hello.get("agentCapabilities") or {}).get("_meta"))
            self.report(n, "steer", attempt, any(((m or {}).get("steering") or {}).get("supported") for m in metas))
            text, first = job.again if again else prompt, True
            while True:
                spoken = len(acp.text)
                box = acp.begin("session/prompt", {"sessionId": chat, "prompt": [{"type": "text", "text": text}]})
                if first:
                    self.report(n, "session", attempt, chat, "new" if not again else "again" if chat == job.old else "copy", None, None if self.st["testAgents"] else home_of(kind, env))
                    first = False
                while not box[0].wait(0.2):
                    if stop.is_set():
                        raise af.AgentError("stopped")
                    if time.time() > until:
                        raise TimeoutError
                    try:
                        what, ids, words = job.orders.get_nowait()
                    except queue.Empty:
                        continue
                    self.steer(n, attempt, acp, chat, ids, words, stop, log)
                job.notes.turn_over()
                log("turn ended: %s" % acp.answer("session/prompt", box).get("stopReason"))
                left = until - time.time()
                self.report(n, "turn-ended", attempt)
                while True:
                    try:
                        what, ids, text = job.orders.get(timeout=0.2)
                    except queue.Empty:
                        if stop.is_set():
                            raise af.AgentError("stopped")
                        if acp.closed.is_set():
                            raise af.AgentError("the agent process ended while it waited for an answer")
                        continue
                    if what != "steer":
                        break
                    self.report(n, "not-delivered", attempt, ids, True)  # the turn was over a moment earlier
                if what == "finish":
                    problem, words = self.files_of(n)[0], " ".join("".join(acp.text[spoken:]).split())
                    return problem and problem + (". The agent's last words: " + cut(words, 300) if words else "")  # often the real reason, such as a used-up quota
                log("new turn: " + cut(text.splitlines()[0], 120))
                until = time.time() + left  # waiting for an answer doesn't count as work
        except TimeoutError:
            if chat:
                acp.cancel(chat)
                time.sleep(1)
            return "not finished after %s s" % limit
        except af.AgentError as e:
            if "authentication required" in str(e).lower():
                return "the agent '%s' is not signed in on this PC, or its sign-in was ended. Sign in again, then use retry." % kind
            return str(e)
        finally:
            log("agent said: " + "".join(acp.text)[-1500:].replace("\n", " "))
            acp.kill()

    def tool_server(self, name):
        """The entry of one of the plan's tool servers (MCP) for an agent. Values of env come from this controller's own environment."""
        return parts.server_entry(self.plan.sd["policies"]["mcp"][name], name, self.st["project"], self.dir / "out")

    def steer(self, n, attempt, acp, chat, ids, words, stop, log):
        """Give a message to an agent in the middle of its turn."""
        try:
            got = acp.request("_session/steering", {"sessionId": chat, "prompt": [{"type": "text", "text": words}], "_meta": {"steering": {"idleBehavior": "promptRequired"}}},
                              time.time() + 20, stop).get("outcome")
        except (TimeoutError, af.AgentError) as e:
            got = "error: %s" % e
        log("message %s while working: %s" % (", ".join(ids), got))
        if got == "injected":
            self.report(n, "delivered", attempt, ids)
        else:
            self.report(n, "not-delivered", attempt, ids, got == "promptRequired")

    def run_tool(self, n, attempt, job, log):
        stop = job.stop
        cmd = [c.replace("{python}", sys.executable).replace("{hoghm}", str(HERE)).replace("{project}", self.st["project"]).replace("{out}", str(self.dir / "out"))
               for c in self.plan.tools[self.plan.nodes[n]["toolRef"]]["command"]]
        limit = self.plan.budget(n, "timeoutSeconds", TOOL_TIMEOUT)
        log("command %s" % cmd)
        job.notes.command(af.typed(cmd))
        said = self.dir / "logs" / ("%s-%d.out.txt" % (n, attempt))
        how = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}
        with open(said, "wb") as f:
            try:
                p = af.start_process(cmd, cwd=self.st["project"], stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, **how)
            except OSError as e:
                return "the command could not start: %s" % e
            self.report(n, "process", attempt, p.pid, af.proc_identity(p.pid))
            until = time.time() + limit
            while p.poll() is None and not stop.is_set() and time.time() < until:
                time.sleep(0.05)
            code = p.poll()
            if code is None or os.name != "nt":
                af.kill_tree_pid(p.pid)
            p.wait(10)
        if code is None:
            return "stopped" if stop.is_set() else "not finished after %s s" % limit
        log("exit code %s" % code)
        job.code = code
        words = self.plan.outcomes(n)
        if code == 0 or words == ["PASS", "FAIL"] or (code == 1 and words):
            return None
        return "exit code %s: %s" % (code, said.read_text(encoding="utf-8", errors="replace")[-300:].strip())

    def read_results(self):
        while True:
            try:
                r = self.results.get_nowait()
            except queue.Empty:
                return
            n, what, attempt = r[:3]
            if what == "air-opened":
                self.emit("air-opened", msg=r[3], node=r[4], error=r[5])
                continue
            if what == "air-group-list":
                self.group_polling = False
                if r[3] and self.st.get("airGroup") and not self.st["airGroup"].get("id"):
                    self.emit("air-group-found", group=r[3])
                continue
            if what == "air-group-none":
                if not self.st["airGroup"].get("id"):
                    self.emit("air-group-none", refused=r[3])
                continue
            if what == "air-group-move":
                self.moving = None
                self.emit("air-group-move-ended", session=r[3], moved=r[4])
                continue
            if what == "air-check":
                if len(r) > 4 and r[4] and r[4] != "Air is closed":
                    self.air_stop_reason = r[4]
                if r[3] not in (-2, -1, 4):
                    self.air_lost = None
                elif self.air_lost is None:
                    self.air_lost = time.monotonic()
                continue
            if what == "servers":
                self.servers = r[3]
                self.without_server()
                continue
            if what == "tool":
                try:
                    a = {"text": self.tool(r[3])}
                except Problem as e:
                    a = {"error": str(e)}
                except Exception as e:  # a strange call must never end the run
                    a = {"error": "The controller can't read this call: %r" % e}
                r[4].put(a)
                continue
            if n not in self.working or attempt != self.st["nodes"][n]["attempt"]:
                continue
            if what == "process":
                self.emit("process-started", node=n, attempt=attempt, pid=r[3], ident=r[4])
                continue
            job = self.working[n]
            if what == "air-interrupted":
                self.air_stop_reason = r[3]
            elif what == "air-launch-retry":
                self.emit("air-launch-retry", node=n, attempt=attempt, retry=r[3], reason="DROPPED_DUPLICATE")
            elif what == "air-session":
                job.chat, job.session = r[3], r[4]
                job.steer = True
                self.emit("air-session", node=n, attempt=attempt, chat=r[3], session=r[4], title=r[5], **r[6])
            elif what == "air-restarted":
                job.idle = False
                job.finishing = False
            elif what == "session":
                self.emit("session", node=n, attempt=attempt, key=self.plan.session(n), session=r[3], how=r[4], **({"chat": r[5]} if r[5] else {}), **({"home": r[6]} if r[6] else {}))
            elif what == "steer":
                job.steer = r[3]
            elif what == "delivered":
                job.handed -= set(r[3])
                self.emit("message-delivered", node=n, messages=r[3], how="while working")
            elif what == "not-delivered":
                job.handed -= set(r[3])
                job.steer = job.steer and r[4]  # it doesn't work with this agent: from now on at the end of its turn
            elif what == "turn-ended":
                job.idle, job.since = True, time.monotonic()
            if what != "end":
                continue
            self.working.pop(n).thread.join(30)
            said = self.st["nodes"][n]["result"]
            if said and said["status"] != "done" and (r[3] is None or job.finishing):
                self.emit("node-failed", node=n, attempt=attempt, error="the agent says %s: %s" % (said["status"], said["text"]),
                          key=self.plan.session(n), again=said["status"] == "failed" and self.st["nodes"][n]["failures"] < self.plan.budget(n, "retries", 0))
            elif r[3] is None:
                self.emit("node-done", node=n, attempt=attempt, files=r[4], **({"outcome": r[5]} if r[5] else {}))
            else:
                self.emit("node-failed", node=n, attempt=attempt, error=r[3], key=self.plan.session(n), again=self.st["nodes"][n]["failures"] < self.plan.budget(n, "retries", 0))
            self.files_after(n, attempt, job.notes)


# ---------------------------------------------------------------- gates and messages
def gate_node(plan, gid):
    return next((n for n, d in plan.nodes.items() if d.get("gateRef") == gid and d["kind"] in ("gate", "loop")), None)


def default_redo(plan, node):
    """The nearest working steps before a gate; for a loop the steps it goes back to."""
    if plan.back[node]:
        return list(plan.back[node])
    out, todo, seen = [], list(plan.before[node]), set()
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        if plan.nodes[n]["kind"] in WORK:
            out.append(n)
        else:
            todo += plan.before[n]
    return out


def check_answer(plan, st, b, run_dir=None):
    """Refuse an answer that doesn't fit the open gate. Returns {question id: answer}, or None: the run ends for good at a failed step."""
    gid = b.get("gate")
    if gid in plan.nodes and gid not in plan.gates:
        if st["nodes"][gid]["state"] != "FAILED" or b.get("action") != "STOP" or not isinstance(b.get("words"), str) or not b["words"].strip():
            raise Problem("'%s' is a step. Only a failed step can be answered, with STOP and the user's words: the run ends for good" % gid)
        return None
    node = gate_node(plan, gid) if gid in plan.gates else None
    if not node:
        raise Problem("there is no gate '%s'" % gid)
    if st["nodes"][node]["state"] != "OPEN":
        raise Problem("gate '%s' is not open" % gid)
    if b.get("round") != st["gates"][gid]["round"]:
        raise Problem("the answer belongs to an earlier round of gate '%s'" % gid)
    allowed = [a for a in plan.gates[gid]["allowedControlActions"] if a in ACTIONS]
    if b.get("action") not in allowed:
        raise Problem("gate '%s' allows %s, not %s" % (gid, ", ".join(allowed), b.get("action")))
    for f in ("words", "messageId"):
        if not isinstance(b.get(f), str) or not b[f].strip():
            raise Problem("the answer needs Main's own words and the id of that message")
    if b["action"] == "REWORK":
        redo = b.get("redo") or default_redo(plan, node)
        bad = [r for r in redo if r not in plan.upstream(node) or plan.nodes[r]["kind"] not in WORK]
        if bad or not redo:
            raise Problem("these are not working steps before the gate: %s" % ", ".join(bad or ["(none)"]))
    given = dict(b.get("answers") or {})
    qs = plan.gates[gid].get("questions") or []
    unknown = set(given) - {q["questionId"] for q in qs}
    if unknown:
        raise Problem("gate '%s' has no question %s" % (gid, ", ".join(sorted(unknown))))
    free = [q for q in qs if q["answerMode"] == "free-form" and q["questionId"] not in given]
    if len(free) == 1:
        given[free[0]["questionId"]] = b["words"]  # one open question: the words are the answer
    fixed = [q for q in qs if q["answerMode"] == "choice" and q["questionId"] not in given]
    if len(fixed) == 1 and len(qs) == 1:  # one question, and the words are one of its answers and nothing else
        said = b["words"].strip().strip(".!\"'“”").casefold()
        given.update({fixed[0]["questionId"]: c for c in fixed[0]["choices"] if c.casefold() == said})
    if b["action"] == "RESUME":
        for q in qs:
            a = given.get(q["questionId"])
            if a is None and q["required"]:
                raise Problem("question '%s' has no answer%s" % (q["questionId"], ". Put it below the words on a line of its own: %s = %s" % (q["questionId"], " | ".join(q["choices"])) if q["answerMode"] == "choice" else ""))
            if a is not None and q["answerMode"] == "choice" and a not in q["choices"]:
                raise Problem("question '%s' takes one of: %s" % (q["questionId"], ", ".join(q["choices"])))
        given = context.with_words(plan, st, run_dir, gid, given) if run_dir else given
    return given


def clash_answer(q, words):
    """(step that works again or None, words) of Main's answer to a question about a file that two steps changed."""
    m = re.fullmatch(r"(?is)\s*(?:(CONTINUE|GO ON|OK)\b.*|AGAIN[ \t]+([\w.\-]+?)[ \t]*(?::\s*(.*?))?\s*)", words)
    if not m or m.group(2) and m.group(2) not in q["clash"]["steps"]:
        raise Problem("answer '%s' with CONTINUE, or with AGAIN and the name of a step%s" % (q["id"], ": " + ", ".join(q["clash"]["steps"]) if q["clash"]["steps"] else ""))
    return m.group(2), m.group(3)


def check_words(plan, st, kind, b):
    """Refuse words of Main that can't reach anybody."""
    if not isinstance(b.get("words"), str) or not b["words"].strip():
        raise Problem("the message needs Main's words")
    if kind == "ANSWER":
        q = st["messages"].get(b.get("replyTo"))
        if not q or q["to"] != "main" or q["type"] not in ("QUESTION", "PROPOSAL"):
            raise Problem("there is no question or proposal '%s' for Main" % b.get("replyTo"))
        if not q["open"]:
            raise Problem("'%s' is closed: it was answered, or its step doesn't need it any more" % q["id"])
        if q.get("clash"):
            clash_answer(q, b["words"])
        return
    to = b.get("to")
    if to not in plan.nodes or plan.nodes[to]["kind"] != "agent":
        raise Problem("there is no agent step '%s'" % to)
    state = st["nodes"][to]["state"]
    if state in ("DONE", "FAILED") or (kind == "QUESTION" and state == "WAITING"):
        raise Problem("the agent of '%s' doesn't work now" % to)


def send(run_dir, mtype, body, mid=None):
    """A message from Main. It is on disk before anyone acts on it, so it also waits for a controller that isn't running."""
    mid = mid or "m-%d-%s" % (time.time_ns(), uuid.uuid4().hex[:6])
    af.write_json(Path(run_dir) / "inbox" / (mid + ".json"), {"id": mid, "type": mtype, "from": "main", "to": "controller", "at": af.now(), "body": body})
    return mid


def take_lock(folder, busy, force=False):
    """controller.json says who works in a folder. Only one program can have it; one that has ended loses it."""
    lf = Path(folder) / "controller.json"
    mine = json.dumps({"os": os.name, "pid": os.getpid(), "ident": af.proc_identity(os.getpid()), "id": uuid.uuid4().hex})
    while True:
        try:
            fd = os.open(lf, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            who = lock_owner(folder)
            if who == "other-os" and not force:
                raise Problem("This run was last worked on from the other system (Windows or WSL). Use that one, or add --force if it is surely not running.")
            if who == "alive":
                raise Problem(busy)
            patient(lambda: lf.unlink(missing_ok=True))
            continue
        with os.fdopen(fd, "w") as f:
            f.write(mine)
        time.sleep(0.1)  # two starts at the same moment: only one lock file survives
        if lf.read_text() != mine:
            raise Problem(busy)
        return


def heard(run_dir, mid, seconds, kind=None):
    """What the controller did with a message: its event (of this kind) or the refusal, or None in time."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        for e in reversed(EventLog(Path(run_dir) / "events.jsonl").read()[0]):
            if e.get("msg") == mid and (e["event"] == "message-refused" or kind in (None, e["event"])):
                return e
        time.sleep(0.1)
    return None


def lock_owner(run_dir):
    """'alive', 'other-os' (can't tell) or 'gone'."""
    lf = Path(run_dir) / "controller.json"
    for _ in range(20):
        try:
            d = json.loads(lf.read_text())
            break
        except FileNotFoundError:
            return "gone"
        except (ValueError, OSError):
            time.sleep(0.1)  # just being written
    else:
        return "gone"
    if d["os"] != os.name:
        return "other-os"
    return "alive" if d["ident"] and af.proc_identity(d["pid"]) == d["ident"] else "gone"


# ---------------------------------------------------------------- "where are we?" and the picture
WORDS = {"WAITING": "waiting", "RUNNING": "running", "DONE": "done", "FAILED": "failed", "OPEN": "asks Main", "ASKING": "asks", "SKIPPED": "skipped"}


def state_word(st, n):
    if st["nodes"][n]["state"] in ("ASKING", "WAITING") and blocking(st, n):
        return "asks " + ", ".join(sorted({"Main" if m["to"] == "main" else m["to"] for m in blocking(st, n)}))
    x = st["nodes"][n]
    if x["state"] == "DONE" and (x.get("outcome") or x.get("byHand")):
        return "done%s%s" % (" by hand" if x.get("byHand") else "", ": " + x["outcome"] if x.get("outcome") else "")
    if x["state"] == "WAITING" and x.get("rounds"):
        return "waiting, went back %d time%s" % (x["rounds"], "s" * (x["rounds"] > 1))
    return WORDS[x["state"]]


def who_does(plan, n):
    d = plan.nodes[n]
    if d["kind"] == "agent":
        who = plan.agent(n)
        return (plan.card(n) + " · " if plan.card(n) else "") + ("test agent" if who[0].startswith("fake") else " ".join(x for x in who if x))
    if d["kind"] == "loop":
        return "goes back at most %d time%s" % (plan.at_most(n), "s" * (plan.at_most(n) > 1))
    return d.get("toolRef") or {"condition": "condition", "branch": "chooses the way", "fan-out": "starts steps together", "fan-in": "waits for all", "gate": "Main decides", "terminal": "end"}.get(d["kind"], d["kind"])


def gate_starts(plan, node):
    """The first working steps or gates beyond this gate, through automatic nodes."""
    todo, seen, found = list(plan.after[node]), set(), []
    while todo:
        n = todo.pop(0)
        if n in seen:
            continue
        seen.add(n)
        if plan.nodes[n]["kind"] in WORK | {"gate"}:
            found.append(plan.nodes[n]["title"] + (" (only if %s)" % condition_text(plan.nodes[n]["condition"]) if plan.nodes[n].get("condition") else ""))
        else:
            todo.extend(plan.after[n])
    return found


def open_questions(plan, st, run_dir=None):
    """What Main can act on now. Nothing in a run that is over: suggestions stay in the messages. run_dir: also what stands beside each question."""
    out = []
    if st["over"]:
        return out
    if not st.get("planApproved", True):
        return [{"plan": True, "title": plan.sd["title"], "text": "Start this plan?", **(context.offer(plan, st, Path(run_dir) / "plan" / ("v%d" % st["planVersion"])) if run_dir else {})}]
    for n in plan.order:
        x, d = st["nodes"][n], plan.nodes[n]
        if x["state"] == "OPEN":
            g = plan.gates[d["gateRef"]]
            title = d["title"]
            if d["kind"] == "loop":
                title = "%s: %s after %d more round%s. Accept it as it is, allow more rounds, or stop?" % (
                    d["title"], ", ".join("'%s' says %s" % (plan.nodes[c]["title"], st["nodes"][c]["outcome"] or "nothing") for c in plan.checks(n)), x["rounds"], "s" * (x["rounds"] != 1))
            out.append({"gate": d["gateRef"], "title": title, "round": st["gates"][d["gateRef"]]["round"], "starts": gate_starts(plan, n),
                        "questions": [{"id": q["questionId"], "text": q["prompt"], "choices": q.get("choices"), "required": bool(q["required"])} for q in g.get("questions") or []],
                        "actions": [a for a in g["allowedControlActions"] if a in ACTIONS]})
        elif x["state"] == "FAILED":
            out.append({"failed": n, "title": d["title"], "error": x["error"], "attempts": x["attempt"],
                        "again": [plan.nodes[r]["title"] for r in again_agents(plan, n)]})
    for m in st["messages"].values():
        if m["open"] and m["to"] == "main":
            out.append({"question" if m["type"] == "QUESTION" else "proposal": m["id"], "step": m["from"], "text": m["text"], "blocking": m["blocking"],
                        **({"clash": m["clash"]["steps"], "files": [{"what": "report", "path": m["clash"]["report"]}], "about": m["clash"].get("about"), "choices": clash_choices(plan, m["clash"])} if m.get("clash") else {})})
    for x in out if run_dir else []:
        context.beside(plan, st, run_dir, x)
    return out


def clash_choices(plan, clash):
    """The answers of such a question as buttons: the text on the button, and the words it sends (the user's own words can follow after a colon)."""
    return [{"label": "Keep the file as it is", "words": "CONTINUE"}] + [{"label": "Do '%s' again" % cut(plan.nodes[n]["title"], 30), "words": "AGAIN %s" % n} for n in clash.get("own") or clash["steps"] if n in plan.nodes]


def where(plan, st, run_dir=None):
    ready = {n for n in plan.order if st["nodes"][n]["state"] == "WAITING" and all(st["nodes"][b]["state"] != "WAITING" for b in plan.before[n])}
    return {"run": st["run"], "status": status_of(st), "stateSeq": st["seq"], "planVersion": st["planVersion"], "project": st["project"],
            "now": [n for n in plan.order if st["nodes"][n]["state"] in ("RUNNING", "ASKING", "OPEN", "FAILED")], "next": [n for n in plan.order if n in ready],
            "forMain": open_questions(plan, st, run_dir), "unclear": st.get("unclear") or [],
            "messages": [{k: m[k] for k in ("id", "at", "type", "from", "to", "replyTo", "open")} | {"text": cut(m["text"], 300)} for m in list(st["messages"].values())[-20:]],
            "steps": [dict(step=n, phase=plan.nodes[n]["phase"], title=plan.nodes[n]["title"], by=who_does(plan, n),
                           **{k: st["nodes"][n][k] for k in ("state", "attempt", "started", "ended", "error", "progress", "result")}) for n in plan.order]}


def layout(plan):
    """Where each step stands in the picture: {step: (x, y)}, box width and height, gap, width and height of all."""
    level = {}
    for n in plan.order:
        level[n] = 1 + max([level[b] for b in plan.before[n]], default=-1)
    cols = {}
    for n in plan.order:
        cols.setdefault(level[n], []).append(n)
    w, h, gx, gy = 220, 74, 56, 22
    tall = max(len(c) for c in cols.values())
    height, width = tall * (h + gy) + 16, len(cols) * (w + gx) - gx + 16
    far = sum(level[m] - level[n] > 1 for n in plan.order for m in plan.after[n])
    up = 12 * far + 10 * bool(far)  # room above the boxes for the lines that pass other steps
    pos = {}
    for c, names in cols.items():
        top = up + (height - len(names) * (h + gy) + gy) / 2
        for i, n in enumerate(names):
            pos[n] = (8 + c * (w + gx), top + i * (h + gy))
    return pos, w, h, gx, width, up + height + (14 + 24 * sum(bool(b) for b in plan.back.values()) if any(plan.back.values()) else 0)


def drawn(plan):
    """(lines, labels) of the picture. The page and the IDEA panel draw both from here, so they can't disagree.
    A line has 2 points (to the next column), 6 (above the steps it passes) or, if it goes back, 4. A label belongs to its 'step' and ends at x when 'end' is true."""
    pos, w, h, gx, _, height = layout(plan)
    lines, labels, far = [], [], 0
    add = lambda n, m, points, back=False: lines.append({"from": n, "to": m, "back": back, "points": [[round(x, 1), round(y, 1)] for x, y in points]})
    note = lambda n, x, y, text, size, end=True: labels.append({"step": n, "x": round(x, 1), "y": round(y, 1), "text": cut(text, size), "end": end})
    for n in plan.order:
        for m in plan.after[n]:
            x1, y1, x2, y2 = pos[n][0] + w, pos[n][1] + h / 2, pos[m][0] - 2, pos[m][1] + h / 2
            if x2 - x1 > gx:
                far += 1
                add(n, m, [(x1, y1), (x1 + gx / 2, y1), (x1 + gx / 2, 12 * far), (x2 - gx / 2, 12 * far), (x2 - gx / 2, y2), (x2, y2)])
            else:
                add(n, m, [(x1, y1), (x2, y2)])
            if (n, m) in plan.only_if:
                note(m, x2 - 4, y2 - 8, condition_text(plan.only_if[n, m]), 40)
        if plan.nodes[n].get("condition"):
            note(n, pos[n][0] + 2, pos[n][1] - 5, "only if " + condition_text(plan.nodes[n]["condition"]), 42, False)
    lane = height - 24 * sum(bool(b) for b in plan.back.values())
    for n in plan.order:
        for m in plan.back[n]:
            (x1, y1), (x2, y2) = pos[n], pos[m]
            add(n, m, [(x1 + w / 2, y1 + h), (x1 + w / 2, lane), (x2 + w / 2, lane), (x2 + w / 2, y2 + h + 2)], True)
        if plan.back[n]:
            note(n, pos[n][0] + w / 2 - 6, lane - 5, "back until %s, at most %d time%s" % (condition_text(plan.nodes[n]["loop"]["stopCondition"]), plan.at_most(n), "s" * (plan.at_most(n) > 1)), 70)
            lane += 24
    return lines, labels


def last_work(plan, node):
    """The nearest working steps before a step, in the order of the plan."""
    found, todo, seen = set(), list(plan.before[node]), set()
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        if plan.nodes[n]["kind"] in WORK:
            found.add(n)
        else:
            todo += plan.before[n]
    return [n for n in plan.order if n in found]


def again_agents(plan, node):
    if node not in plan.nodes:
        return []
    if plan.nodes[node]["kind"] == "agent":
        return [node]
    found, todo, seen = set(), list(plan.before[node]), set()
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        if plan.nodes[n]["kind"] == "agent":
            found.add(n)
        else:
            todo.extend(plan.before[n])
    return [n for n in plan.order if n in found]


def check_again(plan, st, node, words, message_id):
    if node not in plan.nodes or st["nodes"][node]["state"] != "FAILED":
        raise Problem("only a failed step can be done again, '%s' is not one" % node)
    if not isinstance(words, str) or not words.strip() or not isinstance(message_id, str) or not message_id.strip():
        raise Problem("again needs Main's words and the id of that message")
    agents = again_agents(plan, node)
    if not agents:
        raise Problem("there is no earlier agent step to do again")
    return agents


def check_end(plan, st, what, node, words):
    """'end': a step stops now and counts as failed. 'by-hand': the user has made the result of an agent's step, and the workflow goes on with it."""
    if not isinstance(words, str) or not words.strip():
        raise Problem("the user's words are needed")
    state = st["nodes"][node]["state"] if node in plan.nodes else None
    if what == "end" and not (state in ("RUNNING", "ASKING") and plan.nodes[node]["kind"] in WORK):
        raise Problem("only a step that is working can be ended, '%s' is not one" % node)
    if what == "by-hand" and not (state in ("RUNNING", "ASKING", "FAILED") and plan.nodes[node]["kind"] == "agent"):
        raise Problem("only an agent's step that works or has failed can be finished by hand, '%s' is not one" % node)


def only_test_agents(plan, st):
    who = {plan.agent(n)[0] for n in plan.order if plan.nodes[n]["kind"] == "agent"}
    return bool(st["testAgents"]) or bool(who) and all(a.startswith("fake") for a in who)


def needs_air(plan, st):
    return not st.get("testAgents") and any(d["kind"] == "agent" and plan.location(n) == "air" and st["nodes"][n]["state"] != "DONE" for n, d in plan.nodes.items())


BAD_WORDS = {"fail", "failed", "red", "rework", "bad", "broken", "wrong", "no", "untested"}


def bad_end(plan, n, x):
    """A step that ended with a word like red or REWORK: it is done, but nobody should read that as fine. Other words are just ways: small, big."""
    return plan.nodes[n]["kind"] != "gate" and str(x.get("outcome")).lower() in BAD_WORDS


def air_now(st):
    """asks: Air asks the user about the group of this run, or will do it soon."""
    group = st.get("airGroup")
    return st.get("air") and dict(st["air"], asks=bool(group) and not group.get("settled") and not st["over"] and not st["stopped"])


def view(plan, st, run_dir=None, planned=False):
    """Everything another program needs to show a run (the IDEA plugin reads it as view.json). viewVersion changes when a field changes its meaning."""
    pos, w, h, _, width, height = layout(plan)
    run_dir = Path(run_dir) if run_dir else None
    steps = []
    for n in plan.order:
        d, x = plan.nodes[n], st["nodes"][n]
        log = run_dir and x["attempt"] and run_dir / "logs" / ("%s-%d" % (n, x["attempt"]))
        outs = [(run_dir / "out" if o in plan.maker else Path(st["project"])) / plan.artifacts[o]["path"] for o in d.get("outputs") or []] if run_dir else []
        files = [("result", p) for p in outs] + ([("task", Path(str(log) + ".prompt.md")), ("again", Path(str(log) + ".again.md")), ("log", Path(str(log) + ".log")), ("output", Path(str(log) + ".out.txt"))] if log else [])
        steps.append({"step": n, "title": d["title"], "kind": d["kind"], "by": who_does(plan, n), "phase": d["phase"], "state": "PLANNED" if planned else x["state"],
                      "word": "planned" if planned else state_word(st, n), "attempt": x["attempt"], "started": x["started"], "ended": x["ended"], "error": x["error"],
                      "progress": (x["progress"] or {}).get("text"), "result": x["result"], "outcome": x.get("outcome"),
                      "onlyIf": condition_text(d["condition"]) if d.get("condition") else None, "tools": plan.servers(n) if d["kind"] == "agent" else [],
                      **({"skills": plan.given(n, "skills"), "instructions": plan.given(n, "instructions"), "session": "same" if (plan.session(n) or "").startswith("step:") else (plan.session(n) or "name:new")[5:],
                          "sessionNow": (x.get("session") or {}).get("how")} if d["kind"] == "agent" else {}),
                      "wentBack": x.get("rounds", 0) if d["kind"] == "loop" else None, "atMost": plan.at_most(n) if d["kind"] == "loop" else None,
                      "bad": x["state"] == "DONE" and bad_end(plan, n, x), "card": plan.card(n) if d["kind"] == "agent" else None,
                      "where": ("direct" if st.get("testAgents") else plan.location(n)) if d["kind"] == "agent" else None, "air": x.get("air"), "files": [{"what": k, "path": str(p)} for k, p in files if p.is_file()],
                      "makes": [str(p) for p in outs] if d["kind"] == "agent" else [],
                      "x": round(pos[n][0]), "y": round(pos[n][1]), "w": w, "h": h})
    status = "PLANNED" if planned else status_of(st)
    out = {"viewVersion": 1, "title": plan.sd["title"], "status": status, "statusWord": STATUS_WORDS[status] if planned else status_word(plan, st), "end": None if planned else end_of(plan, st), "width": width, "height": height, "steps": steps,
           "edges": [[n, m] for n in plan.order for m in plan.after[n]],
           "lines": drawn(plan)[0], "labels": drawn(plan)[1], "conditions": [{"from": a, "to": b, "text": condition_text(t)} for (a, b), t in plan.only_if.items()],
           "loops": [{"from": n, "to": plan.back[n], "until": condition_text(plan.nodes[n]["loop"]["stopCondition"]), "atMost": plan.at_most(n)} for n in plan.order if plan.back[n]], "forMain": [] if planned else open_questions(plan, st, run_dir)}
    for q in out["forMain"]:
        if "gate" in q:  # what Main decides on: the results of the nearest working steps before the gate
            q["files"] = [f for n in last_work(plan, gate_node(plan, q["gate"])) for s in steps if s["step"] == n for f in s["files"] if f["what"] == "result"]
    if not planned:
        out.update(workspace=hoghm_work.of_run(run_dir, st), unclear=st.get("unclear") or [], needsAir=needs_air(plan, st), air=air_now(st), stopReason=st.get("stopReason"), run=st["run"], runDir=str(run_dir), project=st["project"], created=st["created"], updated=st["updated"], stateSeq=st["seq"], testAgents=only_test_agents(plan, st),
                   messages=[dict({k: m[k] for k in ("id", "at", "type", "from", "to", "replyTo", "text", "blocking", "open")}, delivered=(m["delivered"] or {}).get("how")) for m in list(st["messages"].values())[-100:]])
    return out


def picture(plan, st, planned=False):
    """The workflow graph as one HTML page without any outside files."""
    esc = lambda t: html.escape(str(t), quote=True)
    pos, w, h, gx, width, height = layout(plan)
    svg = []
    lines, labels = drawn(plan)
    for x in lines:
        p = [tuple(round(v) for v in q) for q in x["points"]]
        if x["back"]:
            d = "M%d %dV%dH%dV%d" % (*p[0], p[1][1], p[2][0], p[3][1])
        elif len(p) == 2:
            (x1, y1), (x2, y2) = p
            d = "M%d %dC%d %d %d %d %d %d" % (x1, y1, x1 + gx / 2, y1, x2 - gx / 2, y2, x2, y2)
        else:  # above the steps that it passes
            d = "M%d %dC%d %d %d %d %d %dH%dC%d %d %d %d %d %d" % (*p[0], *p[1], *p[2], p[2][0] + gx / 2, p[2][1], p[3][0] - gx / 2, *p[3], *p[4], *p[5])
        svg.append('<path class="line%s" marker-end="url(#%s)" d="%s"/>' % ((" back", "b", d) if x["back"] else ("", "a", d)))
    svg += ['<text class="why" x="%d" y="%d"%s>%s</text>' % (x["x"], x["y"], ' text-anchor="end"' if x["end"] else "", esc(x["text"])) for x in labels]
    for n in plan.order:
        (x, y), d, s = pos[n], plan.nodes[n], st["nodes"][n]
        word = "planned" if planned else state_word(st, n) + (", attempt %d" % s["attempt"] if s["attempt"] > 1 else "")
        more = "".join(" - " + t for t in (s["error"], (s["progress"] or {}).get("text"), d.get("condition") and "only if " + condition_text(d["condition"])) if t)
        svg.append('<g class="%s"><title>%s</title><rect x="%d" y="%d" width="%d" height="%d" rx="%d"/><text class="t" x="%d" y="%d">%s</text>'
                   '<text x="%d" y="%d">%s</text><text x="%d" y="%d">%s</text></g>' % (
                       "planned" if planned else "asking" if state_word(st, n).startswith("asks") else "failed" if bad_end(plan, n, s) and s["state"] == "DONE" else s["state"].lower(), esc("%s: %s%s" % (n, d["title"], more)),
                       x, y, w, h, 4 if d["kind"] in WORK else 18, x + 12, y + 22, esc(cut(d["title"], 24)),
                       x + 12, y + 42, esc(cut(who_does(plan, n), 33)), x + 12, y + 60, esc(cut(d["phase"] + " · " + word, 33))))
    asks = []
    for q in [] if planned else open_questions(plan, st):
        if q.get("plan"):
            asks.append("<li>%s: %s</li>" % (esc(q["title"]), esc(q["text"])))
        elif "gate" in q:
            asks.append("<li><b>%s</b> (gate %s)%s<br>Possible: %s</li>" % (esc(q["title"]), esc(q["gate"]), "".join(
                "<br>" + esc(x["text"]) + (" [%s]" % esc(", ".join(x["choices"])) if x["choices"] else "") for x in q["questions"]), esc(", ".join(q["actions"]))))
        elif "failed" not in q:
            kind = "question" if "question" in q else "proposal"
            asks.append("<li><b>%s</b> %s (%s%s)<br>%s</li>" % (esc(q["step"]), "asks" if kind == "question" else "suggests", esc(q[kind]), ", waits for the answer" if q["blocking"] else "",
                                                               esc(cut(q["text"], 1500)).replace("\n", "<br>")))
        else:
            asks.append("<li><b>%s</b> failed after %d attempt(s): %s</li>" % (esc(q["failed"]), q["attempts"], esc(q["error"])))
    talk = "".join("<li><b>%s &rarr; %s</b> %s%s: %s</li>" % (esc(m["from"]), esc(m["to"]), esc(m["type"].lower()), " " + esc(m["id"]), esc(cut(m["text"], 240)))
                   for m in list((st.get("messages") or {}).values())[-12:])
    status = "PLANNED" if planned else status_of(st).replace("_", " ")
    done, left_out = (sum(x["state"] == s for x in st["nodes"].values()) for s in PASSED)
    fresh = '<meta http-equiv="refresh" content="3">' if not planned and not st["over"] else ""
    return """<!doctype html><html lang="en"><head><meta charset="utf-8">%s<title>%s</title><style>
:root{--bg:#fafaf8;--fg:#1f2328;--dim:#667;--box:#fff;--edge:#b9bec6;--done:#2e7d4f;--run:#1f6fb5;--ask:#b26a00;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#17191c;--fg:#e6e6e3;--dim:#9aa;--box:#212429;--edge:#555c66;--done:#63c08a;--run:#6cb2f0;--ask:#f0ad4e;--bad:#f2857c}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:24px}h1{font-size:20px;margin:0}p{color:var(--dim);margin:4px 0 16px}
.scroll{overflow-x:auto}text{fill:var(--dim);font-size:12px}.t{fill:var(--fg);font-size:14px;font-weight:600}rect{fill:var(--box);stroke:var(--edge);stroke-width:1.5}
.line{fill:none;stroke:var(--edge);stroke-width:1.5}marker path{fill:var(--edge)}.done rect{stroke:var(--done)}.running rect{stroke:var(--run);stroke-width:3}
.open rect,.asking rect{stroke-dasharray:none;stroke:var(--ask);stroke-width:3}.failed rect{stroke:var(--bad);stroke-width:3}.waiting rect,.planned rect{stroke-dasharray:5 4}.skipped{opacity:.5}.back{stroke:var(--ask);stroke-dasharray:6 4}.why{font-size:11px;fill:var(--ask)}#b path{fill:var(--ask)}li{margin:6px 0}</style></head>
<body><h1>%s</h1><p>%s &middot; %d of %d steps done%s%s%s</p><div class="scroll"><svg viewBox="0 0 %d %d" style="width:100%%;min-width:%dpx;max-width:%dpx" role="img" aria-label="Workflow graph">
<defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L8 4L0 8z"/></marker><marker id="b" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L8 4L0 8z"/></marker></defs>%s</svg></div>%s</body></html>""" % (
        fresh, esc(plan.sd["title"]), esc(plan.sd["title"]), status, done, len(st["nodes"]), ", %d skipped" % left_out if left_out else "",
        "" if planned else " &middot; run " + esc(st["run"]), " &middot; with test agents" if not planned and only_test_agents(plan, st) else "",
        width, height, width * 0.6, width, "".join(svg), ("<h2>For Main</h2><ul>%s</ul>" % "".join(asks) if asks else "") + ("<h2>Messages</h2><ul>%s</ul>" % talk if talk else ""))


# ---------------------------------------------------------------- commands
def read_plan(path, project=None, notes=True):
    path = Path(path).resolve()
    try:
        sd = af.read_json(path)
    except (OSError, ValueError) as e:
        raise Problem("The plan can't be read: %s" % e)
    errs, warn = check_plan(sd, path.parent, project)
    for w in warn if notes else ():
        print("Note: " + w)
    if errs:
        raise Problem("The plan is refused:\n- " + "\n- ".join(errs))
    return sd, path.parent


def export_plan(source, project=None):
    """A whole plan as one JSON object: the steps and all task texts. source: a plan file, or the folder of a run (its own copy)."""
    source = Path(source).resolve()
    if source.is_dir():
        st = load_run(source)[1]
        project = project or st["project"]
        source = source / "plan" / ("v%d" % st["planVersion"]) / "scenario.json"
    sd, folder = read_plan(source)
    texts = {t: (folder / t).read_text(encoding="utf-8") for t in sorted({n["promptTemplate"] for n in sd["nodes"] if n["kind"] == "agent"})}
    for kind, name in given_parts(Plan(sd)):  # so the other side has the same instructions, and not just their names
        found = parts.find(kind, name, folder, project)
        for f, inner in parts.files_of(found) if found else []:
            try:
                texts["/".join(x for x in ("with", kind, parts.slug(name), inner) if x)] = f.read_text(encoding="utf-8")
            except UnicodeError:
                print("Note: %s is no text, so it is not in the export." % f)
        if not found:
            print("Note: '%s' was not found here, so it is not in the export." % name)
    return {"hoghmPlan": 1, "title": sd["title"], "plan": sd, "texts": texts}


def package_of(run_dir, project, plan, st, lessons=None):
    return package.build(export_plan(run_dir, project), plan, st, EventLog(run_dir / "events.jsonl").read()[0], status_of(st), run_dir, lessons)


def export_package(source, project, lessons, hide, allow):
    """export_plan and the results of a finished run (R25), checked for private data. Raises Problem with the list of findings."""
    run_dir = Path(source).resolve()
    if not run_dir.is_dir():
        raise Problem("--results needs the folder of a run, not a plan file.")
    plan, st = load_run(run_dir)
    try:
        return package.checked(package_of(run_dir, project, plan, st, lessons), {"{run}": run_dir, "{project}": st["project"]}, hide, allow)
    except package.Refused as e:
        raise Problem(str(e))


def own_paths(value):
    """Texts in a plan that only mean something on this PC."""
    if isinstance(value, dict):
        return [x for v in value.values() for x in own_paths(v)]
    if isinstance(value, list):
        return [x for v in value for x in own_paths(v)]
    return [value] if isinstance(value, str) and re.match(r"[A-Za-z]:[\\/]|/(home|mnt|Users|tmp)/", value) else []


def programs_in(sd):
    """What a plan of somebody else would start on this PC, as a note for the user."""
    runs = ["%s: %s" % (t["toolId"], " ".join(t["command"])) for t in sd.get("tools") or [] if t.get("command")]
    runs += ["tool server %s: %s" % (k, x.get("url") or " ".join(x["command"])) for k, x in ((sd.get("policies") or {}).get("mcp") or {}).items()]
    return ["It runs these programs. Look at them before you start it:\n  " + "\n  ".join(runs)] if runs else []


def write_texts(folder, texts):
    for name, words in texts.items():
        (Path(folder) / name).parent.mkdir(parents=True, exist_ok=True)
        af.write_text(Path(folder) / name, words)


def import_plan(source, folder):
    """Write an exported plan into a new folder and check it. Nothing is started. Returns (plan file, notes)."""
    source, folder = Path(source).resolve(), Path(folder).resolve()
    try:
        data = package.read(source)
    except (OSError, ValueError) as e:
        raise Problem("The file can't be read: %s" % e)
    if not isinstance(data, dict) or data.get("hoghmPlan") != 1 or not isinstance(data.get("plan"), dict) or not isinstance(data.get("texts"), dict):
        raise Problem("This is not a plan exported by Hoghm: %s" % source)
    if package.is_package(data) and package.problem(data):  # a package of others: its results are only information, and every name in it is looked at before anything is written
        raise Problem("This package is refused: %s." % package.problem(data))
    if folder.exists() and any(folder.iterdir()):
        raise Problem("The folder is not empty: %s" % folder)
    for name, words in data["texts"].items():
        if not isinstance(words, str) or re.search(r"[\\:]", name) or any(part in ("", ".", "..") for part in name.split("/")):
            raise Problem("The file has a text with an unusable name: %s" % name)
    if any(name.lower() == "plan.scenario.json" or name.lower().startswith("plan.scenario.json/") for name in data["texts"]):
        raise Problem("The file has a text whose name conflicts with plan.scenario.json.")
    with tempfile.TemporaryDirectory(prefix="hoghm-import-") as tmp:
        write_texts(tmp, data["texts"])
        errs, warn = check_plan(data["plan"], Path(tmp))
    if errs:
        raise Problem("The plan is refused:\n- " + "\n- ".join(errs))
    write_texts(folder, data["texts"])
    target = folder / "plan.scenario.json"
    af.write_json(target, data["plan"])
    notes = warn + programs_in(data["plan"]) + (package.write_results(data, folder / package.FOLDER) if package.is_package(data) else [])
    return target, notes + ["Path of another PC? " + x for x in own_paths([data["plan"].get("tools"), data["plan"].get("parameters"), data["plan"].get("policies")])]


def facts_of(path):
    """What a plan file says now, to compare it with another one. None: there is no usable plan."""
    try:
        sd = af.read_json(path)
        return None if basic_errors(sd) else context.facts(Plan(sd), Path(path).parent)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        return None


def given_parts(plan):
    """All skills and instruction files that the steps of a plan get: [(kind, name)]."""
    return sorted({(kind, name) for n, d in plan.nodes.items() if d["kind"] == "agent" for kind in parts.KINDS for name in plan.given(n, kind)})


def try_servers(plan, project):
    """Start every tool server that a step gets, ask for its tools and end it again. Returns {name: (tools, problem)}."""
    used = sorted({x for n, d in plan.nodes.items() if d["kind"] == "agent" for x in plan.servers(n)})
    return {x: parts.try_server(parts.server_entry(plan.sd["policies"]["mcp"][x], x, project, Path(project) / ".hoghm"), str(project)) for x in used}


def say_servers(found):
    for name, (tools, problem) in found.items():
        if not problem:
            print("Tool server %s: %s" % (name, ", ".join(tools) or "answers"))
    bad = ["%s: %s" % (name, problem) for name, (tools, problem) in found.items() if problem]
    if bad:
        raise Problem("Nothing was started, because these tool servers don't work:\n- " + "\n- ".join(bad))


def new_run(plan_path, project, run_dir=None, test_agents=False, air_info=None, start_now=False, instead=None, notes=True):
    """start_now: without the user's OK, for scripts. instead: the folder of a run that has not started; this one takes its place."""
    project = Path(project).resolve()
    if not project.is_dir():
        raise Problem("The project folder is not there: %s" % project)
    sd, plan_dir = read_plan(plan_path, project, notes)
    for x in (sd.get("policies") or {}).get("agents", {}).values() if not air_info else ():
        if x.get("where") == "air":  # no Main chat in Air has started this run, so nobody there could show its agents: they work in the background
            x["where"] = "direct"
    plan, changed = Plan(sd), []
    if instead:
        old_plan, old = load_run(instead)
        if old.get("planApproved", True):
            raise Problem("The run %s has started already, so another plan can't take its place. Start the new plan without --instead." % Path(instead).name)
        changed = context.changes(*(context.facts(p, d) for p, d in ((old_plan, Path(instead) / "plan" / ("v%d" % old["planVersion"])), (plan, plan_dir)))) or ["Nothing is different."]
    if not run_dir:
        home = project / ".hoghm"
        home.mkdir(exist_ok=True)
        keep_out_of_git(home)
        run_dir = home / ("%s-%s" % (sd["scenarioId"], time.strftime("%Y%m%d-%H%M%S")))
        run_dir = next(x for i in range(1, 100) for x in [run_dir.with_name(run_dir.name + ("-%d" % i if i > 1 else ""))] if not x.exists())  # a plan in the place of another one comes quickly
    run_dir = Path(run_dir).resolve()
    if run_dir.exists() and any(run_dir.iterdir()):
        raise Problem("The run folder is already used: %s" % run_dir)
    for d in ("inbox", "messages", "out", "logs", "plan/v1"):
        (run_dir / d).mkdir(parents=True, exist_ok=True)
    v1 = run_dir / "plan" / "v1"  # the run keeps its own copy; later edits of the original don't reach it
    af.write_json(v1 / "scenario.json", sd)
    for t in {n["promptTemplate"] for n in sd["nodes"] if n["kind"] == "agent"}:
        (v1 / t).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(plan_dir / t, v1 / t)
    for kind, name in given_parts(plan):
        parts.keep(kind, name, plan_dir, project, v1)
    if test_agents and (plan_dir / "played").is_dir():
        shutil.copytree(plan_dir / "played", v1 / "played")
    EventLog(run_dir / "events.jsonl").add({"seq": 1, "at": af.now(), "event": "run-created", "run": run_dir.name, "project": str(project), "planVersion": 1,
                                            "planDigest": folder_digest(v1), "testAgents": bool(test_agents), "besideAir": True, "home": str(hoghm_home.home()), "app": HERE.name if HERE.parent == hoghm_home.home() / "app" else None, "air": air_info, "planFile": str(Path(plan_path).resolve()), "workspace": hoghm_work.of(plan_path), "review": not start_now, "changed": changed, "nodes": plan.order, "gates": sorted(
                                                d["gateRef"] for d in sd["nodes"] if d["kind"] in ("gate", "loop") and d.get("gateRef"))})
    if instead:
        put_away(instead, run_dir.name)
    return run_dir


def put_away(run_dir, by):
    """The plan of this run has not started, and another run takes its place."""
    if not load_run(run_dir)[1]["over"]:
        over_now(run_dir, send(run_dir, "PLAN", {"action": "NO", "words": "Another plan takes its place: %s" % by, "messageId": "instead", "by": by}))
    (Path(run_dir) / "hidden").touch()


def taken(run_dir, mid, seconds=5):
    """Does a controller take this message? One that is just ending perhaps doesn't: then nobody works on the run, and it must be started again."""
    until, f = time.monotonic() + seconds, Path(run_dir) / "inbox" / (mid + ".json")
    while f.exists() and lock_owner(run_dir) == "alive" and time.monotonic() < until:
        time.sleep(0.05)
    return not f.exists() or lock_owner(run_dir) != "gone"


def over_now(run_dir, mid):
    """An answer that ends a run needs no controller. Where none works, it is taken here; nothing starts."""
    if lock_owner(run_dir) == "gone":
        c = Controller(run_dir)
        c.take_lock()
        try:
            c.plan, c.st = load_run(c.dir, for_writing=True)
            c.read_messages()
        finally:
            patient(lambda: (c.dir / "controller.json").unlink(missing_ok=True))
    event = heard(run_dir, mid, 20) if lock_owner(run_dir) != "other-os" else None
    if event and event["event"] == "message-refused":
        raise Problem("Refused: %s." % event["reason"])
    return bool(event)


def not_started(plan):
    return {"nodes": {n: fresh_node() for n in plan.order}, "over": None, "messages": {}}


def check_data(path, project=None):
    """The check of a plan as data: {errors, warnings, view}. view is the planned picture, or null when the plan is refused."""
    try:
        sd = af.read_json(path)
    except (OSError, ValueError) as e:
        return {"errors": ["The plan can't be read: %s" % e], "warnings": [], "view": None}
    errs, warn = check_plan(sd, Path(path).resolve().parent, project)
    if errs:
        return {"errors": errs, "warnings": warn, "view": None}
    plan = Plan(sd)
    return {"errors": [], "warnings": warn, "view": view(plan, not_started(plan), planned=True)}


def runs_of(project):
    """Short facts about every run in PROJECT/.hoghm, also of the workspaces and demos there, the newest first. A damaged run is listed with its problem."""
    out = []
    for f in parts.run_files(project):
        d = f.parent
        x = {"run": d.name, "runDir": str(d), "title": d.name, "hidden": (d / "hidden").is_file(), "status": "DAMAGED", "statusWord": STATUS_WORDS["DAMAGED"], "end": None, "controller": lock_owner(d), "created": None, "updated": None, "forMain": 0, "problem": None}
        try:
            plan, st = load_run(d)
            x.update(needsAir=needs_air(plan, st), title=plan.sd["title"], status=status_of(st), statusWord=status_word(plan, st), end=end_of(plan, st), created=st["created"], updated=st["updated"], forMain=len(open_questions(plan, st)))
            if not (d / "view.json").is_file() and x["controller"] == "gone":  # a run from before view.json
                af.write_json(d / "view.json", view(plan, st, d))
        except (Problem, OSError, ValueError, KeyError, TypeError) as e:
            x["problem"] = str(e)
        out.append(x)
    return sorted(out, key=lambda x: x["created"] or "", reverse=True)


def new_demo(home, scripted, name=None, start_now=False):
    """A demo: a fresh copy of its workspace in 'home', and a run of its plan. scripted: the test agents play it, no model."""
    x = hoghm_work.demo(home, name)
    return new_run(x["plan"], x["project"], test_agents=scripted, start_now=start_now, notes=False)  # the notes are for the maker of a plan


def keep_out_of_git(home):
    if not (home / ".gitignore").exists():
        (home / ".gitignore").write_text("*\n")  # runs never show up in the project's git


def program():
    """Hoghm's command, as one can type it."""
    return af.typed([sys.executable, "-X", "utf8", "-B", str(HERE / "hoghm.py")])


def also(status, word):
    """What the status alone doesn't say."""
    return "  (%s)" % word if word != STATUS_WORDS.get(status) else ""


def say_offer(item, run_dir):
    print("The plan \"%s\" waits for your OK. Nothing has started.\n%s" % (item["title"], "\n".join(context.offer_lines(item))))
    print("Start it:     %s approve %s --words yes\nPut it away:  %s decline %s --words no" % (*[program(), af.typed([str(run_dir)])] * 2,), flush=True)


def say_where(run_dir):
    plan, st = load_run(run_dir)
    v, owner = where(plan, st, run_dir), lock_owner(run_dir)
    print("%s: %s%s" % (v["run"], v["status"].replace("_", " "), also(v["status"], status_word(plan, st))))
    for s in v["steps"] if st.get("planApproved", True) else []:
        print("  %-20s %-22s %s%s%s" % (state_word(st, s["step"]), s["step"], s["by"], "  (attempt %d)" % s["attempt"] if s["attempt"] > 1 else "",
                                       "  " + s["progress"]["text"] if s["progress"] and s["state"] == "RUNNING" else ""))
    for q in v["forMain"]:
        if q.get("plan"):
            say_offer(q, run_dir)
        elif "gate" in q:
            print("Question for Main, gate %s, round %d: %s" % (q["gate"], q["round"], " | ".join(x["text"] for x in q["questions"]) or q["title"]))
            say_beside(q)
        elif "failed" not in q:
            kind = "question" if "question" in q else "proposal"
            print("%s %s from %s%s: %s" % (kind.capitalize(), q[kind], q["step"], " (nothing new starts before the answer)" if "clash" in q else " (the step waits for the answer)" if q["blocking"] else "", q["text"]))
            say_beside(q)
        else:
            print("Failed: %s: %s" % (q["failed"], q["error"]))
            say_beside(q)
    for x in v["unclear"][-3:]:
        print("While %s worked at the same time:%s" % (", ".join(x["steps"]), "".join("\n  %s: %s" % (f["path"], f["why"]) for f in x["files"][:10]) + ("\n  and %d more" % (len(x["files"]) - 10 + x["more"]) if len(x["files"]) > 10 or x["more"] else "")))
    if st["messages"]:
        print("Messages: %d, see: messages" % len(st["messages"]))
    if v["next"] and not st["over"] and st.get("planApproved", True):
        print("Next: " + ", ".join(v["next"]))
    if not st["over"] and owner == "gone":
        print("No controller is working on it. Continue with: resume")


def say_beside(item):
    print("\n".join("  " + x.replace("\n", "\n  ") for x in context.beside_lines(item, part=0)))


def say_messages(st):
    for m in st["messages"].values():
        d = m["delivered"]
        seen = "" if m["to"] == "main" else "  (%s)" % (d["how"] if d else "not delivered")
        print("%s  %s  %s -> %s  %s%s%s%s\n%s" % (m["id"], m["at"][11:19], m["from"], m["to"], m["type"], " to " + m["replyTo"] if m["replyTo"] else "", "  OPEN" if m["open"] else "", seen,
                                                 bus.quoted(m["text"], "    ")))


def keepers_trial(project):
    """The keeper of an older Hoghm tries this version with a small plan of its own, and knows no --start-now. If it waited there, no home could take in a version with the review."""
    return Path(project).resolve().parent.name.startswith("hoghm-trial-")


def drive(run_dir, a):
    print("Run: %s\nPicture: %s" % (run_dir, Path(run_dir) / "flow.html"), flush=True)
    if not a.no_wait:  # else it is said at the end
        for q in [q for q in open_questions(*load_run(run_dir), run_dir) if q.get("plan")]:
            say_offer(q, run_dir)
    try:
        status = Controller(run_dir, wait=not a.no_wait, force=getattr(a, "force", False), stop_with=a.stop_with).run()
    except KeyboardInterrupt:
        print("Interrupted. Nothing is lost; continue with: resume")
        return 130
    say_where(run_dir)
    return 0 if status in ("DONE", "WAITING_FOR_MAIN", "PAUSED", "STOPPED", "ENDED_BY_MAIN") else 1


def filled(template, project):
    """A page for Main with the real command and project in it."""
    project = str(Path(project or os.getcwd()).resolve())
    command = program()
    if os.name != "nt":
        template = re.sub(r'(\{\{project\}\}|\.hoghm|plans|work|plan|NAME)\\(?!")', r"\1/", template)
    # Quote a project path together with any following path suffix.
    template = re.sub(r"\{\{project\}\}([\\/][^\s`]+)", lambda m: af.typed([project + m.group(1)]), template)
    return template.replace("{{hoghm}}", command).replace("{{project}}", af.typed([project]))


def main(argv=None):
    if (argv or sys.argv[1:])[:1] in (["_codex"], ["_share"]):  # in the place of Codex: its arguments are not ours
        import hoghm_share
        return hoghm_share.command(list(argv or sys.argv[1:]))
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(prog="hoghm", description="Runs a workflow plan (ScenarioDefinition) with agents.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, text, *args):
        c = sub.add_parser(name, help=text)
        c.add_argument("--hoghm-home", metavar="FOLDER", help="work with this Hoghm home")
        for names, kw in args:
            c.add_argument(*names, **kw)
    RUN, NOWAIT = (("run_dir",), {}), (("--no-wait",), dict(action="store_true", help="leave instead of waiting for Main"))
    FORCE = (("--force",), dict(action="store_true", help="the controller on the other system is surely not running"))
    WITH = (("--stop-with",), dict(type=int, metavar="PID", help="stop the run cleanly when this process ends"))
    START = (("--start-now",), dict(action="store_true", help="for scripts: don't wait for the user's OK"))
    INSTEAD = (("--instead",), dict(metavar="RUN", help="take the place of this run, which has not started"))
    add("make", "make a checked plan from a short JSON plan", (("short",), {}))
    add("guide", "instructions for an Air Main chat", (("--project",), {}), (("--start-line",), dict(action="store_true")), (("--no-air",), dict(action="store_true", help="for a Main chat outside Air")))
    add("library", "what Main can read: pages, rules, examples, cards", (("name",), dict(nargs="?")), (("--project",), {}), (("--json",), dict(action="store_true")))
    add("get", "get a demo project of the Library; prints its folder", (("name",), {}))
    add("facts", "what can be used here: agents, tool servers, skills", (("--project",), {}), (("--try",), dict(action="store_true", dest="really", help="also start each agent and each tool server once; no model call")), (("--json",), dict(action="store_true")))
    add("ask", "ask a helper: 'hoghm' knows the runs and the Library, and turns your words into commands", (("words",), dict(nargs="?", help="'-' reads them from the standard input")), (("--project",), {}), (("--helper",), dict(default="hoghm")),
        (("--stdin-json",), dict(action="store_true", help='read {"words": ..., "hello": what Hoghm has said above the question} from the standard input')), (("--json",), dict(action="store_true")))
    add("do", "carry out one command of the user, such as: pause RUN | resume RUN | tell RUN STEP: words | hide RUN | fix NAME", (("words",), dict(metavar="LINE")), (("--project",), {}))
    for command in ("yes", "no"):
        add(command, "the user's answer to a command that 'hoghm' wants to carry out", (("ref",), {}), (("--project",), {}), (("--json",), dict(action="store_true")))
    add("helpers", "the helpers of a project and their program", (("what",), dict(nargs="?", choices=("status", "start", "stop", "history", "chat", "hello"), default="status", help="chat: the id of the one chat with Hoghm in Air, as this project sees it; hello: Hoghm's first words in the panel, without a model")),
        (("--away",), dict(action="store_true", help="with hello: the panel doesn't open with it any more")), (("--project",), {}), (("--json",), dict(action="store_true")))
    add("memory", "what the user decided in this project's runs: search, or --retire an entry", (("what",), dict(nargs="*")), (("--project",), {}), (("--json",), dict(action="store_true")),
        (("--retire",), dict(metavar="ID", help="take an entry out of use; it stays, marked")), (("--words",), dict(help="why (with --retire)")))
    add("places", "a place on the list of a check can stay as it is (--fine), or the debugger shall stop there (--debug)", (("run_dir",), dict(metavar="RUN")), (("step",), dict(help="the step of the check")), (("--fine",), dict(metavar="PLACE")), (("--debug",), dict(metavar="PLACE", help="prints the port for the debugger")), (("--words",), dict(help="why; '-' reads them from the standard input")))
    add("_helpers", "the helpers' program", (("--project",), {}))
    add("_air-chat", "the agent 'Hoghm' in Air's list")
    add("home", "the Hoghm home: where Hoghm, its helpers and your Library are; add or drop a further home; use before|VERSION: another version that is there", (("what",), dict(nargs="?", choices=("show", "add", "drop", "install", "use"), default="show")), (("path",), dict(nargs="?")),
        (("--python",), dict(help="with install: the folder of the Python that comes along")), (("--json",), dict(action="store_true")))
    add("check", "check a plan", (("plan",), {}), (("--project",), {}), (("--servers",), dict(action="store_true", help="also start its tool servers and ask for their tools")), (("--json",), dict(action="store_true", help="errors, warnings and the planned picture as data")))
    add("export", "a plan, or the plan of a run, as one JSON file", (("source",), dict(help="plan file or run folder")), (("--project",), dict(help="where its skills and instruction files are")), (("--out",), dict(required=True)),
        (("--results",), dict(action="store_true", help="a package of the finished run: results, decisions, messages, what each step did; checked for private data")), (("--lessons",), dict(help="a text file: what we learned")),
        (("--hide",), dict(action="append", default=[], metavar="TEXT", help="replace TEXT everywhere in the package")), (("--allow",), dict(action="append", default=[], metavar="TEXT", help="TEXT looks private but is fine")))
    add("package", "show everything that is in a package of a run, as text", (("file",), {}))
    add("import", "take an exported plan into a new folder; nothing is started", (("file",), {}), (("--to",), dict(required=True, help="a new folder")))
    add("runs", "all runs of a project, the newest first", (("--project",), dict(required=True)), (("--json",), dict(action="store_true")), (("--all",), dict(action="store_true", help="also the hidden ones")))
    MANY = (("run_dirs",), dict(nargs="+", metavar="RUN"))
    add("hide", "put runs out of the list; nothing is deleted", MANY)
    add("unhide", "put hidden runs back into the list", MANY)
    add("delete", "delete runs for good; without --yes it only says what would go", MANY, (("--yes",), dict(action="store_true")))
    add("doctor", "check what Hoghm needs on this PC", (("--project",), {}), (("--json",), dict(action="store_true")))
    add("fix", "repair one thing that 'doctor' has found", (("what",), {}), (("--project",), {}))
    add("demo", "a game, a coding puzzle or an adventure, on a fresh copy", (("--home",), dict(help="folder for the copy and the run")), (("--name",), dict(help="which one; without it the first")),
        (("--list",), dict(action="store_true", dest="listing", help="which demos there are")), (("--json",), dict(action="store_true")), (("--test-agents",), dict(action="store_true", help="played, no model and no account")), START, WITH)
    ONE = (("run_dir",), dict(metavar="WHAT"))
    add("workspace", "open: a demo, an example, a folder or a saved file as a new workspace in the project; save: a workspace, or the one of a run, as one file", (("what",), dict(choices=("open", "save"))), ONE,
        (("--project",), {}), (("--out",), dict(metavar="FILE", help="with save")), (("--hide",), dict(action="append", default=[], metavar="TEXT", help="replace TEXT everywhere in the file")),
        (("--allow",), dict(action="append", default=[], metavar="TEXT", help="TEXT looks private but is fine")), (("--json",), dict(action="store_true")))
    add("main", "the Main chat of a run or a workspace; it is made when there is none (one model call)", ONE, (("--project",), {}), (("--new",), dict(action="store_true", help="a fresh chat, which reads what the old one has learned")),
        (("--show",), dict(action="store_true", help="only look, make nothing")), (("--json",), dict(action="store_true")))
    add("air-run", "offer a plan from an Air chat", (("plan",), {}), (("--project",), dict(required=True)), (("--no-group",), dict(action="store_true")), INSTEAD)
    add("air-resume", "continue from an Air chat", RUN, (("--no-group",), dict(action="store_true")))
    PATHS = dict(action="append", default=[], metavar="PATH")
    add("access-check", "check file access from the working agent's sandbox", RUN, (("--read",), PATHS), (("--write",), PATHS))
    add("_air-controller", "Air controller", RUN, (("--main-session",), dict(required=True)), (("--main-chat",), dict(required=True)), (("--main-agent",), dict(default="")), (("--controller",), dict(required=True)), (("--no-group",), dict(action="store_true")))
    for command in ("approve", "decline"):
        add(command, "answer the plan offer", RUN, (("--words",), dict(required=True)), (("--message-id",), dict(default="terminal")))
    add("open", "show an Air chat", RUN, (("step",), {}))
    add("draw", "picture of a plan before it runs", (("plan",), {}), (("--out",), dict(required=True)))
    add("run", "a new run; it starts after your OK (approve)", (("plan",), {}), (("--project",), dict(required=True, help="the folder the agents work in")), (("--run-dir",), {}),
        (("--test-agents",), dict(action="store_true", help="no model is asked; a test agent makes every file")), START, INSTEAD, NOWAIT, WITH)
    add("resume", "continue a run", RUN, NOWAIT, FORCE, WITH)
    add("where", "where are we, what is next?", RUN, (("--json",), dict(action="store_true")))
    add("session", "where the chat of a step is, or of Main", RUN, (("step",), dict(metavar="STEP|main")), (("--json",), dict(action="store_true")))
    add("answer", "Main's answer to a gate; for a failed step: STOP ends the run for good", RUN, (("gate",), dict(metavar="GATE")), (("--action",), dict(required=True, choices=sorted(ACTIONS))),
        (("--words",), dict(help="Main's own words; '-' reads them from the standard input")), (("--message-id",), dict(required=True, help="id of that message; 'terminal' if typed here")),
        (("--round",), dict(type=int, default=1, help="the round shown with the question (default: 1)")),
        (("--stdin-json",), dict(action="store_true", help='read {"words": ..., "answers": {QUESTION: TEXT}} from the standard input')),
        (("--answer",), dict(action="append", default=[], metavar="QUESTION=TEXT")), (("--redo",), dict(action="append", default=[], metavar="STEP")))
    WORDS_OF = ((("--words",), dict(required=True, help="Main's own words; '-' reads them from the standard input")), (("--message-id",), dict(help="id of that message; 'terminal' if typed here")))
    add("messages", "all messages of a run", RUN, (("--json",), dict(action="store_true")))
    add("reply", "Main's answer to a question or a proposal of an agent", RUN, (("message",), dict(help="its id, such as m57")), *WORDS_OF)
    add("tell", "Main writes to the agent of a step", RUN, (("step",), {}), *WORDS_OF, (("--question",), dict(action="store_true", help="Main wants an answer")))
    add("again", "redo the agent work behind a failed step", RUN, (("step",), {}), *WORDS_OF)
    add("end", "end one working step now; then retry, again or by-hand", RUN, (("step",), {}), *WORDS_OF)
    add("by-hand", "the user has made the result files of an agent's step; the workflow goes on with them", RUN, (("step",), {}), *WORDS_OF)
    add("retry", "run a failed step again", RUN, (("step",), {}))
    add("pause", "start no new steps", RUN)
    add("unpause", "start steps again", RUN)
    add("stop", "end the running steps now; resume continues later", RUN)
    a = p.parse_args(argv)
    if getattr(a, "words", None) == "-":
        a.words = sys.stdin.buffer.read().decode("utf-8").replace("\r\n", "\n").strip()  # an answer piped on Windows has its line ends
    try:
        try:
            hoghm_home.settle(a.hoghm_home, getattr(a, "run_dir", None) if a.cmd != "run" else None, new=a.cmd == "home" and a.what == "install")
        except hoghm_home.Trouble as e:
            raise Problem(str(e))
        if a.cmd in ("resume", "air-resume"):
            right = hoghm_home.program_of(a.run_dir)
            if right:
                print("This run was started by %s and goes on with it." % right.parent.name, file=sys.stderr)
                return hoghm_home.hoghm_keeper.call([sys.executable, "-X", "utf8", "-B", str(right), *(argv or sys.argv[1:])])
        typed = {}
        if getattr(a, "stdin_json", False):
            try:
                said = json.loads(sys.stdin.buffer.read().decode("utf-8"))
                a.words, a.hello, typed = said["words"], said.get("hello") or "", dict(said.get("answers") or {})
                if not all(isinstance(x, str) for x in (a.words, a.hello, *typed.values())):
                    raise ValueError("all texts must be strings")
            except (ValueError, KeyError, TypeError) as e:
                raise Problem("The answer on the standard input can't be read: %s" % e)
        if a.cmd == "make":
            import hoghm_make
            try:
                before = facts_of(Path(a.short).resolve().with_name("plan.scenario.json"))
                result, steps, warnings = hoghm_make.make(a.short, check_plan)
                different = context.changes(before, facts_of(result)) if before else []
            except hoghm_make.BadPlan as e:
                raise Problem(str(e))
            print(result)
            for step in steps:
                print("%s: %s" % (step["step"], step["title"]))
            if different:
                print("Different from before:\n- " + "\n- ".join(different))
            for warning in warnings:
                print("Note: " + warning, file=sys.stderr)
        elif a.cmd == "guide":
            if a.start_line:
                template = (HERE / "air" / "START-LINE.txt").read_text(encoding="utf-8")
            else:
                template = (parts.GUIDE / "START.md").read_text(encoding="utf-8")
            if a.no_air:
                template = template.split("## 2. ")[0].replace("each one in its own Air session", "each one in its own chat") + (parts.GUIDE / "START-OUTSIDE-AIR.md").read_text(encoding="utf-8")
            print(filled(template, a.project), end="")
        elif a.cmd == "get":
            import hoghm_projects
            try:
                print(hoghm_projects.get(a.name))
            except hoghm_projects.Trouble as e:
                raise Problem(str(e))
        elif a.cmd == "library":
            import hoghm_library as library
            project = Path(a.project or os.getcwd()).resolve()
            if a.json:
                print(json.dumps(library.shelf(project), ensure_ascii=False))
            elif a.name:
                text = library.page(a.name, project)
                if text is None:
                    raise Problem("The Library has nothing with the name '%s'. Without a name this command lists everything." % a.name)
                print(filled(text, project), end="")
            else:
                print("\n".join("%s:\n%s" % (kind, "\n".join("  %-22s %s" % (x["name"], x["about"]) for x in found)) for kind, found in library.contents(project).items() if found))
        elif a.cmd == "facts":
            import hoghm_library as library
            found = library.facts(a.project or os.getcwd(), a.really)
            print(json.dumps(found, ensure_ascii=False, indent=1) if a.json else library.say_facts(found, a.really))
        elif a.cmd == "memory":
            import hoghm_memory
            return hoghm_memory.command(a)
        elif a.cmd == "places":
            try:
                if bool(a.fine) == bool(a.debug):
                    raise places.Trouble("Give --fine PLACE with --words, or --debug PLACE.")
                if a.debug:
                    print(places.stop_at(a.run_dir, a.step, a.debug))
                else:
                    places.say(a.run_dir, a.step, a.fine, a.words)
                    print("Saved.")
            except places.Trouble as e:
                raise Problem(str(e))
        elif a.cmd == "home":
            return hoghm_home.command(a)
        elif a.cmd == "_air-chat":
            import hoghm_chat
            return hoghm_chat.main()
        elif a.cmd in ("ask", "do", "yes", "no", "helpers", "_helpers"):
            import hoghm_helpers
            return hoghm_helpers.command(a)
        elif a.cmd == "check" and a.json:
            print(json.dumps(check_data(a.plan, a.project), ensure_ascii=False))
        elif a.cmd == "check":
            plan = Plan(read_plan(a.plan, a.project)[0])
            if a.servers:
                say_servers(try_servers(plan, a.project or os.getcwd()))
            print("The plan is fine.")
        elif a.cmd == "export":
            if not a.results and (a.lessons or a.hide or a.allow):
                raise Problem("--lessons, --hide and --allow belong to --results.")
            data = export_package(a.source, a.project, a.lessons, a.hide, a.allow) if a.results else export_plan(a.source, a.project)
            af.write_json(a.out, data)
            print("Exported: %s" % Path(a.out).resolve())
            if a.results:
                print("%s\nThe check replaced %d text(s). Look at the package before you give it away: package %s" % (package.LIMITS, data["check"]["hidden"], Path(a.out).resolve()))
        elif a.cmd == "package":
            try:
                data = package.read(a.file)
            except (OSError, ValueError) as e:
                raise Problem("The file can't be read: %s" % e)
            print(package.view(data) if package.is_package(data) else "This file is not a package of a run (an export of a plan only has the plan and its texts).")
        elif a.cmd == "import":
            target, notes = import_plan(a.file, a.to)
            print(target)
            for x in notes:
                print("Note: " + x)
        elif a.cmd in ("hide", "unhide", "delete", "doctor", "fix"):
            import hoghm_care
            return hoghm_care.command(a)
        elif a.cmd == "runs":
            found = [x for x in runs_of(a.project) if a.json or a.all or not x["hidden"]]
            print(json.dumps(found, ensure_ascii=False) if a.json else "\n".join("%-16s %-10s %s%s" % (x["status"], x["controller"], x["runDir"], also(x["status"], x["statusWord"])) for x in found) or "No runs yet.")
        elif a.cmd in ("workspace", "main"):
            return hoghm_work.command(a)
        elif a.cmd == "demo" and a.listing:
            print(json.dumps(hoghm_work.demos(), ensure_ascii=False) if a.json else "\n".join("%-12s %s: %s" % (x["name"], x["title"], x["about"]) for x in hoghm_work.demos()))
        elif a.cmd == "demo":
            if not a.home:
                raise Problem("Say where the copy should go: --home FOLDER")
            a.no_wait = False
            return drive(new_demo(a.home, a.test_agents, a.name, a.start_now), a)
        elif a.cmd in ("air-run", "air-resume"):
            if a.cmd == "air-resume":
                plan, state = load_run(a.run_dir)
                project = state["project"]
                if state["over"]:
                    raise Problem("This run is over.")
                if lock_owner(a.run_dir) != "gone":
                    raise Problem("Another controller is working on this run.")
            else:
                project = a.project
                plan, state = Plan(read_plan(a.plan, project)[0]), None
            try:
                main_chat = air.find_main(parts.seat(Path(project).resolve()))
            except RuntimeError as e:
                print(str(e), file=sys.stderr)
                return 4 if "sandbox" in str(e).lower() else 2
            controller = "hoghm-" + uuid.uuid4().hex[:4]
            info = {"controller": controller, "mainChat": {"session": main_chat["session"], "chat": main_chat["chat"]}, "agent": main_chat["agent"]}
            run = new_run(a.plan, project, air_info=info, instead=a.instead) if a.cmd == "air-run" else Path(a.run_dir).resolve()
            hoghm_work.started_by(run)
            process = air.launch(run, project, main_chat, controller, a.no_group)
            until = time.monotonic() + 10
            while time.monotonic() < until and process.poll() is None and lock_owner(run) != "alive":
                time.sleep(.1)
            if process.poll() is not None:
                raise Problem("The controller ended at once; see %s." % (run / "logs" / "air-controller.log"))
            print("Run: %s\nController: %s\nEnd your turn now; the controller writes to you." % (run, controller))
        elif a.cmd == "access-check":
            if not (a.read or a.write):
                raise Problem("Specify at least one path with --read or --write.")
            check_access(a.run_dir, a.read, a.write)
        elif a.cmd == "_air-controller":
            info = {"controller": a.controller, "mainChat": {"session": a.main_session, "chat": a.main_chat}, "agent": a.main_agent}
            Controller(a.run_dir, air_info=info, no_group=a.no_group).run()
        elif a.cmd in ("approve", "decline"):
            plan, st = load_run(a.run_dir)
            if st.get("planApproved", True) or st["over"]:
                raise Problem("This plan is not waiting for approval.")
            if not a.words.strip() or not a.message_id.strip():
                raise Problem("The plan answer needs Main's words and a message id.")
            mid = send(a.run_dir, "PLAN", {"action": "OK" if a.cmd == "approve" else "NO", "words": a.words, "messageId": a.message_id})
            print("Saved." if a.cmd == "decline" and over_now(a.run_dir, mid) or taken(a.run_dir, mid) else "Saved. No controller is working on this run now; it takes the message at: resume")
        elif a.cmd == "open":
            plan, st = load_run(a.run_dir)
            info = (st.get("air") or {}).get("mainChat") if a.step == "main" else st["nodes"].get(a.step, {}).get("air")
            if not info:
                raise Problem("There is no Air chat for '%s'." % a.step)
            if lock_owner(a.run_dir) != "alive":
                name = "the Main chat" if a.step == "main" else "its chat"
                where_it_is = " in the group '%s'" % st["airGroup"]["name"] if (st.get("airGroup") or {}).get("id") else ""
                raise Problem("This run %s, so Hoghm can't open %s from here. You find it in Air under Agent Sessions%s%s." % ("is over" if st["over"] else "stands still", name, where_it_is, "" if a.step == "main" else ", as '%s'" % info.get("title", a.step)))
            mid = send(a.run_dir, "CTRL", {"command": "open", "node": a.step})
            event = heard(a.run_dir, mid, 10, "air-opened")
            if not event:
                raise Problem("The controller did not answer within 10 seconds.")
            if event.get("error") or event.get("reason"):
                raise Problem(event.get("error") or event.get("reason"))
            print("Opened.")
        elif a.cmd == "draw":
            plan = Plan(read_plan(a.plan)[0])
            af.write_text(a.out, picture(plan, not_started(plan), planned=True))
            print("Picture: %s" % Path(a.out).resolve())
        elif a.cmd == "run":
            read_plan(a.plan, a.project)  # a broken plan is said before anything is made
            return drive(new_run(a.plan, a.project, a.run_dir, a.test_agents, start_now=a.start_now or keepers_trial(a.project), instead=a.instead), a)
        elif a.cmd == "resume":
            plan, st = load_run(a.run_dir)
            if needs_air(plan, st):
                raise Problem("Continue this run from its Main chat in Air.")
            return drive(Path(a.run_dir).resolve(), a)
        elif a.cmd == "session":
            x = session_of(a.run_dir, a.step)
            print(json.dumps(x, ensure_ascii=False) if a.json else "\n".join("%s: %s" % (k, json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v) for k, v in x.items() if v))
        elif a.cmd == "where":
            if a.json:
                print(json.dumps(dict(where(*load_run(a.run_dir), a.run_dir), controller=lock_owner(a.run_dir)), indent=1, ensure_ascii=False))
            else:
                say_where(a.run_dir)
        elif a.cmd == "messages":
            st = load_run(a.run_dir)[1]
            print(json.dumps(list(st["messages"].values()), indent=1, ensure_ascii=False)) if a.json else say_messages(st)
        else:
            plan, st = load_run(a.run_dir)
            if st["over"]:
                raise Problem("This run is over: %s" % status_of(st).replace("_", " "))
            if a.cmd == "answer":
                bad = [x for x in a.answer if "=" not in x]
                if bad:
                    raise Problem("--answer needs QUESTION=TEXT, not: %s" % bad[0])
                body = {"gate": a.gate, "round": a.round, "action": a.action, "words": a.words, "messageId": a.message_id,
                        "answers": {**dict(x.split("=", 1) for x in a.answer), **typed}, "redo": a.redo}
                try:
                    check_answer(plan, st, body, a.run_dir)  # say it now, not only in the log
                except Problem as e:
                    raise Problem("Refused: %s." % e)
                mid = send(a.run_dir, "GATE", body)
                if a.gate not in plan.gates:  # the end, also when no controller works
                    over_now(a.run_dir, mid)
            elif a.cmd in ("reply", "tell"):
                kind = "ANSWER" if a.cmd == "reply" else "QUESTION" if a.question else "INFO"
                body = {"words": a.words, "messageId": a.message_id, **({"replyTo": a.message} if a.cmd == "reply" else {"to": a.step})}
                try:
                    check_words(plan, st, kind, body)
                except Problem as e:
                    raise Problem("Refused: %s." % e)
                send(a.run_dir, kind, body)
            elif a.cmd == "again":
                check_again(plan, st, a.step, a.words, a.message_id)
                send(a.run_dir, "CTRL", {"command": "again", "node": a.step, "words": a.words, "messageId": a.message_id})
            elif a.cmd in ("end", "by-hand"):
                check_end(plan, st, a.cmd, a.step, a.words)
                if a.cmd == "end" and lock_owner(a.run_dir) == "gone":
                    raise Problem("Nothing to end: no controller is working on this run.")
                mid = send(a.run_dir, "CTRL", {"command": a.cmd, "node": a.step, "words": a.words, "messageId": a.message_id})
                if lock_owner(a.run_dir) == "alive":
                    event = heard(a.run_dir, mid, 40)
                    if not event:
                        raise Problem("The controller did not answer within 40 seconds. The command is saved.")
                    if event["event"] == "message-refused":
                        raise Problem("Refused: %s." % event["reason"])
            elif a.cmd == "retry":
                if st["nodes"].get(a.step, {}).get("state") != "FAILED":
                    raise Problem("Only a failed step can be retried. '%s' is not one." % a.step)
                send(a.run_dir, "CTRL", {"command": "retry", "node": a.step})
            else:
                if a.cmd == "stop" and lock_owner(a.run_dir) == "gone":
                    raise Problem("Nothing to stop: no controller is working on this run.")
                send(a.run_dir, "CTRL", {"command": {"unpause": "resume"}.get(a.cmd, a.cmd)})
            print("Saved." if lock_owner(a.run_dir) != "gone" or load_run(a.run_dir)[1]["over"] else "Saved. No controller is working on this run now; it takes the message at: resume")
        return 0
    except (Problem, hoghm_work.Trouble) as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    af.leave(main())
