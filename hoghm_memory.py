"""The first memory custodian: decisions (W43, DS21). The user's decisions are events of the runs already; this program copies them, without a model, into
PROJECT/.hoghm/memory/decisions.jsonl. Only this program writes there. An entry is only added: a changed decision is a new entry, a retired one gets a 'retired' line.
Taking in is safe at any time: an entry has the id RUN#EVENT, so the same run twice adds nothing, and a line that a kill left unfinished is dropped by EventLog.open().
Who calls it: `hoghm memory`, and the helpers' program before a custodian is asked. The controller never does, so a run never depends on it.
A second sort of knowledge needs: its own file name, its own 'entries from a run' function, and its own line in KEEPS. Taking in, the lock, the secret check, retiring and the search stay."""
import contextlib, json, os, re, sys, time
from pathlib import Path

import agent_flow as af
import hoghm_parts as parts

STORE = "decisions.jsonl"
KEEPS = {"decisions": STORE}  # the 'keeps' of a card -> its file
SECRET = [re.compile(p, re.I) for p in (
    r"\bsk-[A-Za-z0-9_\-]{16,}", r"\bAKIA[0-9A-Z]{16}\b", r"\b(?:ghp|gho|ghs|glpat)[_-][A-Za-z0-9]{16,}", r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"\bpass(?:word|wd)?\b\s*(?:is|=|:)\s*\S{6,}", r"\b(?:secret|token|key)\b\s*(?:is|=|:)\s*(?=\S*\d)\S{6,}",  # "the key is speed" is none
    r"(?-i:(?<![\w+])(?=[A-Za-z0-9+_]*\d)(?=[A-Za-z0-9+_]*[a-z])(?=[A-Za-z0-9+_]*[A-Z])[A-Za-z0-9+_]{32,})")]  # the last: a long mix of upper, lower and digits; no path, no file name with hyphens


def home(project):
    return Path(project).resolve() / ".hoghm" / "memory"


def looks_secret(*texts):
    return any(p.search(t) for t in texts if isinstance(t, str) for p in SECRET)


def norm(t):
    return " ".join(str(t).split()).casefold()


# ---------------------------------------------------------------- entries from one run
def from_run(events, scenario):
    """The decisions in the events of one run. scenario: its plan or None. Yields entries without 'seq' and 'at'."""
    run, nodes, edges = events[0]["run"], (scenario or {}).get("nodes") or [], (scenario or {}).get("edges") or []
    kind, title = {n["nodeId"]: n.get("kind") for n in nodes}, {n["nodeId"]: n.get("title") for n in nodes}
    plan = {"id": (scenario or {}).get("scenarioId"), "title": (scenario or {}).get("title")}
    gates = {g["gateId"]: g for g in (scenario or {}).get("gates") or []}
    paths, before = {a["artifactId"]: a.get("path") for a in (scenario or {}).get("artifacts") or []}, {}
    for e in edges:
        before.setdefault(e["to"], []).append(e["from"])
    files, said, msgs = {}, {}, {}

    def base(node):
        out, todo, seen = [], list(before.get(node, ())), set()
        while todo:
            n = todo.pop(0)
            if n not in seen:
                seen.add(n)
                if files.get(n):
                    out += ["%s (%s)" % (paths.get(a, a), str(h)[:19]) for a, h in files[n].items()]  # the file's name in the run's out folder and the start of its hash
                else:
                    todo += before.get(n, ())
        return sorted(set(out))

    def entry(ev, what, step, asked, decided, words, key, source, answers=None, asked_by=None):
        secret = looks_secret(words, asked, decided, json.dumps(answers or {}, ensure_ascii=False))
        x = {"id": "%s#%d" % (run, ev["seq"]), "kind": what, "key": key, "asked": asked, "askedBy": asked_by, "decided": decided, "words": words, "answers": answers or None, "by": "user",
             "when": ev["at"], "run": run, "plan": plan, "step": step, "stepTitle": title.get(step), "where": {"run": run, "event": ev["seq"], "type": ev["event"]}, "source": source,
             "messageId": ev.get("messageId"), "base": base(step) if step else [], "secret": secret}
        if secret:  # not kept: the entry only says that there was something
            x.update(asked="(not kept: it looks like a secret)", decided="(not kept: it looks like a secret)", words=None, answers=None)
        return x
    for ev in events:
        k = ev["event"]
        if k == "node-done":
            files[ev["node"]] = ev.get("files") or {}
        if k == "message":
            msgs["m%d" % ev["seq"]] = ev
        if k == "gate-answered":
            g = gates.get(ev["gate"]) or {}
            asked = " / ".join(q.get("prompt") or "" for q in g.get("questions") or []) or ev["gate"]
            yield entry(ev, "loop" if kind.get(ev["node"]) == "loop" else "gate", ev["node"], asked, ev["action"], ev.get("words"), None if ev["action"] == "REWORK" else "gate:%s:%s" % (plan["id"], ev["gate"]),  # another round and then a yes is no change of mind
                        "gate %s" % ev["gate"], ev.get("answers"))
        elif k == "message" and ev.get("from") == "main" and ev["type"] == "ANSWER" and ev.get("replyTo") in msgs:
            q = msgs[ev["replyTo"]]
            yield entry(ev, "answer", q["from"], q["text"], "answered", ev["text"], "answer:%s:%s" % (plan["id"], norm(q["text"])[:300]), "message %s" % ev["replyTo"], asked_by=q["from"])
        elif k in ("plan-approved", "plan-declined"):
            yield entry(ev, "plan", None, "Approve the plan?", "OK" if k == "plan-approved" else "NO", ev.get("words"), "plan:%s" % plan["id"], "plan offer")
        elif k == "node-again":
            yield entry(ev, "again", ev["node"], "The step failed: %s" % (ev.get("failedReason") or "") if not ev.get("clash") else "Another step changed the same file, and the change of this step got lost", "AGAIN", ev.get("words"), None, "command again")
        elif k == "node-done" and ev.get("byHand"):
            yield entry(ev, "by-hand", ev["node"], "The step's result files", "BY HAND", ev["byHand"], None, "command by-hand")
        elif k == "node-failed" and str(ev.get("error")).startswith("ended by the user: "):
            yield entry(ev, "end", ev["node"], "A working step", "ENDED", ev["error"][len("ended by the user: "):], None, "command end")


# ---------------------------------------------------------------- the store
def runs(project):
    return sorted(parts.run_files(project))


def locked(folder):
    """One taking in at a time, also from another process. A lock left by a killed program is taken over by hoghm.take_lock."""
    import hoghm
    d = Path(folder) / "lock"
    d.mkdir(parents=True, exist_ok=True)
    until = time.time() + 30
    while True:
        try:
            f = d / "controller.json"
            hoghm.take_lock(d, "busy", force=f.is_file() and time.time() - f.stat().st_mtime > 60)  # taking in needs seconds: an old lock of the other system (Windows or WSL) is a left-over
            return d
        except (hoghm.Problem, FileNotFoundError):  # the other one has just finished
            if time.time() > until:
                raise
            time.sleep(0.2)


def take_in(project):
    """Copy new decisions of all runs into the store. Returns {added, skipped: {run folder: why}}. Damaged or strange runs are skipped, never fatal."""
    import hoghm
    folder, skipped = home(project), {}
    folder.mkdir(parents=True, exist_ok=True)
    hoghm.keep_out_of_git(folder.parent)
    lock = locked(folder)
    try:
        log = hoghm.EventLog(folder / STORE)
        old = log.open() if log.path.is_file() else []
        have, new = {e["id"] for e in old if e["event"] == "decision"}, []
        for f in runs(project):
            try:
                events = hoghm.EventLog(f).read()[0]
                if not events or events[0]["event"] != "run-created":
                    raise hoghm.Problem("not a complete run")
                try:
                    scenario = af.read_json(f.parent / "plan" / ("v%d" % events[0]["planVersion"]) / "scenario.json")
                except (OSError, ValueError, KeyError):
                    scenario = None
                new += [x for x in from_run(events, scenario) if x["id"] not in have]
            except (hoghm.Problem, OSError, ValueError, KeyError, TypeError) as e:
                skipped[str(f.parent)] = str(e)[:200]
        for x in sorted(new, key=lambda x: (x["when"], x["id"])):
            log.add(dict(x, seq=len(old) + 1, at=af.now(), event="decision"))
            old.append(x)
        return {"added": len(new), "skipped": skipped}
    finally:
        with contextlib.suppress(OSError):
            (lock / "controller.json").unlink(missing_ok=True)


def entries(project):
    """The entries as they stand: retired ones marked, and for each the older entry of the same question that decided differently ('differs'), and the newer one ('changedBy')."""
    import hoghm
    f = home(project) / STORE
    events = hoghm.EventLog(f).read()[0] if f.is_file() else []
    out = {e["id"]: dict(e, retired=None, differs=None, differsIn=None, changedBy=None) for e in events if e["event"] == "decision"}
    for e in events:
        if e["event"] == "retired" and e["of"] in out:
            out[e["of"]]["retired"] = {"words": e["words"], "at": e["at"]}
    last = {}
    for x in sorted(out.values(), key=lambda x: (x["when"], x["id"])):
        if x["key"] and not x["secret"]:
            before = last.get(x["key"])
            how = before and ("decided" if before["decided"] != x["decided"] else "answers" if before["answers"] != x["answers"] else "words" if norm(before["words"]) != norm(x["words"]) else None)
            if how:
                x["differs"], x["differsIn"], before["changedBy"] = before["id"], how, x["id"]
            last[x["key"]] = x
    return sorted(out.values(), key=lambda x: (x["when"], x["id"]), reverse=True)


def retire(project, ident, words):
    """The user takes an entry out of use. It stays, marked."""
    import hoghm
    if not words or not words.strip():
        raise hoghm.Problem("Say why, with --words.")
    if looks_secret(words):
        raise hoghm.Problem("These words look like a secret; they are not saved.")
    take_in(project)
    folder = home(project)
    lock = locked(folder)
    try:
        log = hoghm.EventLog(folder / STORE)
        old = log.open()
        found = next((e for e in old if e["event"] == "decision" and e["id"] == ident), None)
        if not found:
            raise hoghm.Problem("There is no entry '%s'." % ident)
        log.add({"seq": len(old) + 1, "at": af.now(), "event": "retired", "of": ident, "words": words.strip()})
    finally:
        with contextlib.suppress(OSError):
            (lock / "controller.json").unlink(missing_ok=True)


def search(project, words, all_=False):
    """Entries that have all the words, best first; no words = all, newest first. Entries that contradict one another come together."""
    found, ws = entries(project), [w for w in re.findall(r"\w+", (words or "").casefold()) if w]
    if ws:
        def hay(x):
            return norm(" ".join(str(x.get(f) or "") for f in ("asked", "decided", "words", "step", "stepTitle", "kind", "run")) + " " + str((x["plan"] or {}).get("title")) + " " + json.dumps(x["answers"] or {}, ensure_ascii=False))
        found = [x for x in found if all(w in hay(x) for w in ws)]
    byid = {x["id"]: x for x in entries(project)}
    out, seen = [], set()
    for x in found:
        for y in (x, *(byid[i] for i in (x["differs"], x["changedBy"]) if i in byid)):
            if y["id"] not in seen:
                seen.add(y["id"])
                out.append(y)
    return out


def say(x, by):
    day = x["when"][:16].replace("T", " ")
    out = ["%s  %s  (%s)%s" % (x["id"], day, x["source"], "  [RETIRED %s: %s]" % (x["retired"]["at"][:10], x["retired"]["words"]) if x["retired"] else ""),
           "  plan: %s, step: %s%s" % ((x["plan"] or {}).get("title"), x["step"] or "-", " (%s)" % x["stepTitle"] if x["stepTitle"] else ""),
           "  asked%s: %s" % (" by the agent of step %s" % x["askedBy"] if x["askedBy"] else "", x["asked"]),
           "  decided: %s%s" % (x["decided"], ", the user's words: " + x["words"] if x["words"] else "")]
    out += ["  answers: " + json.dumps(x["answers"], ensure_ascii=False)] if x["answers"] else []
    out += ["  base files: " + ", ".join(x["base"])] if x["base"] else []
    out += ["  where: run %s, event %d" % (x["where"]["run"], x["where"]["event"])]
    out += ["  %s the older %s: that one decided %s" % ("The same choice in other words as" if x["differsIn"] == "words" else "DIFFERENT from", x["differs"], by[x["differs"]]["decided"] + (" / " + by[x["differs"]]["words"] if by[x["differs"]]["words"] else ""))] if x["differs"] in by else []
    out += ["  later changed by %s" % x["changedBy"]] if x["changedBy"] else []
    return "\n".join(out)


def command(a):
    import hoghm
    project = Path(a.project or os.getcwd()).resolve()
    if not project.is_dir():
        raise hoghm.Problem("The project folder is not there: %s" % project)
    if a.retire:
        retire(project, a.retire, a.words)
        print("Retired: %s. It stays in the store, marked." % a.retire)
        return 0
    got = take_in(project)
    found = search(project, " ".join(a.what))
    if a.json:
        print(json.dumps({"entries": found, **got}, ensure_ascii=False))
        return 0
    by = {x["id"]: x for x in found}
    print("\n\n".join(say(x, by) for x in found) or "No decision found.")
    for run, why in got["skipped"].items():
        print("Not read: %s (%s)" % (run, why), file=sys.stderr)
    return 0


# ---------------------------------------------------------------- for the custodian's agent
def briefing(project, question, again):
    """Lines for the agent's prompt: where the store is, how to read it, and what the program found for this question already."""
    lines = []
    if not again:
        lines += ["Your store: " + str(home(project) / STORE) + " (one JSON object per line, written only by Hoghm's program; you change nothing). Lines with \"event\": \"decision\" are the user's decisions: asked, decided, words (the user's own words), "
                  "when, plan, step, where (run and event number), source, base (files), askedBy (an agent, not the user), key. \"retired\" lines with \"of\" take an entry out of use.",
                  "The program has made a list for you below: entries with the words of the question, newest first; \"differs\" and \"changedBy\" are set only when the same question of the same plan was decided in another way; \"differsIn\": \"words\" means the same choice in other words, which may or may not mean something else.",
                  "Answer with the fact, the user's words, the date and the source (run, event, gate or message), or say \"I don't know\". Only the user's words are decisions; what an agent asked or proposed is a fact about that agent. "
                  "If two entries may contradict in meaning, say \"possibly\". Say when an entry is retired."]
    try:
        found = search(project, "")  # the whole list is small; the model reads it. With many entries the best hits come first
        words = [w for w in re.findall(r"\w+", question.casefold()) if len(w) > 3][:12]
        best = sorted(found, key=lambda x: -sum(w in norm(" ".join(str(x.get(f) or "") for f in ("asked", "decided", "words", "stepTitle"))) for w in words))[:25]
        lines += ["--- Decisions, %d of %d (best match first) ---" % (len(best), len(found)), *[json.dumps({k: v for k, v in x.items() if k not in ("seq", "at", "event")}, ensure_ascii=False) for x in best], "--- End ---"]
    except Exception as e:  # noqa: the answer goes on without the list
        lines += ["(The program could not read the store: %s)" % e]
    return lines
