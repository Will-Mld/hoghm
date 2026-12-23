"""Real Codex, played Air: one chat with Hoghm, several tabs of it, two projects; one tab closed, then deleted.  python talk.py PACK FOLDER CODEX-FOLDER
Needs a signed-in Codex; its own test chats are deleted at the end. The last line is OK or WRONG."""
import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path

pack, work, codex = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).expanduser().resolve()
t0, home, wrong, WIN = time.time(), work / "home", [], os.name == "nt"


def say(*x):
    print("%5.1f" % (time.time() - t0), *x, flush=True)


def check(what, good, seen=""):
    say("right:" if good else "NOT RIGHT:", what, "" if good else seen)
    if not good:
        wrong.append(what)


shutil.rmtree(work, ignore_errors=True)
home.mkdir(parents=True)
os.environ["HOGHM_HOME"] = str(home)
python = ["--python", str(pack / "python")] if WIN else []
r = subprocess.run([str(pack / "python/python.exe") if WIN else sys.executable, "-X", "utf8", "-B", str(pack / "app/hoghm.py"), "home", "install", *python, "--json"], capture_output=True, text=True)
say("install", r.stdout.strip(), r.stderr[-600:])
x = json.loads(r.stdout)
app = Path(x["app"])
(home / "settings.json").write_text(json.dumps({"codexHome": str(codex)}))
sys.path.insert(0, str(app))
import agent_flow as af  # noqa: E402

card = json.loads((app / "guide/agents/hoghm.json").read_text(encoding="utf-8"))
card["agent"]["effort"] = "low"
(home / "library/agents").mkdir(parents=True)
(home / "library/agents/hoghm.json").write_text(json.dumps(card))
shutil.copyfile(app / "guide/agents/hoghm.md", home / "library/agents/hoghm.md")
shop, bakery = work / "shop", work / "bakery"
for p in (shop, bakery):
    p.mkdir()
    (p / "readme.txt").write_text("a small %s\n" % p.name)


def no(p):
    o = next((o for o in p.get("options") or [] if o.get("kind") == "reject_once"), None)
    return {"outcome": "selected", "optionId": o["optionId"]} if o else {"outcome": "cancelled"}


air, stop = af.Acp([x["python"], "-X", "utf8", "-B", str(home / "bin/hoghm-air.py")], dict(os.environ), str(work), no, lambda m: say("air", str(m)[:200])), threading.Event()


def call(method, **p):
    return air.request(method, p, time.time() + 200, stop)


def rows(p):
    return call("session/list", cwd=str(p), _meta={"jetbrains": {"air": {"version": 1, "list": {"limit": 200, "includeWorktrees": True, "archived": "unarchived"}}}})["sessions"]


def ask(sid, text):
    n = len(air.text)
    call("session/prompt", sessionId=sid, prompt=[{"type": "text", "text": text}])
    time.sleep(0.5)
    said = "".join(air.text[n:]).strip()
    say("asked:", text, "->", said[-300:])
    return said.upper()


open_chats = set()
try:
    call("initialize", protocolVersion=1, clientCapabilities={"_meta": {"jetbrains": {"air": {"version": 1, "capabilities": ["sessionIndex"]}}}}, clientInfo={"name": "air-plugin:idea", "version": "1"})
    one = call("session/new", cwd=str(shop), mcpServers=[])["sessionId"]
    open_chats.add(one)
    ask(one, "Please remember the word PLUM. Answer only: ok.")
    time.sleep(2)
    a, b = rows(shop), rows(bakery)
    check("the chat stands in the list of both projects as Hoghm", [y["title"] for y in a + b] == ["Hoghm", "Hoghm"], str([(y["title"]) for y in a + b]))
    other = b[0]["sessionId"]
    call("session/load", sessionId=other, cwd=str(bakery), mcpServers=[])
    two = call("session/new", cwd=str(shop), mcpServers=[])["sessionId"]
    open_chats.add(two)
    check("a new chat is one more tab of the same chat", two != one and two[:36] == one[:36], two)
    said = ask(two, "Which word did I ask you to remember? One word.")
    check("the new tab knows the word", "PLUM" in said, said)  # every open tab hears the answer, so its pieces come several times
    call("session/close", sessionId=one)
    check("after closing the first tab the other project goes on", "BAK" in ask(other, "In which project am I now? One word."))
    call("session/delete", sessionId=one)
    open_chats.discard(one)
    check("after deleting the first tab the second goes on", "SHOP" in ask(two, "And in which project now? One word."))
    call("session/delete", sessionId=two)
    open_chats.discard(two)
    check("with the last tab the chat is gone", rows(shop) == [] and rows(bakery) == [])
except Exception as e:  # noqa: whatever it is, the test says no and cleans up
    check("the talk goes through", False, repr(e)[:600])
finally:
    for sid in open_chats:
        try:
            call("session/delete", sessionId=sid)
        except Exception as e:  # noqa
            say("a test chat could not be deleted:", repr(e)[:200])
    air.kill()
    subprocess.run([x["python"], "-X", "utf8", "-B", str(app / "hoghm.py"), "helpers", "stop", "--project", str(shop)], capture_output=True)
    for _ in range(90):
        if not (codex / "hoghm-share/controller.json").exists():
            break
        time.sleep(1)
    check("the shared server ends by itself", not (codex / "hoghm-share/controller.json").exists())
print("WRONG: " + "; ".join(wrong) if wrong else "OK: the talk went as it should, %d s" % (time.time() - t0), flush=True)
sys.exit(1 if wrong else 0)
