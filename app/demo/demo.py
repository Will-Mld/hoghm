"""Hoghm demo in a console window: you are Main. Start it with 'Start demo.cmd' (add --name puzzle or --name island for another one)."""
import argparse, queue, sys, textwrap, threading, time, webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import hoghm as ho  # noqa: E402
import hoghm_work as work  # noqa: E402

say = lambda t="": print(t, flush=True)


def wrap(text, left="     "):
    return "\n".join(textwrap.fill(line, 100, initial_indent=left, subsequent_indent=left) for line in str(text).splitlines())


def name(plan, n):
    """Who that is, in a few words: the title of a step, You, or the controller."""
    return {"main": "You", "controller": "Controller"}.get(n) or (plan.nodes[n]["title"] if n in plan.nodes else n)


def prepare(free, which):
    run_dir = ho.new_demo(HERE / "runs", free, which)
    return run_dir.parents[2], run_dir


def tell(plan, e):
    """One event in plain words, or None."""
    n, k, t = e.get("node"), e["event"], time.strftime("%H:%M:%S")
    who = name(plan, n)
    title = plan.nodes[n]["title"] if n else ""
    if k == "node-started":
        return "%s  > %s%s" % (t, title, " (attempt %d)" % e["attempt"] if e["attempt"] > 1 else "")
    if k == "node-done" and plan.nodes[n]["kind"] in ho.WORK:
        return "%s  + finished: %s" % (t, title)
    if k == "node-failed":
        return "%s  ! %s did not work: %s%s" % (t, title, e["error"][:300], ". It tries again." if e["again"] else "")
    if k == "progress":
        return "%s  . %s: %s" % (t, who, e["text"])
    if k == "message" and e["to"] != "main" and e["from"] != "main":
        return "%s  %s -> %s, %s:\n%s" % (t, name(plan, e["from"]), name(plan, e["to"]), e["type"].lower(), wrap(e["text"]))
    if k == "message" and e["to"] == "main" and e["type"] in ("INFO", "ANSWER"):
        return "%s  %s -> You:\n%s" % (t, name(plan, e["from"]), wrap(e["text"]))
    if k == "message-refused":
        return "%s  Your message was refused: %s" % (t, e["reason"])
    return None


def choices(plan, q):
    """{question: its fixed answers} of a decision."""
    return {x["questionId"]: x["choices"] for x in plan.gates[q["gate"]].get("questions") or [] if x.get("choices")} if "gate" in q else {}


def ask(plan, st, run_dir, q):
    say("\n" + "=" * 78)
    if q.get("plan"):
        say("  YOUR TURN. Start this plan?  Type: yes   or   stop")
    elif "gate" in q:
        step = next(n for n, d in plan.nodes.items() if d.get("gateRef") == q["gate"])
        for f in (run_dir / "out" / (n + ".md") for n in plan.before[step]):
            if f.is_file():
                say("  %s:\n%s\n" % (plan.nodes[f.stem]["title"], wrap(f.read_text(encoding="utf-8"), "  ")))
        say("  YOUR TURN. %s" % q["title"])
        fixed = [c for x in choices(plan, q).values() for c in x]
        say("  Type one of these: %s" % ", ".join(fixed) if fixed else "  Type for example:  1 and 3        (or: all, or: yes)")
        say("                     again: TEXT    (the step before must be done again, TEXT says why)")
        say("                     stop           (end the run here)")
    elif "question" in q:
        say("  YOUR TURN. %s asks you:\n%s\n\n  Type your answer." % (name(plan, q["step"]), wrap(q["text"], "  ")))
    else:
        say("  YOUR TURN. The step '%s' failed: %s\n  Type:  again  (try once more)   or   stop" % (q["title"], q["error"][:300]))
    say("=" * 78)


def answer(plan, run_dir, st, q, text):
    low = text.lower()
    if low == "stop" and "gate" not in q:
        ho.send(run_dir, "CTRL", {"command": "stop"})
    elif q.get("plan"):
        ho.send(run_dir, "PLAN", {"action": "OK", "words": text, "messageId": "demo-window"})
    elif "question" in q:
        ho.send(run_dir, "ANSWER", {"words": text, "messageId": "demo-window", "replyTo": q["question"]})
    elif "failed" in q:
        if low != "again":
            return say("  Please type: again   or   stop")
        ho.send(run_dir, "CTRL", {"command": "retry", "node": q["failed"]})
    else:
        action, words = ("STOP", text) if low == "stop" else ("REWORK", text[6:].strip() or "again") if low.startswith("again") else ("RESUME", text)
        fixed = choices(plan, q) if action == "RESUME" else {}
        answers = {k: next((c for c in x if c.lower() == low), None) for k, x in fixed.items()}
        if None in answers.values():
            return say("  Please type one of these: %s" % ", ".join(c for x in fixed.values() for c in x))
        ho.send(run_dir, "GATE", {"gate": q["gate"], "round": q["round"], "action": action, "words": words, "messageId": "demo-window", "answers": answers, "redo": []})
    return True


def key(q):
    return (q.get("plan"), q.get("gate"), q.get("round"), q.get("question"), q.get("failed"), q.get("attempts"))


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["real", "free"])
    p.add_argument("--name", choices=work.DEMOS, default=work.DEMOS[0])
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    x = work.card(HERE / a.name)
    say("HOGHM DEMO: %s. You are Main: the agents work, you decide.\n" % x["title"])
    say(wrap(x["about"], "") + "\n" + wrap(x["needs"], "") + "\n")
    if not a.mode:
        say("  1 = with real agents (uses your limits)")
        say("  2 = played, no model, about a minute (the agents play a part that is always the same)")
        while a.mode is None:
            a.mode = {"1": "real", "2": "free"}.get(input("\nType 1 or 2 and press Enter: ").strip())
    home, run_dir = prepare(a.mode == "free", a.name)
    plan, _ = ho.load_run(run_dir)
    page = run_dir / "flow.html"
    end = []

    def drive():
        try:
            end.append(ho.Controller(run_dir).run())
        except Exception as e:
            end.append("PROBLEM: %s" % e)
    worker = threading.Thread(target=drive)
    worker.start()
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(x.strip()) for x in sys.stdin], daemon=True).start()
    opened, seen, asked = a.no_browser, 0, set()
    say("\nThe live picture opens in your browser: %s\n" % page)
    log, t0 = ho.EventLog(run_dir / "events.jsonl"), time.time()
    try:
        while True:
            over = not worker.is_alive()
            if not opened and page.exists():
                opened = True
                webbrowser.open(page.as_uri())
            events = log.read()[0]
            for e in events[seen:]:
                text = tell(plan, e)
                if text:
                    say(text)
            seen = len(events)
            if over:
                break
            _, st = ho.load_run(run_dir)
            waiting = [q for q in ho.open_questions(plan, st) if "proposal" not in q and key(q) not in asked]
            if waiting:
                q = waiting[0]
                ask(plan, st, run_dir, q)
                while not lines.empty():
                    lines.get()  # typed before the question: not an answer to it
                while worker.is_alive():
                    try:
                        text = lines.get(timeout=0.3)
                    except queue.Empty:
                        continue
                    if text and answer(plan, run_dir, st, q, text):
                        asked.add(key(q))
                        say()
                        break
            time.sleep(0.2)
    except KeyboardInterrupt:
        say("\nStopping the agents ...")
        ho.send(run_dir, "CTRL", {"command": "stop"})
    worker.join()
    say("\n" + "=" * 78)
    say("  %s after %d seconds." % (end[0].replace("_", " "), time.time() - t0))
    last = [e for e in log.read()[0] if e["event"] == "node-done" and plan.nodes[e["node"]]["kind"] in ho.WORK][-1:]
    for f in [run_dir / "logs" / ("%s-%d.out.txt" % (e["node"], e["attempt"])) for e in last]:
        if f.is_file():
            say("\n" + "\n".join("  " + x for x in f.read_text(encoding="utf-8", errors="replace").splitlines()))
    say("\n  Everything is saved in: %s" % run_dir)
    say("  The start project was not changed; every demo works on a fresh copy.")
    return 0 if end[0] in ("DONE", "ENDED_BY_MAIN", "STOPPED") else 1


if __name__ == "__main__":
    sys.exit(main())
