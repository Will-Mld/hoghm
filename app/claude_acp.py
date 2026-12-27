"""Claude Code as an agent of Hoghm. Towards the controller this speaks the agent protocol (ACP), like the programs of the other agents.
Behind it runs the user's own, unchanged 'claude' program with its documented options ('claude -p', JSON lines). It signs in by itself
with the user's plan; this file never sees a sign-in. Before every tool Claude asks here (a hook), and here the controller is asked,
so the same rights hold as for every other agent. Standard library only."""
import contextlib, glob, json, os, subprocess, sys, tempfile, threading, uuid
from multiprocessing.connection import Client, Listener

FAMILY = "AF_PIPE" if os.name == "nt" else "AF_UNIX"


def door(chat):
    """Where Claude's hook asks. On Windows and Linux it is only a name; macOS has no such names, so there it is a file in the user's own temporary folder."""
    if os.name == "nt":
        return r"\\.\pipe\hoghm-ask-" + chat
    if sys.platform == "linux":
        return "\0hoghm-ask-" + chat
    path = os.path.join(tempfile.gettempdir(), "hoghm-ask-" + chat)
    return path if len(os.fsencode(path)) < 104 else "/tmp/hoghm-ask-" + chat
TOOLS = {"Read": "read", "Glob": "search", "Grep": "search", "Edit": "edit", "Write": "edit", "NotebookEdit": "edit"}  # no commands: nothing here could fence them in
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
KEPT = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH")  # the user's own settings of Claude


def places(tool, given, cwd):
    """The files or folders that a tool call touches, as full paths."""
    found = [given[k] for k in ("file_path", "notebook_path", "path") if isinstance(given.get(k), str) and given[k]]
    if tool == "Glob":  # a pattern can lead away from its folder
        fixed = []
        for part in str(given.get("pattern") or "").replace("\\", "/").split("/"):
            if any(c in part for c in "*?[{"):
                break
            fixed.append(part)
        found = [os.path.join(found[0] if found else cwd, "/".join(fixed) or ("/" if str(given.get("pattern")).startswith("/") else "."))]
        if ".." in str(given.get("pattern")).replace("\\", "/").split("/"):
            found.append(os.path.dirname(cwd))
    return [os.path.normpath(os.path.join(cwd, p)) for p in found] or [cwd]


def difference(tool, given, path):
    """What an edit does to a file, as the agent protocol shows it: the whole text before and after. Nothing when it can't be told."""
    if tool not in ("Edit", "Write"):
        return []
    try:
        with open(path, "rb") as f:
            old = f.read(1_000_001).decode("utf-8", "replace")
    except OSError:
        old = None
    new = given.get("content")
    if tool == "Edit":
        a, b = given.get("old_string"), given.get("new_string")
        if not isinstance(a, str) or not isinstance(b, str):
            return []
        whole = next((x for x in (old or "", (old or "").replace("\r\n", "\n")) if a and a in x), None)
        old, new = (a, b) if whole is None else (whole, whole.replace(a, b, -1 if given.get("replace_all") else 1))
    return [{"type": "diff", "path": path, "oldText": old, "newText": new}] if isinstance(new, str) else []


def kept(chat):
    """Has Claude still got this session? Only the name of its file counts here; nothing is read."""
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return bool(chat == str(uuid.UUID(chat)) and glob.glob(os.path.join(glob.escape(home), "projects", "*", chat + ".jsonl")))


def ask(address):
    """The hook: hand Claude's question to the adapter and print the answer. Whatever goes wrong here means no."""
    sys.stdin.reconfigure(encoding="utf-8")
    ok, why = False, "The workflow controller does not answer."
    try:
        with Client(address, family=FAMILY, authkey=bytes.fromhex(os.environ["HOGHM_ASK"])) as c:
            c.send_bytes(sys.stdin.read().encode())
            if c.poll(50):
                ok, why = json.loads(c.recv_bytes())
    except Exception as e:  # noqa: any failure
        why += " (%s)" % type(e).__name__
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow" if ok else "deny", "permissionDecisionReason": why}}))


class Adapter:
    def __init__(self, exe):
        self.exe, self.model, self.effort, self.claude, self.turn, self.shown = exe, None, None, None, None, None
        self.old = False  # goes on in a session from before
        self.lock, self.n, self.waiting, self.errors = threading.Lock(), 0, {}, []

    # -- towards the controller
    def send(self, o):
        with self.lock:
            sys.stdout.write(json.dumps(dict(o, jsonrpc="2.0")) + "\n")
            sys.stdout.flush()

    def update(self, **u):
        self.send({"method": "session/update", "params": {"sessionId": self.chat, "update": u}})

    def end_turn(self, problem=None):
        turn, self.turn = self.turn, None
        if turn is not None:
            self.send({"id": turn, "error": {"code": -32000, "message": problem}} if problem else {"id": turn, "result": {"stopReason": "end_turn"}})

    def serve(self):
        for line in sys.stdin:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if "method" not in m:
                box = self.waiting.pop(m.get("id"), None)
                if box:
                    box[1] = m.get("result") or {}
                    box[0].set()
                continue
            try:
                result = self.handle(m["method"], m.get("params") or {}, m.get("id"))
            except (ValueError, KeyError, OSError) as e:
                result = e
            if "id" in m and result is not None:
                self.send({"id": m["id"], "error": {"code": -32602, "message": str(result)}} if isinstance(result, Exception) else {"id": m["id"], "result": result})

    def handle(self, method, p, rid):
        if method == "initialize":
            return {"protocolVersion": 1, "agentCapabilities": {"sessionCapabilities": {"resume": {}}}}
        if method in ("session/new", "session/resume"):
            self.old = method == "session/resume"
            self.chat, self.cwd, self.servers = p["sessionId"] if self.old else str(uuid.uuid4()), p["cwd"], {}
            if self.old and not kept(self.chat):  # Claude itself would say so only after the first words
                raise ValueError("Claude has no session %s any more" % self.chat)
            for s in p.get("mcpServers") or []:
                pairs = {x["name"]: x["value"] for x in s.get("env") or s.get("headers") or []}
                self.servers[s["name"]] = {"type": s.get("type", "http"), "url": s["url"], "headers": pairs} if s.get("url") else {"command": s["command"], "args": s.get("args") or [], "env": pairs}
            return {"sessionId": self.chat, "configOptions": [{"id": "model", "options": []}, {"id": "effort", "options": [{"value": x} for x in EFFORTS]}]}
        if method == "session/set_config_option":
            if p["configId"] == "effort" and p["value"] not in EFFORTS:
                raise ValueError("effort must be one of %s" % ", ".join(EFFORTS))
            setattr(self, {"model": "model", "effort": "effort"}[p["configId"]], p["value"])
            return {}
        if method == "session/prompt":
            if not self.claude:
                self.start()
            self.turn = rid
            words = "\n".join(x.get("text", "") for x in p["prompt"])
            try:
                self.claude.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": words}]}}) + "\n")
                self.claude.stdin.flush()
            except OSError:
                pass  # it has ended; its reader says why
            return None
        if method == "session/cancel":
            if self.claude:
                self.claude.kill()
            return None
        raise ValueError("not supported: %s" % method)

    # -- towards Claude
    def start(self):
        key = uuid.uuid4().hex
        address = door(self.chat)
        if address.startswith("/"):
            with contextlib.suppress(OSError):  # left by a chat that was killed
                os.unlink(address)
        self.door = Listener(address, family=FAMILY, backlog=16, authkey=bytes.fromhex(key))
        threading.Thread(target=self.doorman, daemon=True).start()
        hook = {"type": "command", "command": sys.executable, "args": ["-X", "utf8", "-B", os.path.abspath(__file__), "--ask", address if address.startswith("/") else self.chat], "timeout": 60}
        argv = [self.exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--resume" if self.old else "--session-id", self.chat,
                "--tools", ",".join(TOOLS), "--permission-mode", "dontAsk", "--permission-prompts", "none", "--disable-slash-commands", "--setting-sources", "project",
                "--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": self.servers}),
                "--settings", json.dumps({"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}})]
        argv += (["--model", self.model] if self.model else []) + (["--effort", self.effort] if self.effort else [])
        # A key in the environment would win over the user's plan, and the marks of a surrounding Claude session would confuse the new one.
        env = {k: v for k, v in os.environ.items() if k in KEPT or not k.upper().startswith(("CLAUDE", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"))}
        env.update(HOGHM_ASK=key, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", DISABLE_AUTOUPDATER="1")
        self.claude = subprocess.Popen(argv, cwd=self.cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=0x08000000 if os.name == "nt" else 0)
        threading.Thread(target=self.read_errors, daemon=True).start()
        threading.Thread(target=self.read, daemon=True).start()

    def read_errors(self):
        for line in self.claude.stderr:
            self.errors.append(line)
            del self.errors[:-20]

    def read(self):
        for line in self.claude.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("type") == "system" and m.get("subtype") == "init":
                servers = {s.get("name"): s.get("status") for s in m.get("mcp_servers") or []}
                about = "(Claude Code %s, %s, %s)" % (m.get("claude_code_version"), m.get("model"), ", ".join("%s %s" % x for x in servers.items()))
                if about != self.shown:  # comes again with every turn
                    self.shown = about
                    self.update(sessionUpdate="tool_call", title=about)
                missing = [s for s in self.servers if servers.get(s) not in ("connected", "pending")]
                if missing:
                    self.end_turn("Claude could not start these tool servers: %s" % ", ".join(missing))
            elif m.get("type") == "assistant" and not m.get("parent_tool_use_id"):
                for c in (m.get("message") or {}).get("content") or []:
                    if c.get("type") == "text":
                        self.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": c["text"]})
                    elif c.get("type") == "tool_use":
                        self.update(sessionUpdate="tool_call", toolCallId=c.get("id"), title=c.get("name"), kind=TOOLS.get(c.get("name"), "other"),
                                    **({} if c.get("name") in TOOLS else {"rawInput": c.get("input")}))
            elif m.get("type") == "user":  # how the tools ended
                content = (m.get("message") or {}).get("content")
                for c in content if isinstance(content, list) else []:
                    if isinstance(c, dict) and c.get("type") == "tool_result":
                        self.update(sessionUpdate="tool_call_update", toolCallId=c.get("tool_use_id"), status="failed" if c.get("is_error") else "completed")
            elif m.get("type") == "result":
                words = str(m.get("result") or ", ".join(map(str, m.get("errors") or [])) or m.get("subtype"))
                failed = m.get("is_error") or m.get("subtype") != "success"
                self.end_turn(("authentication required: " if "/login" in words else "") + words if failed else None)
        self.claude.wait()
        self.end_turn("Claude ended with exit code %s. %s" % (self.claude.returncode, "".join(self.errors)[-300:].strip()))

    def doorman(self):
        while True:
            try:
                c = self.door.accept()
            except Exception:  # noqa: somebody without the key, or one that was gone again at once
                continue
            threading.Thread(target=self.answer, args=(c,), daemon=True).start()

    def answer(self, c):
        """One tool call: the controller decides."""
        with c:
            q = json.loads(c.recv_bytes())
            tool, given = str(q.get("tool_name")), q.get("tool_input") or {}
            call = {"title": tool, "kind": TOOLS.get(tool, "other"), "rawInput": {}, **({"toolCallId": q["tool_use_id"]} if q.get("tool_use_id") else {})}
            if tool in TOOLS:
                touched = places(tool, given, self.cwd)
                call.update(locations=[{"path": p} for p in touched], content=difference(tool, given, touched[0]))
            box = [threading.Event(), None]
            with self.lock:
                self.n += 1
                n = "ask-%d" % self.n
            self.waiting[n] = box
            self.send({"id": n, "method": "session/request_permission", "params": {"sessionId": self.chat, "toolCall": call, "options": [
                {"optionId": "yes", "name": "Allow", "kind": "allow_once"}, {"optionId": "no", "name": "Reject", "kind": "reject_once"}]}})
            ok = box[0].wait(45) and (box[1].get("outcome") or {}).get("optionId") == "yes"
            c.send_bytes(json.dumps([ok, "" if ok else "Not allowed in this workflow: only files of the project and the tools that the plan gives to this step. Don't try it again; go on without it."]).encode())


if __name__ == "__main__":
    if sys.argv[1] == "--ask":
        ask(sys.argv[2] if sys.argv[2].startswith("/") else door(sys.argv[2]))
    else:
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
        a = Adapter(sys.argv[1])
        try:
            a.serve()
        finally:
            if a.claude and a.claude.poll() is None:
                a.claude.kill()
