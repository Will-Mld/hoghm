"""What stands beside a question to the user: who asks, why, what it is about, and what each answer does. And the plan before the start: its steps, what it costs, what is different from the one before.
It only reads the plan, the state and the files of a run; the controller decides. `item` is always one entry of forMain (idea-plugin/CONTRACT.md, 0.6.0)."""
import re
from pathlib import Path

import hoghm as ho
from hoghm_bus import cut
from hoghm_flow import condition_text, parse_condition

PROGRAMS = {"codex": "Codex", "claude": "Claude", "agy": "Antigravity (Gemini)", "grok": "Grok", "copilot": "Copilot"}
THEN_YOU = "then you decide"


def names(titles):
    """'A', 'B' and 'C'"""
    titles = ["'%s'" % t for t in titles]
    return " and ".join([", ".join(titles[:-1]), titles[-1]] if len(titles) > 1 else titles)


def shown(plan):
    """The steps that people see: work and decisions. The others only connect them."""
    return [n for n in plan.order if plan.nodes[n]["kind"] in ho.WORK | {"gate"}]


def nearest(plan, n, links, kinds):
    """The first steps of these kinds from here, through all others, in the order of the plan."""
    found, todo, seen = set(), list(links[n]), set()
    while todo:
        x = todo.pop()
        if x in seen:
            continue
        seen.add(x)
        if plan.nodes[x]["kind"] in kinds:
            found.add(x)
        else:
            todo += links[x]
    return [x for x in plan.order if x in found]


def titles(plan, steps):
    return [plan.nodes[n]["title"] for n in steps]


def starting(plan, steps):
    return "%s start%s." % (names(titles(plan, steps)), "s" * (len(steps) == 1)) if steps else "The run is done then."


# ---------------------------------------------------------------- the plan before the start
def task_of(plan, n, folder):
    """What a step does, in the words of the plan: the task of its agent, the question, or the command."""
    d = plan.nodes[n]
    if d["kind"] == "agent":
        return ho.without_mark((Path(folder) / d["promptTemplate"]).read_text(encoding="utf-8")).strip()
    if d["kind"] == "gate":
        return "\n".join(q["prompt"] + (" [%s]" % ", ".join(q["choices"]) if q.get("choices") else "") for q in plan.gates[d["gateRef"]].get("questions") or []) or d["title"]
    return ho.af.typed([x.replace("{python}", "python").replace("{hoghm}", "Hoghm") for x in plan.tools[d["toolRef"]]["command"]])


def loops(plan):
    """[(loop, the working steps right before it)]: people see a loop as a part of the step that checks."""
    return [(n, nearest(plan, n, plan.before, ho.WORK)) for n in plan.order if plan.back[n]]


def again_until(plan, loop):
    """What repeats, in one sentence."""
    until = " and ".join("%s %s %s" % (names([plan.nodes[ref]["title"]]), "doesn't say" if no else "says", " or ".join(words)) for ref, no, words in parse_condition(plan.nodes[loop]["loop"]["stopCondition"]))
    return "Goes back to %s until %s, at most %d time%s%s." % (names(titles(plan, plan.back[loop])), until, plan.at_most(loop), "s" * (plan.at_most(loop) > 1), "; " + THEN_YOU if plan.nodes[loop].get("gateRef") else "")


def by(plan, n, test_agents=False):
    kind = plan.nodes[n]["kind"]
    return "you decide" if kind == "gate" else "a command" if kind != "agent" else "test agent" if test_agents else ho.who_does(plan, n)


def steps_of(plan, folder, test_agents=False):
    """[{step, title, kind, by, task, after, onlyIf, back}] of all steps that people see."""
    out = {}
    for n in shown(plan):
        d = plan.nodes[n]
        ifs = [condition_text(x) for x in [d.get("condition"), *(plan.only_if.get((b, n)) for b in plan.before[n])] if x]
        out[n] = {"step": n, "title": d["title"], "kind": d["kind"], "by": by(plan, n, test_agents), "task": task_of(plan, n, folder),
                  "after": nearest(plan, n, plan.before, ho.WORK | {"gate"}), "onlyIf": " and ".join(ifs) or None, "back": None}
    for loop, checks in loops(plan):
        out[checks[-1]]["back"] = again_until(plan, loop)
    return list(out.values())


def costs(plan, test_agents=False):
    """Whose accounts work, in one sentence."""
    agents = [plan.agent(n) for n in plan.order if plan.nodes[n]["kind"] == "agent"]
    real = [a for a in agents if not a[0].startswith("fake")]
    if not agents:
        return "No agent works in this plan, so no account is used."
    if test_agents or not real:
        return "No account is used: test agents play the work."
    who = ["%s (%s) in %d step%s" % (PROGRAMS.get(a[0], a[0]), " ".join(x for x in a[1:] if x) or "its usual model", real.count(a), "s" * (real.count(a) > 1)) for a in dict.fromkeys(real)]
    return "Your accounts are used: %s.%s" % (", ".join(who), " Steps that repeat use them again." if any(plan.back.values()) else "")


def facts(plan, folder):
    """Everything that a change could touch, with words for people: {None: the plan itself, step: what makes it what it is}."""
    policies = plan.sd.get("policies") or {}
    out = {None: {"title": plan.sd["title"], "steps at the same time": plan.max_parallel, "messages between agents in a step": plan.max_messages, "supervisor": plan.supervisor, "tool servers": policies.get("mcp") or None}}
    for s in steps_of(plan, folder):
        n, d = s["step"], plan.nodes[s["step"]]
        what = {"agent": "task", "gate": "question"}.get(d["kind"], "command")
        x = {"title": s["title"], "who does it": s["by"], what: s["task"], "after": s["after"] or "the start", "only if": s["onlyIf"], "goes back": None,
             "minutes": plan.budget(n, "timeoutSeconds", 0) / 60 or None, "new tries after a failure": plan.budget(n, "retries", 0) or None, "words at the end": plan.outcomes(n) if d["kind"] != "gate" else None}
        if d["kind"] == "agent":
            x.update({"result files": [plan.artifacts[o]["path"] for o in d["outputs"]], "reads": [i["sourceRef"] for i in d.get("inputs") or []], "session": "same" if (plan.session(n) or "").startswith("step:") else (plan.session(n) or "name:new")[5:],
                      "works in": {"air": "Air", "direct": "the background"}[plan.location(n)], "skills": plan.given(n, "skills"), "instructions": plan.given(n, "instructions"), "tools": plan.servers(n)})
        elif d["kind"] == "gate":
            x.update({"why it asks": plan.asks(d["gateRef"]).get("why"), "list to tick": plan.asks(d["gateRef"]).get("pick")})
        out[n] = x
    for loop, checks in loops(plan):
        out[checks[-1]]["goes back"] = "to %s until %s, at most %d" % (", ".join(plan.back[loop]), condition_text(plan.nodes[loop]["loop"]["stopCondition"]), plan.at_most(loop))
    return out


def changes(old, new):
    """What is different between two plans, one sentence each. old and new: what facts() says."""
    def show(v):
        v = "nothing" if v in (None, []) else "%g" % v if isinstance(v, float) else ", ".join(map(str, v)) if isinstance(v, list) else str(v)
        return v if len(v) <= 60 and "\n" not in v else None

    def fields(a, b):
        out = []
        for k in [*a, *(k for k in b if k not in a)]:
            if a.get(k) != b.get(k):
                both = show(a.get(k)), show(b.get(k))
                out.append("%s: %s -> %s" % (k, *both) if all(both) and k not in ("task", "tool servers") else "another %s" % k if k in ("task", "question", "command", "title") else "%s: different" % k)
        return "; ".join(out)
    lines = ["The plan: %s" % fields(old[None], new[None])] if old[None] != new[None] else []
    lines += ["New step '%s' (%s)" % (x["title"], x["who does it"]) for n, x in new.items() if n not in old]
    lines += ["Step '%s' is gone" % x["title"] for n, x in old.items() if n not in new]
    return lines + ["'%s': %s" % (x["title"], fields(old[n], x)) for n, x in new.items() if n and n in old and old[n] != x]


def offer(plan, st, folder):
    """A plan that waits for the user's OK. Nothing has started."""
    return {"steps": steps_of(plan, folder, st["testAgents"]), "decides": titles(plan, [n for n in shown(plan) if plan.nodes[n]["kind"] == "gate"]), "costs": costs(plan, st["testAgents"]), "changed": st.get("changed") or [],
            "asker": {"title": "Hoghm", "place": None},
            "effects": [{"answer": "Start", "text": starting(plan, nearest(plan, None, {**plan.after, None: [n for n in plan.order if not plan.before[n]]}, ho.WORK | {"gate"}))},
                        {"answer": "Discard", "text": "The plan is put away. Nothing has worked."},
                        {"answer": "Change it with Main", "text": "You say what should be different; then the new plan waits here in place of this one."}]}


def offer_lines(item):
    """The same for a terminal and for a chat."""
    out = ["- %s: %s (%s), after: %s%s%s" % (s["step"], s["title"], s["by"], ", ".join(s["after"]) or "start", ", only if " + s["onlyIf"] if s["onlyIf"] else "", ". " + s["back"] if s["back"] else "") for s in item["steps"]]
    out += ["The user decides: %s." % ", ".join(item["decides"])] if item["decides"] else []
    return out + [item["costs"]] + (["Different from the plan before:"] + ["- " + x for x in item["changed"]] if item["changed"] else [])


# ---------------------------------------------------------------- what a question is about
PART = 4000  # characters of a file that stand beside a question


def content(path, title, end=False):
    """One file beside a question, its markdown as it is. end: the last part counts, as in the output of a command."""
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - 4 * PART) if end else 0)
        raw = f.read(4 * PART)
    text = "(This is no text file.)" if b"\0" in raw else raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n")  # agents on Windows write CRLF
    return {"title": title, "text": text[-PART:] if end else text[:PART], "path": str(path), "more": size > len(raw) or len(text) > PART}


def results_of(plan, st, run_dir, n):
    """The files in which a step has put its result; of a command, what it has printed."""
    if plan.nodes[n]["kind"] == "agent":
        files = [Path(run_dir) / "out" / plan.artifacts[o]["path"] for o in plan.nodes[n]["outputs"]]
    else:
        files = [Path(run_dir) / "logs" / ("%s-%d.out.txt" % (n, st["nodes"][n]["attempt"]))]
    return [f for f in files if st["nodes"][n]["state"] != "SKIPPED" and f.is_file()]


def background(plan, st, run_dir, node, first=()):
    """What a decision is about: the results of the working steps right before it."""
    steps, out = list(dict.fromkeys([*first, *nearest(plan, node, plan.before, ho.WORK)])), []
    for n in steps:
        files = results_of(plan, st, run_dir, n)
        for f in files:
            try:
                out.append(content(f, plan.nodes[n]["title"] + (": " + f.name if len(files) > 1 else ""), plan.nodes[n]["kind"] != "agent"))
            except OSError:
                pass  # just being replaced
    return out[:8]


ITEM = re.compile(r" {0,3}(#{1,6} +)?(?:[-*] +)?(?:\*\*|__)?(\d{1,3})[.)](?:\*\*|__)?[ \t]+(\S.*)")


def findings(text):
    """{number: words} of the one numbered list in a text, or {}: there is none, or it isn't clear which one is meant."""
    found, level, fence, gap = [], 0, False, False
    for line in text.splitlines():
        m = None if fence else ITEM.fullmatch(line)
        fence ^= line.lstrip().startswith("```")
        if m:
            found.append((int(m[2]), [m[3]]))
            level = len((m[1] or "").strip())
        elif found and level is not None:  # what belongs to a point: under a heading all up to the next one, else indented lines and those that follow without a gap
            head = not fence and re.match(r"(#{1,6}) ", line)
            if (head and len(head[1]) <= (level or 6)) or not level and gap and not fence and line.strip() and not line[0].isspace():
                level = None
            else:
                found[-1][1].append(line)
        gap = not line.strip()
    return {n: "\n".join(lines).strip() for n, lines in found} if [n for n, _ in found] == list(range(1, len(found) + 1)) else {}


def list_of(plan, st, run_dir, gid):
    """(question, title of the list, {number: words}) when the answer to a decision can be ticked in a list, else None. The plan says it with 'pick'; without it only a question for "which", after one file with one list, is clear."""
    questions, pick = plan.gates[gid].get("questions") or [], plan.asks(gid).get("pick")
    if len(questions) != 1 or questions[0]["answerMode"] != "free-form" or not (pick or re.search(r"\b(which|choose|select|pick)\b", questions[0]["prompt"], re.I)):
        return None
    steps = [pick] if pick else nearest(plan, ho.gate_node(plan, gid), plan.before, ho.WORK)
    files = [(n, f) for n in steps if plan.nodes[n]["kind"] == "agent" for f in results_of(plan, st, run_dir, n)]
    for n, f in files if pick or len(files) == 1 else []:
        try:
            found = findings(f.read_text(encoding="utf-8-sig", errors="replace")) if f.stat().st_size < 400_000 else {}
        except OSError:
            continue
        if found:
            return questions[0]["questionId"], plan.nodes[n]["title"], found
    return None


TICKED = re.compile(r"(?is)\s*(all|none|\d{1,3}(?:(?:\s*(?:,|;|&|\band\b)\s*|\s+)\d{1,3})*)\s*[.!]?\s*(?:[:\n].*)?")


def with_words(plan, st, run_dir, gid, answers):
    """Numbers in an answer become the words of the findings: who works next must not have to look them up, and the list may be another one later."""
    found = list_of(plan, st, run_dir, gid)
    m = found and TICKED.fullmatch(answers.get(found[0]) or "")
    if not m:
        return answers
    question, title, points = found
    word = m[1].lower()
    ticked = list(points) if word == "all" else [] if word == "none" else list(dict.fromkeys(int(x) for x in re.findall(r"\d+", word)))
    wrong = [n for n in ticked if n not in points]
    if wrong and not plan.asks(gid).get("pick"):
        return answers  # perhaps the numbers mean something else
    if wrong:
        raise ho.Problem("there is no number %d in the list '%s', it goes from 1 to %d" % (wrong[0], title, len(points)))
    meant = "nothing from the list '%s'" % title if not ticked else "%s of the list '%s':\n%s" % (
        "all points" if len(ticked) == len(points) else "only this point" if len(ticked) == 1 else "only these points", title, "\n".join("> %d. %s" % (n, cut(points[n], 3000).replace("\n", "\n> ")) for n in ticked))
    return dict(answers, **{question: "%s\nThat means %s" % (answers[question].strip(), meant)})


# ---------------------------------------------------------------- who asks, and what each answer does
def asker(plan, n):
    """A loop asks in the name of the step that checks."""
    steps = shown(plan)
    n = n if n in steps else (nearest(plan, n, plan.before, ho.WORK | {"gate"}) or [None])[-1]
    return {"title": plan.nodes[n]["title"], "place": "step %d of %d" % (steps.index(n) + 1, len(steps))} if n else {"title": "Hoghm", "place": None}


def after_choice(plan, st, node, choice):
    """(what starts, what is left out) when a decision ends with this choice. A condition about a step that isn't done yet may hold."""
    goes, later = {node: True}, plan.downstream(node)

    def may(text):
        for ref, no, words in parse_condition(text) if text else ():
            x = st["nodes"][ref]
            said = choice if ref == node else x.get("outcome")
            if (ref == node or x["state"] in ho.PASSED and ref not in later) and (said is None or (said in words) == no):
                return False
        return True
    for n in plan.order:
        if n in later:
            goes[n] = may(plan.nodes[n].get("condition")) and any(goes.get(b, st["nodes"][b]["state"] != "SKIPPED") and may(plan.only_if.get((b, n))) for b in plan.before[n])
    kinds = ho.WORK | {"gate"}
    first = nearest(plan, node, {n: [m for m in to if goes.get(m, True)] for n, to in plan.after.items()}, kinds)
    return first, [n for n in nearest(plan, node, plan.after, kinds) if not goes[n]]


def again(plan, steps, words="with your words"):
    """What happens when work goes back."""
    return "%s work%s again %s, and then everything after %s." % (names(titles(plan, steps)), "s" * (len(steps) == 1), words, "it" if len(steps) == 1 else "them")


END = "The run ends for good. What is done stays, nothing more starts."


def effects_of_gate(plan, st, node, actions):
    d, out = plan.nodes[node], []
    choices = plan.outcomes(node) if d["kind"] == "gate" else None
    for c in choices or []:
        first, left = after_choice(plan, st, node, c)
        out.append({"answer": c, "text": starting(plan, first) + (" Left out: %s." % names(titles(plan, left)) if left else "")})
    if "RESUME" in actions:
        text = "The run goes on with your choice." if choices else starting(plan, after_choice(plan, st, node, None)[0])
        out.append({"answer": "RESUME", "text": "The work is accepted as it is. " + text if d["kind"] == "loop" else text})
    if "REWORK" in actions and ho.default_redo(plan, node):
        redo = [n for n in plan.order if n in ho.default_redo(plan, node)]
        out.append({"answer": "REWORK", "text": again(plan, redo) + (" At most %d more time%s, then you are asked again." % (plan.at_most(node), "s" * (plan.at_most(node) > 1)) if d["kind"] == "loop" else "")})
    return out + [{"answer": "STOP", "text": END}] * ("STOP" in actions)


def effects_of_failure(plan, n):
    agents = ho.again_agents(plan, n)
    return [{"answer": "RETRY", "text": "Only this step works once more, unchanged."}] + [{"answer": "AGAIN", "text": again(plan, agents)}] * bool(agents) + [
        {"answer": "BY-HAND", "text": "You have put the result file in its place, and the run goes on with it."}] * (plan.nodes[n]["kind"] == "agent") + [{"answer": "STOP", "text": END}]


def beside(plan, st, run_dir, item):
    """Puts into an entry of forMain what the user needs to decide: asker, why, effects, background, and for a list that can be ticked the items."""
    if "gate" in item:
        node, asks = ho.gate_node(plan, item["gate"]), plan.asks(item["gate"])
        checks = plan.checks(node) if plan.back[node] else [asks["pick"]] if asks.get("pick") else []
        said = " and ".join("'%s' says %s" % (plan.nodes[c]["title"], st["nodes"][c]["outcome"] or "nothing") for c in checks)
        why = "%s, after %d more round%s. More rounds need your word." % (said, st["nodes"][node]["rounds"], "s" * (st["nodes"][node]["rounds"] != 1)) if plan.back[node] else asks.get("why")
        item.update(asker=asker(plan, node), why=why, effects=effects_of_gate(plan, st, node, item["actions"]), background=background(plan, st, run_dir, node, checks))
        found = list_of(plan, st, run_dir, item["gate"])
        for q in item["questions"] if found else []:
            q["items"] = [{"id": str(n), "text": words} for n, words in found[2].items()]
    elif "failed" in item:
        n = item["failed"]
        item.update(asker=asker(plan, n), why="The step has failed, and what comes after it can't start.", effects=effects_of_failure(plan, n),
                    background=[content(f, "What the command has printed", True) for f in results_of(plan, st, run_dir, n)] if plan.nodes[n]["kind"] != "agent" else [])
    elif item.get("clash") is not None:
        item.update(asker={"title": "Hoghm", "place": None}, why="Two steps worked at the same time, and the change of one is not there any more. Nothing new starts until you decide.",
                    effects=[{"answer": c["words"], "text": "The file stays as it is, and the run goes on." if c["words"] == "CONTINUE" else again(plan, [c["words"].split()[1]], "and puts its change in again")} for c in item["choices"]],
                    background=[content(f["path"], "What is missing") for f in item["files"] if Path(f["path"]).is_file()])
    else:
        n, m = item["step"], st["messages"][item.get("question") or item["proposal"]]
        known = n in plan.nodes
        goes_on = "Your words go to this agent%s." % (", and it goes on" if item["blocking"] else "; it works on meanwhile")
        item.update(asker=asker(plan, n) if known else {"title": n, "place": None}, why=m.get("why"), background=background(plan, st, run_dir, n) if known and "question" in item else [],
                    effects=[{"answer": a["answer"], "text": a["then"]} for a in m.get("answers") or []] or [{"answer": "", "text": goes_on if "question" in item else "The agent gets your words. The plan of this run stays as it is."}])
        if m.get("answers"):
            item["choices"] = [{"label": a["answer"], "words": a["answer"]} for a in m["answers"]]


def beside_lines(item, part=1500, words=()):
    """The same for a chat and for a terminal. words: what the answers are called there. part: so much of each file; 0: only its path."""
    words, out = dict(words), []
    if item.get("asker", {}).get("place"):
        out.append("Asked in: '%s', %s." % (item["asker"]["title"], item["asker"]["place"]))
    if item.get("why"):
        out.append("Why: %s" % item["why"])
    for b in item.get("background") or []:
        out.append("What it is about: %s, %s%s" % (b["title"], b["path"], ":\n" + "\n".join("> " + x for x in cut(b["text"], part).splitlines()) + ("\n(The file has more.)" if b["more"] or len(b["text"]) > part else "") if part else ""))
    for q in item.get("questions") or []:
        if q.get("items"):
            out.append("The answer can be numbers of this list, such as \"1, 3\", or \"all\", or \"none\":\n" + "\n".join("%s. %s" % (x["id"], cut(" ".join(x["text"].split()), 300)) for x in q["items"]))
    found = [(words.get(e["answer"], e["answer"]) or "Any answer", e["text"]) for e in item.get("effects") or []]
    return out + (["What each answer does:"] + ["- %s: %s" % x for x in found] if found else [])
