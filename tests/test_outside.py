"""The client of the panel's outside door (tools/outside.py) against a small server that plays an IDEA. No IDEA, no model:
    python3 -B -m unittest tests.test_outside"""
import io, json, os, subprocess, sys, tempfile, threading, unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import outside  # noqa: E402

TOKEN = "ab" * 32


class Played(BaseHTTPRequestHandler):
    """An IDEA as the door shows it: the token, the Host, then a few calls."""
    def log_message(self, *a):
        pass

    def answer(self):
        s, n = self.server, int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        s.calls.append((self.command, self.path, body, self.headers.get("Authorization"), self.headers.get("Origin"), self.headers.get("Host")))
        if self.headers.get("Authorization") != "Bearer " + TOKEN:
            return self.send(401, {"error": "The token is missing or wrong."})
        if self.headers.get("Origin") or self.headers.get("Host") != "127.0.0.1:%d" % s.server_port:
            return self.send(403, {"error": "Only programs on this PC."})
        route = self.path.split("?")[0]
        if route == "/v1/panel":
            s.panels += 1
            parts = [{"ref": "hoghm.tab.library", "name": "hoghm.tab.library", "kind": "tab", "shown": True, "text": "Library"}]
            if s.panels >= 3 and not s.gone:
                parts.append({"ref": "hoghm.library.play", "name": "hoghm.library.play", "kind": "button", "shown": True, "text": "Play it (no account needed)"})
            return self.send(200, {"page": "library", "parts": parts})
        if route == "/v1/press" and body.get("name") == "hoghm.nowhere":
            return self.send(404, {"error": "No part “hoghm.nowhere”."})
        if route == "/v1/picture":
            data = b"\x89PNG\r\n\x1a\n" + b"x" * 20
            self.send_response(200); self.send_header("Content-Type", "image/png"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            return
        return self.send(200, {"route": route, "body": body})

    do_GET = do_POST = answer

    def send(self, code, obj):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)


class Client(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.home = Path(self.t.name) / "home .hoghm Հայ"
        (self.home / "outside").mkdir(parents=True)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Played)
        self.server.calls, self.server.panels, self.server.gone = [], 0, False
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.t.cleanup)
        self.key(os.getpid(), self.server.server_port, "2026-12-21T10:00:00Z")

    def key(self, pid, port, started, name=None):
        f = self.home / "outside" / ("ide-%s.json" % (name or pid))
        f.write_text(json.dumps({"port": port, "token": TOKEN, "pid": pid, "version": "0.6.0", "started": started}), encoding="utf-8")

    def run_it(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = outside.main(["--hoghm-home", str(self.home), *args])
        return code, out.getvalue(), err.getvalue()

    def test_it_finds_the_newest_living_idea_and_sends_the_token(self):
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True).stdout.strip()
        self.key(int(dead), 1, "2026-12-21T11:00:00Z")  # newer, but its process has ended
        code, out, err = self.run_it("hello")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["route"], "/v1/hello")
        method, path, body, auth, origin, host = self.server.calls[-1]
        self.assertEqual((method, auth, origin, host), ("GET", "Bearer " + TOKEN, None, "127.0.0.1:%d" % self.server.server_port))

    def test_nothing_alive(self):
        for f in (self.home / "outside").glob("*.json"):
            f.unlink()
        code, out, err = self.run_it("hello")
        self.assertEqual(code, 2)
        self.assertIn("No IDEA", err)

    def test_press_type_choose_and_the_project(self):
        self.assertEqual(self.run_it("--project", "my game", "press", "hoghm.retry")[0], 0)
        self.assertEqual(self.server.calls[-1][2], {"name": "hoghm.retry", "project": "my game"})
        self.run_it("press", "hoghm.picture", "--row", "build", "--right")
        self.assertEqual(self.server.calls[-1][2], {"name": "hoghm.picture", "row": "build", "right": True})
        self.run_it("type", "hoghm.answer", "Այո \"yes\"", "--enter")
        self.assertEqual(self.server.calls[-1][2], {"name": "hoghm.answer", "text": "Այո \"yes\"", "enter": True})
        self.run_it("choose", "hoghm.library.list", "puzzle")
        self.assertEqual(self.server.calls[-1][1:3], ("/v1/choose", {"name": "hoghm.library.list", "item": "puzzle"}))
        self.run_it("--project", "my game", "panel")
        self.assertEqual(self.server.calls[-1][1], "/v1/panel?project=my+game")
        self.run_it("dialog", "--press", "Delete for good", "--text", "0")
        self.assertEqual(self.server.calls[-1][2], {"press": "Delete for good", "type": {"text": "0"}})

    def test_a_refusal_says_why(self):
        code, out, err = self.run_it("press", "hoghm.nowhere")
        self.assertEqual(code, 2)
        self.assertIn("404", err)
        self.assertIn("hoghm.nowhere", err)

    def test_wait_until_shown_and_gone(self):
        code, out, err = self.run_it("wait", "hoghm.library.play", "--text", "Play it", "--seconds", "10")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["text"], "Play it (no account needed)")
        self.server.gone = True
        code, out, err = self.run_it("wait", "hoghm.library.play", "--gone", "--seconds", "10")
        self.assertEqual(code, 0, err)
        code, out, err = self.run_it("wait", "hoghm.library.play", "--seconds", "0.5")
        self.assertEqual(code, 1)

    def test_picture(self):
        f = Path(self.t.name) / "panel.png"
        code, out, err = self.run_it("picture", str(f), "--what", "dialog", "--name", "d1")
        self.assertEqual(code, 0, err)
        self.assertTrue(f.read_bytes().startswith(b"\x89PNG"))
        self.assertIn("what=dialog", self.server.calls[-1][1])

    def test_the_door_refuses_a_wrong_token(self):
        self.key(os.getpid(), self.server.server_port, "2026-12-21T12:00:00Z", name="x")
        f = self.home / "outside" / "ide-x.json"
        k = json.loads(f.read_text(encoding="utf-8")); k["token"] = "0" * 64; f.write_text(json.dumps(k), encoding="utf-8")
        code, out, err = self.run_it("--ide", str(f), "hello")
        self.assertEqual(code, 2)
        self.assertIn("401", err)


if __name__ == "__main__":
    unittest.main()
