"""A played Codex for the tests of the common server: 'app-server' on stdin and stdout, 'app-server --listen unix://' for many clients, 'app-server proxy' for one of them.
It answers every request with its own pid and what it got, and tells all clients about every 'say'. The "socket" is a local port, so that it also works on Windows."""
import base64, contextlib, hashlib, json, os, socket, struct, sys, threading
from pathlib import Path

PORT = Path(os.environ["CODEX_HOME"]) / "app-server-control" / "port"
clients, lock = [], threading.Lock()


def answer(m, tell):
    if m.get("method") == "die":
        os._exit(3)
    if m.get("method") == "say":
        tell({"method": "said", "params": m["params"]})
    return {"id": m["id"], "result": {"pid": os.getpid(), "got": m.get("params"), "air": sorted(k for k in os.environ if k.startswith("AIR_"))}} if "id" in m else None


def exact(s, n):
    out = b""
    while len(out) < n:
        x = s.recv(n - len(out))
        if not x:
            raise EOFError
        out += x
    return out


def frame(first, data):
    n = len(data)
    return bytes([first]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n)) + data


def serve(s):
    head = b""
    while b"\r\n\r\n" not in head:
        head += s.recv(1)
    key = next(x.split(b": ")[1] for x in head.split(b"\r\n") if x.lower().startswith(b"sec-websocket-key"))
    s.sendall(b"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: " + base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()) + b"\r\n\r\n")

    def send(m):
        data = json.dumps(m).encode()
        half = len(data) // 2  # in two pieces, with a ping between them: both are allowed
        s.sendall(frame(1, data[:half]) + frame(137, b"hi") + frame(128, data[half:]))
    with lock:
        clients.append(send)
    whole = b""
    try:
        while True:
            a, b = exact(s, 2)
            n = b & 127
            n = struct.unpack(">H", exact(s, 2))[0] if n == 126 else struct.unpack(">Q", exact(s, 8))[0] if n == 127 else n
            mask, data = exact(s, 4), exact(s, n)
            data = bytes(c ^ mask[i % 4] for i, c in enumerate(data)) if any(mask) else data
            if a & 15 == 8:
                break
            if a & 15 < 3:
                whole += data
                if a & 128:
                    m, whole = json.loads(whole), b""
                    with lock:
                        x = answer(m, lambda t: [c(t) for c in clients])
                        x and send(x)
    except (EOFError, OSError):
        pass
    with lock:
        clients.remove(send)


args = sys.argv[1:]
if args == ["app-server", "--listen", "unix://"]:
    if os.environ.get("FAKE_OLD"):
        sys.exit("error: unexpected argument '--listen'")
    server = socket.create_server(("127.0.0.1", 0))
    PORT.parent.mkdir(exist_ok=True)
    PORT.write_text(str(server.getsockname()[1]))
    while True:
        threading.Thread(target=serve, args=(server.accept()[0],), daemon=True).start()
elif args == ["app-server", "proxy"]:
    try:
        s = socket.create_connection(("127.0.0.1", int(PORT.read_text())), 3)
    except (OSError, ValueError) as e:
        sys.exit("no server: %s" % e)
    s.settimeout(None)

    def back():
        with contextlib.suppress(OSError):
            while x := s.recv(65536):
                sys.stdout.buffer.write(x)
                sys.stdout.buffer.flush()
        # like the real one on Windows: when the server has fallen it stays, and says nothing
    threading.Thread(target=back, daemon=True).start()
    while x := os.read(0, 65536):
        s.sendall(x)
else:
    print(json.dumps({"method": "alone", "params": args}), flush=True)
    for line in sys.stdin:
        x = answer(json.loads(line), lambda t: print(json.dumps(t), flush=True))
        x and print(json.dumps(x), flush=True)
