#!/usr/bin/env python3
"""agent-flow: a small workflow controller. Python decides the order, the gates and the end of every step.
Agents (spoken to over ACP) only do the work inside a step. Standard library only. See README.md."""
import argparse, calendar, errno, hashlib, html, json, os, re, shlex, signal, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RELAY = HERE.parent / "agent-relay" / "agent-relay.mjs"
RELAY_KINDS = ("codex", "agy", "grok", "copilot")
STEP_DONE, STEP_FAILED = "DONE", "FAILED"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def replace_retry(tmp, path):
    """On Windows a reader that has the file open makes the rename fail for a moment. Try again."""
    for i in range(100):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 99:
                raise
            time.sleep(0.05)


def write_json(path, value):
    """Write to a temporary file, then rename. A killed process never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=1, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    replace_retry(tmp, path)


def write_text(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    replace_retry(tmp, path)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def agent_table(plan):
    """Known agent kinds -> argv. The plan may add its own kinds with an 'agents' table."""
    t = {k: {"command": ["node", str(plan.get("relay") or RELAY), k]} for k in RELAY_KINDS}
    t["fake"] = {"command": [sys.executable, str(HERE / "fake_agent.py")]}
    for k, v in (plan.get("agents") or {}).items():
        t[k] = v
    return t


# ---------------------------------------------------------------- validation
PLAN_KEYS = {"name", "project", "max_parallel", "relay", "agents", "watch", "phases"}
PHASE_KEYS = {"id", "title", "steps", "gates"}
STEP_KEYS = {"id", "title", "agent", "prompt", "inputs", "write_dir", "outputs", "check", "timeout_s", "retries"}
AGENT_KEYS = {"kind", "model", "effort"}
GATE_KEYS = {"id", "type", "title", "question", "choices", "allow_text", "stop_on", "command", "timeout_s", "rework_on", "max_rounds"}
REF = re.compile(r"\{([A-Za-z_][\w\-]*(?:\.[\w\-]+)+)\}")


def _norm(p):
    return os.path.normcase(os.path.abspath(p))


def _overlap(a, b):
    a, b = _norm(a), _norm(b)
    return a == b or a.startswith(b + os.sep) or b.startswith(a + os.sep)


def project_root(plan, plan_dir):
    return (Path(plan_dir) / plan.get("project", ".")).resolve()


def validate_plan(plan, plan_dir, run_dir=None):
    """Return a list of plain sentences. Empty list = the plan is accepted."""
    errs = []
    E = errs.append
    if not isinstance(plan, dict):
        return ["The plan must be a JSON object."]
    for k in set(plan) - PLAN_KEYS:
        E("Unknown field '%s' in the plan. Allowed: %s." % (k, ", ".join(sorted(PLAN_KEYS))))
    if not isinstance(plan.get("name"), str) or not plan.get("name"):
        E("The plan needs a 'name' (text).")
    mp = plan.get("max_parallel", 2)
    if not isinstance(mp, int) or isinstance(mp, bool) or mp < 1:
        E("'max_parallel' must be a whole number of 1 or more.")
    w = plan.get("watch", [])
    if not (isinstance(w, list) and all(isinstance(x, str) and x and not os.path.isabs(x) and ".." not in Path(x).parts for x in w)):
        E("'watch' must be a list of folder names inside the project.")
    phases = plan.get("phases")
    if not isinstance(phases, list) or not phases:
        E("The plan needs a list 'phases' with at least one phase.")
        return errs
    kinds = agent_table(plan)
    for k, v in (plan.get("agents") or {}).items():
        if not (isinstance(v, dict) and isinstance(v.get("command"), list) and v["command"] and all(isinstance(x, str) for x in v["command"])):
            E("Agent kind '%s' in 'agents' needs a 'command' list of texts." % k)
    root = project_root(plan, plan_dir)
    ids = {}  # id -> ("step"|"gate", phase index)
    step_of, gate_of = {}, {}
    for pi, ph in enumerate(phases):
        if not isinstance(ph, dict):
            E("Phase %d must be an object." % (pi + 1))
            continue
        for k in set(ph) - PHASE_KEYS:
            E("Unknown field '%s' in phase %d." % (k, pi + 1))
        pid = ph.get("id")
        if not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9_\-]+", pid or ""):
            E("Phase %d needs an 'id' made of letters, digits, '_' or '-'." % (pi + 1))
            continue
        if not ph.get("steps") or not isinstance(ph.get("steps"), list):
            E("Phase '%s' has no steps." % pid)
        for s in ph.get("steps") or []:
            sid = s.get("id") if isinstance(s, dict) else None
            if not isinstance(sid, str) or not re.fullmatch(r"[A-Za-z0-9_\-]+", sid):
                E("A step in phase '%s' needs an 'id' made of letters, digits, '_' or '-'." % pid)
                continue
            if sid in ids:
                E("The id '%s' is used twice. Every phase, step and gate id must be unique." % sid)
            ids[sid] = ("step", pi)
            step_of[sid] = s
        for g in ph.get("gates") or []:
            gid = g.get("id") if isinstance(g, dict) else None
            if not isinstance(gid, str) or not re.fullmatch(r"[A-Za-z0-9_\-]+", gid):
                E("A gate in phase '%s' needs an 'id' made of letters, digits, '_' or '-'." % pid)
                continue
            if gid in ids:
                E("The id '%s' is used twice. Every phase, step and gate id must be unique." % gid)
            ids[gid] = ("gate", pi)
            gate_of[gid] = g
    pids = [p.get("id") for p in phases if isinstance(p, dict)]
    for p in set(x for x in pids if pids.count(x) > 1):
        E("The phase id '%s' is used twice." % p)
    # steps
    deps = {}  # node -> set of nodes it needs (for cycle search)
    for pi, ph in enumerate(phases):
        if not isinstance(ph, dict):
            continue
        dirs = []
        for s in ph.get("steps") or []:
            if not isinstance(s, dict) or s.get("id") not in step_of:
                continue
            sid = s["id"]
            deps.setdefault(sid, set())
            for k in set(s) - STEP_KEYS:
                E("Unknown field '%s' in step '%s'." % (k, sid))
            ag = s.get("agent")
            if not isinstance(ag, dict) or not ag.get("kind"):
                E("Step '%s' needs an 'agent' with a 'kind'." % sid)
            else:
                for k in set(ag) - AGENT_KEYS:
                    E("Unknown field '%s' in the agent of step '%s'." % (k, sid))
                if ag["kind"] not in kinds:
                    E("Step '%s' uses the unknown agent kind '%s'. Known kinds: %s." % (sid, ag["kind"], ", ".join(sorted(kinds))))
                elif ag["kind"] in RELAY_KINDS and not Path(plan.get("relay") or RELAY).is_file():
                    E("Step '%s' needs the agent relay, but %s does not exist." % (sid, plan.get("relay") or RELAY))
            if not isinstance(s.get("prompt"), str) or not s["prompt"].strip():
                E("Step '%s' needs a 'prompt' (text)." % sid)
            outs = s.get("outputs")
            if not isinstance(outs, list) or not outs or not all(isinstance(o, str) and o for o in outs):
                E("Step '%s' has no expected output files. Every step needs 'outputs' (a list of file names inside its write folder)." % sid)
                outs = []
            for o in outs:
                if os.path.isabs(o) or ".." in Path(o).parts:
                    E("Output '%s' of step '%s' must be a relative path inside the write folder." % (o, sid))
            wd = s.get("write_dir")
            if not isinstance(wd, str) or not wd:
                E("Step '%s' needs its own 'write_dir' (a folder inside the project)." % sid)
            else:
                full = (root / wd).resolve()
                if os.path.isabs(wd) or ".." in Path(wd).parts or full == root:
                    E("The write folder '%s' of step '%s' must be a sub-folder of the project." % (wd, sid))
                if run_dir and _overlap(full, run_dir):
                    E("The write folder of step '%s' overlaps the run folder. Agents must never be able to write the controller's files." % sid)
                for (osid, ofull) in dirs:
                    if _overlap(full, ofull):
                        E("Steps '%s' and '%s' run in parallel in phase '%s' and their write folders overlap." % (osid, sid, ph["id"]))
                dirs.append((sid, full))
            for k in ("timeout_s",):
                v = s.get(k, 600)
                if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
                    E("'%s' of step '%s' must be a number above 0." % (k, sid))
            r = s.get("retries", 0)
            if not isinstance(r, int) or isinstance(r, bool) or r < 0:
                E("'retries' of step '%s' must be a whole number of 0 or more." % sid)
            if "check" in s and not (isinstance(s["check"], list) and s["check"] and all(isinstance(x, str) for x in s["check"])):
                E("'check' of step '%s' must be a command list of texts." % sid)
            for inp in s.get("inputs") or []:
                if not isinstance(inp, str):
                    E("An input of step '%s' is not text." % sid)
                elif inp.startswith("@"):
                    t = inp[1:]
                    if t not in step_of:
                        E("Step '%s' uses input '%s', but there is no step '%s'." % (sid, inp, t))
                    else:
                        deps[sid].add(t)
                        if ids[t][1] == pi:
                            E("Step '%s' wants the output of '%s', but both run in parallel in phase '%s'." % (sid, t, ph["id"]))
                elif not (root / inp).exists():
                    early = [x for x in step_of if ids[x][1] < pi and step_of[x].get("write_dir") and _overlap(root / inp, root / step_of[x]["write_dir"])]
                    if not early:
                        E("Input file '%s' of step '%s' does not exist and no earlier step writes there." % (inp, sid))
            for ref in REF.findall(s.get("prompt") or ""):
                parts = ref.split(".")
                if parts[0] == "answers" and len(parts) == 3 and parts[2] in ("choice", "text", "at", "by"):
                    g = gate_of.get(parts[1])
                    if not g:
                        E("The prompt of step '%s' uses {%s}, but there is no gate '%s'." % (sid, ref, parts[1]))
                    elif g.get("type") != "human":
                        E("The prompt of step '%s' uses {%s}, but gate '%s' is not a human gate." % (sid, ref, parts[1]))
                    else:
                        deps[sid].add(parts[1])
                        if ids[parts[1]][1] >= pi:
                            E("The prompt of step '%s' uses {%s}, but that gate comes after this step." % (sid, ref))
                elif parts[0] == "dir" and len(parts) == 2:
                    if parts[1] not in step_of:
                        E("The prompt of step '%s' uses {%s}, but there is no step '%s'." % (sid, ref, parts[1]))
                    else:
                        deps[sid].add(parts[1])
                        if ids[parts[1]][1] == pi:
                            E("The prompt of step '%s' uses {%s}, but both run in parallel in phase '%s'." % (sid, ref, ph["id"]))
                elif parts[0] == "self" and len(parts) == 2 and parts[1] in ("dir", "id"):
                    pass
                else:
                    E("The prompt of step '%s' has the reference {%s}, which I do not know. Use {answers.<gate>.choice|text|at|by}, {dir.<step>}, {self.dir} or {self.id}." % (sid, ref))
        for g in ph.get("gates") or []:
            if not isinstance(g, dict) or g.get("id") not in gate_of:
                continue
            gid = g["id"]
            for k in set(g) - GATE_KEYS:
                E("Unknown field '%s' in gate '%s'." % (k, gid))
            t = g.get("type")
            if t == "human":
                if not isinstance(g.get("question"), str) or not g["question"].strip():
                    E("Human gate '%s' has no question." % gid)
                ch = g.get("choices")
                if not isinstance(ch, list) or not ch or not all(isinstance(c, str) and c for c in ch) or len(set(ch)) != len(ch):
                    E("Human gate '%s' needs 'choices': a list of different, non-empty texts." % gid)
                    ch = []
                for c in g.get("stop_on") or []:
                    if c not in ch:
                        E("Gate '%s' says stop_on '%s', which is not one of its choices." % (gid, c))
                mr = g.get("max_rounds", 3)
                if not isinstance(mr, int) or isinstance(mr, bool) or mr < 1:
                    E("'max_rounds' of gate '%s' must be a whole number of 1 or more (default 3)." % gid)
                ro = g.get("rework_on")
                if ro is not None:
                    if not isinstance(ro, dict) or not ro:
                        E("'rework_on' of gate '%s' must map a choice to a list of steps." % gid)
                        ro = {}
                    for c, sts in ro.items():
                        if c not in ch:
                            E("Gate '%s': rework_on names '%s', which is not one of its choices." % (gid, c))
                        if c in (g.get("stop_on") or []):
                            E("Gate '%s': choice '%s' cannot both stop and rework." % (gid, c))
                        if not isinstance(sts, list) or not sts:
                            E("Gate '%s': rework_on '%s' needs a list of steps." % (gid, c))
                            continue
                        for st in sts:
                            if st not in step_of:
                                E("Gate '%s': rework_on '%s' names the unknown step '%s'." % (gid, c, st))
                            elif ids[st][1] > pi:
                                E("Gate '%s': rework_on '%s' names step '%s' of a later phase. Only steps of this or an earlier phase can be redone." % (gid, c, st))
            elif t == "check":
                if g.get("rework_on") is not None or "max_rounds" in g:
                    E("Only a human gate can have 'rework_on' or 'max_rounds' (gate '%s')." % gid)
                c = g.get("command")
                if not (isinstance(c, list) and c and all(isinstance(x, str) for x in c)):
                    E("Check gate '%s' needs a 'command' (a list of texts)." % gid)
            else:
                E("Gate '%s' has type '%s'. The type must be 'human' or 'check'." % (gid, t))
    # cycles: references plus the order of phases (a step needs everything in the phase before)
    graph = {n: set(d) for n, d in deps.items()}
    for n, (kind, pi) in ids.items():
        graph.setdefault(n, set())
        if pi > 0:
            graph[n] |= {m for m, (_, pj) in ids.items() if pj == pi - 1}
        if kind == "gate":
            graph[n] |= {m for m, (k2, pj) in ids.items() if pj == pi and k2 == "step"}
    state, stack = {}, []

    def dfs(n):
        state[n] = 1
        stack.append(n)
        for m in sorted(graph.get(n, ())):
            if state.get(m) == 1:
                E("There is a cycle: %s." % " -> ".join(stack[stack.index(m):] + [m]))
                return True
            if m not in state and dfs(m):
                return True
        stack.pop()
        state[n] = 2
        return False
    for n in sorted(graph):
        if n not in state and dfs(n):
            break
    return errs


def step_uses(step):
    """Ids of the steps whose output this step uses ('@id' inputs and {dir.id} in the prompt)."""
    u = {i[1:] for i in step.get("inputs") or [] if isinstance(i, str) and i.startswith("@")}
    for ref in REF.findall(step.get("prompt") or ""):
        p = ref.split(".")
        if p[0] == "dir" and len(p) == 2:
            u.add(p[1])
    return u


def mac_start(pid):
    """macOS: when this process began, in seconds since 1970; None: it isn't running. The system's own library first, because a sandbox can forbid 'ps'."""
    try:
        import ctypes
        lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        lib.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        b = ctypes.create_string_buffer(136)  # struct proc_bsdinfo of sys/proc_info.h: pbi_status at 4, pbi_start_tvsec at 120
        if lib.proc_pidinfo(pid, 3, 0, b, 136) == 136:
            return None if int.from_bytes(b[4:8], sys.byteorder) == 5 else int.from_bytes(b[120:128], sys.byteorder)
        if ctypes.get_errno() == errno.ESRCH:
            return None
    except (OSError, AttributeError, ImportError):
        pass
    r = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "stat=,lstart="], capture_output=True, text=True, errors="replace",
                       stdin=subprocess.DEVNULL, env={"LC_ALL": "C", "TZ": "UTC"}, timeout=20)
    words = r.stdout.split()  # Ss Sun Dec 27 21:09:11 2026
    return None if len(words) != 6 or words[0].startswith("Z") else calendar.timegm(time.strptime(" ".join(words[1:]), "%a %b %d %H:%M:%S %Y"))


def leave(code):
    """End this program. Python before 3.13 can crash at its end when a thread is just beginning, so off Windows (there Hoghm has its own, newer Python) its clean-up is left out."""
    if os.name == "nt" or sys.version_info >= (3, 13):
        sys.exit(code)
    for t in threading.enumerate():
        if not t.daemon and t is not threading.current_thread():
            t.join()
    for f in (sys.stdout, sys.stderr):
        try:
            f.flush()
        except (OSError, ValueError, AttributeError):
            pass
    os._exit(code if isinstance(code, int) else 0 if code is None else 1)


def typed(args):
    """A command as one can type it: for cmd and PowerShell on Windows, for a shell on Linux and macOS."""
    return subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)


def proc_identity(pid):
    """A text that names one running process: its start time and program name. None if it is not running."""
    try:
        pid = int(pid)
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.OpenProcess.restype = wintypes.HANDLE
            k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k.CloseHandle.argtypes = [wintypes.HANDLE]
            k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
            k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
            h = k.OpenProcess(0x1000, False, pid)
            if not h:
                return None
            try:
                code = wintypes.DWORD()
                if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:
                    return None
                t = [wintypes.FILETIME() for _ in range(4)]
                k.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
                buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
                return "%d|%s" % ((t[0].dwHighDateTime << 32) | t[0].dwLowDateTime, os.path.basename(buf.value).lower())
            finally:
                k.CloseHandle(h)
        if not os.path.isdir("/proc/self"):  # macOS
            began = mac_start(pid)
            return None if began is None else "%d|" % began
        with open("/proc/%d/stat" % pid) as f:
            data = f.read()
        comm, rest = data[data.index("(") + 1:data.rindex(")")], data[data.rindex(")") + 1:].split()
        return None if rest[0] == "Z" else "%s|%s" % (rest[19], comm)
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def same_process(pid, ident):
    """Is the process with this number still the one we noted? By start time only: a starter that runs `exec` changes its program name
    after we noted it. Start time (clock ticks since boot on Linux, creation time on Windows) with the number is enough; the old text
    still has the name after the bar, which is ignored."""
    cur = proc_identity(pid)
    return bool(ident) and cur is not None and cur.partition("|")[0] == str(ident).partition("|")[0]


def kill_tree_pid(pid):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=0x08000000)
        else:
            os.killpg(int(pid), signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass


def wait_gone(pid, ident, seconds=5):
    """After kill_tree_pid: a process that was told to die can still finish what it is just writing. Off Windows also its children, which are in its group."""
    def there():
        if os.name == "nt":
            return same_process(pid, ident)
        try:
            os.killpg(int(pid), 0)
            return True
        except OSError:  # nobody is left, or (macOS) only dead ones that nobody has collected
            return False
    until = time.monotonic() + seconds
    while there() and time.monotonic() < until:
        time.sleep(0.02)


# ---------------------------------------------------------------- ACP client
class AgentError(Exception):
    pass


_one_start = threading.Lock()

# Linux: a small program stands between the controller and the agent. It holds the read end of a pipe whose write end only the
# controller has. When the controller dies (also by kill -9) the pipe ends, and the program ends its whole process group.
# Not PR_SET_PDEATHSIG: it follows the thread that started the child, reaches only the child and not its children, and needs preexec_fn.
WATCHER = """import os, signal, subprocess, sys, threading
fd = int(sys.argv[1])
try:
    p = subprocess.Popen(sys.argv[2:])
except OSError as e:
    sys.stderr.write("cannot start %s: %s\\n" % (sys.argv[2], e)); sys.exit(127)
def watch():
    try:
        os.read(fd, 1)  # nobody writes: this returns when the controller has gone
    finally:
        os.killpg(0, signal.SIGKILL)
threading.Thread(target=watch, daemon=True).start()
code = p.wait()
if code < 0:
    signal.signal(-code, signal.SIG_DFL); os.kill(os.getpid(), -code)
sys.exit(code)
"""

_job = []


def tie_to_job(p):
    """Windows: the program joins a job that ends all its programs when the last handle of the job closes (that is, when this process
    ends, however it ends). If it cannot be done (for example an old Windows, or a job that does not allow it), go on as before.
    It is called right after the start, so a very quick grandchild may escape."""
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        if not _job:
            class Basic(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD),
                            ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

            class Io(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                                              "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

            class Extended(ctypes.Structure):
                _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Io), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
            h = k.CreateJobObjectW(None, None)
            info = Extended()
            info.BasicLimitInformation.LimitFlags = 0x2000 | 0x800  # KILL_ON_JOB_CLOSE, and BREAKAWAY_OK: a program that asks to leave a job at its start would fail without it
            if not h or not k.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)):  # 9 = JobObjectExtendedLimitInformation
                return False
            _job.append(h)  # never closed by us: Windows closes it when this process ends
        return bool(k.AssignProcessToJobObject(_job[0], int(p._handle)))  # inside another job this makes a nested job (Windows 8 and later)
    except Exception:
        return False


def start_process(argv, tie=False, **kw):
    """One by one. Windows sometimes holds a new process for 5 seconds: measured about 1 in 5 pairs created at the same moment,
    about 1 in 70 when created one after the other. It costs only time.
    tie: the program must not outlive this process. On Linux p.tie is the write end of the pipe, to be closed (untie) when the
    program is ended; the program must be a group leader there (start_new_session)."""
    with _one_start:
        if not tie:
            return subprocess.Popen(argv, **kw)
        if os.name == "nt":
            p = subprocess.Popen(argv, **kw)
            tie_to_job(p)
            return p
        try:
            r, w = os.pipe()
        except OSError:
            return subprocess.Popen(argv, **kw)
        try:
            p = subprocess.Popen([sys.executable, "-S", "-c", WATCHER, str(r)] + list(argv), pass_fds=(r,), **kw)
        except BaseException:
            os.close(w)
            raise
        finally:
            os.close(r)
        p.tie = w
        return p


def untie(p):
    w = getattr(p, "tie", None)
    p.tie = None
    if w is not None:
        try:
            os.close(w)
        except OSError:
            pass


def refusal(text):
    """The reason when a turn ended with an error of the model's service, or None. Codex's adapter ends such a turn as if all was well
    and writes the error as the agent's last line: {"type": "error", "status": 400, "error": {"message": ...}}."""
    last = (text.strip().splitlines() or [""])[-1].strip()
    if not last.startswith("{"):
        return None
    try:
        x = json.loads(last)
    except ValueError:
        return None
    if x.get("type") != "error" or not isinstance(x.get("status"), int) or not isinstance(x.get("error"), dict):
        return None
    return str(x["error"].get("message") or x["error"].get("type") or "error %d" % x["status"])[:300]


class Acp:
    """One agent process. Newline-delimited JSON-RPC on stdio."""

    def __init__(self, argv, env, cwd, policy, log, watch=None):
        """watch: gets every tool call of the agent and every news about one."""
        self.policy, self.log, self.watch = policy, log, watch
        self.n, self.pending, self.closed, self.text = 0, {}, threading.Event(), []
        self.last_tool = 0  # how much text there was at the last call of a tool
        self.writing = threading.Lock()
        self.err = []
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        else:
            kw["start_new_session"] = True
        self.p = start_process(argv, tie=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env,
                               text=True, encoding="utf-8", errors="replace", bufsize=1, **kw)
        self.readers = [threading.Thread(target=f, daemon=True) for f in (self._read, self._read_err)]
        for t in self.readers:
            t.start()

    def _send(self, o):
        try:
            with self.writing:  # the reading thread also answers the agent
                self.p.stdin.write(json.dumps(o) + "\n")
                self.p.stdin.flush()
        except (OSError, ValueError):
            pass

    def _read_err(self):
        for line in self.p.stderr:
            self.err.append(line)
            del self.err[:-30]

    def _read(self):
        try:
            for line in self.p.stdout:
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if "method" not in m:
                    box = self.pending.get(m.get("id"))
                    if box:
                        box[1] = m
                        box[0].set()
                elif m["method"] == "session/request_permission":
                    self._send({"jsonrpc": "2.0", "id": m["id"], "result": {"outcome": self.policy(m.get("params") or {})}})
                elif m["method"] == "session/update":
                    u = (m.get("params") or {}).get("update") or {}
                    if u.get("sessionUpdate") == "agent_message_chunk":
                        self.text.append((u.get("content") or {}).get("text", ""))
                    elif u.get("sessionUpdate") == "tool_call":
                        self.last_tool = len(self.text)
                        self.log("tool: %s" % (u.get("title") or u.get("kind") or ""))
                    if self.watch and u.get("sessionUpdate") in ("tool_call", "tool_call_update"):
                        try:
                            self.watch(u)
                        except Exception as e:  # a strange call must not end the talk with the agent
                            self.log("not noted: %r" % e)
                elif "id" in m:
                    self._send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "not supported"}})
        finally:
            self.closed.set()
            for box in list(self.pending.values()):
                box[0].set()

    def begin(self, method, params):
        """Send a request and go on. box[0] is set when the answer is there; then answer(method, box)."""
        self.n += 1
        if method == "session/prompt":
            self.turn = len(self.text)
        box = [threading.Event(), None]
        self.pending[self.n] = box
        self._send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
        if self.closed.is_set():  # ended before we asked: nobody will answer
            box[0].set()
        return box

    def request(self, method, params, deadline, stop):
        box = self.begin(method, params)
        while not box[0].wait(0.2):
            if stop.is_set():
                raise AgentError("stopped")
            if time.time() > deadline:
                raise TimeoutError(method)
        return self.answer(method, box)

    def answer(self, method, box):
        if box[1] is None:
            try:
                self.p.wait(3)  # its output ends a moment before the process does
            except subprocess.TimeoutExpired:
                pass
            raise AgentError("the agent process ended (exit code %s) %s" % (self.p.poll(), "".join(self.err)[-300:].strip()))
        if "error" in box[1]:
            raise AgentError("%s failed: %s" % (method, json.dumps(box[1]["error"])[:300]))
        if method == "session/prompt" and (why := refusal("".join(self.text[self.turn:]))):
            raise AgentError("the model did not work: %s" % why)
        return box[1].get("result") or {}

    def last_words(self, since):
        """What the agent said after its last tool call: its answer, without the notes on the way to it."""
        return "".join(self.text[max(since, self.last_tool):]).strip() or "".join(self.text[since:])

    def cancel(self, sid):
        self._send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})

    def kill(self):
        # also when the agent itself has ended: its children may still run (taskkill /T and killpg find them only while the group exists)
        if self.p.poll() is None or os.name != "nt":
            kill_tree_pid(self.p.pid)
        try:
            self.p.wait(5)
        except Exception:
            pass
        for t, f in zip(self.readers, (self.p.stdout, self.p.stderr)):
            t.join(1)
            if not t.is_alive():  # closing a pipe that is still being read could hang
                f.close()
        try:
            self.p.stdin.close()
        except (OSError, ValueError):
            pass
        untie(self.p)


def permission_policy(project, write_dir, log):
    """Read inside the project: yes. Write inside the step's own folder: yes. Everything else: no, and write it down."""
    project, write_dir = _norm(project), _norm(write_dir)

    def inside(p, base):
        return any(x == base or x.startswith(base + os.sep) for x in (_norm(p), _norm(os.path.realpath(p))))  # also through a link to the project

    def paths(tc):
        out = [l.get("path") for l in tc.get("locations") or [] if isinstance(l, dict) and l.get("path")]
        ri = tc.get("rawInput")
        if isinstance(ri, dict):
            for k in ("path", "file_path", "filePath", "file", "target_file"):
                if isinstance(ri.get(k), str):
                    out.append(ri[k])
        return out

    def decide(params):
        tc = params.get("toolCall") or {}
        kind, ps = tc.get("kind"), paths(tc)
        ok = False
        if ps:
            if kind in ("read", "search"):
                ok = all(inside(p, project) for p in ps)
            elif kind in ("edit", "delete", "move"):
                ok = all(inside(p, write_dir) for p in ps)
        opts = params.get("options") or []
        pick = next((o for o in opts if o.get("kind") == ("allow_once" if ok else "reject_once")), None)
        log("permission %s: %s %s %s" % ("ALLOWED" if ok else "DECLINED", kind, tc.get("title", ""), ps))
        if pick:
            return {"outcome": "selected", "optionId": pick["optionId"]}
        return {"outcome": "cancelled"}
    return decide


# ---------------------------------------------------------------- controller
class Controller:
    def __init__(self, run_dir, max_parallel=None, wait=True):
        self.run_dir = Path(run_dir).resolve()
        self.state = read_json(self.run_dir / "state.json")
        self.plan = read_json(self.run_dir / "plan.json")
        self.project = Path(self.state["project"])
        self.max_parallel = max_parallel or self.plan.get("max_parallel", 2)
        self.wait = wait
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.kinds = agent_table(self.plan)
        self.windows = {}
        tops = {Path(s["write_dir"]).parts[0] for ph in self.plan["phases"] for s in ph["steps"]}
        tops |= {Path(i).parts[0] for ph in self.plan["phases"] for s in ph["steps"] for i in s.get("inputs") or [] if not i.startswith("@") and len(Path(i).parts) > 1}
        tops |= {Path(w).as_posix() for w in self.plan.get("watch", [])}
        self.watch = sorted(t for t in tops if (self.project / t).is_dir())
        self.steps = {s["id"]: (ph["id"], s) for ph in self.plan["phases"] for s in ph["steps"]}
        self.gates = {g["id"]: (ph["id"], g) for ph in self.plan["phases"] for g in ph.get("gates") or []}

    # -- state on disk
    def save(self):
        with self.lock:
            self.state["updated"] = now()
            write_json(self.run_dir / "state.json", self.state)
            try:
                write_text(self.run_dir / "flow.html", render_html(self.plan, self.state))
            except Exception as e:  # the picture must never stop the run
                self.event("picture-error", error=str(e))

    def event(self, kind, **kw):
        with self.lock:
            with open(self.run_dir / "events.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": now(), "event": kind, **kw}) + "\n")

    def set_step(self, sid, **kw):
        with self.lock:
            self.state["steps"][sid].update(kw)
            self.save()

    def slog(self, sid):
        path = self.run_dir / "logs" / (sid + ".log")
        path.parent.mkdir(exist_ok=True)

        def log(msg):
            with self.lock, open(path, "a", encoding="utf-8") as f:
                f.write("%s %s\n" % (now(), msg))
        return log

    def stop_file(self):
        return self.run_dir / "STOP"

    def stopping(self):
        if self.stop_file().exists():
            self.stop.set()
        return self.stop.is_set()

    # -- the controller lock (one controller per run)
    def take_lock(self):
        lf = self.run_dir / "controller.pid"
        if lock_alive(lf):
            raise SystemExit("Another controller (%s) is working on this run." % lf.read_text().strip())
        write_text(lf, "%s:%d" % (os.name, os.getpid()))

    def drop_lock(self):
        try:
            (self.run_dir / "controller.pid").unlink()
        except OSError:
            pass

    # -- main loop
    def run(self):
        self.take_lock()
        try:
            self.stop_file().unlink(missing_ok=True)
            self.kill_orphans()
            with self.lock:
                for sid, s in self.state["steps"].items():
                    if s["state"] == "RUNNING":
                        s["state"] = "INTERRUPTED"
                self.state["status"], self.state["message"] = "RUNNING", ""
                self.save()
            self.event("controller-start", pid=os.getpid())
            phases, i = self.plan["phases"], 0
            while i < len(phases):
                ph = phases[i]
                ps = self.state["phases"][ph["id"]]
                if ps["status"] == "DONE":
                    i += 1
                    continue
                ps["status"] = "RUNNING"
                self.save()
                todo = [s["id"] for s in ph["steps"] if self.state["steps"][s["id"]]["state"] in ("PENDING", "INTERRUPTED")]
                self.run_steps(todo)
                if self.stopping():
                    return self.finish("STOPPED", "Stopped by the user.")
                failed = [s["id"] for s in ph["steps"] if self.state["steps"][s["id"]]["state"] == STEP_FAILED]
                if failed:
                    ps["status"] = "FAILED"
                    return self.finish("FAILED", "Phase '%s' stopped: failed step(s) %s. Use 'retry <step>' after the cause is fixed." % (ph["id"], ", ".join(failed)))
                jump = None
                for g in ph.get("gates") or []:
                    r = self.run_gate(g)
                    if r == "REWORK":
                        jump = self.state["gates"][g["id"]]["jump"]
                        break
                    if r:
                        return r
                if jump is not None:
                    i = jump
                    continue
                ps["status"] = "DONE"
                self.save()
                i += 1
            self.finish("DONE", "All phases are done.")
        finally:
            self.drop_lock()

    def finish(self, status, message):
        with self.lock:
            self.state["status"], self.state["message"] = status, message
            self.save()
        self.event("run-" + status.lower(), message=message)
        return status

    def run_steps(self, todo):
        if not todo:
            return
        with ThreadPoolExecutor(max_workers=self.max_parallel) as pool:
            futs = [pool.submit(self.execute_step, sid) for sid in todo]
            while not all(f.done() for f in futs):
                self.stopping()  # lets the 'stop' command reach steps that are waiting for an agent
                time.sleep(0.2)
            for f in futs:
                f.result()

    # -- one step
    def execute_step(self, sid):
        ph, step = self.steps[sid]
        tries = 1 + step.get("retries", 0)
        for i in range(tries):
            if self.stopping():
                self.set_step(sid, state="INTERRUPTED")
                return
            with self.lock:
                self.state["steps"][sid]["attempts"] += 1
                n = self.state["steps"][sid]["attempts"]
            self.set_step(sid, state="RUNNING", started=now(), ended=None, error=None)
            self.event("step-start", step=sid, attempt=n)
            try:
                ok, why = self.attempt(sid, step)
            except Exception as e:  # a bug here must fail the step, not the run
                ok, why = False, "controller error: %r" % e
            if self.stopping() and not ok:
                self.set_step(sid, state="INTERRUPTED", ended=now(), error="stopped")
                return
            if ok:
                self.set_step(sid, state=STEP_DONE, ended=now(), error=None, agent_pid=None)
                self.event("step-done", step=sid)
                return
            self.set_step(sid, state=STEP_FAILED, ended=now(), error=why, agent_pid=None)
            self.event("step-failed", step=sid, error=why, attempt=n)

    def render_prompt(self, sid, step):
        wd = self.step_dir(step)

        def sub(m):
            parts = m.group(1).split(".")
            if parts[0] == "self":
                return str(wd) if parts[1] == "dir" else sid
            if parts[0] == "dir":
                return str(self.step_dir(self.steps[parts[1]][1]))
            a = self.state["gates"][parts[1]].get("answer")
            if not a:
                raise RuntimeError("gate '%s' has no answer yet" % parts[1])
            return str(a.get({"choice": "choice", "text": "text", "at": "at", "by": "by"}[parts[2]]) or "")
        text = REF.sub(sub, step["prompt"])
        ins = []
        for i in step.get("inputs") or []:
            if i.startswith("@"):
                t = self.steps[i[1:]][1]
                ins += [str(self.step_dir(t) / o) for o in t["outputs"]]
            else:
                ins.append(str(self.project / i))
        note = self.state["steps"][sid].get("rework_note")
        if note:
            text += "\n\n--- Rework request from the user (round %d, answer '%s') ---\n%s" % (note["round"], note["choice"], note["text"] or "(no text: please do this step again, better)")
        rules = ["", "--- Rules from the controller (not part of your task text) ---"]
        if ins:
            rules.append("Input files you may read: " + ", ".join(ins))
        rules.append("Write every result file ONLY inside this folder: %s" % wd)
        rules.append("You must create these files: " + ", ".join(step["outputs"]))
        rules.append("Anything else you try to write will be declined. Your last message does not count as done: the controller checks the files itself.")
        return text + "\n" + "\n".join(rules)

    def step_dir(self, step):
        return (self.project / step["write_dir"]).resolve()

    def attempt(self, sid, step):
        log = self.slog(sid)
        wd = self.step_dir(step)
        wd.mkdir(parents=True, exist_ok=True)
        for o in step["outputs"]:  # an old file must never look like new work
            try:
                (wd / o).unlink()
            except OSError:
                pass
        t_start = time.time()
        with self.lock:
            self.windows[sid] = [t_start, None]
        before = self.snapshot()
        ag = step["agent"]
        spec = self.kinds[ag["kind"]]
        argv = list(spec["command"])
        env = dict(os.environ, **{k: str(v) for k, v in (spec.get("env") or {}).items()})
        env["AGENT_RELAY_DATA"] = str(self.run_dir / "relay" / sid)
        env["NO_BROWSER"] = "1"
        if ag["kind"] == "codex":
            cfg = {"model_reasoning_effort": ag.get("effort") or "low", "notify": []}
            if ag.get("model"):
                cfg["model"] = ag["model"]
            env["CODEX_CONFIG"] = json.dumps(cfg)
        deadline = t_start + step.get("timeout_s", 600)
        try:
            prompt = self.render_prompt(sid, step)
        except Exception as e:
            return False, "cannot build the prompt: %s" % e
        log("start %s model=%s effort=%s" % (ag["kind"], ag.get("model"), ag.get("effort")))
        acp = Acp(argv, env, str(self.project), permission_policy(self.project, wd, log), log)
        self.set_step(sid, agent_pid=acp.p.pid, agent_ident=proc_identity(acp.p.pid))
        sid_acp = None
        try:
            try:
                acp.request("initialize", {"protocolVersion": 1, "clientCapabilities": {}, "clientInfo": {"name": "agent-flow", "version": "1"}}, deadline, self.stop)
                sid_acp = acp.request("session/new", {"cwd": str(self.project), "mcpServers": []}, deadline, self.stop)["sessionId"]
                if ag["kind"] != "codex":
                    for cid, val in (("model", ag.get("model")), ("thought_level", ag.get("effort"))):
                        if val:
                            try:
                                acp.request("session/set_config_option", {"sessionId": sid_acp, "configId": cid, "value": val}, deadline, self.stop)
                            except AgentError as e:
                                log("could not set %s: %s" % (cid, e))
                res = acp.request("session/prompt", {"sessionId": sid_acp, "prompt": [{"type": "text", "text": prompt}]}, deadline, self.stop)
                log("turn ended: %s" % res.get("stopReason"))
            except TimeoutError:
                if sid_acp:
                    acp.cancel(sid_acp)
                    time.sleep(1)
                return False, "timeout after %s s" % step.get("timeout_s", 600)
            except AgentError as e:
                return False, str(e)
        finally:
            log("agent said: " + "".join(acp.text)[-1500:].replace("\n", " "))
            acp.kill()
        after = self.snapshot()
        with self.lock:
            self.windows[sid][1] = time.time()
        bad = self.outside_changes(sid, wd, before, after)
        if bad:
            log("OUTSIDE CHANGE: " + bad)
            return False, bad
        return self.verify(sid, step, wd, t_start, log)

    # -- "write only in your own folder" is checked here, after the step. It is not enforced.
    def snapshot(self):
        snap, skip = {}, _norm(self.run_dir)
        root = str(self.project)
        for e in os.scandir(root):
            if e.is_file(follow_symlinks=False):
                snap[e.name] = self._sig(e.path)
        for w in self.watch:
            for dp, dns, fns in os.walk(os.path.join(root, w)):
                dns[:] = [d for d in dns if d != ".git" and _norm(os.path.join(dp, d)) != skip]
                for fn in fns:
                    fp = os.path.join(dp, fn)
                    snap[os.path.relpath(fp, root).replace(os.sep, "/")] = self._sig(fp)
        return snap

    @staticmethod
    def _sig(path):
        try:
            st = os.stat(path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def outside_changes(self, sid, wd, before, after):
        mine = self.windows[sid]
        with self.lock:
            others = [o for o, w in self.windows.items() if o != sid and w[0] <= (mine[1] or 1e18) and (w[1] is None or w[1] >= mine[0])]
        own = [wd] + [self.step_dir(self.steps[o][1]) for o in others]
        changed = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p)
                         if not any(_overlap(self.project / p, d) for d in own))
        if not changed:
            return ""
        names = ", ".join(changed[:8]) + (" and %d more" % (len(changed) - 8) if len(changed) > 8 else "")
        if others:
            return "files changed outside the step folder: %s. It was this step or one of the steps that ran at the same time (%s); cannot tell which." % (names, ", ".join(sorted(others)))
        return "wrote outside its own folder: %s" % names

    def verify(self, sid, step, wd, t_start, log):
        """The end of a turn is not the end of the work. Files must exist, be new and non-empty, and the check must pass."""
        for o in step["outputs"]:
            f = wd / o
            if not f.is_file():
                return False, "expected file is missing: %s" % o
            st = f.stat()
            if st.st_size == 0:
                return False, "expected file is empty: %s" % o
            if st.st_mtime < t_start - 1:
                return False, "expected file is not new: %s" % o
        if step.get("check"):
            argv = [self.fill(a, wd) for a in step["check"]]
            try:
                r = subprocess.run(argv, cwd=self.project, capture_output=True, text=True, timeout=120, **nowin())
            except Exception as e:
                return False, "check could not run: %r" % e
            log("check exit %s: %s" % (r.returncode, (r.stdout + r.stderr)[-500:].replace("\n", " ")))
            if r.returncode != 0:
                return False, "check failed (exit %s): %s" % (r.returncode, (r.stdout + r.stderr)[-200:].strip())
        return True, ""

    def fill(self, a, wd=""):
        return a.replace("{python}", sys.executable).replace("{dir}", str(wd)).replace("{project}", str(self.project)).replace("{run}", str(self.run_dir))

    # -- gates
    def run_gate(self, g):
        gs = self.state["gates"][g["id"]]
        if gs["state"] == "PASSED":
            return None
        gid = g["id"]
        if g["type"] == "check":
            gs["state"] = "RUNNING"
            self.save()
            try:
                r = subprocess.run([self.fill(a) for a in g["command"]], cwd=self.project, capture_output=True, text=True, timeout=g.get("timeout_s", 120), **nowin())
                ok, out = r.returncode == 0, (r.stdout + r.stderr)[-300:].strip()
            except Exception as e:
                ok, out = False, repr(e)
            gs.update(state="PASSED" if ok else "FAILED", detail=out, at=now())
            self.save()
            self.event("gate-check", gate=gid, ok=ok)
            if not ok:
                return self.finish("FAILED", "Check gate '%s' failed: %s" % (gid, out))
            return None
        # human gate: only a file written by the 'answer' command (the user) counts
        gs["state"] = "WAITING"
        self.save()
        self.event("gate-open", gate=gid)
        afile = self.run_dir / "answers" / (gid + ".json")
        while True:
            if self.stopping():
                return self.finish("STOPPED", "Stopped by the user.")
            if afile.exists():
                try:
                    a = read_json(afile)
                    assert a.get("choice") in g["choices"], "choice is not one of %s" % g["choices"]
                    if a.get("text") and not g.get("allow_text"):
                        raise AssertionError("this gate does not take text")
                except Exception as e:
                    afile.rename(afile.with_name(gid + ".rejected-%d.json" % time.time()))
                    self.event("answer-rejected", gate=gid, error=str(e))
                    continue
                if a["choice"] in (g.get("rework_on") or {}):
                    if gs.get("rounds", 0) >= g.get("max_rounds", 3):
                        afile.rename(afile.with_name(gid + ".rejected-%d.json" % time.time()))
                        gs["detail"] = "Rework limit of %d rounds is reached. Choose another answer." % g.get("max_rounds", 3)
                        self.save()
                        self.event("answer-rejected", gate=gid, error="rework limit reached")
                        continue
                    self.start_rework(g, a, afile)
                    return "REWORK"
                gs.update(answer=a, at=now())
                stop_now = a["choice"] in (g.get("stop_on") or [])
                gs["state"] = "STOPPED" if stop_now else "PASSED"
                self.save()
                self.event("gate-answered", gate=gid, choice=a["choice"], by=a.get("by"))
                if stop_now:
                    return self.finish("STOPPED", "Gate '%s' was answered '%s'." % (gid, a["choice"]))
                return None
            if not self.wait:
                return self.finish("WAITING", "Waiting for the answer to gate '%s'." % gid)
            time.sleep(0.3)

    def start_rework(self, g, a, afile):
        """Reset the named steps and every step that uses their outputs; the gate asks again after they ran."""
        gid, gs = g["id"], self.state["gates"][g["id"]]
        names = list(g["rework_on"][a["choice"]])
        affected = set(names)
        grew = True
        while grew:
            grew = False
            for sid, (_, st) in self.steps.items():
                if sid not in affected and step_uses(st) & affected:
                    affected.add(sid)
                    grew = True
        gs["rounds"] = gs.get("rounds", 0) + 1
        order = [p["id"] for p in self.plan["phases"]]
        first = min(order.index(self.steps[x][0]) for x in affected)
        with self.lock:
            for sid in affected:
                self.state["steps"][sid].update(state="PENDING", error=None, started=None, ended=None, agent_pid=None, agent_ident=None,
                                                rework_note={"round": gs["rounds"], "choice": a["choice"], "text": a.get("text", "")} if sid in names else None)
            for pid in order[first:order.index(self.gates[gid][0]) + 1]:
                self.state["phases"][pid]["status"] = "PENDING"
            gs.setdefault("history", []).append(dict(a, round=gs["rounds"], redone=sorted(affected)))
            gs.update(state="PENDING", answer=None, jump=first, detail="Round %d: redoing %s" % (gs["rounds"], ", ".join(sorted(affected))))
            self.save()
        afile.rename(afile.with_name("%s.round%d.json" % (gid, gs["rounds"])))
        self.event("gate-rework", gate=gid, choice=a["choice"], redo=sorted(affected), round=gs["rounds"])

    def kill_orphans(self):
        """After a killed controller, a step's agent may still run. End it only if the PID still belongs to the same
        program with the same start time as when we started it. Otherwise leave it alone and say so."""
        for sid, st in self.state["steps"].items():
            pid, ident = st.get("agent_pid"), st.get("agent_ident")
            if not pid or st["state"] != "RUNNING":
                continue
            cur = proc_identity(pid)
            if cur is None:
                self.event("orphan-gone", step=sid, pid=pid)
            elif same_process(pid, ident):
                kill_tree_pid(pid)
                self.event("orphan-killed", step=sid, pid=pid, identity=ident)
            else:
                self.event("orphan-not-ours", step=sid, pid=pid, recorded=ident, found=cur)


def lock_alive(lf):
    """True/False for a controller started on this OS; None when it was started on the other OS (cannot tell)."""
    if not Path(lf).exists():
        return False
    osname, _, pid = Path(lf).read_text().strip().partition(":")
    return pid_alive(pid) if osname == os.name else None


def nowin():
    return {"creationflags": 0x08000000} if os.name == "nt" else {}


def pid_alive(pid):
    return proc_identity(pid) is not None


# ---------------------------------------------------------------- the picture
def render_html(plan, state):
    esc = html.escape

    def dur(s):
        if not s.get("started"):
            return ""
        a = datetime.fromisoformat(s["started"])
        b = datetime.fromisoformat(s["ended"]) if s.get("ended") and s["state"] != "RUNNING" else datetime.now(timezone.utc)
        return "%.1f s" % (b - a).total_seconds()
    cols = []
    uses = {st["id"]: step_uses(st) for ph in plan["phases"] for st in ph["steps"]}
    usedby = {}
    for a, us in uses.items():
        for u in us:
            usedby.setdefault(u, []).append(a)
    for ph in plan["phases"]:
        ps = state["phases"][ph["id"]]["status"]
        cards = []
        for s in ph["steps"]:
            st = state["steps"][s["id"]]
            ag = s["agent"]
            err = '<div class="err">%s</div>' % esc(st["error"]) if st.get("error") else ""
            ins = [i for i in s.get("inputs") or [] if not i.startswith("@")]
            io = []
            if ins:
                io.append("reads: " + ", ".join(ins))
            if uses[s["id"]]:
                io.append("uses output of: <b>%s</b>" % esc(", ".join(sorted(uses[s["id"]]))))
            io.append("writes: %s/ &rarr; %s" % (esc(s["write_dir"]), esc(", ".join(s["outputs"]))))
            if usedby.get(s["id"]):
                io.append("output used by: <b>%s</b>" % esc(", ".join(sorted(usedby[s["id"]]))))
            if s.get("check"):
                io.append("check: program")
            note = st.get("rework_note")
            if note:
                io.append("<b>rework round %d:</b> %s" % (note["round"], esc(note.get("text") or "(no text)")))
            cards.append('<div class="card %s"><b>%s</b><div>%s</div><div class="st">%s</div><div class="m">%s &middot; try %d &middot; %s</div><div class="io">%s</div>%s</div>' % (
                st["state"], esc(s.get("title") or s["id"]), esc(ag["kind"] + (" / " + ag["model"] if ag.get("model") else "")), st["state"],
                esc(dur(st)) or "not started", st["attempts"], esc(s["id"]), "<br>".join(io), err))
        cols.append('<section class="col"><h2>%s <small class="%s">%s</small></h2>%s</section>' % (esc(ph.get("title") or ph["id"]), ps, ps, "".join(cards)))
        gs = []
        for g in ph.get("gates") or []:
            st = state["gates"][g["id"]]
            q = ""
            if g["type"] == "human":
                rw = g.get("rework_on") or {}
                q = '<div class="q%s"><b>Question:</b> %s<br>Choices: %s%s' % (" open" if st["state"] == "WAITING" else "", esc(g["question"]), esc(", ".join(g["choices"])),
                    ("<br>Redo: " + esc("; ".join("%s &rarr; %s" % (c, ", ".join(v)) for c, v in rw.items())) + " (max %d rounds)" % g.get("max_rounds", 3)) if rw else "")
                if st["state"] == "WAITING":
                    q += "<br><code>answer %s --choice ...</code>" % esc(g["id"])
                if st.get("rounds"):
                    q += "<br>Rework rounds so far: %d" % st["rounds"]
                if st.get("answer"):
                    a = st["answer"]
                    q += '<br>Answer: <b>%s</b>%s<br>by %s at %s' % (esc(a["choice"]), esc(" - " + a["text"]) if a.get("text") else "", esc(str(a.get("by"))), esc(a.get("at", "")[11:19]))
                q += "</div>"
            else:
                q = '<div class="q">Program check: %s%s</div>' % (esc(" ".join(g["command"])[:120]), ("<br>" + esc(st["detail"])) if st.get("detail") else "")
            gs.append('<div class="gate"><div class="dia %s"><span>%s</span></div><div class="gl">%s<br><small>%s &middot; %s</small></div>%s</div>' % (
                st["state"], "?" if g["type"] == "human" else "&#10003;", esc(g.get("title") or g["id"]), esc(g["type"]), st["state"], q))
        if not gs:
            gs.append('<div class="gate none"><div class="gl"><small>no gate<br>&rarr;</small></div></div>')
        cols.append('<aside class="gcol">%s</aside>' % "".join(gs))
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="5"><title>%(t)s</title>
<style>
:root{--bg:#f6f7f9;--fg:#1d2330;--card:#fff;--line:#c9ced8;--mut:#5b6474;--ok:#1b7f3b;--run:#1f5fbf;--bad:#b3261e;--warn:#9a6700}
@media (prefers-color-scheme:dark){:root{--bg:#14171d;--fg:#e6e9ef;--card:#1f242d;--line:#3a4252;--mut:#9aa4b5;--ok:#58c27b;--run:#6ea8ff;--bad:#ff8a80;--warn:#e3b341}}
:root[data-theme=light]{--bg:#f6f7f9;--fg:#1d2330;--card:#fff;--line:#c9ced8;--mut:#5b6474;--ok:#1b7f3b;--run:#1f5fbf;--bad:#b3261e;--warn:#9a6700}
:root[data-theme=dark]{--bg:#14171d;--fg:#e6e9ef;--card:#1f242d;--line:#3a4252;--mut:#9aa4b5;--ok:#58c27b;--run:#6ea8ff;--bad:#ff8a80;--warn:#e3b341}
body{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,sans-serif}
header{display:flex;gap:16px;align-items:baseline;flex-wrap:wrap}h1{font-size:18px;margin:0}
.flow{display:flex;gap:0;align-items:flex-start;overflow-x:auto;margin-top:16px}
.col{min-width:230px;max-width:280px}.col h2{font-size:15px;margin:0 0 8px}small{color:var(--mut);font-weight:400}
.card{background:var(--card);border:1px solid var(--line);border-left:6px solid var(--mut);border-radius:6px;padding:8px 10px;margin-bottom:8px}
.card.DONE{border-left-color:var(--ok)}.card.RUNNING{border-left-color:var(--run)}.card.FAILED{border-left-color:var(--bad)}.card.INTERRUPTED{border-left-color:var(--warn)}
.st{font-weight:700;font-size:12px}.DONE .st{color:var(--ok)}.RUNNING .st{color:var(--run)}.FAILED .st{color:var(--bad)}.INTERRUPTED .st{color:var(--warn)}
.m{color:var(--mut);font-size:12px}.err{color:var(--bad);font-size:12px;margin-top:4px;word-break:break-word}
.gcol{min-width:150px;max-width:230px;padding:30px 12px 0;border-left:2px dashed var(--line);margin:0 12px}
.gate.none{text-align:center;margin-top:20px}.io{font-size:12px;color:var(--mut);margin-top:4px;word-break:break-word}.q.open{border-width:2px}
.gate{margin-bottom:16px}.dia{width:42px;height:42px;border:3px solid var(--mut);transform:rotate(45deg);margin:8px 0 14px 14px;display:flex;align-items:center;justify-content:center;background:var(--card)}
.dia span{transform:rotate(-45deg);font-weight:700}.dia.PASSED{border-color:var(--ok)}.dia.WAITING{border-color:var(--warn)}.dia.FAILED,.dia.STOPPED{border-color:var(--bad)}
.q{background:var(--card);border:1px solid var(--warn);border-radius:6px;padding:6px 8px;font-size:12px;margin-top:6px}
small.RUNNING{color:var(--run)}small.DONE{color:var(--ok)}small.FAILED{color:var(--bad)}
button{background:var(--card);color:var(--fg);border:1px solid var(--line);border-radius:4px;padding:2px 8px}
</style></head><body>
<header><h1>%(t)s</h1><span><b>Run: %(s)s</b></span><span class="m">%(m)s</span><small>updated %(u)s</small>
<button onclick="var r=document.documentElement,d=r.dataset.theme!=='dark';r.dataset.theme=d?'dark':'light';localStorage.t=r.dataset.theme">Light / dark</button></header>
<div class="flow">%(c)s</div>
<script>if(localStorage.t)document.documentElement.dataset.theme=localStorage.t</script></body></html>""" % {
        "t": esc(plan["name"]), "s": esc(state["status"]), "m": esc(state.get("message") or ""), "u": esc(state["updated"][11:19] + " UTC"), "c": "".join(cols)}


# ---------------------------------------------------------------- scenario export
def export_scenario(plan, plan_dir):
    """Map the plan to a ScenarioDefinition (version 0.1). Parallel steps become a fan-out/fan-in pair."""
    roles = [{"roleId": "main-session", "kind": "human-session"}, {"roleId": "runner", "kind": "runner"}]
    nodes, edges, gates, artifacts = [], [], [], []
    seen_roles = set()

    def edge(a, b):
        edges.append({"edgeId": "e%03d" % (len(edges) + 1), "from": a, "to": b, "type": "control"})
    prev = None
    for ph in plan["phases"]:
        pid = ph["id"]
        fo, fi = pid + "-start", pid + "-join"
        nodes.append({"nodeId": fo, "kind": "fan-out", "phase": pid, "title": "Start " + pid, "roleRef": "runner"})
        if prev:
            edge(prev, fo)
        for s in ph["steps"]:
            role = "agent-" + s["agent"]["kind"]
            if role not in seen_roles:
                seen_roles.add(role)
                roles.append({"roleId": role, "kind": "agent-cli", "adapter": "simulated-compiler"})
            aids = []
            for o in s["outputs"]:
                aid = (s["id"] + "-" + o).replace("/", "-").replace(".", "-")
                aids.append(aid)
                artifacts.append({"artifactId": aid, "mediaType": "text/plain", "path": s["write_dir"] + "/" + o, "phase": pid, "required": True})
            nodes.append({"nodeId": s["id"], "kind": "agent", "phase": pid, "title": s.get("title") or s["id"], "roleRef": role,
                          "promptTemplate": s["prompt"], "outputs": aids})
            edge(fo, s["id"])
        nodes.append({"nodeId": fi, "kind": "fan-in", "phase": pid, "title": "Join " + pid, "roleRef": "runner"})
        for s in ph["steps"]:
            edge(s["id"], fi)
        prev = fi
        for g in ph.get("gates") or []:
            nodes.append({"nodeId": g["id"], "kind": "gate", "phase": pid, "title": g.get("title") or g["id"], "gateRef": g["id"], "roleRef": "main-session"})
            edge(prev, g["id"])
            prev = g["id"]
    nodes.append({"nodeId": "complete", "kind": "terminal", "phase": "complete", "title": "Done", "roleRef": "runner"})
    edge(prev, "complete")
    next_target = {}
    order = [n["nodeId"] for n in nodes]
    for ph in plan["phases"]:
        for g in ph.get("gates") or []:
            nxt = [n for n in nodes if n["kind"] == "agent" and order.index(n["nodeId"]) > order.index(g["id"])]
            next_target[g["id"]] = nxt[0]["nodeId"] if nxt else None
    for ph in plan["phases"]:
        for g in ph.get("gates") or []:
            tgt = next_target[g["id"]] or g["id"]
            ent = {"gateId": g["id"], "allowedControlActions": ["RESUME", "STOP"], "responseSchemaRef": "schemas/gate-interaction.schema.json", "injectionTargets": [next_target[g["id"]] or "complete"]}
            if g["type"] == "human":
                ent["questions"] = [{"questionId": g["id"] + "-q", "prompt": g["question"], "answerMode": "choice", "required": True, "choices": g["choices"],
                                     "bindings": [{"bindingId": "bind-" + g["id"], "targetId": tgt, "useAs": "prompt-input", "targetPath": "answer_" + g["id"].replace("-", "_")}]}]
            gates.append(ent)
    return {"version": "0.1", "scenarioId": plan["name"], "title": plan["name"],
            "description": "Exported from an agent-flow plan. Order, phases, parallel branches and gates only; limits, checks and agent models are not carried over.",
            "source": {"kind": "direct-graph", "identity": "agent-flow:" + plan["name"], "projectionMode": "clean"},
            "parameters": {}, "roles": roles, "tools": [], "artifacts": artifacts, "pointers": [],
            "ledgers": [{"ledgerId": "event-ledger", "kind": "event", "path": "trace.jsonl", "appendOnly": True}],
            "policies": {"answersRequireDeclaredBindings": True, "graphAmendmentsRequireReview": True, "artifactDecisionsAreSeparate": True},
            "budgets": {"maxAgentInvocations": max(1, sum(len(p["steps"]) for p in plan["phases"])), "maxWallMinutes": 60},
            "nodes": nodes, "edges": edges, "gates": gates, "entryNodeId": nodes[0]["nodeId"], "terminalNodeIds": ["complete"]}


# ---------------------------------------------------------------- commands
def load_plan(path):
    path = Path(path).resolve()
    try:
        return read_json(path), path.parent
    except (OSError, ValueError) as e:
        raise SystemExit("Cannot read the plan %s: %s" % (path, e))


def fresh_state(plan, plan_dir, run_dir):
    return {"name": plan["name"], "status": "NEW", "message": "", "created": now(), "updated": now(), "project": str(project_root(plan, plan_dir)),
            "plan_digest": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()[:16],
            "phases": {p["id"]: {"status": "PENDING"} for p in plan["phases"]},
            "steps": {s["id"]: {"state": "PENDING", "attempts": 0, "started": None, "ended": None, "error": None, "agent_pid": None} for p in plan["phases"] for s in p["steps"]},
            "gates": {g["id"]: {"state": "PENDING", "answer": None} for p in plan["phases"] for g in p.get("gates") or []}}


def cmd_validate(a):
    plan, d = load_plan(a.plan)
    errs = validate_plan(plan, d)
    for e in errs:
        print("ERROR:", e)
    print("The plan is OK." if not errs else "%d error(s). Nothing was run." % len(errs))
    return 1 if errs else 0


def planned_state(plan, plan_dir):
    st = fresh_state(plan, plan_dir, None)
    st["status"], st["message"] = "PLANNED", "Plan only. Nothing was run."
    for v in st["phases"].values():
        v["status"] = "PLANNED"
    for v in st["steps"].values():
        v["state"] = "PLANNED"
    for v in st["gates"].values():
        v["state"] = "PLANNED"
    return st


def cmd_draw(a):
    plan, d = load_plan(a.plan)
    errs = validate_plan(plan, d)
    if errs:
        print("\n".join("ERROR: " + e for e in errs))
        print("Nothing was drawn.")
        return 1
    out = Path(a.out or Path(a.plan).resolve().with_suffix(".html"))
    write_text(out, render_html(plan, planned_state(plan, d)).replace('<meta http-equiv="refresh" content="5">', ""))
    print("Wrote", out)
    return 0


def cmd_run(a):
    plan, d = load_plan(a.plan)
    run_dir = Path(a.run_dir or d / "runs" / (plan.get("name", "run") + "-" + time.strftime("%Y%m%d-%H%M%S"))).resolve()
    errs = validate_plan(plan, d, run_dir)
    if errs:
        for e in errs:
            print("ERROR:", e)
        print("Nothing was run.")
        return 1
    if (run_dir / "state.json").exists():
        print("The run folder already has a run. Use 'resume'.")
        return 1
    run_dir.mkdir(parents=True, exist_ok=True)
    write_json(run_dir / "plan.json", plan)
    write_json(run_dir / "state.json", fresh_state(plan, d, run_dir))
    print("Run folder:", run_dir)
    return drive(run_dir, a)


def drive(run_dir, a):
    c = Controller(run_dir, getattr(a, "max_parallel", None), wait=not getattr(a, "no_wait", False))
    c.run()
    print("%s: %s" % (c.state["status"], c.state["message"]))
    return 0 if c.state["status"] in ("DONE", "WAITING") else 2


def cmd_resume(a):
    return drive(a.run_dir, a)


def cmd_status(a):
    s = read_json(Path(a.run_dir) / "state.json")
    if a.json:
        print(json.dumps(s, indent=1))
        return 0
    alive = lock_alive(Path(a.run_dir) / "controller.pid")
    print("Run %s: %s %s (controller %s)" % (s["name"], s["status"], s["message"], {True: "running", False: "not running", None: "started on the other OS, cannot tell"}[alive]))
    for sid, st in s["steps"].items():
        print("  step %-14s %-12s tries %d  %s" % (sid, st["state"], st["attempts"], st.get("error") or ""))
    for gid, g in s["gates"].items():
        print("  gate %-14s %-12s %s" % (gid, g["state"], ("answer: %(choice)s by %(by)s at %(at)s" % g["answer"]) if g.get("answer") else ""))
    return 0


def cmd_answer(a):
    run_dir = Path(a.run_dir)
    plan = read_json(run_dir / "plan.json")
    g = next((g for p in plan["phases"] for g in p.get("gates") or [] if g["id"] == a.gate), None)
    if not g or g["type"] != "human":
        print("There is no human gate '%s'." % a.gate)
        return 1
    if a.choice not in g["choices"]:
        print("'%s' is not a choice of this gate. Choices: %s." % (a.choice, ", ".join(g["choices"])))
        return 1
    if a.text and not g.get("allow_text"):
        print("This gate does not take text.")
        return 1
    write_json(run_dir / "answers" / (a.gate + ".json"), {"choice": a.choice, "text": a.text or "", "by": a.by, "at": now()})
    print("Answer recorded for gate '%s'." % a.gate)
    return 0


def cmd_retry(a):
    run_dir = Path(a.run_dir)
    if lock_alive(run_dir / "controller.pid") is not False:
        print("A controller may still be running. Stop it first (command 'stop').")
        return 1
    s = read_json(run_dir / "state.json")
    st = s["steps"].get(a.step)
    if not st or st["state"] not in (STEP_FAILED, "INTERRUPTED"):
        print("Step '%s' is not FAILED or INTERRUPTED. Only that can be retried." % a.step)
        return 1
    plan = read_json(run_dir / "plan.json")
    ph = next(p["id"] for p in plan["phases"] if any(x["id"] == a.step for x in p["steps"]))
    st.update(state="PENDING", error=None, started=None, ended=None, agent_pid=None)
    s["phases"][ph]["status"] = "PENDING"
    s["updated"] = now()
    write_json(run_dir / "state.json", s)
    print("Step '%s' will run again." % a.step)
    return 0 if a.no_run else drive(run_dir, a)


def cmd_stop(a):
    run_dir = Path(a.run_dir)
    write_text(run_dir / "STOP", now())
    if lock_alive(run_dir / "controller.pid") is False:
        s = read_json(run_dir / "state.json")
        s["status"], s["message"] = "STOPPED", "Stopped by the user."
        write_json(run_dir / "state.json", s)
    print("Stop requested.")
    return 0


def cmd_export(a):
    plan, d = load_plan(a.plan)
    errs = validate_plan(plan, d)
    if errs:
        print("\n".join("ERROR: " + e for e in errs))
        return 1
    write_json(a.out, export_scenario(plan, d))
    print("Wrote", a.out)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="agent_flow", description="Workflow controller: phases, parallel steps, gates.")
    sp = p.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("validate"); x.add_argument("plan"); x.set_defaults(f=cmd_validate)
    x = sp.add_parser("run"); x.add_argument("plan"); x.add_argument("--run-dir"); x.add_argument("--max-parallel", type=int); x.add_argument("--no-wait", action="store_true"); x.set_defaults(f=cmd_run)
    x = sp.add_parser("resume"); x.add_argument("run_dir"); x.add_argument("--max-parallel", type=int); x.add_argument("--no-wait", action="store_true"); x.set_defaults(f=cmd_resume)
    x = sp.add_parser("status"); x.add_argument("run_dir"); x.add_argument("--json", action="store_true"); x.set_defaults(f=cmd_status)
    x = sp.add_parser("answer"); x.add_argument("run_dir"); x.add_argument("gate"); x.add_argument("--choice", required=True); x.add_argument("--text"); x.add_argument("--by", default="user"); x.set_defaults(f=cmd_answer)
    x = sp.add_parser("retry"); x.add_argument("run_dir"); x.add_argument("step"); x.add_argument("--no-run", action="store_true"); x.add_argument("--no-wait", action="store_true"); x.add_argument("--max-parallel", type=int); x.set_defaults(f=cmd_retry)
    x = sp.add_parser("stop"); x.add_argument("run_dir"); x.set_defaults(f=cmd_stop)
    x = sp.add_parser("draw"); x.add_argument("plan"); x.add_argument("--out"); x.set_defaults(f=cmd_draw)
    x = sp.add_parser("export-scenario"); x.add_argument("plan"); x.add_argument("out"); x.set_defaults(f=cmd_export)
    a = p.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
