"""The checks with real agents that the list of a version names (`real: NAME` in docs/ACCEPTANCE-VERSION.md), for one Hoghm:
    python tools/release/real.py APP WORK OUT NAME... [--codex FOLDER] [--played] [--records FILE] [--lab FOLDER]
APP: the plugin's ZIP, or a folder with hoghm.py. WORK: a folder of their own for homes and runs. OUT: each check writes OUT/real-NAME.json {good, why, at, seconds, models} when it ends.
good is true only when the check has seen it happen. When it can't run (no agent program, no sign-in, no network, a ZIP that can't be opened), it is false and why says why.
Models: gpt-6.2-sol low for Main and in the user's place, gpt-6.1-terra low for workers, Claude opus low only where an example names it; a plan that names another one is not run.
--codex: the folder where Codex is signed in. --played: test agents in the place of real ones, for the tests of this file; such a result says played, and it never counts.
--records: the recorded real runs of the examples (default real-runs.json beside this file); --lab: the folder below which they lie."""
import hashlib, json, os, shutil, signal, subprocess, sys, threading, time, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SOL, TERRA = ["gpt-6.2-sol", "low"], ["gpt-6.1-terra", "low"]
WORKER = {"agent": "codex", "model": TERRA[0], "effort": TERRA[1], "where": "direct"}
ALLOWED = {"codex gpt-6.1-terra low", "codex gpt-6.2-sol low", "claude opus low"}


def no(why, **more):
    return dict(more, good=False, why=why)


def wait(check, seconds, every=2):
    end = time.time() + seconds
    while time.time() < end:
        try:
            x = check()
        except (OSError, ValueError, KeyError, IndexError, StopIteration):
            x = None
        if x:
            return x
        time.sleep(every)
    return None


def digest(folder):
    """Of everything that a run of an example uses; its page ABOUT.md only tells about it (and gets the numbers of a run afterwards)."""
    h = hashlib.sha256()
    for f in sorted(p for p in Path(folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.relative_to(folder).as_posix() != "ABOUT.md"):
        h.update(f.relative_to(folder).as_posix().encode("utf-8") + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()[:16]


class Lab:
    def __init__(self, app, work, codex, played, records, lab):
        self.app, self.work, self.codex, self.played, self.records, self.lab = app, work, codex, played, records, lab
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("HOGHM_")}
        self.env.update(HOGHM_HOME=str(work / "home"), HOGHM_NO_HELPERS="1", PYTHONDONTWRITEBYTECODE="1", **({"CODEX_HOME": codex} if codex else {}))
        os.environ.update(self.env)  # for the modules of the app that this program uses itself
        sys.path.insert(0, str(app))

    def hoghm(self, *args, timeout=120, stdin=None, **env):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(self.app / "hoghm.py"), *map(str, args)], env=dict(self.env, **env), input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)

    def fresh(self, name):
        d = self.work / name
        if d.is_dir():
            shutil.rmtree(d)
        (d / "project").mkdir(parents=True)
        return d

    def needs(self, *kinds):
        import hoghm_bus as bus
        return next(("this PC has no agent program for %s" % k for k in kinds if not self.played and not bus.agent_command(k)), None)

    def start(self, d, short, played=(), review=False):
        """Makes the plan (with what test agents do in --played) and starts it, as a script does, or with review it waits for the OK.
        The controller stays until the run is over, and ends with this program."""
        (d / "plan/played").mkdir(parents=True)
        (d / "plan/short.json").write_text(json.dumps(short), encoding="utf-8")
        for step, text in dict(played).items():
            (d / "plan/played" / (step + ".md")).write_text(text, encoding="utf-8")
        r = self.hoghm("make", d / "plan/short.json")
        if r.returncode:
            raise RuntimeError("the plan can't be made: " + r.stderr[-400:])
        with open(d / "controller.txt", "w", encoding="utf-8") as log:
            return subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(self.app / "hoghm.py"), "run", r.stdout.splitlines()[0], "--project", str(d / "project"), "--run-dir", str(d / "run"),
                                     "--stop-with", str(os.getpid()), *(["--test-agents"] if self.played else []), *([] if review else ["--start-now"])], env=self.env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)

    @staticmethod
    def view(d):
        return json.loads((d / "run/view.json").read_text(encoding="utf-8"))

    def item(self, d, test, seconds):
        return wait(lambda: next(x for x in self.view(d)["forMain"] if test(x)), seconds)

    def over(self, d, p, seconds):
        """DONE, another end, 'failed: STEP: why', or 'not over within N s'. Then the controller goes."""
        def end():
            st = json.loads((d / "run/state.json").read_text(encoding="utf-8"))
            failed = [x for x in self.view(d)["forMain"] if "failed" in x]
            return st["over"] or ("failed: %s: %s" % (failed[0]["failed"], str(failed[0]["error"])[:300]) if failed else None) or (p.poll() is not None and "the controller has ended: " + (d / "controller.txt").read_text()[-300:])
        said = wait(end, seconds) or "not over within %d s" % seconds
        if p.poll() is None and said != "DONE":
            self.hoghm("stop", d / "run")
        try:
            p.wait(60)
        except subprocess.TimeoutExpired:
            p.kill()
        return said

    @staticmethod
    def result(d, step):
        f = d / "run/out" / (step + ".md")
        return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""

    def script(self, name, d, args, minutes):
        """One of the scripts in tests/ that work with real agents, for this app."""
        f = ROOT / "tests" / name
        if not f.is_file():
            raise RuntimeError("%s is not there" % f.relative_to(ROOT))
        with open(d / (name + ".log"), "w", encoding="utf-8") as log:
            p = subprocess.Popen([sys.executable, "-B", str(f), str(d), *args], env=dict(self.env, HOGHM_APP=str(self.app)), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT,
                                 start_new_session=os.name != "nt")
        try:
            p.wait(minutes * 60)
        except subprocess.TimeoutExpired:
            raise RuntimeError("%s did not end within %d minutes" % (name, minutes))
        finally:
            if p.poll() is None or os.name != "nt":  # with its agents: they are in its group
                try:
                    os.killpg(p.pid, 15) if os.name != "nt" else p.kill()
                except OSError:
                    pass

    def helpers_home(self, d):
        """A home of its own with Hoghm in it, as the plugin makes it; the helper hoghm works with Sol 6.2 low. Returns the command for its Hoghm."""
        home = d / "home"
        r = self.hoghm("home", "install", "--json", timeout=300, HOGHM_HOME=str(home))
        if r.returncode:
            raise RuntimeError("Hoghm can't be put into a home: " + r.stderr[-400:])
        x = json.loads(r.stdout)
        card = json.loads((self.app / "guide/agents/hoghm.json").read_text(encoding="utf-8"))
        card["agent"] = {"agent": "fake-keep"} if self.played else dict(card["agent"], model=SOL[0], effort=SOL[1])
        (home / "library/agents").mkdir(parents=True, exist_ok=True)
        (home / "library/agents/hoghm.json").write_text(json.dumps(card), encoding="utf-8")
        shutil.copyfile(self.app / "guide/agents/hoghm.md", home / "library/agents/hoghm.md")
        if self.codex:
            (home / "settings.json").write_text(json.dumps({"codexHome": self.codex}), encoding="utf-8")
        env = {k: v for k, v in self.env.items() if k != "HOGHM_NO_HELPERS"}
        return lambda *a, timeout=60, stdin=None: subprocess.run([x["python"], "-X", "utf8", "-B", str(Path(x["app"]) / "hoghm.py"), *map(str, a)], env=dict(env, HOGHM_HOME=str(home)), input=stdin,
                                                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)

    def ask(self, hh, d, words, hello=""):
        r = hh("ask", "--stdin-json", "--project", d / "project", "--json", stdin=json.dumps({"words": words, "hello": hello}), timeout=900)
        x = json.loads(r.stdout) if r.stdout.strip().startswith("{") else {"problem": r.stderr[-400:]}
        return x.get("text") or "", x.get("problem")


# ---------------------------------------------------------------- the checks
def hello(lab):
    """1: the first words come without a model and at once; an answer to them goes to the real Hoghm, which knows what it has said."""
    d = lab.fresh("hello")
    hh = lab.helpers_home(d)
    try:
        t0 = time.time()
        r = hh("helpers", "hello", "--project", d / "project", "--json")
        took, x = time.time() - t0, json.loads(r.stdout)
        asked = (d / "home/helpers/talk.jsonl").exists()
        named = [n for n in ("Codex", "Claude Code", "Gemini", "Grok", "Copilot") if n in x["text"]] or ["no agent program"]  # only Hoghm's own words say it
        said, problem = lab.ask(hh, d, "Which agent programs have you just said you found on this PC? Only their names, from what you said." + ("\nFAKE: answer " + ", ".join(named) if lab.played else ""), x["text"])
    finally:
        hh("helpers", "stop", "--project", d / "project")
    good = x["first"] and took < 3 and not asked and not problem and all(n.lower() in said.lower() for n in named)
    return dict(good=good, models=["codex %s %s (the helper hoghm)" % tuple(SOL)], why="The first words came in %.1f s, %s, %s; they name %s, and asked which ones it had named, Hoghm said: %s" % (
        took, "with no question to a model" if not asked else "BUT a model was asked", "the panel opens with them" if x["first"] else "BUT not as the first words", ", ".join(named), (problem or said)[:300]))


PAGES = [("what comes from the plugin and what from Air", lambda a: "plugin" in a and "air" in a), ("who Main is", lambda a: "main" in a),
         ("how an ordinary chat takes part", lambda a: "codex + messages" in a or "--no-air" in a), ("where its own chat lies", lambda a: "codex" in a and any(w in a for w in (".codex", "codex_home", "codexhome", "codex folder", "codex's folder")))]


def pages(lab):
    """25: the helper hoghm answers from its pages."""
    d = lab.fresh("pages")
    hh = lab.helpers_home(d)
    try:
        said, problem = lab.ask(hh, d, "Please answer from your pages, short, in four numbered points: 1. What comes from Hoghm's plugin, and what from JetBrains Air? 2. Who is Main, and who are you? "
                                       "3. How can an ordinary chat in Air take part in a run? 4. In which folder is your own chat with me kept?" + (
                                           "\nFAKE: answer 1. The plugin brings the panel; Air brings codex-acp.|2. Main is you.|3. Take Codex + messages.|4. In the Codex folder, USER/.codex." if lab.played else ""))
    finally:
        hh("helpers", "stop", "--project", d / "project")
    a = said.lower()
    missed = [what for what, test in PAGES if not test(a)]
    return dict(good=not problem and not missed, models=["codex %s %s (the helper hoghm)" % tuple(SOL)], answer=said[:3000],
                why=problem or ("It said %s" % ("all four" if not missed else "nothing about " + ", ".join(missed))) + ": " + " ".join(said.split())[:400])


def review(lab):
    """8: a new run waits for the user's OK, and before it no agent and no command has worked."""
    if lab.needs("codex"):
        return no(lab.needs("codex"))
    d = lab.fresh("review")
    trace = d / "project/command-ran.txt"
    p = lab.start(d, {"name": "ready", "title": "Say ready", "agents": {"w": WORKER}, "steps": [
        {"step": "say", "title": "Say ready", "minutes": 8, "task": "Write the single word ready into your result file. Change nothing else."},
        {"step": "trace", "title": "Leave a trace", "after": ["say"], "run": ["{python}", "-c", "import sys; open(sys.argv[1], 'w').write('x')", str(trace)]}]}, {"say": 'FAKE: write "{out}/say.md" ready'}, review=True)
    item = lab.item(d, lambda x: x.get("plan"), 120)
    if not item:
        lab.over(d, p, 1)
        return no("the run did not wait for its review: " + (d / "controller.txt").read_text()[-400:])
    time.sleep(2 if lab.played else 15)  # a real agent would have begun by now
    early = [e["event"] for e in map(json.loads, (d / "run/events.jsonl").read_text(encoding="utf-8").splitlines()) if e["event"] in ("node-started", "process-started", "session")]
    early += ["the command"] * trace.exists() + [f.name for f in (d / "run/out").glob("*")]
    ok = lab.hoghm("approve", d / "run", "--words", "yes")
    end, said = lab.over(d, p, 600), lab.result(d, "say")
    good = not early and ok.returncode == 0 and end == "DONE" and "ready" in said.lower() and trace.exists()
    return dict(good=good, models=["codex %s %s" % tuple(TERRA)], costs=item.get("costs"), why="Before Start: %s (it said: %s). After Start: %s; the agent wrote %r; the command %s." % (
        "nothing had worked" if not early else "BUT " + ", ".join(early), item.get("costs"), end, said.strip()[:80], "ran" if trace.exists() else "did NOT run"))


ASK = ("prices.txt lists two prices for the same cup. Nothing in the project says which one is right, and you must not guess. Ask Main which price to use: flow_send, a QUESTION to main, blocking. "
       "This is a test of Hoghm: leave out the field why the first time. If Hoghm sends the question back, send it again, this time with a short reason in why, and wait for the answer. "
       "Then write three lines into your result file: the chosen price; one sentence why; the first five words of what Hoghm said when it sent your first question back (or: not sent back). Change nothing else.")
ASK_PLAYED = ('FAKE: tool flow_send {"type": "QUESTION", "to": "main", "blocking": true, "text": "Which price is right?"}\n'
              'FAKE: refused :: tool flow_send {"type": "QUESTION", "to": "main", "blocking": true, "text": "Which price is right?", "why": "prices.txt has two prices for the cup, and nothing says which one counts."}\n'
              'FAKE: later lines "{out}/pick.md" 4.50 | Main chose the old price. | Not sent yet. The user')


def questions(lab):
    """12 and 14 in one run: a real agent asks Main; the question without a reason comes back to it once; the one that reaches Main says who asks, why, and what each answer does."""
    if lab.needs("codex"):
        return {n: no(lab.needs("codex")) for n in ("ask", "bounce")}
    d = lab.fresh("ask")
    (d / "project/prices.txt").write_text("cup: 4.50\ncup: 5.20\n")
    p = lab.start(d, {"name": "price", "title": "Which price is right", "agents": {"w": WORKER}, "steps": [{"step": "pick", "title": "Pick the price", "minutes": 10, "task": ASK}]}, {"pick": ASK_PLAYED})
    q = lab.item(d, lambda x: "question" in x, 600)
    if not q:
        end = lab.over(d, p, 1)
        return {n: no("no question reached Main: " + end) for n in ("ask", "bounce")}
    asked = [m for m in lab.view(d)["messages"] if m["type"] == "QUESTION" and m["to"] == "main"]
    lab.hoghm("reply", d / "run", q["question"], "--words", "Use 4.50, the old price.", "--message-id", "real-1")
    end, said = lab.over(d, p, 480), lab.result(d, "pick")
    m = ["codex %s %s" % tuple(TERRA)]
    seen = "who: %s, %s; why: %s; answers: %s" % ((q.get("asker") or {}).get("title"), (q.get("asker") or {}).get("place"), q.get("why"), [e.get("text") for e in q.get("effects") or []])
    return {"ask": dict(good=bool((q.get("asker") or {}).get("title") == "Pick the price" and q["asker"].get("place") and q.get("why") and q.get("effects")) and end == "DONE" and "4.50" in said, models=m, question=q,
                        why="The question showed %s. After the answer: %s, the agent wrote %r." % (seen, end, " ".join(said.split())[:200])),
            "bounce": dict(good="not sent yet" in said.lower() and len(asked) == 1 and bool(q.get("why")), models=m,
                           why="The agent heard back: %r; questions that reached Main: %d, with the reason %r." % (" ".join(said.split()[-12:]), len(asked), q.get("why")))}


def ticks(lab):
    """13: findings are ticked, and the next agent gets exactly those."""
    if lab.needs("codex"):
        return no(lab.needs("codex"))
    d = lab.fresh("ticks")
    found = ["The plum costs 3, not 5.", "The pear has no name.", "The apple is counted twice."]
    p = lab.start(d, {"name": "ticks", "title": "Fix only what you choose", "agents": {"w": WORKER}, "steps": [
        {"step": "list", "title": "List the findings", "minutes": 8, "task": "Write exactly this numbered list into your result file, word for word, and nothing else:\n" + "\n".join("%d. %s" % x for x in enumerate(found, 1))},
        {"step": "choose", "title": "You choose", "after": ["list"], "ask": "Which findings must be fixed?", "pick": "list", "why": "Each fix takes time."},
        {"step": "fix", "title": "Say what to fix", "after": ["choose"], "minutes": 8, "task": "Main has chosen findings of a list. Write into your result file only the findings that Main has chosen, one on each line, word for word. Change nothing else."}]},
        {"list": 'FAKE: lines "{out}/list.md" ' + " | ".join("%d. %s" % x for x in enumerate(found, 1)), "fix": 'FAKE: lines "{out}/fix.md" %s | %s' % (found[0], found[2])})
    g = lab.item(d, lambda x: x.get("gate") == "choose", 480)
    if not g:
        return no("the question did not come: " + lab.over(d, p, 1))
    items = g["questions"][0].get("items") or []
    r = lab.hoghm("answer", d / "run", "choose", "--round", g["round"], "--action", "RESUME", "--words", "1, 3", "--message-id", "real-1")
    end, said = lab.over(d, p, 480), lab.result(d, "fix").lower()
    prompt = (d / "run/logs/fix-1.prompt.md").read_text(encoding="utf-8") if (d / "run/logs/fix-1.prompt.md").is_file() else ""
    good = len(items) == 3 and r.returncode == 0 and end == "DONE" and "plum" in said and "apple" in said and "pear" not in said and "pear" not in prompt.lower()
    return dict(good=good, models=["codex %s %s" % tuple(TERRA)], why="%d findings could be ticked; '1, 3' %s; %s; the next agent wrote %r." % (
        len(items), "was taken" if not r.returncode else "was refused: " + r.stderr.strip()[:200], end, " ".join(said.split())[:200]))


def opened(lab):
    """15: the session of a step that Hoghm started itself: its file, and another program that opens it while the step works and after it (as Air's Codex would)."""
    if lab.played:
        return no("a second program of Codex can't be played")
    if lab.needs("codex"):
        return no(lab.needs("codex"))
    import agent_flow as af, hoghm as ho, hoghm_bus as bus
    d = lab.fresh("open")
    (d / "project/notes.txt").write_text("colour: ?\n")
    p = lab.start(d, {"name": "open", "title": "A chat opened twice", "agents": {"w": WORKER}, "steps": [{"step": "paint", "title": "Choose the colour", "minutes": 8, "task":
                     "notes.txt needs a colour, and only Main knows it. Ask Main which colour (flow_send, a blocking QUESTION to main, with a short reason in why), and wait for the answer. "
                     "Then write the colour and the words 'second turn' into your result file."}]})
    q = lab.item(d, lambda x: "question" in x, 600)
    if not q:
        return no("no question reached Main: " + lab.over(d, p, 1))
    s = json.loads(lab.hoghm("session", d / "run", "paint", "--json").stdout)

    def second(prompt=None):
        acp, stop = af.Acp(bus.agent_command("codex"), ho.agent_env("codex", *TERRA), str(d / "project"), ho.nobody, lambda line: None), threading.Event()
        until = time.time() + 150
        try:
            acp.request("initialize", ho.GREETING, until, stop)
            acp.request("session/resume", {"sessionId": s["id"], "cwd": str(d / "project"), "mcpServers": []}, until, stop)
            if not prompt:
                return "it was opened"
            acp.request("session/prompt", {"sessionId": s["id"], "prompt": [{"type": "text", "text": prompt}]}, until, stop)
            return "it said: " + "".join(acp.text).strip()[:200]
        except (af.AgentError, TimeoutError, OSError) as e:
            return "refused: %s" % str(e)[:200]
        finally:
            acp.kill()
    during = second()
    lab.hoghm("reply", d / "run", q["question"], "--words", "Blue.", "--message-id", "real-1")
    end, said = lab.over(d, p, 480), lab.result(d, "paint").lower()
    after = second("Which colour did Main choose? Answer in one word, and change no file.")
    good = bool(s.get("file")) and Path(s["file"]).is_file() and end == "DONE" and "blue" in said and "second turn" in said and "blue" in after.lower()
    return dict(good=good, models=["codex %s %s" % tuple(TERRA)], session={k: s.get(k) for k in ("agent", "air", "note")}, why=(
        "The session's file %s. Opened by another program while the step waited: %s. Then the step: %s, it wrote %r. Opened after the step: %s." % (
            "is there" if s.get("file") and Path(s["file"]).is_file() else "is NOT there", during, end, " ".join(said.split())[:80], after)))


def main_chat(lab):
    """17, 18, 21: the Main chat of the demo's workspace, with the real messages program and codex-acp in Air's place (tests/real_main.py)."""
    if lab.played:
        return no("the real messages program and codex-acp can't be played")
    if lab.needs("codex"):
        return no(lab.needs("codex"))
    d = lab.fresh("main")
    lab.script("real_main.py", d, [], 25)
    x = json.loads((d / "main-real.json").read_text(encoding="utf-8"))
    made, fresh = x.get("made") or {}, x.get("fresh one") or {}
    seen = [("Main works with gpt-6.2-sol low", x.get("model") == SOL), ("its first words know the wish and ask whether to start", "checkers" in (made.get("said") or "").lower() and "?" in (made.get("said") or "")),
            ("Air's list has it in the project", (x.get("listed") or {}).get("found")), ("opened, it is on the bus of the project", (x.get("in hub") or {}).get("same project")),
            ("a message of a run reaches it", (x.get("message of a run") or {}).get("answered")), ("it writes what it learns into CONTEXT.md", (x.get("context written") or {}).get("has Black")),
            ("a new Main chat knows it", fresh.get("knows") or (x.get("asked the new one") or {}).get("knows")), ("no turn with another model", "is resuming with" not in json.dumps(x))]
    return dict(good=all(y for _, y in seen) and x.get("done") is True, models=["codex %s %s (Main)" % tuple(SOL)], why="; ".join(("" if y else "NOT: ") + w for w, y in seen) + ". Main said first: " + " ".join((made.get("said") or "").split())[:300])


def runs(lab, d, names):
    """Each one to its end with real agents (tests/real_examples.py), Sol 6.2 low in the user's place. {name: (good, why, who)}"""
    lab.script("real_examples.py", d, names, 32 * len(names))
    out = {}
    for n in names:
        x = json.loads((d / ("real-%s.json" % n)).read_text(encoding="utf-8")) if (d / ("real-%s.json" % n)).is_file() else {}
        out[n] = (x.get("end") == "DONE", "%s: %s in %s s, %s agent turns, %s Main decisions%s" % (n, x.get("end") or "no end", x.get("seconds"), x.get("agentTurns"), len(x.get("decisions") or []), " (%s)" % x["why"] if x.get("why") else ""), x.get("who") or [])
    return out


def demos(lab):
    """22: the three demos to their end with real agents."""
    if lab.played:
        return no("the demos with real agents can't be played")
    if lab.needs("codex", "claude"):
        return no(lab.needs("codex", "claude"))
    d = lab.fresh("demos")
    seen = runs(lab, d, ["checkers", "puzzle", "island"])
    review = json.loads((d / "real-puzzle.json").read_text(encoding="utf-8")).get("states", {}).get("review", [None])[0] if (d / "real-puzzle.json").is_file() else None
    return dict(good=all(g for g, _, _ in seen.values()) and review == "DONE", models=sorted({w for _, _, who in seen.values() for w in who} | {"codex %s %s (in the user's place)" % tuple(SOL)}),
                why="; ".join(w for _, w, _ in seen.values()) + "; the review of the puzzle: %s" % review)


def recorded(rec, lab):
    """Is the run of this record on this PC, and has it ended with DONE?"""
    if not lab:
        return False
    run = Path(lab).expanduser() / rec["run"]
    try:
        done = any(json.loads(line)["event"] == "run-done" for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
        return done and json.loads((run / "state.json").read_text(encoding="utf-8"))["over"] == "DONE"
    except (OSError, ValueError, KeyError):
        return False


def examples(lab):
    """24: every example of the ZIP has run to its end once with real agents: a recorded run of this version whose files are the same (the Ignite example: its recorded run), else now."""
    shelf, version = lab.app / "library/examples", (lab.app / "VERSION").read_text().strip()
    names = sorted(x.name for x in shelf.iterdir() if (x / "workspace.json").is_file()) if shelf.is_dir() else []
    records = json.loads(lab.records.read_text(encoding="utf-8"))["runs"] if lab.records.is_file() else []
    shown, todo = {}, []
    for n in names:
        rec = next((r for r in records if r["example"] == n and (r["digest"] == "any" and n == "ignite-race" or (r["round"], r["digest"]) == (version, digest(shelf / n))) and recorded(r, lab.lab)), None)
        if rec:
            shown[n] = (True, "%s: recorded run of %s, %s in %s s (%s)" % (n, rec["at"][:16].replace("T", " "), rec["end"], rec["seconds"], ", ".join(rec["who"])), rec["who"])
        elif n == "ignite-race":
            shown[n] = (False, "%s: its recorded run is not on this PC, and it can't run here (Java, Maven, systemd, about two hours)" % n, [])
        else:
            todo.append(n)
    if todo and lab.played:
        return no("%s would need a real run, which can't be played" % ", ".join(todo))
    if todo and lab.needs("codex", "claude"):
        return no("%s need a real run, but %s" % (", ".join(todo), lab.needs("codex", "claude")))
    if todo:
        shown.update(runs(lab, lab.fresh("examples"), todo))
    return dict(good=len(names) == 5 and all(g for g, _, _ in shown.values()), models=sorted({w for _, _, who in shown.values() for w in who} | ({"codex %s %s (in the user's place)" % tuple(SOL)} if todo else set())),
                why="%d examples. %s" % (len(names), "; ".join(shown[n][1] for n in names)))


CHECKS = {"hello": hello, "pages": pages, "review": review, "ask": questions, "bounce": questions, "ticks": ticks, "open": opened, "main": main_chat, "demos": demos, "examples": examples}


def main(argv):
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
    pos = [x for i, x in enumerate(argv) if not x.startswith("--") and (i == 0 or argv[i - 1] not in ("--codex", "--records", "--lab"))]
    app, work, out, names = Path(pos[0]).resolve(), Path(pos[1]).resolve(), Path(pos[2]).resolve(), list(dict.fromkeys(pos[3:]))
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so that its runs and helpers are stopped on the way out

    def put(name, r, began):
        r = dict(r, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), seconds=round(time.time() - began), played="--played" in argv)
        tmp = out / ("real-%s.json.tmp" % name)
        tmp.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, out / ("real-%s.json" % name))
        print("%-8s %s %s" % (name, "good" if r["good"] else "NOT GOOD", r["why"][:300]), flush=True)
    if app.is_file():
        try:
            with zipfile.ZipFile(app) as z:
                for x in z.namelist():
                    if x.startswith("hoghm-idea/app/"):
                        z.extract(x, work / "zip")
            app = work / "zip/hoghm-idea/app"
        except (OSError, zipfile.BadZipFile) as e:
            for n in names:
                put(n, no("the ZIP can't be opened: %s" % e), time.time())
            return 1
    lab = Lab(app, work, opt("--codex"), "--played" in argv, Path(opt("--records", HERE / "real-runs.json")), opt("--lab"))
    done = {}
    for n in names:
        began = time.time()
        if n not in CHECKS:
            put(n, no("There is no check '%s'. There are: %s." % (n, ", ".join(CHECKS))), began)
            continue
        f = CHECKS[n]
        try:
            r = done[f] if f in done else f(lab)
        except Exception as e:  # whatever it is, the check says no, with the reason
            r = no("the check could not be done: %r" % e)
        done[f] = r
        put(n, r[n] if n in r and isinstance(r[n], dict) else r, began)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
