"""Two steps that work at the same time and change the same file (D19): the loss is noticed, nothing new starts, Main decides. No model is used."""
import contextlib, datetime, difflib, io, itertools, json, os, re, shutil, subprocess, sys, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import agent_flow as af  # noqa: E402
import claude_acp  # noqa: E402
import hoghm as ho  # noqa: E402
import hoghm_edits as ed  # noqa: E402
from test_hoghm import PY, ROOT, Base, Build  # noqa: E402

START = "one\ntwo\nthree\nfour\nfive\n"


class Files(Base):
    def setUp(self):
        super().setUp()
        self.f = self.project / "notes.txt"
        self.fresh()

    def fresh(self):
        """The file as it was, and no flags."""
        self.put(START)
        for x in self.d.glob("*.flag"):
            x.unlink()

    def put(self, text):
        self.f.write_bytes(text.encode("utf-8"))

    def flag(self, name):
        return str(self.d / (name + ".flag"))

    def set(self, name):
        return "write %s x" % self.flag(name)

    def wait(self, name):
        return "wait " + self.flag(name)

    def race(self, line_a=2, line_b=5, way_a="", way_b="", more_b=()):
        """b reads the file, a changes it, b writes its old copy back: the change of a is lost, always and on every PC."""
        return [self.wait("read"), self.rmw(line_a, 0, "A-edit", way_a), self.set("wrote")], [self.rmw(line_b, self.flag("read") + "+" + self.flag("wrote"), "B-edit", way_b), *more_b]

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)

    def two(self, a, b, after=True, **kw):
        """a and b work together; 'end' comes after both."""
        plan = Build(3).node("split", "fan-out").agent("a", ["split"], *a, **kw).agent("b", ["split"], *b)
        return plan.node("join", "fan-in", ["a", "b"]).agent("last", ["join"]) if after else plan

    def rmw(self, line, hold, text, way="", f=None):
        return 'rmw%s "%s" %d %s %s' % (way, f or self.f, line, hold, text)

    def questions(self):
        return [m for m in self.st()["messages"].values() if m.get("clash")]

    def reply(self, words, q=None):
        q = q or next(m for m in self.questions() if m["open"])
        return ho.send(self.rd, "ANSWER", {"replyTo": q["id"], "words": words, "messageId": "msg-1"})

    def asked(self, owner, *words):
        """The run waits with one question about the change of this step, and nothing new has started."""
        q, = self.questions()
        self.assertTrue(q["open"])
        self.assertIn("the change of 'Title %s' (%s)" % (owner, owner), q["text"])
        for w in words:
            self.assertIn(w, q["text"])
        self.assertEqual(self.states()["last"], "WAITING")
        self.assertEqual(ho.status_of(self.st()), "WAITING_FOR_MAIN")
        return q

    def quiet(self):
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.questions(), [])


class Noticed(Files):
    def test_other_line_lost_and_put_in_again(self):
        self.new(self.two(*self.race()))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertNotIn("A-edit", self.f.read_text())
        q = self.asked("a", "notes.txt", "Missing, for example: A-edit", "AGAIN a")
        self.assertEqual(q["clash"]["steps"], ["a", "b"])
        item, = ho.view(*ho.load_run(self.rd), self.rd)["forMain"]
        self.assertEqual((item["question"], item["step"], item["clash"]), (q["id"], "controller", ["a", "b"]))
        self.assertEqual(item["choices"], [{"label": "Keep the file as it is", "words": "CONTINUE"}, {"label": "Do 'Title a' again", "words": "AGAIN a"}])
        self.assertIn("Missing, for example: A-edit", item["about"])
        self.assertNotIn("Answer with", item["about"])
        for c in item["choices"]:  # every button sends something that is accepted, also with the user's own words
            ho.clash_answer(q, c["words"]); ho.clash_answer(q, c["words"] + ": my words")
        report = Path(item["files"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("A-edit", report)
        kept = next(x.split(": ", 1)[1] for x in report.splitlines() if x.startswith("- The file as that step left it"))
        self.assertEqual(Path(kept).read_text(), START.replace("two", "A-edit"))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")  # asked once only
        self.assertEqual(len(self.questions()), 1)
        self.reply("AGAIN a: both must be in")
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.f.read_text(), START.replace("two", "A-edit").replace("five", "B-edit"))
        st = self.st()
        self.assertEqual([st["nodes"][n]["attempt"] for n in ("a", "b", "last")], [2, 1, 1])
        self.assertEqual(len(self.questions()), 1)
        told = (self.rd / "logs" / "a-2.prompt.md").read_text(encoding="utf-8")
        self.assertIn("both must be in", told)
        self.assertIn(item["files"][0]["path"], told)
        self.assertNotIn("both must be in", (self.rd / "logs" / "last-1.prompt.md").read_text(encoding="utf-8"))

    def test_same_line_and_go_on(self):
        self.new(self.two(*self.race(3, 3)))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.asked("a")
        self.reply("CONTINUE: B is right")
        self.assertEqual(self.go(), "DONE")
        self.assertIn("B-edit", self.f.read_text())
        self.assertEqual(self.st()["nodes"]["a"]["attempt"], 1)

    def test_like_claude_with_permission(self):
        self.new(self.two(*self.race(way_a="_ask", way_b="_ask")))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.asked("a", "A-edit")

    def test_deleted_renamed_or_undone_by_a_command(self):
        for line in ('rm "%s"' % self.f, 'rm_sh "%s"' % self.f, 'rm_quiet "%s"' % self.f, 'rm_ask "%s"' % self.f, "race"):
            with self.subTest(line):
                shutil.rmtree(self.rd, ignore_errors=True)
                self.fresh()
                self.new(self.two(*self.race(way_b="_sh")) if line == "race" else self.two([self.rmw(2, 0, "A-edit"), self.set("wrote")], [self.wait("wrote"), line]))
                self.assertEqual(self.go(), "WAITING_FOR_MAIN")
                self.asked("a", "the file does not exist any more" if line != "race" else "ran a command with the name of this file")

    def test_a_change_without_an_end_counts_from_its_beginning(self):
        """This agent asks for permission and never says that the call is over. Its change is written down only at the end of its turn, when the other step has ended long ago."""
        a, b = self.race(way_a="_ask")
        self.new(self.two([*a, "sleep 2.5"], b))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.asked("a")

    def test_a_step_that_failed_or_was_ended_counts_too(self):
        self.new(self.two(*self.race(more_b=["crash"])))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.assertEqual(self.states()["b"], "FAILED")
        self.asked("a")

    def test_two_runs_in_one_project(self):
        runs = {n: self.project / ".hoghm" / n for n in ("first", "second")}
        a, b = self.race(more_b=[self.set("done")])
        ho.new_run(self.save(Build().agent("b", [], *b)), self.project, runs["second"], start_now=True)
        ho.new_run(self.save(Build().agent("a", [], *a, self.wait("done")).agent("last", ["a"])), self.project, runs["first"], start_now=True)
        for d in runs.values():
            self.cli("resume", d, "--no-wait", bg=True)
        for p in self.procs:
            p.wait(40)
        self.rd = runs["second"]  # the change of the other run is gone
        q, = self.questions()
        self.assertIn("step 'a' of another run, first,", q["text"])
        self.assertNotIn("AGAIN", q["text"])
        self.reply("CONTINUE")
        self.assertEqual(self.go(), "DONE")
        self.rd = runs["first"]
        self.assertIn("step 'b' of another run, second,", self.asked("a")["text"])
        self.reply("AGAIN a")
        self.assertEqual(self.go(), "DONE")
        self.assertEqual(self.f.read_text(), START.replace("two", "A-edit").replace("five", "B-edit"))

    def test_renamed_and_written_again_under_the_old_name(self):
        """a renames the file and tells only the new name, as Codex does, or with a command; b had read it before and writes its copy back under the old name."""
        moved = self.project / "moved.txt"
        for way in ("", "_sh"):
            with self.subTest(way):
                shutil.rmtree(self.rd, ignore_errors=True)
                self.fresh()
                moved.unlink(missing_ok=True)
                self.new(self.two([self.wait("read"), 'mv%s "%s" %s' % (way, self.f, moved), self.set("wrote")], [self.rmw(5, self.flag("read") + "+" + self.flag("wrote"), "B-edit")]))
                self.assertEqual(self.go(), "WAITING_FOR_MAIN")
                self.assertEqual((self.f.read_text(), moved.read_text()), (START.replace("five", "B-edit"), START))  # both files, with different work
                q = self.asked("a", "notes.txt", "is half undone: it gave this file the new name moved.txt, but the old name is there again", "'Title b' (b) changed the file after it")
                self.assertIn("AGAIN a", q["text"])
                self.reply("CONTINUE")
                self.assertEqual(self.go(), "DONE")

    def test_moved_under_a_condition(self):
        """b puts the new line of a under an "if": the text is there, but it does something else now."""
        self.f = self.project / "shop.py"
        self.fresh = lambda: self.put("def total(order):\n    order.check()\n    order.count()\n    return order.sum\n")
        self.fresh()
        self.new(self.two([self.rmw(3, 0, "    order.discount()"), self.set("a")], [self.wait("a"), self.rmw(2, 0, "    if order.big:"), self.rmw(3, 0, "        order.discount()")]))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        q = self.asked("a", "shop.py", "is still in the file, but under another condition or loop", "Moved, for example: order.discount()")
        report = Path(q["clash"]["report"]).read_text(encoding="utf-8")
        self.assertIn("Lines that stand under another condition or loop now", report)

    def test_wrong_answer_is_refused(self):
        self.new(self.two(*self.race(3, 3)))
        self.go()
        for words in ("yes", "AGAIN", "AGAIN last", "AGAIN nobody: x", "continued"):
            self.reply(words)  # from another program: the controller looks at it again
            self.assertEqual(self.go(), "WAITING_FOR_MAIN", words)
            self.assertTrue(self.questions()[0]["open"], words)
        r = self.cli("reply", self.rd, self.questions()[0]["id"], "--words", "again A")
        self.assertNotEqual(r.returncode, 0)
        r = self.cli("reply", self.rd, self.questions()[0]["id"], "--words", "go on, it is fine")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.go(), "DONE")


class Swapped(Files):
    def test_the_reports_come_in_the_wrong_order(self):
        """b writes its old copy a moment after a has changed the file, but Hoghm hears of b's change first."""
        real = ho.edits.Notes.tool

        def late(notes, u):
            if notes.file.name.startswith("a-"):
                time.sleep(0.4)
            real(notes, u)
        self.new(self.two(*self.race()))
        with mock.patch.object(ho.edits.Notes, "tool", late):
            self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        self.asked("a", "changed the file at the same moment")

    def test_a_moment_before_and_nothing_lost(self):
        """b's change and then a's in the same second, both there: nobody is asked."""
        self.new(self.two([self.wait("b"), self.rmw(2, 0, "A-edit")], [self.rmw(5, 0, "B-edit"), self.set("b")]))
        self.quiet()


class NotAsked(Files):
    def test_an_edit_goes_along_with_a_rename(self):
        """b renames the file after a has changed it: a's change is in the new file."""
        moved = self.project / "moved.txt"
        for way in ("", "_sh"):
            with self.subTest(way):
                shutil.rmtree(self.rd, ignore_errors=True)
                self.fresh()
                moved.unlink(missing_ok=True)
                self.new(self.two([self.rmw(2, 0, "A-edit"), self.set("wrote")], [self.wait("wrote"), 'mv%s "%s" %s' % (way, self.f, moved)]))
                self.quiet()
                self.assertEqual(moved.read_text(), START.replace("two", "A-edit"))

    def test_a_step_changes_its_own_line_with_a_command(self):
        """b wrote the file with a's change in it; then a changed its own line again with a command."""
        self.new(self.two([self.rmw(2, 0, "A-edit"), self.set("a"), self.wait("b"), self.rmw(2, 0, "A-two", "_sh")], [self.wait("a"), self.rmw(5, 0, "B-edit"), self.set("b")]))
        self.quiet()
        self.assertEqual(self.f.read_text(), START.replace("two", "A-two").replace("five", "B-edit"))

    def test_each_its_own_file(self):
        g = self.project / "other.txt"
        g.write_bytes(START.encode())
        self.new(self.two([self.rmw(2, 0.3, "A-edit")], [self.rmw(2, 0.3, "B-edit", f=g)]))
        self.quiet()

    def test_one_after_the_other(self):
        self.new(Build().agent("a", [], self.rmw(3, 0, "A-edit")).agent("b", ["a"], self.rmw(3, 0, "B-edit")).agent("c", ["b"], 'rm "%s"' % self.f))
        self.quiet()

    def test_both_changes_are_there(self):
        self.new(self.two([self.rmw(2, 0, "A-edit"), self.set("a"), self.wait("b")], [self.wait("a"), self.rmw(5, 0, "B-edit"), self.set("b")]))
        self.quiet()
        self.assertEqual(self.f.read_text(), START.replace("two", "A-edit").replace("five", "B-edit"))

    def test_a_rename_that_is_reported_a_moment_later(self):
        """a ends after b has renamed the file and before Hoghm hears of it."""
        moved, real = self.project / "moved.txt", ho.edits.Notes.tool

        def late(notes, u):
            if notes.file.name.startswith("b-"):
                time.sleep(0.5)
            real(notes, u)
        self.new(self.two([self.rmw(2, 0, "A-edit"), self.set("wrote"), self.wait("renamed")], [self.wait("wrote"), 'mv_sh "%s" %s' % (self.f, moved), self.set("renamed")]))
        with mock.patch.object(ho.edits.Notes, "tool", late):
            self.quiet()
        self.assertEqual(moved.read_text(), START.replace("two", "A-edit"))

    def test_renamed_with_permission(self):
        self.new(self.two([self.set("a"), self.wait("b")], [self.wait("a"), 'mv_ask "%s" %s' % (self.f, self.project / "moved.txt"), self.set("b")]))
        self.quiet()
        self.assertFalse(self.f.exists())

    def test_its_own_later_change(self):
        self.new(self.two([self.rmw(2, 0, "draft"), self.set("a"), self.wait("b"), self.rmw(2, 0, "A-edit")], [self.wait("a"), self.rmw(5, 0, "B-edit"), self.set("b")]))
        self.quiet()

    def test_a_later_step_changes_it_on_purpose(self):
        plan = Build(3).node("split", "fan-out").agent("a", ["split"], self.rmw(2, 0, "A-edit"), self.set("a"))
        plan.agent("b", ["split"], self.wait("a"), self.rmw(5, 0, "B-edit", "_sh"), self.set("b"), self.wait("c"))
        plan.agent("c", ["a"], self.wait("b"), self.rmw(2, 0, "C-edit"), self.set("c")).node("join", "fan-in", ["b", "c"])
        self.new(plan)
        self.quiet()
        self.assertIn("C-edit", self.f.read_text())

    def test_only_listed(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        self.new(self.two([self.wait("b"), self.rmw(2, 0, "A-edit", "_quiet"), self.set("a")], [self.set("b"), self.wait("a")]))
        self.quiet()
        x, = self.st()["unclear"]
        self.assertEqual([(f["path"], f["why"]) for f in x["files"]], [(str(self.f.resolve()), "no agent reported this change")])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            ho.say_where(self.rd)
        self.assertIn("no agent reported this change", out.getvalue())
        self.assertEqual(ho.view(*ho.load_run(self.rd), self.rd)["unclear"], self.st()["unclear"])

    def test_a_list_that_cannot_be_read_does_not_end_the_run(self):
        real, ed.look = ed.look, lambda *a: 1 / 0
        try:
            self.new(self.two([self.rmw(3, 0.1, "A-edit")], [self.rmw(3, 0.5, "B-edit")]))
            self.assertEqual(self.go(), "DONE")
        finally:
            ed.look = real
        self.assertTrue(self.ev("files-not-checked"))


class Crashes(Files):
    def test_crash_after_every_event(self):
        n = 0
        while True:
            n += 1
            shutil.rmtree(self.rd, ignore_errors=True)
            self.fresh()
            self.new(self.two(*self.race()))
            r = subprocess.run([PY, "-B", str(ROOT.parent / "tests" / "crash_controller.py"), str(self.rd), str(n), "whole"], capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                break
            self.assertEqual(r.returncode, 9, r.stderr)
            for _ in range(6):
                if self.go() == "DONE":
                    break
                q = next((m for m in self.questions() if m["open"]), None)
                if not q and any("list assignment index out of range" in (e.get("error") or "") for e in self.ev("node-failed")):
                    break  # the played agent was killed in the middle of writing, and the next one can't work with half a file
                self.assertTrue(q, "event %d\n%s" % (n, "\n".join(json.dumps(e)[:700] for e in self.ev())))
                self.reply(re.search(r"AGAIN \w+", q["text"]).group(), q)
            if any("list assignment index out of range" in (e.get("error") or "") for e in self.ev("node-failed")):
                n -= 1
                continue
            # Either the loss was noticed and repaired, or the steps started again after the crash and nothing was lost.
            self.assertEqual(set(self.states().values()), {"DONE"}, n)
            self.assertIn("A-edit", self.f.read_text(), n)
            self.assertIn("B-edit", self.f.read_text(), n)
            seen = [m["clash"]["keys"] for m in self.questions()]
            self.assertEqual(len(seen), len({tuple(x) for x in seen}), n)
        self.assertGreater(n, 8)


class Parts(Files):
    def setUp(self):
        super().setUp()
        self.n = ed.Notes(self.d / "r", self.project, "a", 1, "2026-01-01T00:00:00Z")

    def edit(self, old, new, path=None, **kw):
        self.n.tool({"sessionUpdate": "tool_call", "toolCallId": "x", "kind": "edit", "content": [{"type": "diff", "path": str(path or self.f), "oldText": old, "newText": new, **kw}]})
        self.n.tool({"sessionUpdate": "tool_call_update", "toolCallId": "x", "status": "completed"})

    def list(self):
        return ed.Attempt(self.n.file)

    def fate(self):
        a = self.list()
        return ed.fate(a, a.edits[ed.same(self.f)], str(self.f))

    def test_what_became_of_a_change(self):
        self.edit(START, START.replace("two", "A"))
        for now, want in ((START.replace("two", "A"), None), (START.replace("two", "A").replace("\n", "\r\n"), None), ("new\n" + START.replace("two", "  A"), None), (START, "lost"), ("", "lost")):
            self.f.write_bytes(now.encode())
            self.assertEqual(self.fate()[0], want, now)
        self.f.unlink()
        self.assertEqual(self.fate()[0], "gone")

    def test_only_taken_out(self):
        self.edit(START, START.replace("two\n", ""))
        self.assertEqual(self.fate()[:2], ("back", ["two"]))
        self.put(START.replace("two\n", ""))
        self.assertIsNone(self.fate()[0])

    def test_deleted_file_is_there_again(self):
        self.edit(START, "", _meta={"kind": "delete"})
        self.assertEqual(self.fate()[0], "back")
        self.f.unlink()
        self.assertIsNone(self.fate()[0])

    def test_failed_call_and_files_of_the_run_do_not_count(self):
        self.n.tool({"sessionUpdate": "tool_call", "toolCallId": "x", "kind": "edit", "content": [{"type": "diff", "path": str(self.f), "oldText": "a", "newText": "b"}]})
        self.n.tool({"sessionUpdate": "tool_call_update", "toolCallId": "x", "status": "failed"})
        self.edit("a", "b", self.d / "r" / "out" / "x.txt")
        self.assertEqual(self.list().edits, {})

    def test_a_path_in_the_form_of_an_address(self):
        """Antigravity on Windows writes /D:/x. In the demo of 20 Dec 2026 this led to a question about a lost change that nobody had lost."""
        self.assertEqual([ed.plain(x, True) for x in ("/D:/a b/x.md", "\\D:\\x.md", "file:///D:/a%20b/x.md", "D:\\x.md", "x.md", "/d:", "\\\\PC\\x.md")],
                         ["D:/a b/x.md", "D:\\x.md", "D:/a b/x.md", "D:\\x.md", "x.md", "d:", "\\\\PC\\x.md"])
        self.assertEqual([ed.plain(x, False) for x in ("/D:/x", "file:///srv/a%20b/x", "/srv/x%20y")], ["/D:/x", "/srv/a b/x", "/srv/x%20y"])
        for path in ([("/" + f.as_posix()) for f in (self.d / "r" / "out" / "x.txt", self.f)] if os.name == "nt" else []) + [f.as_uri() for f in (self.d / "r" / "out" / "x.txt", self.f)]:
            self.edit(START, START.replace("two", "A"), path)
        self.assertEqual(set(self.list().edits), {ed.same(self.f)})  # the file of the run doesn't count, and the project's file has its own name

    def test_no_copy_of_secrets_and_big_files(self):
        self.edit("", "KEY=1", self.project / ".env")
        self.edit("", "x" * (ed.MAX_TEXT + 1))
        self.assertFalse((self.d / "r" / "edits" / "files").exists() and [x for x in (self.d / "r" / "edits" / "files").iterdir() if "env" in x.name or x.stat().st_size > ed.MAX_TEXT])
        self.assertEqual(self.fate()[0], "unknown")
        self.assertNotIn("KEY=1", self.n.file.read_text())

    def test_command_notes_keep_only_names(self):
        self.n.tool({"sessionUpdate": "tool_call", "toolCallId": "y", "kind": "other", "title": "replace_text", "rawInput": {"pathInProject": "notes.txt", "password": "hunter2"}})
        text = self.n.file.read_text()
        self.assertIn("notes.txt", text)
        self.assertNotIn("hunter2", text)
        self.assertEqual(self.list().touched(ed.same(self.f), str(self.f), "2026"), "command")

    def test_strange_calls(self):
        for u in ({}, {"sessionUpdate": "tool_call"}, {"sessionUpdate": "tool_call", "content": "x", "rawInput": 5}, {"sessionUpdate": "tool_call_update", "toolCallId": "new", "status": "completed"},
                  {"sessionUpdate": "tool_call", "toolCallId": "q", "kind": "edit", "content": [None, {"type": "diff"}, {"type": "diff", "path": 5}]}):
            self.n.tool(u)
        self.n.end()
        with open(self.n.file, "ab") as f:
            f.write(b'{"at": "2026", "path": "cut o')
        self.assertEqual(self.list().edits, {})

    def test_difference_of_claudes_tools(self):
        p = str(self.f)
        d, = claude_acp.difference("Edit", {"old_string": "two", "new_string": "A"}, p)
        self.assertEqual((d["oldText"], d["newText"]), (START, START.replace("two", "A")))
        self.f.write_bytes(START.replace("\n", "\r\n").encode())
        d, = claude_acp.difference("Edit", {"old_string": "two\nthree", "new_string": "A"}, p)
        self.assertEqual(d["newText"], START.replace("two\nthree", "A"))
        d, = claude_acp.difference("Edit", {"old_string": "not there", "new_string": "A"}, p)
        self.assertEqual((d["oldText"], d["newText"]), ("not there", "A"))
        d, = claude_acp.difference("Write", {"content": "x"}, str(self.project / "new.txt"))
        self.assertEqual((d["oldText"], d["newText"]), (None, "x"))
        self.assertEqual(claude_acp.difference("Read", {}, p) + claude_acp.difference("Edit", {"old_string": 1}, p), [])



SHOP = """def total(order):
    order.check()
    if order.big:
        order.mark()
    return order.sum
"""
JS = """function total(order) {
    order.check();
    if (order.big) {
        order.mark();
    }
    return order.sum;
}
"""


class Meaning(Parts):
    """A change that is still there in other words, and one whose words are there but do something else."""

    def fate_of(self, name, old, new, now):
        self.f = self.project / name
        self.n = ed.Notes(self.d / ("r%d" % len(os.listdir(self.d))), self.project, "a", 1, "2026-01-01T00:00:00Z")
        self.put(new)
        self.edit(old, new)
        self.put(now)
        return self.fate()[0]

    def test_under_another_condition(self):
        mine = SHOP.replace("    return", "    order.discount()\n    return")
        for name, old, new, now in (
                ("shop.py", SHOP, mine, mine.replace("    order.discount()", "    if order.new:\n        order.discount()")),  # under an "if"
                ("shop.py", SHOP, SHOP.replace("order.mark()", "order.mark()\n        order.discount()"), mine),  # out of one
                ("shop.py", SHOP, mine, mine.replace("    order.discount()", "    for line in order:\n        order.discount()")),  # into a loop
                ("shop.py", SHOP + "    if order.old:\n        pass\n", SHOP.replace("order.mark()", "order.mark()\n        order.discount()") + "    if order.old:\n        pass\n",
                 SHOP + "    if order.old:\n        order.discount()\n        pass\n"),  # from one condition to another one
                ("shop.js", JS, JS.replace("    return", "    order.discount();\n    return"), JS.replace("    return", "    if (order.new) {\n    order.discount();\n    }\n    return")),  # braces, no indent
                ("shop.js", JS, JS.replace("    return", "    order.discount();\n    return"), JS.replace("    return", "    if (order.new)\n        order.discount();\n    return")),  # no braces
                ("shop.js", JS, JS.replace("order.mark();", "order.mark();\n        order.discount();"), JS.replace("    }\n", "    } else {\n        order.discount();\n    }\n"))):  # into the "else"
            with self.subTest(now):
                self.assertEqual(self.fate_of(name, old, new, now), "moved")

    def test_said_in_other_words(self):
        """A formatter, an agent's style, a condition with more words, a block that only holds the lines: nothing is lost."""
        mine = SHOP.replace("    return", "    order.discount(order.lines, 'all', 0.5)\n    return")
        js = JS.replace("    return", "    order.discount(order.lines, 'all');\n    return")
        for name, old, new, now in (
                ("shop.py", SHOP, mine, mine.replace("    ", "  ")),
                ("shop.py", SHOP, mine, mine.replace("    ", "\t")),
                ("shop.py", SHOP, mine, mine.replace("order.discount(order.lines, 'all', 0.5)", 'order.discount(\n        order.lines,\n        "all",\n        0.5,\n    )')),
                ("shop.py", SHOP, mine, mine.replace("order.discount(order.lines, 'all', 0.5)", "order.discount(order.lines,'all',0.5)  # the user's wish")),
                ("shop.py", SHOP, SHOP.replace("return order.sum", "return order.sum + order.tax"), SHOP.replace("return order.sum", "return (\n        order.sum + order.tax\n    )")),
                ("shop.py", SHOP, SHOP.replace("order.mark()", "order.mark()\n        order.discount()"), SHOP.replace("order.mark()", "order.mark()\n        order.discount()").replace("if order.big:", "if order.big and order.paid:")),
                ("shop.py", SHOP, mine, mine.replace("    order.discount", "    with order.lock:\n        order.discount")),
                ("shop.py", SHOP, mine, mine.replace("    if order.big:", "    if order.small:\n        pass\n    elif order.big:")),
                ("shop.js", JS, js, js.replace(";", "")),
                ("shop.js", JS, js, js.replace("order.discount(order.lines, 'all');", "order.discount(\n        order.lines,\n        \"all\",\n    );")),
                ("prices.json", '{\n  "tea": 3\n}\n', '{\n  "tea": 3,\n  "cake": 4\n}\n', '{\n  "tea": 3,\n  "cake": 4,\n  "milk": 1\n}\n'),
                ("notes.md", "# Shop\n\nOld text.\n", "# Shop\n\nOld text. The shop opens at nine and closes at six on every day of the week.\n",
                 "# Shop\n\nOld text. The shop opens at nine and closes\nat six on every day of the week.\n")):
            with self.subTest(now):
                self.assertIsNone(self.fate_of(name, old, new, now))

    def test_a_line_that_is_there_twice(self):
        """The new line is the same as another one in the file: if one of them goes, a change is lost."""
        mine = SHOP.replace("    return", "    order.check()\n    return")
        self.assertEqual(self.fate_of("shop.py", SHOP, mine, SHOP), "lost")
        self.assertIsNone(self.fate_of("shop.py", SHOP, mine, mine.replace("order.mark()", "order.mark(1)")))

    def test_brackets_that_never_close(self):
        """No code that Hoghm can read, and a big file: it goes line by line, and it is quick."""
        text = "".join("function f%d(x) {\n    if (x > %d) {\n        h(x);\n" % (i, i) for i in range(1500))
        began = time.monotonic()
        self.assertEqual(ed.judge([(text, text.replace("h(x);", "h(x, 1);", 1))], text, ".js")[0], "lost")
        self.assertLess(time.monotonic() - began, 5)


def parts(old, new):
    """What codex-acp shows of a change: each changed place, with three lines around it."""
    out = []
    for line in itertools.islice(difflib.unified_diff(old.splitlines(True), new.splitlines(True), n=3), 2, None):
        if line.startswith("@@"):
            out.append(["", ""])
        else:
            out[-1][0] += line[1:] if line[0] != "+" else ""
            out[-1][1] += line[1:] if line[0] != "-" else ""
    return out


class Reports(Files):
    """Two attempts of one run, as their agents report what they change; no controller."""
    LONG = "".join("line %d\n" % i for i in range(1, 21))

    def setUp(self):
        super().setUp()
        tick, start = itertools.count(), datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        clock = mock.patch.object(af, "now", lambda: (start + datetime.timedelta(milliseconds=next(tick))).isoformat(timespec="milliseconds"))
        clock.start()
        self.addCleanup(clock.stop)
        self.ids = itertools.count()
        self.again(self.rd)

    def again(self, run):
        self.rd, self.notes = run, {s: ed.Notes(run, self.project, s, 1, af.now()) for s in "ab"}

    def report(self, step, changes, path=None, where=(), done=True):
        """One call of an agent's edit tool: [(text before, text after)] for one file; where: the paths that it names besides (codex-acp 2.16 and later)."""
        one = "c%d" % next(self.ids)
        self.notes[step].tool({"sessionUpdate": "tool_call", "toolCallId": one, "kind": "edit", "status": "in_progress", **({"locations": [{"path": str(p)} for p in where]} if where else {}),
                               "content": [{"type": "diff", "path": str(path or self.f), "oldText": a, "newText": b} for a, b in changes]})
        if done:
            self.done(step, one)
        return one

    def done(self, step, one):
        self.notes[step].tool({"sessionUpdate": "tool_call_update", "toolCallId": one, "status": "completed"})

    def found(self):
        for n in self.notes.values():
            n.end()
        return ed.look(self.rd, self.project, "b", 1)[0]

    def test_only_the_changed_lines(self):
        """Codex shows each changed place of a file on its own. A loss in the first place counts as much as one in the last."""
        mine = self.LONG.replace("line 2\n", "A-first\n").replace("line 18\n", "A-last\n")
        self.put(mine)
        self.report("a", parts(self.LONG, mine))
        self.put(self.LONG.replace("line 18\n", "A-last\n").replace("line 10\n", "B-edit\n"))  # b had read the file before
        self.report("b", [(mine, self.f.read_text())])
        c, = self.found()
        self.assertEqual((c["owner"].step, c["what"], c["lines"]), ("a", "lost", ["A-first"]))
        self.assertEqual(Path(c["copy"]).read_text(), mine)  # the whole file as a had left it

    def test_renamed(self):
        """a renames the file, as Codex reports it in each version of codex-acp; b had read it before and writes it again."""
        moved = self.project / "moved.txt"
        for i, how in enumerate(("only the new name", "both names", "renamed and changed", "told before it was done")):
            with self.subTest(how):
                self.again(self.d / ("run%d" % i))
                self.f.rename(moved)
                if how == "told before it was done":
                    moved.rename(self.f)
                    one = self.report("a", parts(START, START.replace("one", "A-edit")), moved, done=False)
                    self.f.rename(moved)
                    moved.write_text(START.replace("one", "A-edit"))
                    self.done("a", one)
                elif how == "renamed and changed":
                    moved.write_text(START.replace("one", "A-edit"))
                    self.report("a", parts(START, START.replace("one", "A-edit")), moved, (self.f, moved))
                else:
                    self.report("a", [("", "")], moved, (self.f, moved) if how == "both names" else ())
                self.put(START.replace("five", "B-edit"))
                self.report("b", [(None, self.f.read_text())])
                c, = self.found()
                self.assertEqual((c["owner"].step, c["what"], c["path"], c["to"]), ("a", "renamed", str(self.f), str(moved)))
                moved.unlink()

    def test_many_edits_of_a_long_file(self):
        """30 edits of each step in a file of 2000 lines: the check at the end of the step takes seconds, not minutes."""
        self.f = self.project / "long.py"
        self.put("".join("def f%d(x):\n    if x > %d:\n        return g(x)\n    return x\n" % (i, i) for i in range(500)))
        for k in range(30):
            for step, i in (("a", k * 7 % 250), ("b", 250 + k * 7 % 250)):
                old = self.f.read_text()
                self.put(old.replace("def f%d(x):\n" % i, "def f%d(x):\n    %s_%d()\n" % (i, step, k), 1))
                self.report(step, [(old, self.f.read_text())])
        old = self.f.read_text()
        self.put(old.replace("    a_0()\n", ""))
        self.report("b", [(old, self.f.read_text())])
        began = time.monotonic()
        c, = self.found()
        self.assertLess(time.monotonic() - began, 15)
        self.assertEqual((c["owner"].step, c["lines"]), ("a", ["a_0()"]))

    def test_renamed_and_changed_by_the_other_one(self):
        """b changes the file under its new name: nothing is lost, and a's work goes on there."""
        moved = self.project / "moved.txt"
        self.f.rename(moved)
        self.report("a", [("", "")], moved)
        moved.write_text(START.replace("five", "B-edit"))
        self.report("b", parts(START, START.replace("five", "B-edit")), moved)
        self.assertEqual(self.found(), [])


if __name__ == "__main__":
    unittest.main()
