"""Air and agent-relay transport for Hoghm. Decisions stay in the controller."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

from agent_flow import start_process  # one after the other: Windows can hold programs that start at the same moment

HERE = Path(__file__).resolve().parent
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
OLD_AIR = ("This Air can't show the agents as chats: its command air-ide has no 'session' and no 'group'. The Air that comes with IDEA is older than the one of its plugin page. "
           "Tell the user both ways: update the plugin Air in IDEA (Settings, Plugins, Installed) and restart; or work without chats of the agents: run the same plan with "
           "'run PLAN --project DIR --no-wait' in place of 'air-run', then it waits under Workflows in the Hoghm panel, and the user presses Start there.")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def relay_home():
    """Where the messages program lives when Hoghm installs it: outside its own versions, because Air's list names this path."""
    return (Path(os.environ["LOCALAPPDATA"]) if os.environ.get("LOCALAPPDATA") else Path.home() / ".local" / "share") / "Hoghm" / "agent-relay"


def air_list():
    """Air's own list of agents on this PC."""
    return Path.home() / ".jetbrains" / "acp.json"


def relay_program():
    """The messages program that Air starts for "Codex + messages", or None. Only this one path is taken from Air's file."""
    try:
        d = json.loads(air_list().read_text(encoding="utf-8-sig"))
        args = d["agent_servers"]["Codex + messages"]["args"]
        return next((Path(x) for x in args if isinstance(x, str) and re.search(r"agent-relay\.mjs$", x)), None)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def codex_home():
    """Where Air's chats "Codex + messages" keep their chats and their sign-in, or None: they use Codex's usual home, or nobody has signed in there.
    The chats that Hoghm starts itself belong there too, not between the user's own ones. The Hoghm home can name another place."""
    import hoghm_home
    named = hoghm_home.read("settings.json").get("codexHome")
    if isinstance(named, str) and Path(named).is_absolute() and (Path(named) / "auth.json").is_file():
        return named
    try:
        d = json.loads(air_list().read_text(encoding="utf-8-sig"))
        home = Path(d["agent_servers"]["Codex + messages"]["env"]["CODEX_HOME"])
        return str(home) if home.is_absolute() and (home / "auth.json").is_file() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def node():
    """Node.js: the one of this PC, else the one that Air has brought."""
    from hoghm_bus import air_caches, newest
    return shutil.which("node") or newest(air_caches() + [Path.home() / ".cache"], ".runtimes/node/*/" + ("node.exe" if os.name == "nt" else "bin/node"), 0 if os.name == "nt" else 1)


def hub():
    """The mailboxes of the chats in Air: always beside the messages program that Air really starts."""
    if os.environ.get("AGENT_RELAY_DATA"):
        return Path(os.environ["AGENT_RELAY_DATA"])
    beside, program = HERE.parent / "agent-relay", relay_program()
    return (program.parent if program else beside if beside.is_dir() else relay_home()) / "data"


def project_key(folder):
    s = str(folder) if os.name == "nt" else os.path.realpath(folder)  # as in the messages program: the same folder can also be reached through a link
    s = s.replace("\\", "/").rstrip("/")
    return s.lower() if re.match(r"^[a-z]:", s, re.I) else s


def write(path, text):
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        for i in range(100):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if i == 99:
                    raise
                time.sleep(.05)
    finally:
        tmp.unlink(missing_ok=True)


def entries():
    out = []
    for f in (hub() / "agents").glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                out.append(data)
        except (OSError, ValueError):
            continue
    return out


def entry(name):
    try:
        data = json.loads((hub() / "agents" / (name + ".json")).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("name") == name else None
    except (OSError, ValueError):
        return None


def name_for(kind, session):
    return kind + "-" + hashlib.sha256(session.encode("utf-8")).hexdigest()[:4]


def dynamic(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return "acp.dynamic." + ("acp." + slug).encode("utf-8").hex()


def program():
    override = os.environ.get("HOGHM_AIR_IDE")
    if override:
        return [sys.executable, "-X", "utf8", "-B", override] if override.lower().endswith(".py") else [override]
    found = shutil.which("air-ide")
    if found:
        return [found]
    import hoghm_home
    noted = hoghm_home.read("air-ide.json").get("path")
    if isinstance(noted, str) and Path(noted).is_file():  # the panel writes down where the Air of its IDEA is; it can also be the one that comes with IDEA
        return [noted]
    if os.name == "nt":
        found = Path(os.environ.get("APPDATA") or "/nowhere").glob("JetBrains/*/plugins/air-plugin/air-session/windows-*/air-ide.exe")
    elif sys.platform == "darwin":
        found = (Path.home() / "Library/Application Support/JetBrains").glob("*/plugins/air-plugin/air-session/*/air-ide")
    else:
        found = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share").glob("JetBrains/*/air-plugin/air-session/*/air-ide")
    return next(([str(p)] for p in sorted(found, reverse=True) if p.is_file() and os.access(p, os.X_OK)), None)


def too_old():
    """Can this Air start and show chats for us? The one that comes with IDEA 2026.3 can't: its air-ide has no 'session' and no 'group'. What gives no list of commands is not judged."""
    code, out, _ = call(["--help"], timeout=15)
    return code == 0 and "Commands:" in out and not all(re.search(r"(?m)^\s+%s\s" % x, out) for x in ("session", "group"))


def call(args, log=None, timeout=30, stop=None, session=None):
    exe = program()
    if not exe:
        return -2, "", "Air's command air-ide was not found."
    try:
        p = start_process([*exe, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
        deadline = time.monotonic() + timeout
        while True:
            try:
                raw_out, raw_err = p.communicate(timeout=min(.25, max(.01, deadline-time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                if (stop and stop.is_set()) or time.monotonic() >= deadline:
                    p.kill()
                    p.communicate()
                    raise subprocess.TimeoutExpired(args, timeout)
        code, out, err = p.returncode, raw_out.decode("utf-8", "replace").strip(), raw_err.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        code, out, err = -1, "", "no answer after %s seconds" % timeout
    except OSError as e:
        code, out, err = -2, "", str(e)
    if log:
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write("%s air-ide %s -> %s %s %s\n" % (now(), " ".join(args)[:240], code, out[:1000], err[:1000]))
        except OSError:
            pass
    if session and "AMBIGUOUS_SESSION" in (out + err) and "--session" not in args:
        return call(["--session", session, *args], log=log, timeout=timeout, stop=stop)
    return code, out, err


def refusal(result):
    code, out, err = result
    if not code:
        return {}
    for text in (out, err):
        try:
            body = json.loads(text)
        except ValueError:
            continue
        if isinstance(body, dict) and body.get("status") == "refused":
            return body
    return {}


def interruption(result):
    """A definitive IDE transport failure, rather than a failed worker."""
    code, _, err = result
    reason = refusal(result).get("code")
    if reason == "UNAUTHORIZED":
        return "Air no longer accepts this controller's session credential"
    if reason == "NO_IDE" or (code == 4 and err.endswith("(NO_IDE)")):
        return "Air is closed"
    return None


class Interrupted(Exception):
    """The controller must stop and continue from a fresh Main chat."""


def start_session(call, args, stop, log, on_retry):
    for number, delay in enumerate((0, .4, 1.2)):
        if stop.wait(delay):
            return -1, "", "stopped"
        result = call(args, log=log, timeout=90, stop=stop)
        if problem := interruption(result):
            raise Interrupted(problem)
        body = refusal(result)
        duplicate = body.get("code") == "LAUNCH_FAILED" and "DROPPED_DUPLICATE" in str(body.get("message"))
        if not duplicate or number == 2:
            return result
        on_retry(number + 1)


def facts(text):
    return dict(re.findall(r"^(\w+):\s*(.*?)\s*$", text, re.M))


def find_main(project):
    if too_old():
        raise RuntimeError(OLD_AIR)
    result = call(["whoami"], timeout=15)
    code, out, err = result
    if interruption(result):
        raise RuntimeError("Open a fresh chat with messages in the project in Air and run this command there.")
    if code == 4:
        raise RuntimeError("Air is blocked by the sandbox; run the same command again outside the sandbox.")
    if code:
        raise RuntimeError("Open an Air chat and run this command from that chat: %s" % (err or out))
    me = facts(out)
    if not me.get("session"):
        raise RuntimeError("Open an Air chat and run this command from that chat.")
    session = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID") or ""
    here = [a for a in entries() if a.get("project") == project_key(project) and a.get("kind") != "hoghm" and
            time.time() * 1000 - a.get("seen", 0) < 15000]
    name = name_for("codex", session) if session else None
    matches = [a for a in here if a.get("name") == name] if name else [a for a in here if a.get("status") == "working"]
    if len(matches) != 1:
        raise RuntimeError("This chat is not on the message bus; use an Air chat with messages and run the command there.")
    return {"session": me["session"], "chat": matches[0]["name"], "agent": me.get("agent", ""), "project": project_key(project), **({"thread": session} if session else {})}


class Relay:
    def __init__(self, name, project, title):
        self.name, self.project, self.title = name, project, title

    def register(self):
        folder = hub() / "agents"
        folder.mkdir(parents=True, exist_ok=True)
        write(folder / (self.name + ".json"), json.dumps({"name": self.name, "kind": "hoghm", "title": self.title,
              "project": self.project, "status": "working", "pid": os.getpid(), "seen": int(time.time() * 1000)}, ensure_ascii=False))

    def close(self):
        (hub() / "agents" / (self.name + ".json")).unlink(missing_ok=True)

    def send(self, to, text):
        mid = "%014d-%05d-%s" % (int(time.time() * 1000), os.getpid() % 100000, uuid.uuid4().hex[:8])
        folder = hub() / "inbox" / to
        folder.mkdir(parents=True, exist_ok=True)
        message = {"id": mid, "at": now(), "from": self.name, "fromTitle": self.title, "to": to, "text": text}
        write(folder / (mid + ".json"), json.dumps(message, ensure_ascii=False, indent=1))
        self.log({"event": "sent", "id": mid, "from": self.name, "to": to, "text": text})
        return mid

    def receive(self):
        folder = hub() / "inbox" / self.name
        for path in sorted(folder.glob("*.json")):
            try:
                message = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(message, dict) and message.get("id") == path.stem and message.get("to") == self.name:
                    yield path, message
            except (OSError, ValueError):
                continue

    def acknowledge(self, path, message):
        path.unlink(missing_ok=True)
        self.log({"event": "delivered", "id": message["id"], "from": message.get("from"), "to": self.name, "how": "read by the controller"})

    @staticmethod
    def log(data):
        try:
            with open(hub() / "log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": now(), **data}, ensure_ascii=False) + "\n")
        except OSError:
            pass


def reasons(text):
    """A question and what may stand below it: 'WHY: reason' and 'IF answer: what happens then'. A reason goes on until the next such line."""
    ask, why, answers = [], [], []
    part = ask
    for line in text.splitlines():
        m = re.match(r"\s*(?:WHY|IF ([^:]{1,100})):\s*(.*)", line)
        if m:
            part = why
            if m[1]:
                part = []
                answers.append((m[1].strip(), part))
            line = m[2]
        part.append(line)
    out = {"why": "\n".join(why).strip(), "answers": [{"answer": a, "then": "\n".join(x).strip() or "-"} for a, x in answers]}
    return {"text": "\n".join(ask).strip(), **{k: v for k, v in out.items() if v}}


def parse_agent(text):
    text = text.strip()
    if re.fullmatch(r"(?i)WHERE[.?!]*\s*", text):
        return "flow_where", {}
    done = re.fullmatch(r"(?is)DONE(?:\b|(?=[.?!:]))[.?!:]*\s*(.*)", text)
    if done:
        return "flow_done", {"status": "done", "text": done.group(1).lstrip(" -–—\t\r\n").strip()}
    m = re.fullmatch(r"(?is)(FAILED|BLOCKED|PROGRESS|PROPOSAL)\s*:\s*(.+)", text)
    if m:
        kind, words = m.group(1).upper(), m.group(2).strip()
        if kind in ("FAILED", "BLOCKED"):
            return "flow_done", {"status": kind.lower(), "text": words}
        return ("flow_send", {"type": "SYNC", "text": words}) if kind == "PROGRESS" else ("flow_propose", {"text": words})
    m = re.fullmatch(r"(?is)(QUESTION|INFO)(?:\s+to\s+([\w.\-]+))?\s*:\s*(.+)", text)
    if m:
        kind, target, words = m.group(1).upper(), m.group(2), m.group(3).strip()
        if kind == "INFO" and not target:
            return None
        return "flow_send", {"type": kind, "to": target or "main", "blocking": kind == "QUESTION", **(reasons(words) if kind == "QUESTION" else {"text": words})}
    m = re.fullmatch(r"(?is)ANSWER\s+(m\d+)\s*:\s*(.+)", text)
    if m:
        return "flow_send", {"type": "ANSWER", "replyTo": m.group(1).lower(), "text": m.group(2).strip()}
    return None


def parse_main(text, question_ids=()):
    text = text.strip()
    m = re.fullmatch(r"(?is)PLAN\s+(OK|NO)\s*:\s*(.+)", text)
    if m:
        return ("PLAN", {"action": m.group(1).upper(), "words": m.group(2).strip()})
    m = re.fullmatch(r"(?is)ANSWER\s+(m\d+)\s*:\s*(.+)", text)
    if m:
        return "ANSWER", {"replyTo": m.group(1).lower(), "words": m.group(2).strip()}
    m = re.fullmatch(r"(?is)GATE\s+([\w.\-]+)\s+(CONTINUE|AGAIN|STOP)(?:\s+([0-9]+))?\s*:\s*(.+)", text)
    if m:
        try:
            round_no = int(m.group(3) or 1)
        except ValueError:
            return None
        lines = m.group(4).strip().splitlines()
        answers = {k.strip(): v.strip() for line in lines if "=" in line for k, v in [line.split("=", 1)] if k.strip() in question_ids}
        return "GATE", {"gate": m.group(1), "action": {"CONTINUE": "RESUME", "AGAIN": "REWORK", "STOP": "STOP"}[m.group(2).upper()],
                        "round": round_no, "words": m.group(4).strip(), "answers": {k.strip(): v.strip() for k, v in answers.items()}}
    m = re.fullmatch(r"(?is)AGAIN\s+([\w.\-]+)\s*:\s*(.+)", text)
    if m:
        return "CTRL", {"command": "again", "node": m.group(1), "words": m.group(2).strip()}
    m = re.fullmatch(r"(?is)TELL\s+([\w.\-]+)\s*:\s*(.+)", text)
    if m:
        return "INFO", {"to": m.group(1), "words": m.group(2).strip()}
    m = re.fullmatch(r"(?i)RETRY\s+([\w.\-]+)", text)
    if m:
        return "CTRL", {"command": "retry", "node": m.group(1)}
    command = {"PAUSE": "pause", "GO ON": "resume", "STOP": "stop", "WHERE": "where"}.get(text.upper())
    return ("CTRL", {"command": command}) if command else None


def detached(args, cwd, log_file):
    """Start a program of ours that outlives the caller, without a window."""
    with open(log_file, "ab") as log:
        options = {"cwd": str(cwd), "stdin": subprocess.DEVNULL, "stdout": log, "stderr": log, "close_fds": True}
        if os.name == "nt":
            options["creationflags"] = NO_WINDOW | 0x200 | 0x01000000
        else:
            options["start_new_session"] = True
        try:
            return start_process(args, **options)
        except OSError:
            if os.name != "nt":
                raise
            options["creationflags"] = NO_WINDOW | 0x200
            return subprocess.Popen(args, **options)


def launch(run, project, main, controller, no_group=False):
    args = [sys.executable, "-X", "utf8", "-B", str(HERE / "hoghm.py"), "_air-controller", str(run),
            "--main-session", main["session"], "--main-chat", main["chat"], "--main-agent", main["agent"], "--controller", controller]
    if no_group:
        args.append("--no-group")
    return detached(args, project, Path(run) / "logs" / "air-controller.log")
