"""A small fake ACP agent for tests. It reads lines starting with 'FAKE:' in the prompt.

Directives (one per line):
  FAKE: sleep N                  wait N seconds
  FAKE: sleep_if_no FLAG N       wait N seconds unless the file FLAG exists
  FAKE: write PATH TEXT...       write TEXT to PATH
  FAKE: lines PATH A | B | C     write the lines A, B, C to PATH
  FAKE: copy FROM TO             copy a file (TO may be in double quotes too)
A path with spaces as the first argument goes in double quotes.
  FAKE: stamp PATH               write {"start":..,"end":..} (unix time) to PATH
  FAKE: crash                    exit with code 3 at once
  FAKE: crash_unless FLAG        exit with code 3 unless the file FLAG exists
  FAKE: hang                     never answer
  FAKE: ask_write PATH           ask permission to edit PATH; write "allowed" there only if allowed
  FAKE: ask_read PATH            ask permission to read PATH (no file is written)
  FAKE: spawn PIDFILE            start a child process (sleeps 300 s); write "agentpid childpid" to PIDFILE
  FAKE: ask_exec                 ask permission to run a command
  FAKE: rmw PATH LINE HOLD TEXT  read PATH now, wait HOLD seconds, put TEXT in line LINE (1 = first) of what was read, write the whole file back (what an agent does that edits from its memory)
                                 HOLD can also be FLAG1+FLAG2: after reading make the file FLAG1, then wait for the file FLAG2
  FAKE: wait FLAG                wait until this file exists (at most 60 seconds)
  FAKE: rm PATH                  delete a file
  FAKE: mv FROM TO               rename a file
  These three report the texts before and after, like Codex does with its patch tool. rmw_sh, rm_sh, mv_sh report only a command with the names of the files.
  rmw_quiet, rm_quiet, mv_quiet report nothing (a script that the agent wrote). rmw_ask, rm_ask, mv_ask ask permission first, with the paths and texts (like Claude does). If SF_TRACE is a file, the times of reading and writing are added to it.
  FAKE: json {"write": PATH, "text": TEXT, "sleep": N}   write TEXT to PATH after N seconds; spaces are fine
  FAKE: json "PATH" {"text": TEXT}  the same; for a path that a plan fills in, which isn't JSON on Windows (C:\\...)
Talking (Hoghm, stage 2):
  FAKE: notes PATH               from now on add every later prompt and every tool result to PATH
  FAKE: tool NAME {JSON}         call a tool of the MCP server that the controller gave. "{id}" = id of the newest message in this prompt
  FAKE: later DIRECTIVE          do it when the next message arrives
  FAKE: refused :: DIRECTIVE     do it only when the tool call before it was refused
  FAKE: unless TEXT :: DIRECTIVE do it only when TEXT is not in the prompt (FAKE lines don't count); "only TEXT ::" is the opposite
  FAKE: forget                   from now on this session can't be opened again
  FAKE: answer TEXT              the last words of this turn ("|" = new line, "{how}" = new or again: did it get the whole introduction of a helper?)
With --keep it can open an old session again and knows the FAKE lines of each step that it has worked on there.
Lines of a message from another agent start with '> ' and are obeyed too. With --steer it takes messages while it works.
"""
import json, os, queue, re, shutil, subprocess, sys, tempfile, threading, time, uuid

STEER, KEEP = "--steer" in sys.argv, "--keep" in sys.argv
SESSIONS = os.path.join(tempfile.gettempdir(), "hoghm-fake-sessions")
mine = [None]  # the file of this session
sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
inbox, steered, notes, servers, tools, later, refused = queue.Queue(), [], [None], [], [], [], [False]
said = [None]


def read():
    for line in sys.stdin:
        inbox.put(json.loads(line))
    inbox.put(None)


def send(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()


def note(kind, text):
    if notes[0]:
        with open(notes[0], "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (kind, text))


def take(timeout=None, working=True):
    """The next message from the controller. While working, a steering message is accepted here."""
    while True:
        m = inbox.get(timeout=timeout) if timeout is None or timeout > 0 else inbox.get_nowait()
        if m is None:  # the controller is gone
            if working:
                continue  # a busy agent doesn't notice: the controller must end it later
            os._exit(0)
        if m.get("method") == "_session/steering":
            send({"jsonrpc": "2.0", "id": m["id"], "result": {"outcome": "injected" if working else "promptRequired"}})
            if working:
                steered.append("".join(p.get("text", "") for p in m["params"]["prompt"]))
                return m
            continue
        return m


def pause(secs):
    end = time.time() + secs
    while time.time() < end:
        try:
            take(max(0.001, min(1.0, end - time.time())))
        except queue.Empty:
            pass
        obey_steered()


def wait_for(flag):
    end = time.time() + 60
    while not os.path.exists(flag) and time.time() < end:
        pause(0.05)


def obey_steered():
    while steered:
        text = steered.pop(0)
        note("STEERED", text)
        run(text)


calls = [0]


def report(kind, title, content=None, done=True):
    """Tell the controller about a tool call, like the real programs."""
    calls[0] += 1
    one = "call-%d" % calls[0]
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {"sessionUpdate": "tool_call", "toolCallId": one, "title": title, "kind": kind, "status": "in_progress",
                                                                                                  **({"content": content} if content else {})}}})
    return lambda ok=True: send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {"sessionUpdate": "tool_call_update", "toolCallId": one, "status": "completed" if ok else "failed"}}})


def diff(path, old, new, kind="update"):
    return {"type": "diff", "path": path, "oldText": old, "newText": new, "_meta": {"kind": kind}}


def text_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


pending = {}
def ask(title, kind, path=None, content=None):
    rid = 9000 + len(pending)
    tool = {"toolCallId": "t%d" % rid, "title": title, "kind": kind}
    if content:
        tool["content"] = content
    if path:
        tool["locations"] = [{"path": p} for p in ([path] if isinstance(path, str) else path)]
    send({"jsonrpc": "2.0", "id": rid, "method": "session/request_permission", "params": {"sessionId": "s1", "toolCall": tool,
          "options": [{"optionId": "yes", "name": "Allow", "kind": "allow_once"}, {"optionId": "no", "name": "Reject", "kind": "reject_once"}]}})
    while True:
        m = take()
        if m.get("id") == rid and "result" in m:
            o = m["result"]["outcome"]
            return o.get("outcome") == "selected" and o.get("optionId") == "yes"


def tool(name, args):
    """A very small MCP client."""
    if not tools:
        s = servers[0]
        kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
        p = subprocess.Popen([s["command"], *s["args"]], env=dict(os.environ, **{e["name"]: e["value"] for e in s["env"]}), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True, encoding="utf-8", **kw)
        tools.append(p)
        rpc(p, "initialize", {"protocolVersion": "2025-06-18"})
        assert name in [t["name"] for t in rpc(p, "tools/list", {})["tools"]] + ["wrong"]
    r = rpc(tools[0], "tools/call", {"name": name, "arguments": args})
    note("TOOL", "%s %s: %s" % (name, "ERROR" if r["isError"] else "ok", r["content"][0]["text"]))
    refused[0] = bool(r["isError"])


def rpc(p, method, params):
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n"); p.stdin.flush()
    return json.loads(p.stdout.readline())["result"]


def sf_trace(**kw):
    if os.environ.get("SF_TRACE"):
        with open(os.environ["SF_TRACE"], "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(kw, t=time.time(), step=said_step[0])) + "\n")


said_step = [None]


def run(prompt):
    t0 = time.time()
    said_step[0] = (re.findall(r"^You work on step '([^']+)'", prompt, re.M) or [None])[0]
    ids = re.findall(r"^\[Message (m\d+) from", prompt, re.M)
    without = "\n".join(x for x in prompt.splitlines() if not x.startswith("FAKE:"))  # the prompt without the directives themselves
    planned = ["FAKE: " + x for x in later]
    later.clear()
    for line in prompt.splitlines() + planned:
        line = line[2:] if line.startswith("> ") else line
        if not line.startswith("FAKE:"):
            continue
        line = line[5:].strip()
        if line.startswith("unless "):
            text, line = line[7:].split(" :: ", 1)
            if text in without:
                continue
        if line.startswith("only "):
            text, line = line[5:].split(" :: ", 1)
            if text not in without:
                continue
        if line.startswith("refused :: "):
            if not refused[0]:
                continue
            line = line[11:]
        a = line.split(" ", 2)
        cmd = a[0]
        if len(a) > 1 and a[1].startswith('"'):
            _, first, rest = line.split('"', 2)
            a = [cmd, first, rest.strip()]
        if cmd == "sleep":
            pause(float(a[1]))
        elif cmd == "wait":
            wait_for(a[1])
        elif cmd == "sleep_if_no":
            if not os.path.exists(a[1]):
                pause(float(a[2]))
        elif cmd == "write":
            open(a[1], "w").write(a[2] if len(a) > 2 else "x")
        elif cmd == "lines":
            with open(a[1], "w", encoding="utf-8") as f:
                f.write("\n".join(x.strip() for x in a[2].split(" | ")) + "\n")
        elif cmd.split("_")[0] in ("rmw", "rm", "mv"):
            base, way = (cmd + "_").split("_")[:2]
            path, kind = a[1], {"rmw": "edit", "rm": "delete", "mv": "move"}[base]
            if base == "rmw":
                nr, hold, text = a[2].split(" ", 2)
                held = text_of(path).split("\n")
                sf_trace(act="read", file=path)
                if "+" in hold:
                    first, second = hold.split("+")
                    open(first, "w").close()
                    wait_for(second)
                else:
                    pause(float(hold))
                held[int(nr) - 1] = text
                after = "\n".join(held)
                content = [diff(path, text_of(path), after)]
            elif base == "rm":
                content = [diff(path, text_of(path), "", "delete")]
            else:
                content = [diff(a[2], text_of(path), text_of(path))]
            if way == "ask" and not ask("%s %s" % (base, path), kind, [path] + ([a[2]] if base == "mv" else []), content if base == "rmw" else None):
                continue
            end = report("edit", "Editing files", content) if not way else report("execute", "%s %s" % ({"rmw": "sed -i", "rm": "rm", "mv": "mv"}[base], " ".join([path] + ([a[2]] if base == "mv" else [])))) if way == "sh" else None
            try:
                if base == "rmw":
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(after)
                elif base == "rm":
                    os.remove(path)
                else:
                    os.rename(path, a[2])
            except OSError:
                if end:
                    end(False)
                raise
            if end:
                end()
            sf_trace(act="write" if base == "rmw" else base, file=path)
        elif cmd == "copy":
            shutil.copyfile(a[1], a[2].strip('"'))
        elif cmd == "json":
            j = dict(json.loads(a[2]), write=a[1]) if line[5:].startswith('"') else json.loads(line[5:])
            pause(j.get("sleep", 0))
            with open(j["write"], "w", encoding="utf-8") as f:
                f.write(j["text"])
        elif cmd == "stamp":
            open(a[1], "w").write(json.dumps({"start": t0, "end": time.time()}))
        elif cmd == "crash":
            os._exit(3)
        elif cmd == "crash_unless":
            if not os.path.exists(a[1]):
                os._exit(3)
        elif cmd == "spawn":
            kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
            c = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], **kw)
            open(a[1], "w").write("%d %d" % (os.getpid(), c.pid))
        elif cmd == "hang":
            pause(10 ** 6)
        elif cmd == "ask_write":
            if ask("edit " + a[1], "edit", a[1]):
                open(a[1], "w").write("allowed")
        elif cmd == "ask_read":
            ask("read " + a[1], "read", a[1])
        elif cmd == "ask_exec":
            ask("run rm -rf", "execute")
        elif cmd == "answer":
            said[0] = line[7:].replace("|", "\n").replace("{how}", "new" if "You are the helper" in prompt else "again")
        elif cmd == "forget":
            os.remove(mine[0])
        elif cmd == "opened":  # as if the user looks at this chat in Air from now on
            open(mine[0] + ".open", "w").close()
        elif cmd == "halfway":  # a note on the way, a tool, and then the turn ends without an answer
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": line[8:]}}}})
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {"sessionUpdate": "tool_call", "toolCallId": "h1", "title": "refused", "kind": "read", "status": "failed"}}})
            said[0] = False
        elif cmd == "later":
            later.append(line[6:])
        elif cmd == "notes":
            notes[0] = a[1]
        elif cmd == "tool":
            tool(a[1], json.loads((a[2] if len(a) > 2 else "{}").replace('"{id}"', '"%s"' % (ids[-1] if ids else "none"))))
    try:
        while True:
            take(0)  # what came at the very end of the turn
    except queue.Empty:
        pass
    obey_steered()


threading.Thread(target=read, daemon=True).start()
first = True
while True:
    m = take(working=False)
    mid, meth = m.get("id"), m.get("method")
    if meth == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentInfo": {"name": "fake", "version": "0"}, "_meta": {"steering": {"supported": STEER}},
              **({"agentCapabilities": {"sessionCapabilities": {"resume": {}, "fork": {}}}} if KEEP else {})}})
    elif meth == "session/new":
        servers[:] = m["params"].get("mcpServers") or []
        sid = "s-" + uuid.uuid4().hex if KEEP else "s1"
        mine[0] = os.path.join(SESSIONS, sid)
        if KEEP:  # it is there before anybody hears of it: the controller can be killed right after
            os.makedirs(SESSIONS, exist_ok=True)
            with open(mine[0], "w", encoding="utf-8") as f:
                f.write("{}")
        send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": sid}})
    elif meth == "session/resume" and KEEP:
        servers[:] = m["params"].get("mcpServers") or []
        mine[0] = os.path.join(SESSIONS, m["params"]["sessionId"])
        known, locked = os.path.isfile(mine[0]), os.path.isfile(mine[0] + ".open")  # .open: as if Air had it open
        send({"jsonrpc": "2.0", "id": mid, **({"result": {}} if known and not locked else
              {"error": {"code": -32600, "message": "This Codex session is in use by another Codex client", "data": {"reason": "thread_active_writer"}}} if known else {"error": {"code": -32002, "message": "no such session"}})})
    elif meth == "session/fork" and KEEP and not os.path.isfile(os.path.join(SESSIONS, "no-copies")):
        sid = "s-" + uuid.uuid4().hex
        shutil.copyfile(os.path.join(SESSIONS, m["params"]["sessionId"]), os.path.join(SESSIONS, sid))
        send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": sid}})
    elif meth == "session/set_config_option":
        send({"jsonrpc": "2.0", "id": mid, "result": {"configOptions": []}})
    elif meth == "session/prompt":
        text = "".join(p.get("text", "") for p in m["params"]["prompt"])
        if not first:
            note("PROMPT", text)
        before = ""
        if first and KEEP:  # what it knows of this session: the task of each step
            step, tasks = (re.findall(r"^You work on step '([^']+)'", text, re.M) or ["?"])[0], {}
            if os.path.isfile(mine[0]):
                with open(mine[0], encoding="utf-8") as f:
                    tasks = json.load(f)
            if "the task is the same" in text:
                if step not in tasks:  # it was cut off before it had read the task: it reads the file, as the text says
                    with open(re.search(r"Its whole text is in (.+?): read it again", text)[1], encoding="utf-8") as f:
                        tasks[step] = [x for x in f.read().splitlines() if x.startswith("FAKE:")]
                before = "\n".join(tasks[step]) + "\n"
            else:
                tasks[step] = [x for x in text.splitlines() if x.startswith("FAKE:")]
                os.makedirs(SESSIONS, exist_ok=True)
                with open(mine[0] + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(tasks, f)
                os.replace(mine[0] + ".tmp", mine[0])
        first = False
        run(before + text)
        if said[0] is not False:
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "s1", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": said[0] or "done (fake)"}}}})
        said[0] = None
        send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
    elif meth in ("session/close",):
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif mid is not None and meth:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no"}})
sys.stdout.flush()
os._exit(0)  # Python before 3.13 can crash at its end when a thread is just beginning
