"""One Codex server for all who have Hoghm's chats open. Codex lets only one server write into a chat, but many clients can use one server: then Air and the panel are in the same chat at the same time.

The agent program of Air (codex-acp) starts "codex app-server" and talks to it line by line. Instead of Codex it gets this file (HOME/bin/codex-shared):
it makes sure that the common server runs, and passes the lines on. Workflow steps don't come here: each has a server of its own, so a fall of one stops no other.

CODEX_HOME/hoghm-share: controller.json (who keeps the server), users (one small file for each client), log."""
import base64, contextlib, json, os, struct, subprocess, sys, threading, time, uuid
from pathlib import Path

import agent_flow as af

HERE = Path(__file__).resolve().parent
REST = int(os.environ.get("HOGHM_SHARE_REST") or 60)  # seconds without a client: then the server ends
WAIT = 40      # seconds for a server that is just starting
WATCH = 2       # seconds between two looks whether the server still lives
PIECE = 1 << 20  # a longer message goes in several frames


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def place():
    return codex_home() / "hoghm-share"


def note(words):
    with contextlib.suppress(OSError):
        f = place() / "log"
        if f.is_file() and f.stat().st_size > 500_000:
            os.replace(f, f.with_name("log.before"))
        with open(f, "a", encoding="utf-8") as out:
            out.write("%s %d %s\n" % (af.now(), os.getpid(), words))


def program():
    """The real Codex: the one that came with Air's agent program."""
    import hoghm_bus as bus
    return os.environ.get("HOGHM_CODEX") or bus.codex_program()


def argv_of(codex):
    return [sys.executable, "-B", codex] if codex.endswith(".py") else [codex]


def bare():
    """The environment of the server. It outlives the Air tab that needed it first, so that tab's own passes are not for it."""
    return {k: v for k, v in os.environ.items() if not k.startswith("AIR_") and k not in ("CODEX_PATH", "CODEX_CONFIG")}


NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


# ---------------------------------------------------------------- one client of the server
class Link:
    """A connection to the server: web socket messages through 'codex app-server proxy', because Python on Windows can't open this kind of socket itself."""

    def __init__(self, codex, seconds=10):
        self.p = subprocess.Popen([*argv_of(codex), "app-server", "proxy"], env=bare(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, **NO_WINDOW)
        self.writing = threading.Lock()
        late = threading.Timer(seconds, self.p.kill)
        late.start()
        try:
            key = base64.b64encode(os.urandom(16)).decode()
            self.p.stdin.write(("GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % key).encode())
            head = b""
            while b"\r\n\r\n" not in head:
                x = self.p.stdout.read(1)
                if not x or len(head) > 20000:
                    raise OSError("the server does not answer")
                head += x
            if b" 101 " not in head.split(b"\r\n")[0]:
                raise OSError("the server refuses: %s" % head.split(b"\r\n")[0][:100].decode("latin-1"))
        except OSError:
            self.close()
            raise
        finally:
            late.cancel()

    def exact(self, n):
        parts = []
        while n:
            x = self.p.stdout.read(n)
            if not x:
                raise EOFError
            parts.append(x)
            n -= len(x)
        return b"".join(parts)

    def frame(self, first, data):
        n = len(data)  # a mask of zeros is allowed, and leaves the words as they are
        size = bytes([128 | n]) if n < 126 else bytes([254]) + struct.pack(">H", n) if n < 65536 else bytes([255]) + struct.pack(">Q", n)
        data = memoryview(bytes([first]) + size + b"\0\0\0\0" + data)
        while data:
            data = data[self.p.stdin.write(data):]

    def send(self, data):
        with self.writing:
            for at in range(0, len(data) or 1, PIECE):
                self.frame((0 if at else 1) | (128 if at + PIECE >= len(data) else 0), data[at:at + PIECE])

    def receive(self):
        """The next message, or None: the connection is over."""
        whole = []
        try:
            while True:
                a, b = self.exact(2)
                n = b & 127
                n = struct.unpack(">H", self.exact(2))[0] if n == 126 else struct.unpack(">Q", self.exact(8))[0] if n == 127 else n
                mask = self.exact(4) if b & 128 else None
                data = self.exact(n)
                if mask:
                    data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
                kind = a & 15
                if kind == 8:
                    return None
                if kind == 9:
                    with self.writing:
                        self.frame(138, data)
                if kind < 3:
                    whole.append(data)
                    if a & 128:
                        return b"".join(whole)
        except (EOFError, OSError, ValueError):
            return None

    def close(self):
        with contextlib.suppress(OSError):
            self.p.stdin.close()
        with contextlib.suppress(OSError):
            self.p.kill()
        self.p.wait()


# ---------------------------------------------------------------- the keeper
def users():
    """The clients that live. A file of one that has ended goes."""
    out = []
    for f in (place() / "users").glob("*.json"):
        try:
            d = json.loads(f.read_text())
            if d["ident"] and af.proc_identity(d["pid"]) == d["ident"]:
                out.append(d["pid"])
                continue
        except (OSError, ValueError, KeyError, TypeError):
            if time.time() - f.stat().st_mtime < 10 if f.exists() else True:
                continue  # just being written, or gone
        with contextlib.suppress(OSError):
            f.unlink()
    return out


def keep():
    """The program that owns the server: starts it, and ends it when nobody has needed it for a while. Only one of them can be there."""
    import hoghm
    (place() / "users").mkdir(parents=True, exist_ok=True)
    try:
        hoghm.take_lock(place(), "busy", force=True)
    except hoghm.Problem:
        return 0
    codex, p = program(), None
    try:
        with open(place() / "server.log", "ab") as log:
            if log.tell() > 5_000_000:
                log.truncate(0)
            p = af.start_process([*argv_of(codex), "app-server", "--listen", "unix://"], tie=True, env=bare(), cwd=str(codex_home()), stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                 **(NO_WINDOW or {"start_new_session": True}))
        note("server %d starts: %s" % (p.pid, codex))
        rest = 0
        while p.poll() is None and rest < REST:
            time.sleep(1)  # counted in rounds and not by the clock: after the PC has slept the clients are still there
            rest = 0 if users() else rest + 1
        note("server ended by itself: %s" % p.returncode if p.poll() is not None else "nobody needs the server any more")
    finally:
        if p:
            if p.poll() is None:
                p.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    p.wait(5)
            af.kill_tree_pid(p.pid) if p.poll() is None or os.name != "nt" else None
            af.untie(p)
        with contextlib.suppress(OSError):
            (place() / "controller.json").unlink(missing_ok=True)
    return 0


def start_keeper():
    """Over a program in between that ends at once: who later ends the tree of programs below an Air tab doesn't reach the server."""
    import hoghm_air as air
    air.detached([sys.executable, "-X", "utf8", "-B", str(HERE / "hoghm.py"), "_share", "start"], codex_home(), os.devnull).wait(30)


def link(codex):
    """A connection, and the server is started if it isn't there. None: it can't be done (for example a Codex that is too old for this); the reason is in the log."""
    import hoghm
    until, starts, why = time.time() + WAIT, 0, ""
    while time.time() < until:
        try:
            return Link(codex)
        except OSError as e:
            why = str(e)
        if hoghm.lock_owner(place()) != "alive":
            if starts == 2:
                break
            starts += 1
            try:
                start_keeper()
            except (OSError, subprocess.SubprocessError) as e:
                why = str(e)
            soon = time.time() + 8
            while hoghm.lock_owner(place()) != "alive" and time.time() < soon:
                time.sleep(0.1)
        time.sleep(0.2)
    note("no common server: %s" % why)
    return None


# ---------------------------------------------------------------- in the place of Codex
def connect(args):
    """What codex-acp starts instead of Codex. Anything else than a plain 'app-server' goes to the real one."""
    codex = program()
    if not codex:
        sys.stderr.write("Codex was not found. Start a Codex chat in Air once; Air then brings it along.\n")
        return 127
    mine = place() / "users" / ("%d-%s.json" % (os.getpid(), uuid.uuid4().hex[:8]))
    try:
        there = None
        if args == ["app-server"]:
            with contextlib.suppress(OSError):
                mine.parent.mkdir(parents=True, exist_ok=True)
                af.write_json(mine, {"pid": os.getpid(), "ident": af.proc_identity(os.getpid())})
                there = link(codex)
        if not there:
            return subprocess.run([*argv_of(codex), *args]).returncode
        code = pass_on(there)
    finally:
        with contextlib.suppress(OSError):
            mine.unlink(missing_ok=True)
    os._exit(code)  # the reading thread may still wait for a line


def pass_on(there):
    over = threading.Event()

    def out():
        try:
            for line in sys.stdin.buffer:
                if line.strip():
                    there.send(line.strip())
        except (OSError, ValueError):
            pass
        over.set()  # who started us has closed its side or has ended
        there.close()
    threading.Thread(target=out, daemon=True).start()

    def watch():
        """On Windows the proxy doesn't notice that the server has fallen."""
        import hoghm
        gone = 0 if hoghm.lock_owner(place()) == "alive" else None  # None: somebody else's server
        while gone is not None and gone < 2 and not over.wait(WATCH):
            gone = 0 if hoghm.lock_owner(place()) == "alive" else gone + 1
        if gone == 2:
            there.close()
    threading.Thread(target=watch, daemon=True).start()
    while True:
        m = there.receive()
        if m is None:
            break
        try:
            sys.stdout.buffer.write((json.dumps(json.loads(m)).encode() if b"\n" in m else m) + b"\n")
            sys.stdout.buffer.flush()
        except (OSError, ValueError):
            break
    if not over.wait(0.3):
        note("the server has gone")  # codex-acp then starts its "Codex" again, and that is us
    there.close()
    return 0 if over.is_set() else 1


def command(args):
    if args[0] == "_codex":
        return connect(args[1:])
    if args[1:] == ["start"]:
        import hoghm_air as air
        place().mkdir(parents=True, exist_ok=True)
        air.detached([sys.executable, "-X", "utf8", "-B", str(HERE / "hoghm.py"), "_share", "keep"], codex_home(), place() / "keeper.log")
        return 0
    return keep()
