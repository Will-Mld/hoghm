"""Demo projects that are got from an address."""
import functools, hashlib, http.server, io, json, os, sys, tempfile, threading, unittest, zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(ROOT))
import hoghm_library as library
import hoghm_projects as projects


class Projects(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.top = Path(t.name)

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.top)))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.address = "http://127.0.0.1:%d/" % s.server_port
        env = mock.patch.dict(os.environ, {"HOGHM_HOME": str(self.top / "home"), "HOGHM_PROJECTS": str(self.top / "list.json")})
        env.start()
        self.addCleanup(env.stop)

    def offer(self, files, **more):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n, t in files.items():
                z.writestr(n, t)
        (self.top / "p.zip").write_bytes(b.getvalue())
        (self.top / "list.json").write_text(json.dumps([dict({"name": "p", "title": "T", "about": "A", "needs": "N", "url": self.address + "p.zip", "sha256": hashlib.sha256(b.getvalue()).hexdigest(), "published": True}, **more)]))

    def test_it_is_got_once(self):
        self.offer({"a/x.txt": "one", ".hoghm-demo/demo.json": "{}"})
        to = projects.get("p")
        self.assertEqual((to / "a/x.txt").read_text(), "one")
        (to / "a/x.txt").write_text("mine")
        self.assertEqual((projects.get("p") / "a/x.txt").read_text(), "mine")
        self.assertEqual([f.name for f in to.parent.iterdir()], [to.name])
        self.assertEqual([x["title"] for x in library.shelf()["projects"]], ["T"])

    def test_nothing_strange_is_unpacked(self):
        self.offer({"x": "1"}, sha256="0" * 64)
        self.assertRaisesRegex(projects.Trouble, "not the demo that this Hoghm knows", projects.get, "p")
        for bad in ("../x", "/x", "c:/x"):
            self.offer({bad: "1"})
            self.assertRaisesRegex(projects.Trouble, "not as it should be", projects.get, "p")
        self.offer({"x": "1"}, url=self.address + "none.zip")
        self.assertRaisesRegex(projects.Trouble, "can't be got", projects.get, "p")
        self.assertRaisesRegex(projects.Trouble, "no demo project", projects.get, "q")
        self.assertFalse(any((self.top / "home/demos").glob("p-*")))

    def test_what_is_not_public_is_not_shown(self):
        self.offer({"x": "1"}, published=False)
        self.assertEqual(library.shelf()["projects"], [])
        for x in json.loads(projects.LIST.read_text(encoding="utf-8")):
            self.assertTrue(not x["published"] or len(x["sha256"]) == 64, x["name"])

    def test_the_packed_demo_is_the_one_in_the_repository(self):
        top = Path(__file__).resolve().parent.parent
        sys.path.insert(0, str(top / "tools" / "release"))
        import demos
        for x in json.loads(projects.LIST.read_text(encoding="utf-8")):
            packed = top / "demo-projects" / "packed" / x["url"].rsplit("/", 1)[1]
            self.assertEqual(hashlib.sha256(packed.read_bytes()).hexdigest(), x["sha256"])
            self.assertEqual(demos.pack(x["name"]), packed.read_bytes(), "the folder has changed: pack it with the next number")


if __name__ == "__main__":
    unittest.main()
