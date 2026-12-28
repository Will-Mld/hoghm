"""What a step gets with it: skills, instruction files and tool servers (MCP). Finds them, keeps a copy for the run, and tries the servers before the start."""
import json, os, queue, re, shutil, subprocess, sys, threading, time, urllib.request
from pathlib import Path

import agent_flow as af
import hoghm_home

from agent_flow import start_process  # one after the other: Windows can hold programs that start at the same moment

HERE = Path(__file__).resolve().parent
GUIDE, LIBRARY = HERE / "guide", HERE / "library"  # Hoghm's own pages and its agent; examples, rules and ready agents, which need not be there
KINDS = ("skills", "instructions")
MOST_FILES, MOST_BYTES = 300, 5_000_000  # of one skill
NOT_KEPT = ("__pycache__", ".git", "node_modules")


def seat(project):
    """The user's project, when the agents work in the folder of a workspace inside it (USER/.hoghm/work/NAME/project, or the same below demo); else the project itself."""
    p = Path(project)
    return p.parents[3] if len(p.parents) > 3 and p.name == "project" and p.parents[1].name in ("work", "demo") and p.parents[2].name == ".hoghm" else p


def run_files(project):
    """The events of every run of a project: its own ones, and those of the workspaces and demos in it."""
    home = Path(project).resolve() / ".hoghm"
    return [f for x in ("", "work/*/project/.hoghm/", "demo/*/project/.hoghm/") for f in home.glob(x + "*/events.jsonl")]


def homes(project=None):
    """The places of the Library, the nearest first: the project's own, the user's own in the Hoghm home, those of further homes, what lies beside the program, and Hoghm's own pages."""
    return ([p / ".hoghm" / "library" for p in dict.fromkeys((Path(project), seat(project)))] if project else []) + [h / "library" for h in hoghm_home.plugged()] + [LIBRARY, GUIDE]


def skill_homes(project=None):
    """Where a skill is looked for by its name, the nearest first."""
    mine = [p / d for p in dict.fromkeys((Path(project), seat(project))) for d in (".agents/skills", ".claude/skills", ".codex/skills")] if project else []
    return mine + [home / "skills" for home in homes(project)] + [Path.home() / d for d in (".agents/skills", ".claude/skills", ".codex/skills")]


def slug(name):
    return re.sub(r"[^\w.\-]+", "-", name).strip("-.") or "x"


def find(kind, name, plan_dir, project=None):
    """The file of an instruction, or the folder of a skill (the one with SKILL.md). None: not there. The plan's own copy comes first."""
    good = (lambda p: (p / "SKILL.md").is_file()) if kind == "skills" else Path.is_file
    places = [Path(plan_dir) / "with" / kind / slug(name)]
    if Path(name).is_absolute():
        places.append(Path(name))
    else:
        places += [Path(b) / name for b in (plan_dir, project, *homes(project)) if b]
        places += [home / name for home in skill_homes(project)] if kind == "skills" else []
    return next((p for p in places if good(p)), None)


def files_of(path):
    """The files of a skill or an instruction, each with its name inside the copy."""
    if path.is_file():
        return [(path, "")]
    return [(f, f.relative_to(path).as_posix()) for f in sorted(path.rglob("*")) if f.is_file() and not any(x in NOT_KEPT for x in f.relative_to(path).parts)]


def too_big(path):
    files = files_of(path)
    size = sum(f.stat().st_size for f, _ in files)
    return "%d files, %.1f MB" % (len(files), size / 1e6) if len(files) > MOST_FILES or size > MOST_BYTES else None


def keep(kind, name, plan_dir, project, target):
    """Copy it next to the run's own plan: later changes don't reach the run, and one can see later what an agent was told."""
    source, to = find(kind, name, plan_dir, project), Path(target) / "with" / kind / slug(name)
    for f, inner in files_of(source):
        out = to / inner if inner else to
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, out)


def about(folder):
    """The description that a skill gives in the head of its SKILL.md, on one line."""
    head = re.match(r"\ufeff?---\s*\n(.*?)\n---", (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace"), re.S)
    found = head and re.search(r"^description:[ \t]*(.*(?:\n[ \t]+.*)*)", head.group(1), re.M)
    words = " ".join(re.sub(r"^[>|][+-]?\s", "", found.group(1) + " ").split()).strip("\"'") if found else ""
    return words if len(words) < 240 else words[:239] + "…"


# ---------------------------------------------------------------- tool servers (MCP)
def server_entry(x, name, project, out):
    """The entry of one of the plan's tool servers for an agent. Values of env come from this program's own environment."""
    if x.get("url"):
        return {"type": x.get("type", "http"), "name": name, "url": x["url"], "headers": []}
    command = [c.replace("{python}", sys.executable).replace("{project}", str(project)).replace("{out}", str(out)) for c in x["command"]]
    return {"name": name, "command": shutil.which(command[0]) or command[0], "args": command[1:],
            "env": [{"name": v, "value": os.environ[v]} for v in x.get("env") or [] if v in os.environ]}


HELLO = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "hoghm", "version": "1"}}


def try_server(entry, cwd, seconds=20):
    """Say hello to a tool server and ask for its tools. Returns (names of the tools, None) or (None, problem). It calls none of them."""
    try:
        return (try_url if entry.get("url") else try_program)(entry, cwd, time.time() + seconds), None
    except Exception as e:  # noqa: whatever goes wrong, the server can't be used
        return None, "%s" % (str(e) or type(e).__name__)


def try_program(entry, cwd, until):
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}
    p = start_process([entry["command"], *entry["args"]], cwd=cwd, env=dict(os.environ, **{e["name"]: e["value"] for e in entry["env"]}), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, **kw)
    lines, errors = queue.Queue(), []
    readers = [threading.Thread(target=lambda: [lines.put(x) for x in p.stdout] + [lines.put(None)], daemon=True), threading.Thread(target=lambda: errors.extend(p.stderr), daemon=True)]
    for t in readers:
        t.start()

    def say(**m):
        p.stdin.write(json.dumps(dict(m, jsonrpc="2.0")) + "\n")
        p.stdin.flush()

    def ask(number, method, params):
        try:
            say(id=number, method=method, params=params)
        except OSError:
            pass  # it has ended already; below its own words say why
        while True:
            try:
                line = lines.get(timeout=max(0.01, until - time.time()))
            except queue.Empty:
                raise OSError("no answer to '%s' in time" % method)
            if line is None:
                readers[1].join(1)
                raise OSError("the program ended: %s" % ("".join(errors)[-300:].strip() or "exit code %s" % p.wait(3)))
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if isinstance(m, dict) and m.get("id") == number and "method" not in m:
                return answer_of(m, method)
    try:
        ask(1, "initialize", HELLO)
        say(method="notifications/initialized")
        return [t["name"] for t in ask(2, "tools/list", {}).get("tools") or []]
    finally:
        af.kill_tree_pid(p.pid)
        p.wait(5)
        for t, f in zip(readers, (p.stdout, p.stderr)):
            t.join(1)
            if not t.is_alive():  # closing a pipe that is still being read could hang
                f.close()
        try:
            p.stdin.close()
        except OSError:
            pass


def answer_of(m, method):
    if "error" in m:
        raise OSError("'%s' was refused: %s" % (method, json.dumps(m["error"], ensure_ascii=False)[:300]))
    return m.get("result") or {}


def try_url(entry, cwd, until):
    if entry.get("type") == "sse":  # the old way of talking: a greeting is all we can see without keeping the line open
        with urllib.request.urlopen(urllib.request.Request(entry["url"], headers={"Accept": "text/event-stream"}), timeout=max(0.1, until - time.time())) as r:
            if "event-stream" not in r.headers.get("Content-Type", ""):
                raise OSError("this address is no SSE server")
            return []
    given = {}

    def post(m):
        head = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": HELLO["protocolVersion"], **given}
        with urllib.request.urlopen(urllib.request.Request(entry["url"], json.dumps(dict(m, jsonrpc="2.0")).encode(), head), timeout=max(0.1, until - time.time())) as r:
            if r.headers.get("Mcp-Session-Id"):
                given["Mcp-Session-Id"] = r.headers["Mcp-Session-Id"]
            if "id" not in m:
                return None
            if "event-stream" not in r.headers.get("Content-Type", ""):
                return answer_of(json.loads(r.read()), m["method"])
            for line in r:  # the answer comes as one event of a stream
                if line.startswith(b"data:") and json.loads(line[5:]).get("id") == m["id"]:
                    return answer_of(json.loads(line[5:]), m["method"])
        raise OSError("no answer to '%s'" % m["method"])
    post({"id": 1, "method": "initialize", "params": HELLO})
    post({"method": "notifications/initialized"})
    return [t["name"] for t in post({"id": 2, "method": "tools/list", "params": {}}).get("tools") or []]
