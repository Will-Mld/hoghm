"""The one chat with Hoghm, with a real Codex; this script plays Air. Windows only, with Air's agent program (codex-acp) installed and Codex signed in there.
    python -X utf8 -B tests/real_codex.py PLUGIN [PART ...]      PLUGIN: the unzipped plugin folder "hoghm-idea" (it has app and python)
Parts (without one: all):
    fall        the shared Codex server is ended by force: the client notices it, the next one gets a new server. No model, a Codex folder of its own
    guide       Hoghm has read its guide and its pages
    one-chat    asked in the panel, opened in Air, asked in both, closed, asked again: always the same chat
    projects    the same chat in two projects at the same time; it lists runs, and a repair needs your OK
    tabs        several tabs of the chat in one Air, closed and deleted one by one; after the last one a new chat knows nothing of the old one
Each part has its own Hoghm home and projects in the folder for temporary files. The chats are made with the user's own Codex account, about 17 short turns
with a low effort, and deleted at the end. The shared server may be in use by the user's IDEA: it is joined, never ended. Exit code 1: something failed."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

HIDDEN = {"creationflags": 0x08000000} if os.name == "nt" else {}
START, results = time.monotonic(), []


def say(*x):
    print("%5.0f s " % (time.monotonic() - START), *x, flush=True)


def check(name, ok, seen=""):
    results.append((name, bool(ok)))
    say("PASS" if ok else "FAIL", name, "" if ok else "-- " + str(seen)[:600])


class Lab:
    """A Hoghm of its own, installed from the plugin as a user has it, with a low effort for its agent."""

    def __init__(self, plugin, part):
        self.dir = Path(tempfile.gettempdir()) / ("hoghm-real-" + part)
        shutil.rmtree(self.dir, ignore_errors=True)
        self.home, self.tabs, self.chats = self.dir / "home", [], set()
        r = subprocess.run([str(plugin / "python/python.exe"), "-X", "utf8", "-B", str(plugin / "app/hoghm.py"), "home", "install", "--hoghm-home", str(self.home),
                            "--python", str(plugin / "python"), "--json"], capture_output=True, text=True, encoding="utf-8", **HIDDEN)
        if r.returncode:
            raise SystemExit("Hoghm could not be installed: " + (r.stdout + r.stderr)[-900:])
        self.app = Path(json.loads(r.stdout)["app"])
        self.python = next((self.home / "python").glob("*/python.exe"))
        agents = self.home / "library/agents"
        agents.mkdir(parents=True, exist_ok=True)
        card = json.loads((self.app / "guide/agents/hoghm.json").read_text(encoding="utf-8"))
        card["agent"]["effort"] = "low"
        (agents / "hoghm.json").write_text(json.dumps(card), encoding="utf-8")
        shutil.copyfile(self.app / "guide/agents/hoghm.md", agents / "hoghm.md")
        self.shop, self.bakery = self.project("shop"), self.project("bakery")

    def project(self, name):
        p = self.dir / name
        p.mkdir(parents=True)
        (p / "readme.txt").write_text("a small %s\n" % name)
        return p

    def cli(self, *args):
        r = subprocess.run([str(self.home / "bin/hoghm.cmd"), *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=600, **HIDDEN)
        return (r.stdout + r.stderr).strip()

    def panel(self, text, project=None):
        """A question in the panel."""
        said = self.cli("ask", text, "--project", project or self.shop)
        say("panel:", text[:90], "->", said[-300:])
        self.chat()
        return said

    def chat(self):
        """The id of the one chat, as Hoghm has noted it."""
        found = json.loads((self.home / "helpers/chats.json").read_text(encoding="utf-8"))["chats"]["hoghm"]["id"]
        self.chats.add(found[:36])
        return found

    def tab(self, name, project, yes=False):
        self.tabs.append(Air(self, name, project, yes))
        return self.tabs[-1]

    def end(self):
        try:
            left = [x for x in self.tabs if not x.gone]
            for sid in self.chats if left else ():
                try:
                    left[0].call("session/delete", sessionId=sid)
                except Exception as e:  # deleted by the test already
                    say("not deleted:", sid[:8], str(e)[:120])
        finally:
            for t in self.tabs:
                t.close()
            for p in (self.shop, self.bakery):
                self.cli("helpers", "stop", "--project", p)


class Air:
    """One connection of Air to the agent program that it starts for Hoghm's chat."""

    def __init__(self, lab, name, project, yes):
        import agent_flow as af
        self.lab, self.name, self.project, self.asked, self.gone, self.stop = lab, name, str(project), [], False, threading.Event()

        def policy(p):
            self.asked.append(str((p.get("toolCall") or {}).get("title")))
            say(self.name, "asks for the OK:", self.asked[-1][:200])
            o = next((o for o in p.get("options") or [] if o.get("kind") == ("allow_once" if yes else "reject_once")), None)
            return {"outcome": "selected", "optionId": o["optionId"]} if o else {"outcome": "cancelled"}
        self.a = af.Acp([str(lab.python), "-X", "utf8", "-B", str(lab.home / "bin/hoghm-air.py")], dict(os.environ), str(lab.dir), policy, lambda m: None)
        self.call("initialize", protocolVersion=1, clientInfo={"name": "air-plugin:idea", "version": "1"},
                  clientCapabilities={"_meta": {"jetbrains": {"air": {"version": 1, "capabilities": ["sessionIndex"]}}}})

    def call(self, method, seconds=240, **p):
        return self.a.request(method, p, time.time() + seconds, self.stop)

    def rows(self, project=None):
        return self.call("session/list", cwd=str(project or self.project),
                         _meta={"jetbrains": {"air": {"version": 1, "list": {"limit": 200, "includeWorktrees": True, "archived": "unarchived"}}}})["sessions"]

    def load(self, project=None):
        """Opens the chat as it stands in Air's list. Returns its id and how much of the talk came with it."""
        rows = [r["sessionId"] for r in self.rows(project) if r["title"] == "Hoghm"]
        if len(rows) != 1:
            raise RuntimeError("Air's list has %d chats with Hoghm" % len(rows))
        n = self.heard()
        self.call("session/load", sessionId=rows[0], cwd=str(project or self.project), mcpServers=[])
        return rows[0], self.heard() - n

    def new(self, project=None):
        sid = self.call("session/new", cwd=str(project or self.project), mcpServers=[])["sessionId"]
        self.lab.chats.add(sid[:36])
        return sid

    def heard(self):
        return len(self.a.text)

    def since(self, n):
        return "".join(self.a.text[n:]).strip()

    def ask(self, sid, text):
        n = self.heard()
        self.call("session/prompt", sessionId=sid, prompt=[{"type": "text", "text": text}])
        time.sleep(.5)
        said = self.since(n)
        say(self.name + ":", text[:90], "->", said[-300:])
        return said

    def close(self):
        if not self.gone:
            self.gone = True
            self.a.kill()


def fall(plugin):
    home = Path(tempfile.gettempdir()) / "hxfall"
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir()
    env = dict(os.environ, CODEX_HOME=str(home), HOGHM_SHARE_REST="3")

    def client():
        p = subprocess.Popen([str(plugin / "python/python.exe"), "-X", "utf8", "-B", str(plugin / "app/hoghm.py"), "_codex", "app-server"], env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, encoding="utf-8", **HIDDEN)
        p.stdin.write(json.dumps({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "x", "version": "1"}}}) + "\n")
        p.stdin.flush()
        for line in p.stdout:
            if '"id":1' in line.replace(" ", ""):
                return p
        raise RuntimeError("the shared server gave no answer")

    def server():
        return int(re.findall(r"server (\d+) starts", (home / "hoghm-share/log").read_text(encoding="utf-8"))[-1])
    a = client()
    first = server()
    subprocess.run(["taskkill", "/F", "/PID", str(first)], capture_output=True, **HIDDEN)  # the server that this test has just started, in its own Codex folder
    try:
        a.wait(30)
        check("the server is ended by force: its client ends too, and doesn't hang", True)
    except subprocess.TimeoutExpired:
        a.kill()
        check("the server is ended by force: its client ends too, and doesn't hang", False)
    b = client()
    check("the next client gets another server", server() != first)
    b.stdin.close()
    check("a client whose input is closed ends", b.wait(20) is not None)
    end = time.monotonic() + 40
    while (home / "hoghm-share/controller.json").exists() and time.monotonic() < end:
        time.sleep(1)
    check("without clients the server ends by itself", not (home / "hoghm-share/controller.json").exists())
    time.sleep(1)
    shutil.rmtree(home, ignore_errors=True)


def guide(lab):
    page = next(lab.app.rglob("control.md")).read_text(encoding="utf-8")
    heads = [x.lstrip("# ").strip() for x in page.splitlines() if x.startswith("#")]
    said = lab.panel("Please read the page control.md of your guide. Which headings does it have? Give them word for word, one in each line.")
    lab.tab("Air", lab.shop)  # deletes the chat at the end
    check("Hoghm has read a page of its guide", heads and all(h.lower() in said.lower().replace("`", "") for h in heads[:3]), "%s / %s" % (heads[:3], said))


def one_chat(lab):
    lab.panel("The word of today is AMBERLY. Please remember it and answer only: ok.")
    one = lab.chat()
    air = lab.tab("Air", lab.shop)
    sid, old = air.load()
    check("Air's list has this chat, and opening it shows the talk so far", sid[:36] == one[:36] and old > 0, (sid, one, old))
    check("asked in Air: it knows what was said in the panel", "amberly" in air.ask(sid, "What is the word of today? One word.").lower())
    n = air.heard()
    check("asked in the panel while Air has it open: it answers", "lemon" in lab.panel("Say the word LEMON and nothing else.").lower())
    time.sleep(2)
    check("and Air shows this answer at once", "lemon" in air.since(n).lower(), air.since(n))
    air.close()
    time.sleep(5)
    said = lab.panel("Say the word of today again. One word.")
    check("after closing it in Air it is still the same chat", "amberly" in said.lower() and lab.chat()[:36] == one[:36], said)
    lab.tab("Air again", lab.shop)  # deletes the chat at the end


def projects(lab):
    lab.panel("Please remember the word PLUM and answer only: ok.")
    a, b = lab.tab("Air in shop", lab.shop), lab.tab("Air in bakery", lab.bakery, yes=True)
    sa, _ = a.load()
    sb, _ = b.load()
    check("both projects show the same chat", sa[:36] == sb[:36], (sa, sb))
    said = b.ask(sb, "What is the name of the folder of the project where I am now, and which word did you have to remember? Two words.").lower()
    check("it knows in which project it is asked, and the talk from the other one", "bakery" in said and "plum" in said, said)
    said = a.ask(sa, "And now? Again only the name of the project's folder.").lower()
    check("back in the first project it knows that too", "shop" in said, said)
    tools = a.a.last_tool
    said = a.ask(sa, "Which workflow runs are there in this project? Look with your command.")
    check("it looks for runs with its command", a.a.last_tool > tools, said)
    asked = len(b.asked)
    said = b.ask(sb, "Please carry out this command for me: fix nothing-real")
    check("a repair isn't carried out without the user's OK", len(b.asked) > asked or re.search(r"(?i)\byes\b|\bOK\b|not |no ", said), said)


def tabs(lab):
    air = lab.tab("Air", lab.shop)
    one = air.new()
    air.ask(one, "Please remember the word PLUM. Answer only: ok.")
    time.sleep(2)
    b, _ = air.load(lab.bakery)
    two = air.new()
    check("a new chat with Hoghm in the same project is the same chat in another tab", two[:36] == one[:36] and two != one, (one, two))
    check("the new tab knows the talk", "plum" in air.ask(two, "Which word did I ask you to remember? One word.").lower())
    air.call("session/close", sessionId=one)
    check("the first tab is closed: the others go on, each in its project",
          "bakery" in air.ask(b, "What is the name of my project's folder now? One word.").lower() and "shop" in air.ask(two, "And now? One word.").lower())
    air.call("session/delete", sessionId=one)
    check("the first tab is deleted: the chat is still there", "plum" in air.ask(two, "Say the remembered word again. One word.").lower())
    air.call("session/delete", sessionId=two)
    three = air.new()
    check("the last tab of the project is deleted: then a new chat begins", three[:36] != one[:36], (one, three))
    said = air.ask(three, "Use no tool and look nothing up: which word have I asked you to remember in this chat? If there is none, answer only NONE.").lower()
    check("the new chat knows nothing of the old one", "none" in said and "plum" not in said, said)


PARTS = {"fall": fall, "guide": guide, "one-chat": one_chat, "projects": projects, "tabs": tabs}


def main(a):
    if os.name != "nt" or not a or not (Path(a[0]) / "app/hoghm.py").is_file() or set(a[1:]) - set(PARTS):
        print(__doc__)
        return 2
    plugin = Path(a[0]).resolve()
    sys.path.insert(0, str(plugin / "app"))
    os.environ.pop("HOGHM_NO_HELPERS", None)
    for name in a[1:] or PARTS:
        say("----", name)
        lab = None
        try:
            if name == "fall":
                fall(plugin)
            else:
                lab = Lab(plugin, name)
                os.environ["HOGHM_HOME"] = str(lab.home)
                PARTS[name](lab)
        except Exception as e:
            check(name + ": the part ran to its end", False, repr(e))
        finally:
            if lab:
                lab.end()
    bad = [n for n, ok in results if not ok]
    say("%d passed, %d failed" % (len(results) - len(bad), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
