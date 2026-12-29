"""The Library: what Main reads before it plans, and the parts that a plan can name (agents, tool servers, skills, examples).
Its places, the nearest first: PROJECT/.hoghm/library, the one in the Hoghm home, those of further homes, what lies in library beside the program (it need not be there), and Hoghm's own pages in guide."""
import json, os, re, threading, time
from pathlib import Path

import agent_flow as af
import hoghm_bus as bus
import hoghm_home
import hoghm_package as package
import hoghm_parts as parts
import hoghm_places as places
import hoghm_projects as projects

INSTRUCTION_FILES = ("AGENTS.md", "AGENT.md", "CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md")


class BadCard(Exception):
    pass


def card(kind, name, project=None):
    """The card of an agent or of a tool server, or None. kind: agents, servers or checks."""
    if not re.fullmatch(r"[A-Za-z][\w.\-]*", str(name)):
        return None
    for home in parts.homes(project):
        f = home / kind / (name + ".json")
        if f.is_file():
            try:
                x = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError, UnicodeError) as e:
                raise BadCard("The card %s can't be read: %s" % (f, e))
            if not isinstance(x, dict) or not isinstance(x.get({"agents": "agent", "checks": "finds"}.get(kind, "server"), {}), dict):
                raise BadCard("The card %s is not usable." % f)
            return x
    return None


def names(kind, project=None):
    """All names of a kind, with the place of the one that counts. An example is a workspace (hoghm_work.py), or only a short.json as up to version 0.5."""
    found = {}
    for home in parts.homes(project):
        for f in sorted((home / kind).glob("*.json")) if kind in ("agents", "servers", "packages", "checks") else sorted((home / kind).glob("*/SKILL.md")) if kind == "skills" else \
                [d / x for d in sorted((home / kind).glob("*")) for x in ("workspace.json", "short.json") if (d / x).is_file()] if kind == "examples" else sorted((home / kind).glob("*.md")):
            found.setdefault(f.stem if kind in ("agents", "servers", "pages", "rules", "packages", "checks") else f.parent.name, f)
    return found


def with_checks(short, project):
    """A step that names a check of the Library becomes a command, and the plan remembers the check with the steps that it is about. Returns what is wrong."""
    if "checks" in short:
        return ["Unknown plan field 'checks'. A check is a step: \"check\": NAME, \"of\": [tasks]."]
    steps, wrong = [s for s in short["steps"] if isinstance(s, dict)] if isinstance(short.get("steps"), list) else [], []
    for s in steps:
        if "check" not in s:
            wrong += ["Step '%s': only a check can have '%s'." % (s.get("step"), k) for k in ("of", "watch") if k in s]
            continue
        n, label = s.get("step"), "Step '%s'" % s.get("step")
        x, of, seen = card("checks", s["check"], project), s.get("of"), s.get("watch", [])
        if not x:
            wrong.append("%s: the Library has no check '%s'. It has: %s." % (label, s["check"], ", ".join(names("checks", project)) or "none"))
        elif places.bad_card(x):
            wrong.append("The check '%s' of the Library is not usable: %s." % (s["check"], places.bad_card(x)))
        elif not isinstance(of, list) or not of or not all(any(t.get("step") == o and "task" in t for t in steps) for o in of):
            wrong.append("%s: 'of' must name the tasks whose changes are checked." % label)
        elif any(k in s for k in ("task", "ask", "run")):
            wrong.append("%s: give exactly one of task, ask, run or check." % label)
        elif not isinstance(seen, list) or not all(isinstance(v, str) and v for v in seen):
            wrong.append("%s: 'watch' must be the command that runs the tests." % label)
        else:
            short.setdefault("checks", {})[n] = {"name": s["check"], "card": x, "of": of}
            s["run"] = ["{python}", "{hoghm}/hoghm_places.py", "check", "--out", "{out}", "--step", n] + (["--", *seen] if seen else [])
            for k in ("check", "of", "watch"):
                s.pop(k, None)
    named = {x["name"] for x in short.get("checks", {}).values()}
    for n in names("checks", project):
        if (card("checks", n, project) or {}).get("always") and n not in named and any("task" in s for s in steps):
            wrong.append("This project always wants the check '%s'. Add a step: {\"step\": ..., \"title\": ..., \"after\": [...], \"check\": \"%s\", \"of\": [the tasks that change files]}." % (n, n))
    return wrong


def unused_checks(short, project):
    """Notes for the maker of a plan: checks of the Library that fit the files of this project, but aren't in the plan."""
    if not project or not any("task" in s for s in short["steps"]):
        return []
    out, named = [], {x["name"] for x in short.get("checks", {}).values()}
    for n in names("checks", project):
        x = card("checks", n, project) or {}
        try:
            fits = n not in named and not places.bad_card(x) and places.any_source(project, x.get("files") or [])
        except OSError:
            fits = False
        if fits:
            out.append("The Library has the check '%s', and this plan doesn't use it. %s Add it (page 'checks'), or tell the user why it isn't needed." % (n, x.get("when", "")))
    return out


def with_cards(short, project=None):
    """The short plan with everything filled in that it only names: agents by their card, and tool servers of the Library."""
    if not isinstance(short, dict):
        return short
    short = json.loads(json.dumps(short))
    wrong = with_checks(short, project)
    agents = short.get("agents") if isinstance(short.get("agents"), dict) else {}
    for key, cfg in agents.items():
        if not isinstance(cfg, dict) or "card" not in cfg:
            continue
        x = card("agents", cfg["card"], project)
        if not x or not x.get("agent"):
            wrong.append("Agent '%s': the Library has no agent card '%s'. It has: %s." % (key, cfg["card"], ", ".join(names("agents", project)) or "none"))
            continue
        mine = {k: v for k, v in cfg.items() if k != "card"}
        full = dict(x["agent"], **{k: v for k, v in x.items() if k in parts.KINDS + ("mcp", "session")})
        if mine.get("agent", full["agent"]) != full["agent"]:  # another program: the model and effort of the card mean nothing for it
            full = {k: v for k, v in full.items() if k not in ("model", "effort", "where")}
        for k in parts.KINDS + ("mcp",):
            if isinstance(mine.get(k), list):
                mine[k] = list(dict.fromkeys([*full.get(k, []), *mine[k]]))
        agents[key] = dict(full, **mine, card=cfg["card"])
    used = [x.get("mcp") for x in [*agents.values(), *(short["steps"] if isinstance(short.get("steps"), list) else [])] if isinstance(x, dict)]
    known = short.get("mcp", {})
    for name in dict.fromkeys(n for v in used if isinstance(v, list) for n in v if isinstance(n, str)):
        if isinstance(known, dict) and name not in known:
            x = card("servers", name, project)
            if x and x.get("server"):
                short.setdefault("mcp", known)[name] = x["server"]
            elif x:
                wrong.append("The tool server '%s' is not set up on this PC. %s" % (name, x.get("setup", "")))
    if wrong:
        raise BadCard("\n- ".join(wrong))
    return short


# ---------------------------------------------------------------- what Main can read
def about(kind, path):
    """One line about an entry."""
    if kind == "packages":
        return package.one_line(path)
    if kind in ("agents", "servers", "checks"):
        x = json.loads(path.read_text(encoding="utf-8"))
        return x.get("about", "") + ("" if kind != "servers" or x.get("server") else " NOT SET UP on this PC yet.")
    if kind == "skills":
        return parts.about(path.parent)
    if kind == "examples" and path.name == "workspace.json":
        return json.loads(path.read_text(encoding="utf-8"))["about"]
    lines = (path.with_name("ABOUT.md") if kind == "examples" else path).read_text(encoding="utf-8").splitlines()
    return next((x.lstrip("# ") for x in lines if x.strip()), "")


def about_it(kind, path):
    """The same, also for an entry that somebody has written wrongly: one of them must not hide the others."""
    try:
        return about(kind, path)
    except (OSError, ValueError, AttributeError, TypeError, KeyError) as e:
        return "CAN'T BE READ: %s" % (e if isinstance(e, (OSError, ValueError)) else "not in the right form")


def contents(project=None):
    return {kind: [{"name": n, "about": about_it(kind, f), "path": str(f if kind != "examples" else f.parent)} for n, f in names(kind, project).items()]
            for kind in ("pages", "rules", "checks", "examples", "agents", "servers", "skills", "packages")}


def shelf(project=None):
    """The same for the panel: with the file to open, where it comes from, and for agents what they are."""
    import hoghm_helpers as helpers
    import hoghm_work
    here, out = {"project": Path(project).resolve() / ".hoghm" / "library" if project else None, "home": hoghm_home.home() / "library", **{str(h): h / "library" for h in hoghm_home.also()}}, {}
    for kind, found in contents(project).items():
        out[kind] = []
        for x in found:
            f = names(kind, project)[x["name"]]
            x = dict(x, file=str(f.with_name("ABOUT.md") if kind == "examples" and f.with_name("ABOUT.md").is_file() else f), source=next((k for k, d in here.items() if d and f.is_relative_to(d)), "hoghm"))
            if kind == "examples":  # workspace: what 'workspace open' takes
                x.update({k: v for k, v in hoghm_work.card(f.parent).items() if k in ("title", "needs")}, workspace=x["name"])
            if kind == "agents":
                try:
                    c = card("agents", x["name"], project) or {}
                except BadCard:
                    c = {}
                rules = f.with_suffix(".md")
                a = c.get("agent") or {}
                x.update(onCall=bool(c.get("onCall")), agent=" ".join(str(a[k]) for k in ("agent", "model", "effort") if a.get(k)), session=c.get("session"), rules=str(rules) if rules.is_file() else None)
            out[kind].append(x)
    out["projects"] = [{k: x.get(k) for k in ("name", "title", "about", "needs")} for x in projects.known()]
    states = helpers.states(project) if project else {}
    for x in out["agents"]:
        x["state"] = states.get(x["name"], "asleep") if x["onCall"] else None
    return out


def page(name, project=None):
    """The text of an entry, or None."""
    for kind in ("pages", "rules", "checks", "examples", "agents", "servers", "skills", "packages"):
        f = names(kind, project).get(name)
        if not f:
            continue
        if kind == "packages":
            return package.library_view(f)
        if kind == "examples":
            f, about_it = f.with_name("plan") / "short.json" if f.name == "workspace.json" else f, f.with_name("ABOUT.md")
            text = f.read_text(encoding="utf-8").rstrip("\n")
            return (about_it.read_text(encoding="utf-8") + "\n" if about_it.is_file() else "") + "To use it: `{{hoghm}} workspace open %s --project {{project}}` makes a copy in the project, with its wish, its plan and its files.\nThe plan is in %s%s" % (
                name, f, ":\n```json\n%s\n```\n" % text if len(text) < 9000 else " (%d lines; read the steps that you need).\n" % (text.count("\n") + 1))
        text = f.read_text(encoding="utf-8")
        if kind == "agents" and f.with_suffix(".md").is_file():
            text += "\n" + f.with_suffix(".md").read_text(encoding="utf-8")
        return text
    return None


# ---------------------------------------------------------------- what there is now
def try_agent(kind, project, seconds=60):
    """Start the agent program and open a session, without a word to the model. Returns (what it offers, problem)."""
    command, until, stop = bus.agent_command(kind), time.time() + seconds, threading.Event()
    if kind == "agy":
        bus.agy_apart()
    acp = af.Acp(command, dict(os.environ, NO_BROWSER="1"), str(project), lambda p: {"outcome": "cancelled"}, lambda m: None)
    try:
        can = acp.request("initialize", {"protocolVersion": 1, "clientCapabilities": {}, "clientInfo": {"name": "hoghm", "version": "1"}}, until, stop).get("agentCapabilities") or {}
        new = acp.request("session/new", {"cwd": str(project), "mcpServers": []}, until, stop)
        offers = {o.get("id"): [x.get("value") for x in o.get("options") or [] if isinstance(x, dict)] for o in new.get("configOptions") or [] if isinstance(o, dict)}
        return {"keepsSession": (can.get("sessionCapabilities") or {}).get("resume") is not None or bool(can.get("loadSession")), "models": offers.get("model") or []}, None
    except (af.AgentError, TimeoutError) as e:
        return None, "not signed in" if "authentication required" in str(e).lower() else "no answer in %d s" % seconds if isinstance(e, TimeoutError) else str(e)[:300]
    finally:
        acp.kill()


def facts(project, really=False):
    """What can be used here. really: also start each agent and each server once."""
    project = Path(project).resolve()
    out = {"agents": [], "servers": [], "skills": [], "instructions": [x for x in INSTRUCTION_FILES if (project / x).is_file()], "cards": contents(project)["agents"]}
    for kind in bus.REAL:
        x = {"name": kind, "installed": bool(bus.agent_command(kind))}
        if really and kind == "claude":
            x["problem"] = None if not x["installed"] else "installed; whether it is signed in shows only at its first step"  # its adapter starts Claude with the first words
        elif really and x["installed"]:
            offers, x["problem"] = try_agent(kind, project)
            x.update(offers or {})
        out["agents"].append(x)
    for n in names("servers", project):
        s = card("servers", n, project)
        x = {"name": n, "about": s.get("about", ""), "setUp": bool(s.get("server"))}
        if really and s.get("server"):
            x["tools"], x["problem"] = parts.try_server(parts.server_entry(s["server"], n, project, project / ".hoghm"), str(project))
        out["servers"].append(x)
    seen = set()
    for home in parts.skill_homes(project):
        for f in sorted(home.glob("*/SKILL.md")) if home.is_dir() else []:
            if f.parent.name not in seen:
                seen.add(f.parent.name)
                out["skills"].append({"name": f.parent.name, "about": parts.about(f.parent), "path": str(f.parent)})
    return out


def say_facts(x, really):
    short = lambda t, n=110: t if len(t) <= n else t[:n - 1] + "…"
    lines = ["Agent programs (%s):" % ("each was started once, without a model call; a used-up quota can't be seen" if really else "installed or not; --try also starts them")]
    for a in x["agents"]:
        state = "not here" if not a["installed"] else a["problem"] if a.get("problem") else "works" + ("" if a["keepsSession"] else ", can't go on in an old session") if really else "installed"
        lines.append("  %-8s %s%s" % (a["name"], state, "; models: " + ", ".join(map(str, a["models"][:12])) if a.get("models") else ""))
    lines += ["Agent cards:"] + ["  %-12s %s" % (c["name"], c["about"]) for c in x["cards"]]
    lines.append("Tool servers:")
    for s in x["servers"]:
        state = "NOT SET UP on this PC" if not s["setUp"] else "PROBLEM: " + s["problem"] if s.get("problem") else "%d tools" % len(s["tools"]) if s.get("tools") is not None else "set up"
        lines.append("  %-12s %s. %s" % (s["name"], state, s["about"]))
    lines += ["Instruction files in the project: %s" % (", ".join(x["instructions"]) or "none"), "Skills:"]
    return "\n".join(lines + ["  %-28s %s" % (s["name"], short(s["about"])) for s in x["skills"]] + ([] if x["skills"] else ["  none"]))
