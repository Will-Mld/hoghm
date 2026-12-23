"""The check before every commit: it finds what is private, it never repeats the value, and it refuses to be silent when it can't check.
    python3 -B -m unittest tests.test_private"""
import os, shutil, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY = "sk-" + "a1b2c3" * 6
FOUND = {"a key or token": KEY, "a private key": "-----BEGIN " + "PRIVATE KEY-----", "a password or key in the text": "api_" + "key = \"q8Zr2mXk77Lp01\"", "an e-mail address": "ani@" + "somewhere.am",
         "a folder of a user": "C:\\Users" + "\\zorvak\\x", "a link that lets others in": "tcp://10" + ".1.2.3:5990#jt=abcdefgh", "an id of a chat or session": "01a2" + "3456-789a-7bcd-8ef0-123456789abc",
         "a password in an address": "https://bob:" + "s3cretpass@host.example/x", "an address in a private network": "192." + "168.1.77", "one of the user's own words": "ask Zorvak"}
CLEAN = "Co-Authored-By: X <noreply@somewhere.com>. Write to ani@example.com or name@users.noreply.github.com. See C:\\Users\\NAME, /home/user, 127.0.0.1, password = os.environ[\"X\"], api_key: \"${KEY}\".\n"


class Private(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "repo"
        shutil.copytree(ROOT / "tools/release", self.d / "tools/release", ignore=shutil.ignore_patterns("__pycache__"))
        (self.d / "tools/release/private-ok.txt").write_text("# nothing\n")
        (self.d / ".release").mkdir()
        (self.d / ".release/private-words.txt").write_text("# words\nzorvak\n")
        (self.d / ".gitignore").write_text(".release/\nlibrary/\n")
        self.git("init", "-q")
        self.git("config", "core.hooksPath", "tools/release/hooks")

    def git(self, *a, good=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.autocrlf=false", *a], cwd=self.d, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode == 0, good, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def check(self, *a):
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", "tools/release/private.py", *a], cwd=self.d, capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout

    def put(self, name, text):
        f = self.d / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        return f

    def test_every_kind_is_found_and_not_repeated(self):
        for kind, text in FOUND.items():
            with self.subTest(kind):
                code, said = self.check("--text", self.put(".release/x.txt", "fine\n" + text + "\n"))
                self.assertEqual(code, 1, said)
                self.assertIn("the text:2: " + kind, said)
                self.assertNotIn(text, said)
        self.assertEqual(self.check("--text", self.put(".release/x.txt", CLEAN)), (0, "Nothing private found.\n"))

    def test_the_commit_is_refused(self):
        self.put("a.txt", "hello\n")
        self.git("add", "a.txt")
        self.git("commit", "-m", "fine")
        self.put("b.txt", "key " + KEY)
        self.git("add", "b.txt")
        self.assertIn("b.txt:1: a key or token", self.git("commit", "-m", "with a key", good=False))
        self.put("b.txt", "no key any more")  # what counts is what is staged, not what lies in the folder
        self.assertIn("b.txt:1", self.git("commit", "-m", "with a key", good=False))
        self.git("add", "b.txt")
        self.assertIn("the text:1: one of the user's own words", self.git("commit", "-m", "for Zorvak", good=False))
        self.git("commit", "-m", "fine")

    def test_names_folders_pictures(self):
        for name, why in ((".env", "a file of this name"), (".hoghm/library/agents/x.json", "stays out of this repository"), ("docs/a.png", "a picture"), ("notes/zorvak.md", "its name holds")):
            self.put(name, "x")
            self.git("add", "-f", name)
            code, said = self.check()
            self.assertEqual(code, 1)
            self.assertIn(why, said)
            self.git("rm", "-q", "-f", "--cached", name)

    def test_what_somebody_has_looked_at(self):
        self.put("tests/a.txt", "key %s and %s" % (KEY, KEY))
        self.git("add", "tests/a.txt")
        self.assertEqual(self.check()[0], 1)
        self.put("tools/release/private-ok.txt", "tests/a.txt | %s | made up\n" % KEY)
        self.assertEqual(self.check()[0], 0)
        self.put("other.txt", KEY)  # only there
        self.git("add", "other.txt")
        self.assertEqual(self.check(), (1, "other.txt:1: a key or token\n"))

    def test_in_a_package(self):
        with zipfile.ZipFile(self.d / "in.jar", "w") as z:
            z.writestr("a/b.txt", KEY)
        with zipfile.ZipFile(self.d / "out.zip", "w") as z:
            z.write(self.d / "in.jar", "lib/in.jar")
        self.assertEqual(self.check("--zip", self.d / "out.zip"), (1, "out.zip!lib/in.jar!a/b.txt:1: a key or token\n"))

    def test_one_folder_in_every_form(self):
        self.git("add", "tools")
        for n, x in enumerate(("C:\\Users" + "\\ani", "c:/Users" + "/ani", "/mnt/c/Users" + "/ani", "/home" + "/ani", "\\\\wsl.localhost\\Ubuntu\\home" + "\\ani", "//wsl$/Ubuntu/home" + "/ani", "/mnt" + "/d/work")):
            self.put("a.txt", "in %s/x\n" % x)
            self.git("add", "a.txt")
            self.assertEqual(self.check()[0], 1, x)
        self.put("a.txt", "/mnt/c/Users/NAME/x and C:/Users/you/x and /home/user/x\n")
        self.git("add", "a.txt")
        self.assertEqual(self.check()[0], 0)

    def test_what_is_no_text_is_not_called_clean(self):
        (self.d / "a.gz").write_bytes(b"\x1f\x8b\x08\0\0\0")
        self.git("add", "a.gz")
        self.assertIn("a.gz: no text", self.check()[1])

    def test_an_exception_counts_in_the_package_too(self):
        self.put("tools/release/private-ok.txt", "guide/x.md | %s | made up\n" % KEY)
        with zipfile.ZipFile(self.d / "out.zip", "w") as z:
            z.writestr("hoghm-idea/app/guide/x.md", KEY)
        self.assertEqual(self.check("--zip", self.d / "out.zip")[0], 0)

    def test_no_check_is_no_yes(self):
        self.put("a.txt", "hello\n")
        self.git("add", "a.txt")
        (self.d / ".release/private-words.txt").unlink()
        code, said = self.check()
        self.assertEqual(code, 2)
        self.assertIn("could not be checked", said)
        self.git("commit", "-m", "fine", good=False)


if __name__ == "__main__":
    unittest.main()
