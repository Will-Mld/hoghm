"""A real Main chat, with the real messages program (agent-relay) and the real codex-acp; this script stands in Air's place.
Made by `main`, listed for the project, loaded, in the hub, gets a message of a run, writes CONTEXT.md; a fresh one (--new) goes on from it.
Every result goes into main-real.json at once, so a lost machine loses nothing that was found. Model: what "Codex + messages" uses by default (gpt-6.2-sol low without a setting).
Linux, with Air's codex-acp in ~/.cache and a Codex that is signed in at CODEX_HOME (without it ~/.codex). One model call for each of five turns:
    python3 -B tests/real_main.py FOLDER          FOLDER: an empty folder for the test (its own home, hub and project); HOGHM_APP: another Hoghm than this one"""
import json, os, sys, threading, time
from pathlib import Path

L = Path(sys.argv[1]).resolve()
APP, T, REAL = Path(os.environ.get("HOGHM_APP") or Path(__file__).resolve().parent.parent / "app"), L / "t-main", Path.home()
CODEX = os.environ.get("CODEX_HOME") or str(REAL / ".codex")
sys.path.insert(0, str(APP))
os.environ.update(HOME=str(T / "home"), XDG_CACHE_HOME=str(REAL / ".cache"), AGENT_RELAY_DATA=str(T / "hub"), HOGHM_NO_HELPERS="1", CODEX_HOME=CODEX)
import agent_flow as af  # noqa: E402
import hoghm_air as air  # noqa: E402
import hoghm_bus as bus  # noqa: E402
import hoghm_work as work  # noqa: E402

out, stop = {}, threading.Event()


def note(k, v):
    out[k] = v
    (L / "main-real.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(time.strftime("%H:%M:%S"), k, json.dumps(v, ensure_ascii=False)[:600], flush=True)


def wait_for(fn, secs):
    end = time.time() + secs
    while time.time() < end:
        r = fn()
        if r:
            return r
        time.sleep(1)
    return None


node, js = bus.agent_command("codex")
relay = APP / "agent-relay/agent-relay.mjs"
entry = {"command": node, "args": [str(relay), "codex"], "env": {"CODEX_HOME": CODEX, "AGENT_RELAY_DATA": str(T / "hub"), "AGENT_RELAY_ADAPTER": js}}
(T / "home/.jetbrains").mkdir(parents=True, exist_ok=True)
(T / "home/.jetbrains/acp.json").write_text(json.dumps({"agent_servers": {"Codex + messages": entry}}), encoding="utf-8")
project = T / "games"
project.mkdir(parents=True, exist_ok=True)
note("model", work.default_model())

x = work.open_it("checkers", project)
w = Path(x["folder"])
note("workspace", {k: x[k] for k in ("folder", "title", "project")})
t0 = time.time()
m = work.main_chat(w, project)
note("made", dict(m, seconds=round(time.time() - t0)))
sid = m["session"]

# Air's place: the relay with codex-acp behind it, as Air starts "Codex + messages"
log = open(T / "air-client.log", "a", encoding="utf-8")


def in_air():
    """Air's place, with the model of Main: without it Codex goes on with the default of this PC (a bigger one on the cloud machine)."""
    a = af.Acp([node, str(relay), "codex"], dict(os.environ, **entry["env"], CODEX_CONFIG=json.dumps({"model": "gpt-6.2-sol", "model_reasoning_effort": "low", "notify": []})), str(project), lambda p: {"outcome": "selected", "optionId": next((o["optionId"] for o in p.get("options") or [] if o.get("kind", "").startswith("allow")), "allow")},
               lambda s: log.write("%s %s\n" % (af.now(), s)) and log.flush())
    a.request("initialize", {"protocolVersion": 1, "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}}, "clientInfo": {"name": "air-in-a-test", "version": "1"}}, time.time() + 60, stop)
    return a


acp = in_air()
try:
    rows = acp.request("session/list", {"cwd": str(project)}, time.time() + 60, stop).get("sessions") or []
    mine = next((r for r in rows if r.get("sessionId") == sid), None)
    note("listed", {"found": bool(mine), "title": (mine or {}).get("title"), "cwd": (mine or {}).get("cwd"), "chats": len(rows)})
    acp.request("session/load", {"sessionId": sid, "cwd": str(project), "mcpServers": []}, time.time() + 120, stop)
    chat = air.name_for("codex", sid)
    card = wait_for(lambda: (T / "hub/agents" / (chat + ".json")).is_file() and json.loads((T / "hub/agents" / (chat + ".json")).read_text(encoding="utf-8")), 30)
    note("in hub", {"chat": chat, "project": (card or {}).get("project"), "same project": (card or {}).get("project") == air.project_key(project), "title": (card or {}).get("title")})

    run = air.Relay("hoghm-test", air.project_key(project), "Three agents play checkers")
    run.register()
    since = len(acp.text)
    run.send(chat, "A test message of the run: please answer only with the word RECEIVED, and start nothing.")
    replies = lambda: [json.loads(f.read_text(encoding="utf-8")).get("text", "")[:200] for f in (T / "hub/inbox/hoghm-test").glob("*.json")]  # noqa: E731
    after = lambda: "".join(acp.text[since:]).split("start nothing.", 1)[-1]  # what the chat says after the message that the relay shows  # noqa: E731
    got = wait_for(lambda: "RECEIVED" in after() or any("RECEIVED" in r for r in replies()), 240)
    note("message of a run", {"answered": bool(got), "shown and said": "".join(acp.text[since:])[-400:], "to the run": replies()})
    run.close()

    wait_for(lambda: False, 5)
    since = len(acp.text)
    acp.request("session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": "Before we start: I say that Black will win. That is my decision. Write it down for later Main chats as your guide says, and don't start the plan yet."}]}, time.time() + 300, stop)
    context = (w / "CONTEXT.md").read_text(encoding="utf-8")
    note("context written", {"has Black": "Black will win" in context or "Black wins" in context or "bet" in context.lower() and "Black" in context, "context": context[-600:], "said": "".join(acp.text[since:])[-400:]})
finally:
    acp.kill()

t0 = time.time()
m2 = work.main_chat(w, project, again=True)
note("fresh one", dict(m2, seconds=round(time.time() - t0), knows=("Black" in (m2["said"] or "")), before=json.loads((w / "main.json").read_text(encoding="utf-8"))["before"]))
acp = in_air()  # its first words need not name it: asked, it must know
try:
    acp.request("session/load", {"sessionId": m2["session"], "cwd": str(project), "mcpServers": []}, time.time() + 120, stop)
    since = len(acp.text)
    acp.request("session/prompt", {"sessionId": m2["session"], "prompt": [{"type": "text", "text": "Who did I say will win the game? One sentence, and start nothing."}]}, time.time() + 240, stop)
    said = "".join(acp.text[since:])
    note("asked the new one", {"knows": "black" in said.lower(), "said": said[-400:]})
finally:
    acp.kill()
note("done", True)
