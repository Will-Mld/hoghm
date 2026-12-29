"""Turn the short Air plan into a checked ScenarioDefinition."""
import json
import math
import ntpath
import os
from pathlib import Path
import re
import tempfile

import hoghm_library as library
from hoghm_flow import WORD, condition_text, parse_condition

NAME = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,63}\Z")
MARK = "hoghm-make-v1"
PROMPT_MARK = "<!-- Made by hoghm make. -->\n"
TOP = {"name", "title", "parallel", "messages", "agents", "steps", "mcp", "session", "supervisor", "checks"}
FIELDS = {"step", "title", "agent", "task", "ask", "run", "after", "reads", "makes", "minutes", "retries", "choices", "why", "pick", "for", "says", "when", "back", "session", "mcp", "skills", "instructions"}
AGENT = {"card", "agent", "model", "effort", "where", "mcp", "skills", "instructions", "session"}
WITH = ("mcp", "skills", "instructions")
BACK = {"to", "atMost", "until"}


class BadPlan(Exception):
    pass


def text(v):
    return isinstance(v, str) and bool(v.strip())


def name(v):
    return isinstance(v, str) and bool(NAME.fullmatch(v))


def path_ok(v):
    return text(v) and not ntpath.isabs(v) and not ntpath.splitdrive(v)[0] and all(x not in ("", ".", "..") for x in re.split(r"[\\/]", v))


def items(v, label, errors, allow_empty=True, twice=False):
    if not isinstance(v, list) or (not allow_empty and not v):
        errors.append(label + " must be a list" + (" with at least one item." if not allow_empty else "."))
        return []
    if not all(text(x) for x in v):
        errors.append(label + " must contain only non-empty texts.")
        return [x for x in v if text(x)]
    if not twice and len(v) != len(set(v)):
        errors.append(label + " contains the same item twice.")
    return v


    return v


def says(s):
    """The words with which a step can end, or None. A command: the first word for exit code 0; for another word of its own it must also print that word as its last line."""
    if s.get("says"):
        return s["says"]
    if "run" in s:
        return ["PASS", "FAIL"]
    back = s.get("back") if "task" in s else None
    if not isinstance(back, dict) or ("until" in back and s.get("step") not in {n for n, _, _ in conditions_of(back["until"])}):
        return None  # another step decides whether the work goes back; this one only repairs
    return ["PASS", "REWORK"]


def conditions_of(text):
    try:
        return parse_condition(text)
    except (ValueError, TypeError):
        return []  # check() names the mistake


def until(s):
    """When a step with 'back' lets the plan go on."""
    return s["back"].get("until") or "%s is %s" % (s["step"], says(s)[0])


def asked_steps(steps):
    """The steps that a condition of the plan asks about."""
    texts = [s["when"] for s in steps if s.get("when")] + [until(s) for s in steps if s.get("back")]
    return {ref for t in texts for ref, _, _ in parse_condition(t)}


def given(x, label, where, short, errors):
    """What an agent, or one of its steps, gets with it."""
    for k in WITH:
        for v in items(x[k], label + " '%s'" % k, errors) if k in x else []:
            if k == "mcp" and (not isinstance(short.get("mcp"), dict) or v not in short["mcp"]):
                errors.append(label + ": the plan has no tool server '%s' in 'mcp'." % v)
    if x.get("mcp") and where == "air":
        errors.append(label + ": a chat in Air gets its tool servers from Air's settings. Take 'mcp' away or use where: direct.")


def agent_of(s, short):
    return s.get("agent") or next(iter(short["agents"]))


def session_of(s, short):
    return s.get("session") or short["agents"][agent_of(s, short)].get("session") or short.get("session", "same")


def validate(short):
    errors = []
    if not isinstance(short, dict):
        return ["The short plan must be a JSON object."]
    for k in sorted(short.keys() - TOP):
        errors.append("Unknown plan field '%s'." % k)
    if not name(short.get("name")):
        errors.append("Plan 'name' must start with a letter and contain only letters, digits, '.', '_' or '-'.")
    if not text(short.get("title")):
        errors.append("Plan 'title' must be a non-empty text.")
    parallel = short.get("parallel", 2)
    if not isinstance(parallel, int) or isinstance(parallel, bool) or parallel < 1:
        errors.append("Plan 'parallel' must be a whole number of at least 1.")
    messages = short.get("messages", 10)
    if not isinstance(messages, int) or isinstance(messages, bool) or messages < 0:
        errors.append("Plan 'messages' must be a whole number of 0 or more.")
    if "session" in short and short["session"] not in ("same", "new"):
        errors.append("Plan 'session' must be same or new. A name belongs to the steps that share it.")
    if "supervisor" in short and not name(short["supervisor"]):
        errors.append("Plan 'supervisor' must be the name of a helper that listens, such as \"supervisor\".")
    agents = short.get("agents")
    if not isinstance(agents, dict):
        errors.append("Plan 'agents' must be an object.")
        agents = {}
    agent_names = set()
    for key, cfg in agents.items():
        if key.lower() in agent_names:
            errors.append("Agent '%s': this name is used twice." % key)
        agent_names.add(key.lower())
        if not name(key):
            errors.append("Agent name '%s' is not usable." % key)
        label = "Agent '%s'" % key
        if not isinstance(cfg, dict):
            errors.append(label + " must be an object.")
            continue
        for k in sorted(cfg.keys() - AGENT):
            errors.append(label + ": unknown field '%s'." % k)
        if cfg.get("agent") not in ("codex", "claude", "agy", "copilot", "grok"):
            errors.append(label + ": unknown agent; use codex, claude, agy, copilot or grok.")
        for k in ("model", "effort", "where"):
            if k in cfg and not text(cfg[k]):
                errors.append(label + ": '%s' must be a non-empty text." % k)
        if cfg.get("agent") != "codex":
            for k in ("model", "effort"):
                if not text(cfg.get(k)):
                    errors.append(label + ": '%s' is required for this agent." % k)
        if "where" in cfg and cfg["where"] not in ("air", "direct"):
            errors.append(label + ": 'where' must be air or direct.")
        if cfg.get("where") == "air" and cfg.get("agent") in ("grok", "claude"):
            errors.append(label + ": %s cannot work in Air." % cfg["agent"])
        given(cfg, label, cfg.get("where"), short, errors)
        if "session" in cfg and cfg["session"] not in ("same", "new"):
            errors.append(label + ": 'session' must be same or new. A name belongs to the steps that share it.")
    if not isinstance(short.get("mcp", {}), dict):
        errors.append("Plan 'mcp' must be an object: name -> command or url.")
    steps = short.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("Plan 'steps' must be a list with at least one step.")
        return errors
    known, step_items = {}, []
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            errors.append("Step %d must be an object." % (i + 1))
            continue
        n = s.get("step")
        label = "Step '%s'" % n if text(n) else "Step %d" % (i + 1)
        for k in sorted(s.keys() - FIELDS):
            errors.append(label + ": unknown field '%s'." % k)
        if not name(n) or n.lower() in ("main", "controller", "all"):
            errors.append(label + ": 'step' must be a usable name, different from main, controller and all.")
        elif n.lower() in known:
            errors.append(label + ": this name is used twice.")
        else:
            known[n.lower()] = n
        if not text(s.get("title")):
            errors.append(label + ": 'title' must be a non-empty text.")
        types = [k for k in ("task", "ask", "run") if k in s]
        if len(types) != 1:
            errors.append(label + ": give exactly one of task, ask, run or check.")
        for k in ("task", "ask"):
            if k in s and not text(s[k]):
                errors.append(label + ": '%s' must be a non-empty text." % k)
        if "run" in s:
            items(s["run"], label + " 'run'", errors, False, True)
        if "task" in s:
            who = s.get("agent")
            if who is None and len(agents) == 1:
                who = next(iter(agents))
            if not isinstance(who, str) or who not in agents:
                errors.append(label + ": choose a known agent.")
            else:
                given(s, label, agents[who].get("where") if isinstance(agents[who], dict) else None, short, errors)
            if "session" in s and (not name(s["session"]) or s["session"] not in ("same", "new") and s["session"].lower() in ("same", "new")):
                errors.append(label + ": 'session' must be same, new, or a name that several steps share.")
        elif "agent" in s:
            errors.append(label + ": only a task can name an agent.")
        for k in ("after", "reads", "for", "choices"):
            if k in s:
                items(s[k], label + " '%s'" % k, errors, k not in ("choices", "for"))
        for k in ("reads", "makes", "minutes", "retries", "session") + WITH:
            if k in s and "task" not in s and not (k == "minutes" and "run" in s):
                errors.append(label + (": only a task or a run can have '%s'." if k == "minutes" else ": only a task can have '%s'.") % k)
        if "says" in s:
            words = items(s["says"], label + " 'says'", errors, False)
            if "ask" in s:
                errors.append(label + ": an ask step has 'choices', not 'says'.")
            elif len(words) < 2 or not all(WORD.fullmatch(w) for w in words):
                errors.append(label + ": 'says' needs at least two short words without spaces.")
        if "when" in s:
            try:
                parse_condition(s["when"])
            except (ValueError, TypeError):
                errors.append(label + ": 'when' must look like: STEP is WORD, or STEP is not WORD, joined with 'and'.")
        if "back" in s:
            b = s["back"]
            if "ask" in s:
                errors.append(label + ": an ask step can't go back by itself; there the user decides.")
            elif not isinstance(b, dict) or b.keys() - BACK:
                errors.append(label + ": 'back' must be an object with 'to', 'atMost' and 'until'.")
            else:
                items(b.get("to"), label + " 'back.to'", errors, False)
                most = b.get("atMost", 3)
                if not isinstance(most, int) or isinstance(most, bool) or not 1 <= most <= 49:
                    errors.append(label + ": 'back.atMost' must be a whole number from 1 to 49.")
                try:
                    parse_condition(b.get("until", "x is y"))
                except (ValueError, TypeError):
                    errors.append(label + ": 'back.until' must look like: STEP is WORD, joined with 'and'.")
        for k in ("choices", "for", "why", "pick"):
            if k in s and "ask" not in s:
                errors.append(label + ": only an ask step can have '%s'." % k)
        if "why" in s and not text(s["why"]):
            errors.append(label + ": 'why' must be a non-empty text.")
        if "pick" in s and "choices" in s:
            errors.append(label + ": give 'choices' or 'pick', not both.")
        makes = s.get("makes", (str(n) + ".md"))
        if "task" in s:
            if isinstance(makes, str):
                makes = [makes]
            else:
                makes = items(makes, label + " 'makes'", errors, False)
            for p in makes:
                if not path_ok(p):
                    errors.append(label + ": output path must stay inside its folder: %s." % p)
        for k in ("minutes", "retries"):
            if k in s and (isinstance(s[k], bool) or not isinstance(s[k], (int, float) if k == "minutes" else int) or not math.isfinite(s[k]) or s[k] < (0.0001 if k == "minutes" else 0)):
                errors.append(label + ": '%s' must be a usable %s." % (k, "positive number" if k == "minutes" else "whole number of 0 or more"))
        step_items.append(s)
    by_name = {s.get("step"): s for s in step_items if name(s.get("step"))}
    after = {}
    for n, s in by_name.items():
        after[n] = [x for x in s.get("after", []) if isinstance(x, str)] if isinstance(s.get("after", []), list) else []
        for k in ("after", "reads", "for"):
            values = s.get(k, [])
            if not isinstance(values, list):
                continue
            for ref in values:
                if isinstance(ref, str) and ref not in by_name:
                    errors.append("Step '%s': '%s' names unknown step '%s'." % (n, k, ref))
    def upstream(n, seen):
        for p in after.get(n, []):
            if p in by_name and p not in seen:
                seen.add(p)
                upstream(p, seen)
        return seen
    for n, s in by_name.items():
        before = upstream(n, set())
        if n in before:
            errors.append("Step '%s': the plan has a circle. To repeat steps, use 'back' on the step that checks them." % n)
        to = s["back"].get("to") if isinstance(s.get("back"), dict) else None
        for r in to if isinstance(to, list) else []:
            if not isinstance(r, str) or r not in before or "ask" in by_name[r]:
                errors.append("Step '%s': 'back' names '%s', which must be an earlier task or run." % (n, r))
        for r in s.get("reads", []) if isinstance(s.get("reads", []), list) else []:
            if isinstance(r, str) and r in by_name and r not in before:
                errors.append("Step '%s': reads '%s', which must be an earlier step." % (n, r))
        if "pick" in s and (not isinstance(s["pick"], str) or s["pick"] not in before or "task" not in by_name[s["pick"]]):
            errors.append("Step '%s': 'pick' must be an earlier task, the one that writes the numbered list." % n)
        for r in s.get("for", []) if isinstance(s.get("for", []), list) else []:
            if isinstance(r, str) and r in by_name and (n not in upstream(r, set()) or "task" not in by_name[r]):
                errors.append("Step '%s': answer target '%s' must be a later task." % (n, r))
    followers = {n: [] for n in by_name}
    for n, parents in after.items():
        for parent in parents:
            if parent in followers:
                followers[parent].append(n)
    for n, step in by_name.items():
        if "ask" not in step:
            continue
        explicit = step.get("for")
        todo, seen, targets = ([] if "for" in step else list(followers[n])), set(), []
        if isinstance(explicit, list):
            targets.extend(r for r in explicit if isinstance(r, str) and r in by_name and "task" in by_name[r] and n in upstream(r, set()))
        while todo:
            item = todo.pop(0)
            if item in seen:
                continue
            seen.add(item)
            if "task" in by_name[item]:
                targets.append(item)
            else:
                todo.extend(followers[item])
        if not targets and "choices" in step and not any(re.search(r"(^|\s)%s\s+is\s" % re.escape(n), str(x.get("when", ""))) or n in (x.get("reads") or []) for x in by_name.values()):
            errors.append("Step '%s': no agent gets this answer, so choices would change nothing. Ask a question where Continue means yes." % n)
    paths = {}
    for n, s in by_name.items():
        if "task" not in s:
            continue
        out = s.get("makes", n + ".md")
        out = [out] if isinstance(out, str) else out if isinstance(out, list) else []
        for p in out:
            if path_ok(p):
                key = ntpath.normcase(ntpath.normpath(p))
                if any(key.startswith(old + "\\") or old.startswith(key + "\\") for old in paths):
                    errors.append("Step '%s': output '%s' conflicts with another output path." % (n, p))
                if key in paths:
                    errors.append("Step '%s': output '%s' is already made by step '%s'." % (n, p, paths[key]))
                paths[key] = n
    return errors

def build(short):
    steps = short["steps"]
    names = {s["step"] for s in steps}
    by_name = {s["step"]: s for s in steps}
    before = {n: s.get("after", []) for n, s in by_name.items()}
    after = {n: [] for n in names}
    for n, parents in before.items():
        for p in parents:
            after[p].append(n)
    used = {n.lower() for n in names}
    def fresh(base):
        result, i = base, 1
        while result.lower() in used:
            i += 1
            result = base + str(i)
        used.add(result.lower())
        return result
    def nearest(starts, links):
        found, seen, todo = [], set(), list(starts)
        while todo:
            n = todo.pop(0)
            if n in seen:
                continue
            seen.add(n)
            if "task" in by_name[n]:
                found.append(n)
            else:
                todo.extend(links[n])
        return found
    start, end = fresh("hoghm-start"), fresh("hoghm-end")
    joins = {n: fresh("hoghm-join-" + n) for n in by_name if len(before[n]) > 1}
    loops = {n: fresh("hoghm-loop-" + n) for n in by_name if by_name[n].get("back")}
    asked = asked_steps(steps)
    sd = {"version": "0.1", "scenarioId": short["name"], "title": short["title"],
          "source": {"kind": "direct-graph", "identity": MARK}, "parameters": {},
          "roles": [], "policies": {"maxParallel": short.get("parallel", 2), **({"maxMessages": short["messages"]} if "messages" in short else {}), **({"supervisor": short["supervisor"]} if "supervisor" in short else {}), "agents": {}},
          "tools": [], "artifacts": [], "pointers": [], "ledgers": [], "nodes": [], "edges": [],
          "gates": [], "entryNodeId": start, "terminalNodeIds": [end]}
    for key, cfg in short["agents"].items():
        adapter = cfg["agent"]
        servers = cfg.get("mcp") or any(s.get("mcp") for s in steps if "task" in s and agent_of(s, short) == key)
        sd["roles"].append({"roleId": key, "kind": "agent-cli", "adapter": adapter, "policyRef": "agents." + key})
        sd["policies"]["agents"][key] = {"model": cfg.get("model", "gpt-6.1-terra"), "effort": cfg.get("effort", "low"),
                                          "where": cfg.get("where", "air" if adapter == "codex" and not servers else "direct"),
                                          **({"card": cfg["card"]} if cfg.get("card") else {}), **{k: cfg[k] for k in WITH if cfg.get(k)}}
    extra = {s["step"]: {k: s[k] for k in WITH if s.get(k)} for s in steps if "task" in s}
    sessions = {s["step"]: session_of(s, short) for s in steps if "task" in s and session_of(s, short) != "same"}
    asks = {s["step"]: {k: s[k] for k in ("why", "pick") if k in s} for s in steps if "why" in s or "pick" in s}
    for k, v in (("with", {n: x for n, x in extra.items() if x}), ("sessions", sessions), ("asks", asks)):
        if v:
            sd["policies"][k] = v
    if short.get("checks"):
        sd["policies"]["checks"] = short["checks"]
    if short.get("mcp"):
        sd["policies"]["mcp"] = short["mcp"]
    words = {s["step"]: says(s) for s in steps if "ask" not in s and (s["step"] in asked or s.get("says") or s.get("back")) and says(s)}
    if words:
        sd["policies"]["outcomes"] = words
    def node(n, kind, title, **kw):
        if n in by_name and by_name[n].get("when"):
            kw["condition"] = by_name[n]["when"]
        sd["nodes"].append({"nodeId": n, "kind": kind, "phase": "work", "title": title, **kw})
    def edge(a, b, kind="control", **kw):
        sd["edges"].append({"edgeId": "edge-%d" % (len(sd["edges"]) + 1), "from": loops.get(a, a), "to": b, "type": kind, **kw})
    node(start, "fan-out", "Start the plan")
    prompts, problems = {}, []
    for s in steps:
        n = s["step"]
        if "task" in s:
            agent = agent_of(s, short)
            files = s.get("makes", n + ".md")
            files = [files] if isinstance(files, str) else files
            outputs = []
            for i, filename in enumerate(files):
                artifact = "artifact-" + str(len(sd["artifacts"]) + 1)
                outputs.append(artifact)
                sd["artifacts"].append({"artifactId": artifact, "path": filename, "mediaType": "text/markdown" if filename.lower().endswith(".md") else "text/plain"})
            reads = s.get("reads", nearest(before[n], before))
            inputs = [{"name": "input-" + r, "sourceType": "node-output", "sourceRef": r} for r in reads if "ask" not in by_name[r]]  # an answer comes through its gate
            node(n, "agent", s["title"], roleRef=agent, promptTemplate="prompts/" + n + ".md", outputs=outputs, inputs=inputs,
                 budget={"timeoutSeconds": s.get("minutes", 30) * 60, "retries": s.get("retries", 1)})
            prompts[n] = PROMPT_MARK + s["task"].strip() + "\n"
        elif "ask" in s:
            targets = s.get("for", nearest(after[n], after))
            targets = targets + [x["step"] for x in steps if n in x.get("reads", []) and x["step"] not in targets]
            if not targets:
                targets = [joins.get(after[n][0], after[n][0]) if after[n] else end]
            bindings = [{"bindingId": "binding-" + str(i + 1), "targetId": t, "useAs": "structured-input"} for i, t in enumerate(targets)]
            q = {"questionId": "question-" + n, "prompt": s["ask"], "answerMode": "choice" if s.get("choices") else "free-form", "required": True, "bindings": bindings}
            if s.get("choices"):
                q["choices"] = s["choices"]
            sd["gates"].append({"gateId": n, "allowedControlActions": ["RESUME", "REWORK", "STOP"], "injectionTargets": targets, "questions": [q]})
            node(n, "gate", s["title"], gateRef=n)
        else:
            tid = "tool-" + n
            sd["tools"].append({"toolId": tid, "version": "1", "effect": "workspace-write", "command": s["run"]})
            node(n, "deterministic-check", s["title"], toolRef=tid, **({"budget": {"timeoutSeconds": s["minutes"] * 60}} if "minutes" in s else {}))
        parents = before[n]
        if len(parents) > 1:
            join = joins[n]
            node(join, "fan-in", "Wait, then: " + s["title"])
            for p in parents:
                edge(p, join)
            edge(join, n)
        elif parents:
            edge(parents[0], n)
        else:
            edge(start, n)
        if n in loops:
            stop, loop = until(s), loops[n]
            node(loop, "loop", "Repeat until " + condition_text(stop), gateRef=loop, loop={"maxIterations": s["back"].get("atMost", 3) + 1, "stopCondition": stop})
            sd["gates"].append({"gateId": loop, "allowedControlActions": ["RESUME", "REWORK", "STOP"], "injectionTargets": s["back"]["to"]})
            sd["edges"].append({"edgeId": "edge-%d" % (len(sd["edges"]) + 1), "from": n, "to": loop, "type": "control"})
            for t in s["back"]["to"]:
                edge(n, t, "loop-back", condition="not yet: " + condition_text(stop))
    node(end, "terminal", "Plan complete")
    for n in by_name:
        if not after[n]:
            edge(n, end)
    return sd, prompts, problems


def generated(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return isinstance(data, dict) and data.get("source", {}).get("identity") == MARK and not path.is_symlink()
    except (OSError, ValueError, AttributeError, UnicodeError):
        return False


def project_of(path):
    """The project of a plan in PROJECT/.hoghm/plans/NAME, or None."""
    return next((p.parent for p in Path(path).resolve().parents if p.name == ".hoghm"), None)


def make(path, checker):
    path = Path(path).resolve()
    try:
        short = library.with_cards(json.loads(path.read_text(encoding="utf-8")), project_of(path))
    except (OSError, ValueError, UnicodeError) as e:
        raise BadPlan("The short plan can't be read: %s" % e)
    except library.BadCard as e:
        raise BadPlan("The short plan needs corrections:\n- %s" % e)
    errors = validate(short)
    if errors:
        raise BadPlan("The short plan needs corrections:\n- " + "\n- ".join(errors))
    sd, prompts, errors = build(short)
    if errors:
        raise BadPlan("The short plan needs corrections:\n- " + "\n- ".join(errors))
    folder, target = path.parent, path.parent / "plan.scenario.json"
    if target.is_symlink() or (target.exists() and not generated(target)):
        raise BadPlan("The existing %s was not made by Hoghm; it stays unchanged." % target)
    prompt_dir = folder / "prompts"
    if prompt_dir.exists() and (not prompt_dir.is_dir() or prompt_dir.resolve().parent != folder):
        raise BadPlan("The prompts folder must be inside the short plan folder.")
    for n in prompts:
        dest = prompt_dir / (n + ".md")
        if os.path.lexists(dest) and (not dest.is_file() or dest.is_symlink() or not dest.read_text(encoding="utf-8").startswith(PROMPT_MARK)):
            raise BadPlan("The existing %s was not made by Hoghm; it stays unchanged." % dest)
    with tempfile.TemporaryDirectory(prefix="hoghm-make-") as tmp:
        stage = Path(tmp)
        (stage / "prompts").mkdir()
        for n, content in prompts.items():
            (stage / "prompts" / (n + ".md")).write_text(content, encoding="utf-8", newline="\n")
        errors, warnings = checker(sd, stage)
        if errors:
            raise BadPlan("The generated plan is refused:\n- " + "\n- ".join(errors))
        warnings = [*warnings, *library.unused_checks(short, project_of(path))]
    prompt_dir.mkdir(exist_ok=True)
    for n, content in prompts.items():
        (prompt_dir / (n + ".md")).write_text(content, encoding="utf-8", newline="\n")
    target.write_text(json.dumps(sd, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return target, short["steps"], warnings
