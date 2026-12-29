"""Hands one Java program of the tests over to IDEA's debugger: the first one that loads a certain class. The others (a compiler, a build tool) run on untouched. No model.
Each Java program connects to us before its first line runs. We ask it to say when it loads the class, and let it run. When it says so, it stands still; then IDEA connects to us,
gets the program's first message as if nothing had happened, and from there on we only pass the bytes on. The protocol is JDWP; everything stays on 127.0.0.1.
Usage: hoghm_debug.py PROJECT CLASS[,CLASS...] -- COMMAND. The first line it prints: READY PORT, or NONE and what the tests said."""
import json, os, queue, socket, struct, subprocess, sys, threading

HELLO = b"JDWP-Handshake"
WAIT = 60  # seconds for IDEA to connect
LONGEST = 600  # seconds for the tests until they load the class


def exactly(s, n):
    out = b""
    while len(out) < n:
        part = s.recv(n - len(out))
        if not part:
            raise OSError("the other side has gone")
        out += part
    return out


def packet(s):
    """(id, flags, two bytes: command set and command, or the error of a reply; data; all of it)"""
    head = exactly(s, 11)
    size, ident, flags = struct.unpack(">IIB", head[:9])
    if not 11 <= size < 1 << 24:
        raise OSError("this is no debugger message")
    data = exactly(s, size - 11)
    return ident, flags, head[9:11], data, head + data


class Program:
    """A Java program that has connected and stands still at its beginning."""

    def __init__(self, s):
        self.s, self.next = s, 1 << 30  # far from the numbers that IDEA will use
        s.sendall(HELLO)
        if exactly(s, len(HELLO)) != HELLO:
            raise OSError("this is no Java program")
        self.events = []
        while not self.events:
            self.read()
        self.first = self.events.pop(0)

    def read(self):
        ident, flags, code, data, whole = packet(self.s)
        if not flags & 0x80 and code == b"\x40\x64":
            self.events.append(whole)
            return None
        return ident, code, data

    def ask(self, group, command, data=b""):
        self.next += 1
        self.s.sendall(struct.pack(">IIBBB", 11 + len(data), self.next, 0, group, command) + data)
        while True:
            x = self.read()
            if x and x[0] == self.next:
                if x[1] != b"\0\0":
                    raise OSError("the program answered with error %d" % struct.unpack(">H", x[1]))
                return x[2]

    def until(self, classes):
        """Lets it run until it loads one of these classes; it stands still then. False: it has ended without that."""
        asked = []
        for c in classes:
            name = c.encode("utf-8")
            asked.append(self.ask(15, 1, b"\x08\x02" + struct.pack(">IBI", 1, 5, len(name)) + name)[:4])  # event: class prepared; all threads stop; only this name
        self.events.clear()
        self.ask(1, 9)  # go on
        try:
            while not any(e[16] == 8 for e in self.events):  # after the head: who stops, how many, the kind of the first event
                self.read()
            for ident in asked:
                self.ask(15, 2, b"\x08" + ident)
        except OSError:
            return False
        return True


def pump(a, b):
    try:
        while True:
            part = a.recv(65536)
            if not part:
                break
            b.sendall(part)
    except OSError:
        pass
    for s in (a, b):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def classes_of(name):
    """a.b.Shop.In.method can be in a.b.Shop$In; a name can also be the class itself."""
    out = []
    for c in (name.rpartition(".")[0], name):
        parts = c.split(".")
        out += [".".join(parts[:i]) + "".join("$" + p for p in parts[i:]) for i in range(len(parts), 0, -1)]
    return list(dict.fromkeys(x for x in out if x))


def main(argv):
    cut = argv.index("--")
    (project, classes), command = argv[:cut], argv[cut + 1:]
    door = socket.create_server(("127.0.0.1", 0))
    found = queue.Queue()
    taken = threading.Lock()

    def look(s):
        try:
            p = Program(s)
            if not p.until(classes.split(",")):
                return
            if taken.acquire(blocking=False):
                found.put(p)
            else:
                p.ask(1, 6)  # somebody else is in the debugger already: this one runs on alone
        except OSError:
            s.close()

    def guests():
        while True:
            try:
                s, _ = door.accept()
            except OSError:
                return
            threading.Thread(target=look, args=(s,), daemon=True).start()

    threading.Thread(target=guests, daemon=True).start()
    agent = "-agentlib:jdwp=transport=dt_socket,server=n,suspend=y,address=127.0.0.1:%d" % door.getsockname()[1]
    env = dict(os.environ, JAVA_TOOL_OPTIONS=(os.environ.get("JAVA_TOOL_OPTIONS", "") + " " + agent).strip())
    tests = subprocess.Popen(command, cwd=project, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    said = []

    def ended():
        said.append(tests.stdout.read().decode("utf-8", "replace"))
        tests.wait()
        found.put(None)

    threading.Thread(target=ended, daemon=True).start()
    try:
        program = found.get(timeout=LONGEST)
    except queue.Empty:
        program = None
    if program is None:
        print("NONE " + json.dumps(said[0][-600:].strip() if said else "They have not ended."), flush=True)
        if tests.poll() is None:
            tests.kill()
        return 1
    ide = socket.create_server(("127.0.0.1", 0))
    ide.settimeout(WAIT)
    print("READY %d" % ide.getsockname()[1], flush=True)
    try:
        s, _ = ide.accept()
        s.settimeout(None)
        if exactly(s, len(HELLO)) != HELLO:
            raise OSError("this is no debugger")
        s.sendall(HELLO + program.first)
    except OSError:
        program.ask(1, 6)  # nobody came: the program runs on
        tests.wait()
        return 1
    threading.Thread(target=pump, args=(s, program.s), daemon=True).start()
    pump(program.s, s)
    tests.wait()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
