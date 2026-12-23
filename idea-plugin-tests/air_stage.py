"""Plays Air for the plugin test: offers a plan from a made-up Main chat, and plays the agents' chats. No model, no real Air, its own message folder.
Usage: air_stage.py STAGE-FOLDER PROJECT. An agent works until the file STAGE/go-STEP exists. Ends with the file STAGE/quit, or after 10 minutes."""
import hashlib, json, os, re, subprocess, sys, time, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent; FLOW = HERE.parent / "app"; sys.path.insert(0, str(FLOW))
stage, project = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
hub, play = stage / "hub", stage / "play"
for d in (hub / "agents", hub / "inbox", play, stage / "plan"): d.mkdir(parents=True, exist_ok=True)
os.environ.update(AGENT_RELAY_DATA=str(hub), AIR_PLAY=str(play), HOGHM_AIR_IDE=str(HERE / "fake_air.py"))
import hoghm, hoghm_air as air

short = {"name": "air-test", "title": "Air test", "agents": {"worker": {"agent": "codex"}}, "steps": [
    {"step": "look", "title": "Look at the game", "task": "Write what you see."},
    {"step": "choose", "title": "You choose", "ask": "What should be fixed?", "after": ["look"]},
    {"step": "fix", "title": "Fix it", "task": "Fix it.", "after": ["choose"]}]}
(stage / "plan" / "short.json").write_text(json.dumps(short), encoding="utf-8")
hidden = dict(creationflags=air.NO_WINDOW)
subprocess.run([sys.executable, "-X", "utf8", "-B", str(FLOW / "hoghm.py"), "make", str(stage / "plan" / "short.json")], check=True, **hidden)
chats = {}  # name -> {"status", "step"}


def register(name, status, title):
    air.write(hub / "agents" / (name + ".json"), json.dumps({"name": name, "kind": "codex", "title": title, "project": air.project_key(project), "status": status, "seen": int(time.time() * 1000)}))


def say(sender, to, text):
    mid = "%014d-%s" % (time.time() * 1000, uuid.uuid4().hex[:8]); (hub / "inbox" / to).mkdir(parents=True, exist_ok=True)
    air.write(hub / "inbox" / to / (mid + ".json"), json.dumps({"id": mid, "from": sender, "to": to, "text": text}))


main = "codex-main"; register(main, "idle", "Main")
info = {"controller": "hoghm-test", "mainChat": {"session": "local:main", "chat": main}, "agent": "acp.dynamic.x-messages"}
run = hoghm.new_run(stage / "plan" / "plan.scenario.json", project, air_info=info)
(run / "logs").mkdir(exist_ok=True)
plan = hoghm.load_run(run)[0]
controller = subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(FLOW / "hoghm.py"), "_air-controller", str(run), "--main-session", "local:main", "--main-chat", main,
                               "--main-agent", info["agent"], "--controller", "hoghm-test"], cwd=project, stdout=open(stage / "controller.log", "wb"), stderr=subprocess.STDOUT, **hidden)
(stage / "run.txt").write_text(str(run), encoding="utf-8")
end = time.time() + 600
while time.time() < end and not (stage / "quit").exists():
    for ask in play.glob("*.ask"):
        a = json.loads(ask.read_text(encoding="utf-8")); local, sid = "local:" + uuid.uuid4().hex[:8], uuid.uuid4().hex
        prompt = Path(re.search(r"Read (.+) and do exactly", a[-1]).group(1)); step = re.match(r"(.+)-\d+\.prompt\.md", prompt.name).group(1)
        name = air.name_for("codex", sid); chats[name] = {"status": "working", "step": step, "title": a[-1].splitlines()[0]}
        rows = json.loads((play / "sessions.json").read_text(encoding="utf-8")) if (play / "sessions.json").exists() else []
        rows.append({"resource": local, "title": chats[name]["title"], "_meta": {"x-air-ij": {"agentSessionId": sid}}}); air.write(play / "sessions.json", json.dumps(rows))
        register(name, "working", chats[name]["title"]); ask.unlink()
        air.write(play / (ask.stem + ".answer"), json.dumps({"session": {"localSessionId": local}}))
    for name, c in chats.items():
        for m in (hub / "inbox" / name).glob("*.json") if (hub / "inbox" / name).is_dir() else []: m.unlink()
        if c["status"] == "working" and (stage / ("go-" + c["step"])).exists():
            for o in plan.nodes[c["step"]]["outputs"]:
                f = run / "out" / plan.artifacts[o]["path"]; f.parent.mkdir(parents=True, exist_ok=True); f.write_text("Made by the stand-in for " + c["step"] + ".\n", encoding="utf-8")
            c["status"] = "idle"; say(name, "hoghm-test", "DONE")
        register(name, c["status"], c["title"])
    for m in (hub / "inbox" / main).glob("*.json") if (hub / "inbox" / main).is_dir() else []:
        with open(stage / "main.txt", "a", encoding="utf-8") as f: f.write(json.loads(m.read_text(encoding="utf-8"))["text"] + "\n=====\n")
        m.unlink()
    register(main, "idle", "Main"); time.sleep(.3)
if controller.poll() is None:
    hoghm.send(run, "CTRL", {"command": "stop"})
    try: controller.wait(20)
    except subprocess.TimeoutExpired: controller.kill()
