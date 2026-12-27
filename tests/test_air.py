"""Air integration checks using an isolated file bus and a scripted air-ide."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock

import hoghm as ho
import hoghm_air as air
from tests.test_hoghm import Build

ROOT = Path(__file__).resolve().parent.parent / "app"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
FAKE = r'''
import hashlib, json, os, sys, time, uuid
from pathlib import Path
p=Path(os.environ["AIR_PLAY"]); a=[x for x in sys.argv[1:] if x!="--json"]
if (p/"ambiguous").exists() and a!=["whoami"] and a[:1]!=["--session"]:
 print("AMBIGUOUS_SESSION",file=sys.stderr);sys.exit(2)
if a[:1]==["--session"]:
 if len(a)<3 or a[1]!="local:main": print("wrong session",file=sys.stderr);sys.exit(2)
 a=a[2:]
if a==["whoami"]:
 if (p/"sandbox").exists(): print("sandbox blocks Air",file=sys.stderr);sys.exit(4)
 if (p/"closed").exists(): print("Air closed",file=sys.stderr);sys.exit(4)
 if (p/"refused").exists(): print("Main archived",file=sys.stderr);sys.exit(3)
 print("session: local:main\nagent: codex-messages")
elif a[:2]==["session","start"]:
 title=a[-1].splitlines()[0]
 marker=p/"duplicate-seen"
 if (p/"unauthorized").exists():
    print(json.dumps({"status":"refused","code":"UNAUTHORIZED","message":"The IDE does not know this session credential."}));sys.exit(3)
 if title=="Title b" and (p/"duplicate-once").exists() and not marker.exists():
    marker.touch()
    print(json.dumps({"status":"refused","code":"LAUNCH_FAILED","message":"The launch did not start: DROPPED_DUPLICATE."}));sys.exit(3)
 local=uuid.uuid4().hex; sid="session-"+local; chat="codex-"+hashlib.sha256(sid.encode()).hexdigest()[:4]
 row={"resource":local,"title":a[-1].splitlines()[0],"_meta":{"x-air-ij":{"agentSessionId":sid}}}
 (p/(local+".json")).write_text(json.dumps(row),encoding="utf-8")
 folder=Path(os.environ["AGENT_RELAY_DATA"])/"agents";folder.mkdir(parents=True,exist_ok=True)
 info={"name":chat,"kind":"codex","title":row["title"],"project":os.environ["TEST_PROJECT"],"status":"working","seen":int(time.time()*1000)}
 (folder/(chat+".json")).write_text(json.dumps(info),encoding="utf-8")
 print(json.dumps({"session":{"localSessionId":local}}))
elif a[:2]==["session","list"]:
 rows=[json.loads(f.read_text(encoding="utf-8")) for f in p.glob("*.json") if f.name!="group.json"]
 print(json.dumps({"items":rows}))
elif a[:2]==["session","open"]: print("Opened")
elif a[:2]==["group","create"]:
 if (p/"deny-create").exists(): print("GROUP_REFUSED",file=sys.stderr);sys.exit(3)
 (p/"group.json").write_text(json.dumps({"id":"g1","name":a[2]}),encoding="utf-8")
 print("CONFIRMATION_PENDING\nrequest: r1",file=sys.stderr);sys.exit(3)
elif a[:2]==["group","list"]:
 g=json.loads((p/"group.json").read_text(encoding="utf-8")) if (p/"group.json").exists() and (p/"allow-group").exists() else None
 if g: print("%s\tactive\t0\t%s" % (g["id"], g["name"]))
elif a[:2]==["group","move"]:
 with (p/"moves.txt").open("a",encoding="utf-8") as f:f.write(a[2]+"\n")
 if (p/"deny-group").exists(): print("CONFIRMATION_PENDING\nrequest: r7",file=sys.stderr);sys.exit(3)
 with (p/"in-group.txt").open("a",encoding="utf-8") as f:f.write(a[2]+"\n")
 print("{}")
elif a[:2]==["group","sessions"]: print((p/"in-group.txt").read_text(encoding="utf-8") if (p/"in-group.txt").exists() else "")
elif a[:2]==["group","request"]: print("state: DENIED" if (p/"said-no").exists() else "state: WAITING")
else: print("unknown",file=sys.stderr);sys.exit(2)
'''


os.environ["HOGHM_NO_HELPERS"] = "1"  # no test leaves a program behind
class AirTest(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="hoghm air "))
        self.project = self.d / "project հայերեն with spaces"
        self.project.mkdir()
        self.hub, self.play = self.d / "hub", self.d / "play"
        self.play.mkdir()
        (self.hub / "agents").mkdir(parents=True)
        (self.hub / "inbox").mkdir()
        self.fake = self.d / "fake_air.py"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.env = {"AGENT_RELAY_DATA": str(self.hub), "AIR_PLAY": str(self.play), "HOGHM_AIR_IDE": str(self.fake),
                    "CODEX_THREAD_ID": "main-chat", "TEST_PROJECT": air.project_key(self.project)}
        self.envpatch = patch.dict(os.environ, self.env)
        self.envpatch.start()
        self.main = air.name_for("codex", "main-chat")
        self.register(self.main, "working")
        self.procs = []
        self.run = None
        self.controller = None

    def register(self, name, status):
        p = self.hub / "agents" / (name + ".json")
        air.write(p, json.dumps({"name": name, "kind": "codex", "project": air.project_key(self.project),
                                 "status": status, "seen": int(time.time() * 1000)}))

    def tearDown(self):
        if self.run:
            try:
                ho.send(self.run, "CTRL", {"command": "stop"})
                end = time.monotonic() + 8
                while ho.lock_owner(self.run) == "alive" and time.monotonic() < end:
                    time.sleep(.1)
                lock = self.run / "controller.json"
                if lock.exists() and ho.lock_owner(self.run) == "alive":
                    data = json.loads(lock.read_text())
                    if data.get("ident") and ho.af.proc_identity(data["pid"]) == data["ident"]:
                        ho.af.kill_tree_pid(data["pid"])
            except Exception:
                pass
        self.envpatch.stop()
        shutil.rmtree(self.d, ignore_errors=True)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "hoghm.py"), *map(str,args)],
                              cwd=self.project, env={**os.environ, **self.env}, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=35, creationflags=NO_WINDOW)

    def test_air_of_idea_itself(self):
        """23 Dec: a new user had only the Air that comes with IDEA. Hoghm didn't find it, and it can't show chats for us."""
        import hoghm_home
        exe = self.d / "bundled" / "air-ide.exe"
        exe.parent.mkdir()
        exe.touch()
        with patch.dict(os.environ, {"HOGHM_HOME": str(self.d / "home"), "HOGHM_AIR_IDE": "", "APPDATA": str(self.d / "none"), "XDG_DATA_HOME": str(self.d / "none"), "HOME": str(self.d)}), patch.object(air.shutil, "which", lambda x: None):
            self.assertIsNone(air.program())
            hoghm_home.home().mkdir(parents=True, exist_ok=True)
            (hoghm_home.home() / "air-ide.json").write_text(json.dumps({"path": str(exe)}))
            self.assertEqual(air.program(), [str(exe)])
            exe.unlink()
            self.assertIsNone(air.program())
        commands = "Commands:\n  whoami    x\n  %s   x\n  %s    x\n"
        for text, old in ((commands % ("sessions", "start"), True), (commands % ("session", "group"), False), ("something else", False)):
            with patch.object(air, "call", lambda *a, **k: (0, text, "")):
                self.assertEqual(air.too_old(), old)
        with patch.object(air, "too_old", lambda: True), self.assertRaisesRegex(RuntimeError, "--no-wait"):
            air.find_main(self.project)

    def plan(self):
        b = Build().node("split", "fan-out").agent("a", ["split"]).agent("b", ["split"]).node("join", "fan-in", ["a", "b"])
        b.gate("ask", ["join"], "fix").agent("fix", ["ask"], role="steer").node("done", "terminal", ["fix"])
        if getattr(self, "timeout", None):
            next(x for x in b.sd["nodes"] if x["nodeId"] == "a")["budget"] = {"timeoutSeconds": self.timeout}
        b.sd["roles"][0].update(adapter="codex", policyRef="agents.air")
        b.sd["policies"]["agents"] = {"air": {"model": "gpt-6.1-terra", "effort": "low", "where": "air"}}
        if getattr(self, "sessions", None):
            b.sd["policies"]["sessions"] = self.sessions
        folder = self.d / "plan"
        for name, text in b.prompts.items():
            f = folder / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        path = folder / "plan.scenario.json"
        path.write_text(json.dumps(b.sd, ensure_ascii=False), encoding="utf-8")
        return path

    def start(self, no_group=True):
        result = self.cli("air-run", self.plan(), "--project", self.project, *(["--no-group"] if no_group else []))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.run = Path(re.search(r"^Run: (.+)$", result.stdout, re.M).group(1).strip())
        self.controller = re.search(r"^Controller: (.+)$", result.stdout, re.M).group(1).strip()
        return result

    def send(self, text, sender=None):
        air.Relay(sender or self.main, air.project_key(self.project), "Scripted chat").send(self.controller, text)

    def wait(self, predicate, seconds=25):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                result = predicate()
                if result:
                    return result
            except (OSError, ValueError, ho.Problem, KeyError):
                pass
            time.sleep(.1)
        self.fail("Timed out waiting for the scripted Air run")

    def state(self):
        return ho.load_run(self.run)[1]

    def start_agents(self, no_group=True):
        self.start(no_group=no_group)
        self.wait(lambda: self.state().get("mainTold"))
        self.send("PLAN OK: proceed")
        self.wait(lambda: all(self.state()["nodes"][n].get("air") for n in ("a", "b")))
        return {n: self.state()["nodes"][n]["air"]["chat"] for n in ("a", "b")}

    def inbox(self, chat):
        box = self.hub / "inbox" / chat
        messages = []
        for p in sorted(box.glob("*.json")):
            try:
                messages.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return messages

    def drain(self, chat):
        relay = air.Relay(chat, air.project_key(self.project), "Test chat")
        messages = list(relay.receive())
        for path, msg in messages:
            relay.acknowledge(path, msg)
        return [m for _, m in messages]

    def test_questions_and_first_answer_wins(self):
        chats = self.start_agents()
        self.send("QUESTION: Which colour?", chats["a"])
        back = self.wait(lambda: [m["text"] for m in self.inbox(chats["a"])])[0]
        self.assertTrue(back.startswith("Not sent yet. ") and "'WHY: ...'" in back, back)
        self.send("QUESTION: Which colour?\nWHY: The plan names two.\nIF blue: I paint the door.\nIF red: I stop here.", chats["a"])
        told = self.wait(lambda: [m["text"] for m in self.inbox(self.main) if "Which colour?" in m["text"]])[0]
        self.assertIn('"Which colour?"\nAsked in: \'Title a\', step 1 of 4.\nWhy: The plan names two.\nWhat each answer does:\n- blue: I paint the door.\n- red: I stop here.\n', told)
        self.send("QUESTION to b: Can you help?", chats["a"])
        self.wait(lambda: len([m for m in self.state()["messages"].values() if m["type"] == "QUESTION"]) == 2)
        log = (self.run / "logs" / "a-1.log").read_text(encoding="utf-8")
        self.assertIn("Air agent", log)
        self.assertIn("Air session", log)
        self.assertIn("QUESTION: Which colour?", log)
        state = self.state()
        qmain = next(m for m in state["messages"].values() if m["type"] == "QUESTION" and m["to"] == "main")
        qother = next(m for m in state["messages"].values() if m["type"] == "QUESTION" and m["to"] == "b")
        self.send("ANSWER %s: yes" % qother["id"], chats["b"])
        self.wait(lambda: not self.state()["messages"][qother["id"]]["open"])
        ho.send(self.run, "ANSWER", {"replyTo": qmain["id"], "words": "blue", "messageId": "panel-first"})
        self.wait(lambda: not self.state()["messages"][qmain["id"]]["open"])
        self.send("ANSWER %s: red" % qmain["id"])
        self.wait(lambda: any("Refused:" in m["text"] for m in self.inbox(self.main)))
        answers = [m for m in self.state()["messages"].values() if m.get("replyTo") == qmain["id"]]
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0]["text"], "blue")

    def test_invalid_message_and_done_without_file_two_reminders(self):
        chats = self.start_agents()
        before = len(self.state()["messages"])
        self.send("not a recognised form", chats["a"])
        self.wait(lambda: any("Use DONE" in m["text"] for m in self.inbox(chats["a"])))
        self.assertEqual(len(self.state()["messages"]), before)
        self.drain(chats["a"])
        self.send("DONE", chats["a"])
        self.wait(lambda: any("Refused:" in m["text"] for m in self.inbox(chats["a"])))
        self.drain(chats["a"])
        self.send("QUESTION to a: Are you ready?", chats["b"])
        self.wait(lambda: any("Are you ready?" in m["text"] for m in self.inbox(chats["a"])))
        for i in (1, 2):
            self.drain(chats["a"])
            self.register(chats["a"], "idle")
            self.wait(lambda: any("[Reminder %d of 2" % i in m["text"] for m in self.inbox(chats["a"])), seconds=15)
            got = [m["text"] for m in self.inbox(chats["a"])]
            self.assertEqual(len(got), 1)
            self.assertRegex(got[0], r"expected file is missing: .*a\.txt")
            self.assertRegex(got[0], r"still open: m\d+ from b \(Are you ready\?\)")
            self.assertIn("send QUESTION to STEP: your question", got[0])
            self.assertTrue(next(m for m in self.state()["messages"].values() if m["to"] == "a")["open"], "b still waits for a")
        self.drain(chats["a"])
        self.register(chats["a"], "idle")
        self.wait(lambda: self.state()["nodes"]["a"]["state"] == "FAILED", seconds=15)
        self.assertEqual(self.inbox(chats["a"]), [])
        self.assertEqual(self.state()["nodes"]["a"]["attempt"], 1)
        self.assertEqual([e["reminder"] for e in ho.EventLog(self.run / "events.jsonl").read()[0] if e["event"] == "node-turn"], [1, 2])

    def test_retry_creates_new_session_and_rejects_old(self):
        chats = self.start_agents()
        self.send("FAILED: cannot finish", chats["a"])
        self.wait(lambda: (self.state()["nodes"]["a"].get("result") or {}).get("status") == "failed")
        self.register(chats["a"], "idle")
        self.wait(lambda: self.state()["nodes"]["a"]["state"] == "FAILED", seconds=20)
        self.send("RETRY a")
        self.wait(lambda: self.state()["nodes"]["a"]["attempt"] == 2 and self.state()["nodes"]["a"].get("air"), seconds=20)
        self.assertNotEqual(chats["a"], self.state()["nodes"]["a"]["air"]["chat"])
        self.send("PROGRESS: late old message", chats["a"])
        self.wait(lambda: any(e["event"] == "call-refused" for e in ho.EventLog(self.run / "events.jsonl").read()[0]))
        self.assertNotEqual((self.state()["nodes"]["a"].get("progress") or {}).get("text"), "late old message")

    def test_duplicate_launch_retries_inside_the_same_attempt(self):
        (self.play / "duplicate-once").touch()
        self.start_agents()
        events = ho.EventLog(self.run / "events.jsonl").read()[0]
        retries = [(e["node"], e["attempt"], e["retry"]) for e in events if e["event"] == "air-launch-retry"]
        self.assertEqual(retries, [("b", 1, 1)])
        self.assertFalse(any(e["event"] == "node-failed" for e in events))
        self.assertEqual(self.state()["nodes"]["b"]["attempt"], 1)
        prompt = (self.run / "logs" / "b-1.prompt.md").read_text(encoding="utf-8")
        self.assertIn("access-check", prompt)
        self.assertIn("Use the actual tool names the server exposes", prompt)

    def test_launch_retries_are_bounded_and_only_for_explicit_duplicates(self):
        refusals = [
            (3, json.dumps({"status": "refused", "code": "LAUNCH_FAILED", "message": "DROPPED_DUPLICATE"}), ""),
            (-1, "", "no answer"),
            (3, json.dumps({"status": "refused", "code": "LAUNCH_FAILED", "message": "Other failure"}), ""),
        ]
        for result, tries in zip(refusals, (3, 1, 1)):
            with self.subTest(result=result):
                call = MagicMock(return_value=result)
                stop = MagicMock()
                stop.wait.return_value = False
                self.assertEqual(air.start_session(call, ["session", "start"], stop, None, MagicMock()), result)
                self.assertEqual(call.call_count, tries)

    def test_bad_air_credential_stops_without_failing_steps_and_fresh_chat_resumes(self):
        flag = self.play / "unauthorized"
        flag.touch()
        self.start()
        self.wait(lambda: self.state().get("mainTold"))
        self.send("PLAN OK: proceed")
        self.wait(lambda: self.state()["stopped"])
        self.wait(lambda: ho.lock_owner(self.run) == "gone")
        state = self.state()
        self.assertTrue(state["planApproved"])
        self.assertIn("credential", state["stopReason"])
        self.assertEqual(state["nodes"]["b"]["state"], "WAITING")
        self.assertFalse(any(e["event"] == "node-failed" for e in ho.EventLog(self.run / "events.jsonl").read()[0]))
        flag.unlink()
        self.main = air.name_for("codex", "fresh-main")
        self.env["CODEX_THREAD_ID"] = "fresh-main"
        self.register(self.main, "working")
        result = self.cli("air-resume", self.run, "--no-group")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.wait(lambda: all(self.state()["nodes"][n].get("air") for n in ("a", "b")))
        self.assertEqual(self.state()["air"]["mainChat"]["chat"], self.main)
        self.assertIsNone(self.state()["stopReason"])

    def test_access_check_reads_a_folder(self):
        self.start()
        (self.project / "src").mkdir()
        result = self.cli("access-check", self.run, "--read", "src")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Read access:", result.stdout)
        missing = self.cli("access-check", self.run, "--read", "nothing-here")
        self.assertNotEqual(missing.returncode, 0)

    def test_access_check_probes_existing_and_new_paths_without_changing_them(self):
        self.start()
        source = self.project / "հայերեն file.txt"
        source.write_text("original", encoding="utf-8")
        new = self.project / "new folder" / "new file.txt"
        output = self.run / "out" / "result.txt"
        result = self.cli("access-check", self.run, "--read", source.name, "--write", source.name,
                          "--write", new, "--write", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Write access:", result.stdout)
        self.assertEqual(source.read_text(encoding="utf-8"), "original")
        self.assertFalse(new.parent.exists())
        self.assertFalse(output.exists())
        self.assertFalse(list(self.project.glob("tmp*")))
        refusal = self.cli("access-check", self.run, "--write", self.run / "state.json", "--write", self.d / "outside.txt")
        self.assertEqual(refusal.returncode, 2, refusal.stdout)
        self.assertIn("outside the allowed workspace", refusal.stderr)
        with patch("hoghm.os.open", side_effect=PermissionError("fixture denies write")):
            with self.assertRaisesRegex(ho.Problem, "fixture denies write"):
                ho.check_access(self.run, [], [str(source)])

    def test_ambiguous_calls_use_the_main_session(self):
        (self.play / "ambiguous").touch()
        chats = self.start_agents()
        self.assertEqual(len(chats), 2)
        result = self.cli("open", self.run, "a")
        self.assertEqual(result.returncode, 0, result.stderr)
        log = (self.run / "logs" / "air.log").read_text(encoding="utf-8")
        self.assertIn("AMBIGUOUS_SESSION", log)
        self.assertIn("--session local:main", log)

    def test_approve_command(self):
        self.start()
        result = self.cli("approve", self.run, "--words", "proceed", "--message-id", "ok-1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.wait(lambda: self.state().get("planApproved"))

    def test_another_plan_takes_the_place_of_the_offer(self):
        self.start()
        old = self.run
        offer = self.wait(lambda: self.inbox(self.main))[0]["text"]
        for words in ('"Test plan"', "- a: Title a (codex gpt-6.1-terra low), after: start", "- ask: Title ask (you decide), after: a, b", "The user decides: Title ask.", "Your accounts are used: Codex (gpt-6.1-terra low) in 2 steps", "PLAN OK: ", '--instead "%s"' % old):
            self.assertIn(words, offer)
        self.timeout = 600
        r = self.cli("air-run", self.plan(), "--project", self.project, "--no-group", "--instead", old)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.run = Path(re.search(r"^Run: (.+)$", r.stdout, re.M).group(1).strip())
        self.wait(lambda: ho.load_run(old)[1]["over"] and ho.lock_owner(old) == "gone")
        texts = [m["text"] for m in self.wait(lambda: len(self.inbox(self.main)) == 2 and self.inbox(self.main))]
        self.assertIn("Different from the plan before:\n- 'Title a': minutes: nothing -> 10", texts[1])
        self.assertTrue((old / "hidden").is_file())
        self.assertEqual(len(texts), 2)  # nobody tells Main that the old one has ended
        self.assertEqual({x["state"] for x in self.state()["nodes"].values()}, {"WAITING"})

    def test_decline_command(self):
        self.start()
        result = self.cli("decline", self.run, "--words", "not now", "--message-id", "no-1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.wait(lambda: self.state().get("over") == "ENDED_BY_MAIN")
        self.assertFalse(any(n.get("air") for n in self.state()["nodes"].values()))

    def test_group_create_refused_does_not_stop_agents(self):
        (self.play / "deny-create").touch()
        self.start_agents(no_group=False)
        self.assertEqual(self.state()["nodes"]["a"]["state"], "RUNNING")
        self.assertFalse((self.play / "group.json").exists())

    def test_direct_test_agents_override_air_policy(self):
        plan = self.plan()
        result = self.cli("run", plan, "--project", self.project, "--test-agents", "--start-now", "--no-wait")
        self.assertEqual(result.returncode, 0, result.stderr)
        run = Path(re.search(r"^Run: (.+)$", result.stdout, re.M).group(1).strip())
        state = ho.load_run(run)[1]
        self.assertEqual(state["nodes"]["ask"]["state"], "OPEN")
        self.assertFalse(ho.view(*ho.load_run(run), run)["needsAir"])
        self.assertFalse(list(self.play.glob("*.json")))

    def test_open_main_and_agent_then_refuse_when_stopped(self):
        chats = self.start_agents()
        self.assertEqual(self.cli("open", self.run, "main").returncode, 0)
        # The caller has no usable air-ide; the already-running controller does.
        self.env["HOGHM_AIR_IDE"] = str(self.d / "missing-air-ide.exe")
        self.assertEqual(self.cli("open", self.run, "a").returncode, 0)
        events = ho.EventLog(self.run / "events.jsonl").read()[0]
        self.assertTrue(any(e["event"] == "air-opened" and e["node"] == "a" and e["error"] is None for e in events))
        ho.send(self.run, "CTRL", {"command": "stop"})
        self.wait(lambda: ho.lock_owner(self.run) == "gone", seconds=15)
        result = self.cli("open", self.run, "a")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Title a", result.stderr)

    def test_where_policy_validation(self):
        path = self.plan()
        plan = json.loads(path.read_text(encoding="utf-8"))
        plan["policies"]["agents"]["air"]["where"] = "elsewhere"
        self.assertTrue(any("where" in e for e in ho.check_plan(plan, path.parent, self.project)[0]))
        plan["policies"]["agents"]["air"]["where"] = "air"
        plan["roles"][0]["adapter"] = "grok"
        self.assertTrue(any("cannot work in Air" in e for e in ho.check_plan(plan, path.parent, self.project)[0]))
        plan["roles"][0]["adapter"] = "agy"
        errors, warnings = ho.check_plan(plan, path.parent, self.project)
        self.assertFalse(errors)
        self.assertTrue(any("not tried in Air yet" in w for w in warnings))

    def test_group_pending_and_allowed(self):
        chats = self.start_agents(no_group=False)
        self.wait(lambda: (self.play / "group.json").exists())
        self.assertTrue(all(self.state()["nodes"][n].get("air") for n in ("a", "b")))
        self.assertFalse((self.play / "moves.txt").exists())
        (self.play / "allow-group").touch()
        self.wait(lambda: (self.play / "moves.txt").exists(), seconds=15)
        self.wait(lambda: len((self.play / "moves.txt").read_text().splitlines()) >= 2, seconds=15)
        self.assertEqual(len((self.play / "moves.txt").read_text().splitlines()), 2)

    def finish(self, chats):
        for name in ("a", "b"):
            (self.run / "out" / (name + ".txt")).write_text("made by scripted chat", encoding="utf-8")
            self.send("DONE", chats[name])
            self.register(chats[name], "idle")
        self.wait(lambda: self.state()["nodes"]["ask"]["state"] == "OPEN", seconds=35)

    def test_group_takes_chats_that_are_done(self):
        """19 Dec: two quick parallel steps were done before the user allowed the group, and stayed outside."""
        self.finish(self.start_agents(no_group=False))
        self.assertFalse((self.play / "moves.txt").exists())
        (self.play / "allow-group").touch()
        self.wait(lambda: (self.play / "moves.txt").exists() and len((self.play / "moves.txt").read_text().splitlines()) == 2, seconds=20)
        self.assertEqual(sorted((self.play / "moves.txt").read_text().splitlines()), sorted(self.state()["nodes"][n]["air"]["session"] for n in ("a", "b")))

    def test_group_allowed_after_the_end(self):
        self.finish(self.start_agents(no_group=False))
        self.send("GATE ask CONTINUE: go on")
        self.wait(lambda: self.state()["over"] == "DONE" and not (self.run / "controller.json").exists(), seconds=35)
        before = (self.run / "events.jsonl").read_bytes()
        (self.play / "allow-group").touch()
        self.wait(lambda: (self.play / "moves.txt").exists() and len((self.play / "moves.txt").read_text().splitlines()) == 2, seconds=25)
        self.assertEqual((self.run / "events.jsonl").read_bytes(), before)  # the run is closed

    def moved(self):
        f = self.play / "moves.txt"
        return f.read_text().splitlines() if f.exists() else []

    def test_group_asks_once_and_waits_for_the_answer(self):
        """23 Dec: the second question waited already when the user pressed "Allow for This Session" at the first one."""
        (self.play / "allow-group").touch()
        (self.play / "deny-group").touch()  # Air asks
        self.start_agents(no_group=False)
        self.wait(lambda: self.moved(), seconds=15)
        time.sleep(4)
        self.assertEqual(len(self.moved()), 1)  # the other chat waits for the answer
        self.assertTrue(json.loads((self.run / "view.json").read_text(encoding="utf-8"))["air"]["asks"])
        (self.play / "deny-group").unlink()  # "Allow for This Session": Air moves this one, and the next one without a question
        with (self.play / "in-group.txt").open("a", encoding="utf-8") as f:
            f.write(self.moved()[0] + "\n")
        self.wait(lambda: len(self.moved()) == 2, seconds=20)
        self.assertEqual(len(set(self.moved())), 2)
        self.assertFalse(json.loads((self.run / "view.json").read_text(encoding="utf-8"))["air"]["asks"])

    def test_group_itself_refused_then_nothing_says_that_air_asks(self):
        self.start_agents(no_group=False)
        self.assertTrue(self.state()["airGroup"])
        self.assertTrue(json.loads((self.run / "view.json").read_text(encoding="utf-8"))["air"]["asks"])
        (self.play / "said-no").touch()
        self.wait(lambda: self.state()["airGroup"].get("refused"), seconds=20)
        self.wait(lambda: not json.loads((self.run / "view.json").read_text(encoding="utf-8"))["air"]["asks"], seconds=5)
        self.assertEqual(self.moved(), [])

    def test_group_question_waits_across_a_crash(self):
        """The chat whose question waited is asked for again (Air gives the same request), and no other one."""
        st = {"airGroup": {"name": "g", "id": "G", "moving": "s1"}, "airSessions": ["s1", "s2"], "airMoved": ["s1"]}
        ctl = ho.Controller.__new__(ho.Controller)
        ctl.no_group, ctl.st, ctl.moving, ctl.group_polling, ctl.group_until = False, st, None, False, 0
        asked = []
        ctl.emit = lambda k, **ev: asked.append(ev.get("session"))
        ctl.move_chat = lambda session, group: True
        ctl.report = lambda *a: None
        ctl.group_tick()
        self.assertEqual(asked, ["s1"])

    def test_group_no_is_a_no_for_all_chats(self):
        (self.play / "allow-group").touch()
        (self.play / "deny-group").touch()
        self.start_agents(no_group=False)
        self.wait(lambda: self.moved(), seconds=15)
        (self.play / "said-no").touch()
        self.wait(lambda: self.state()["airGroup"].get("refused"), seconds=20)
        time.sleep(4)
        self.assertEqual(len((self.play / "moves.txt").read_text().splitlines()), 1)  # a no to one is a no to all

    def test_time_limit_notifies_old_attempt(self):
        self.timeout = 2
        chats = self.start_agents()
        self.wait(lambda: self.state()["nodes"]["a"]["state"] == "FAILED", seconds=15)
        self.assertIn("not finished", self.state()["nodes"]["a"]["error"])
        self.assertTrue(any("attempt is over" in m["text"] for m in self.inbox(chats["a"])))

    def test_stale_chat_is_failed(self):
        chats = self.start_agents()
        path = self.hub / "agents" / (chats["a"] + ".json")
        old = json.loads(path.read_text(encoding="utf-8"))
        old["seen"] = 1
        air.write(path, json.dumps(old))
        self.wait(lambda: self.state()["nodes"]["a"]["state"] == "FAILED", seconds=15)
        self.assertIn("not connected", self.state()["nodes"]["a"]["error"])

    def test_killed_controller_resumes(self):
        self.sessions = {"b": "new"}  # a goes on in its chat, b gets a fresh one
        chats = self.start_agents()
        data = json.loads((self.run / "controller.json").read_text(encoding="utf-8"))
        self.assertEqual(ho.af.proc_identity(data["pid"]), data["ident"])
        ho.af.kill_tree_pid(data["pid"])
        self.wait(lambda: ho.lock_owner(self.run) == "gone", seconds=15)
        result = self.cli("air-resume", self.run, "--no-group")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.controller = re.search(r"^Controller: (.+)$", result.stdout, re.M).group(1).strip()
        self.wait(lambda: self.state()["nodes"]["a"]["attempt"] == 2 and self.state()["nodes"]["a"].get("air"), seconds=20)
        self.wait(lambda: self.state()["nodes"]["b"]["attempt"] == 2 and self.state()["nodes"]["b"].get("air"), seconds=20)
        told = [m["text"] for m in self.inbox(chats["a"])]
        self.assertTrue(any("attempt is over" in x for x in told))
        self.assertIn("a-2.again.md", told[-1])  # first the end of the old attempt, then the new words
        self.assertIn("now called " + self.controller, (self.run / "logs" / "a-2.again.md").read_text(encoding="utf-8"))
        self.assertEqual(chats["a"], self.state()["nodes"]["a"]["air"]["chat"])
        self.assertNotEqual(chats["b"], self.state()["nodes"]["b"]["air"]["chat"])

    def test_air_closed_then_resume(self):
        chats = self.start_agents()
        (self.play / "closed").touch()
        self.wait(lambda: any(e.get("event") == "run-stopped" and e.get("reason") == "Air is closed" for e in ho.EventLog(self.run / "events.jsonl").read()[0]), seconds=90)
        self.wait(lambda: ho.lock_owner(self.run) == "gone", seconds=15)
        (self.play / "closed").unlink()
        self.register(self.main, "working")  # the scripted Main is connected again
        result = self.cli("air-resume", self.run, "--no-group")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.controller = re.search(r"^Controller: (.+)$", result.stdout, re.M).group(1).strip()
        self.wait(lambda: self.state()["nodes"]["a"]["attempt"] == 2 and self.state()["nodes"]["a"].get("air"), seconds=20)
        self.assertTrue(any("attempt is over" in m["text"] for m in self.inbox(chats["a"])))

    def test_resume_from_another_main_and_refuse_plain_resume(self):
        chats = self.start_agents()
        result = self.cli("resume", self.run)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Main chat in Air", result.stderr)
        ho.send(self.run, "CTRL", {"command": "stop"})
        self.wait(lambda: ho.lock_owner(self.run) == "gone", seconds=20)
        new_main = air.name_for("codex", "other-main")
        self.register(new_main, "working")
        self.env["CODEX_THREAD_ID"] = "other-main"
        result = self.cli("air-resume", self.run, "--no-group")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.controller = re.search(r"^Controller: (.+)$", result.stdout, re.M).group(1).strip()
        self.main = new_main
        self.wait(lambda: self.state().get("air", {}).get("mainChat", {}).get("chat") == new_main)
        self.wait(lambda: self.state()["nodes"]["a"]["attempt"] == 2 and self.state()["nodes"]["a"].get("air"), seconds=20)
        self.assertTrue(any("attempt is over" in m["text"] for m in self.inbox(chats["a"])))

    def test_failed_main_message_requires_user_and_cleans_dashes(self):
        chats = self.start_agents()
        self.send("FAILED: broken\n----\n\nmore detail", chats["a"])
        self.wait(lambda: (self.state()["nodes"]["a"].get("result") or {}).get("status") == "failed")
        self.register(chats["a"], "idle")
        self.wait(lambda: self.state()["nodes"]["a"]["state"] == "FAILED", seconds=20)
        self.wait(lambda: any("The user decides what happens now" in m["text"] for m in self.inbox(self.main)))
        text = next(m["text"] for m in self.inbox(self.main) if "The user decides what happens now" in m["text"])
        self.assertIn("AGAIN a:", text)
        self.assertIn("RETRY a (only this step, unchanged)", text)
        self.assertIn("Log:", text)
        self.assertNotIn("\n----\n", text)
        item = next(q for q in ho.view(*ho.load_run(self.run), self.run)["forMain"] if q.get("failed") == "a")
        self.assertEqual(item["again"], ["Title a"])
        prompt = (self.run / "logs" / "a-1.prompt.md").read_text(encoding="utf-8")
        self.assertIn("Python for commands, if you need it: " + sys.executable, prompt)

    def test_again_after_failed_command_and_restart(self):
        flag = self.project / "repaired.flag"
        directive = "only The step 'Title tests' failed after your work :: json " + json.dumps({"write": str(flag), "text": "fixed"})
        b = Build().agent("fix", [], directive).check("middle", ["fix"], "print('middle')")
        b.check("tests", ["middle"], "from pathlib import Path; assert Path(%r).exists(), 'not fixed'" % str(flag))
        b.node("done", "terminal", ["tests"])
        folder = self.d / "again-plan"
        for name, text in b.prompts.items():
            f = folder / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        path = folder / "plan.scenario.json"
        path.write_text(json.dumps(b.sd), encoding="utf-8")
        run = self.d / "again-run"
        ho.new_run(path, self.project, run, test_agents=True, start_now=True)
        self.assertEqual(ho.Controller(run, wait=False).run(), "WAITING_FOR_MAIN")
        plan, state = ho.load_run(run)
        self.assertEqual(state["nodes"]["tests"]["state"], "FAILED")
        self.assertEqual(ho.again_agents(plan, "tests"), ["fix"])
        self.assertEqual(ho.again_agents(plan, "fix"), ["fix"])
        self.assertEqual(next(q for q in ho.view(plan, state, run)["forMain"] if q.get("failed") == "tests")["again"], ["Title fix"])
        rejected = self.cli("again", run, "fix", "--words", "x", "--message-id", "bad")
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("only a failed step", rejected.stderr)
        command = [sys.executable, "-X", "utf8", "-B", str(ROOT / "hoghm.py"), "again", str(run), "tests", "--words", "-", "--message-id", "user-1"]
        queued = subprocess.run(command, cwd=self.project, input="Fix the failing test", capture_output=True, encoding="utf-8", creationflags=NO_WINDOW, timeout=30)
        self.assertEqual(queued.returncode, 0, queued.stderr)
        crash = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT.parent / "tests" / "crash_controller.py"), str(run), "2", "whole"],
                               cwd=self.project, capture_output=True, encoding="utf-8", creationflags=NO_WINDOW, timeout=30)
        self.assertEqual(crash.returncode, 9, crash.stderr)
        plan, state = ho.load_run(run)
        self.assertEqual(state["nodes"]["fix"]["note"]["words"], "Fix the failing test")
        self.assertEqual(state["nodes"]["fix"]["note"]["failedTitle"], "Title tests")
        self.assertEqual(ho.Controller(run, wait=False).run(), "DONE")
        self.assertTrue(flag.exists())
        prompt = (run / "logs" / "fix-2.prompt.md").read_text(encoding="utf-8")
        self.assertIn("Fix the failing test", prompt)
        self.assertIn("The step 'Title tests' failed after your work:", prompt)
        self.assertIn(str(run / "logs" / "tests-1.log"), prompt)
        self.assertIn("Python for commands, if you need it: " + sys.executable, prompt)
        self.assertTrue((run / "old" / "fix-1" / "fix.txt").is_file())

    def test_again_without_earlier_agent_is_refused(self):
        b = Build().check("tests", [], "raise RuntimeError('broken')").node("done", "terminal", ["tests"])
        plan = ho.Plan(b.sd)
        state = {"nodes": {"tests": {"state": "FAILED"}, "done": {"state": "WAITING"}}}
        with self.assertRaisesRegex(ho.Problem, "no earlier agent"):
            ho.check_again(plan, state, "tests", "fix", "id")
        self.assertEqual(ho.again_agents(plan, "tests"), [])

    def test_parser_forms(self):
        self.assertEqual(air.parse_agent("QUESTION to a: line one\nline two")[1]["blocking"], True)
        self.assertEqual(air.parse_agent("ANSWER m57: yes")[1]["replyTo"], "m57")
        self.assertIsNone(air.parse_agent("some unrecognised message"))
        self.assertEqual(air.parse_main("GATE ask CONTINUE: reason\nq-ask = yes", {"q-ask"})[1]["answers"], {"q-ask": "yes"})
        self.assertIsNone(air.parse_main("please decide for me"))
        self.assertEqual(air.parse_agent("DONE — wrote it")[1]["text"], "wrote it")
        self.assertEqual(air.parse_agent("DONE - – — wrote it")[1]["text"], "wrote it")
        self.assertEqual(air.parse_main("AGAIN tests: fix the test")[1], {"command": "again", "node": "tests", "words": "fix the test"})
        self.assertEqual(air.parse_agent("DONE.")[1]["status"], "done")
        self.assertEqual(air.parse_agent("Done: wrote the file")[1]["text"], "wrote the file")
        self.assertEqual(air.parse_agent("DONE\nfinished")[1]["text"], "finished")
        self.assertEqual(air.parse_agent("WHERE?")[0], "flow_where")
        answer = air.parse_main("GATE ask CONTINUE: Fix so that 200, 10 = 180", {"q-ask"})[1]
        self.assertEqual(answer["answers"], {})
        self.assertIn("10 = 180", answer["words"])

    def test_refusal_is_not_a_lost_air_connection(self):
        ctl = ho.Controller(self.d)
        ctl.results.put((None, "air-check", 0, 3))
        ctl.read_results()
        self.assertIsNone(ctl.air_lost)
        ctl.results.put((None, "air-check", 0, 4))
        ctl.read_results()
        self.assertIsNotNone(ctl.air_lost)
        ctl.results.put((None, "air-check", 0, 3))
        ctl.read_results()
        self.assertIsNone(ctl.air_lost)
        ctl.results.put((None, "air-check", 0, -2))
        ctl.read_results()
        self.assertIsNotNone(ctl.air_lost)

    def test_registration_and_agent_reply_are_retried(self):
        ctl = ho.Controller(self.d)
        relay = MagicMock()
        ctl.relay = relay
        ctl.st = {"over": None, "stopped": False}
        ctl.air_info = {"mainChat": {"chat": "main"}}
        job = MagicMock()
        job.chat, job.finishing, job.token, job.attempt = "agent", False, "token", 1
        ctl.working = {"a": job}
        message = {"id": "relay-1", "from": "agent", "text": "WHERE"}
        relay.receive.return_value = [(self.d / "inbox.json", message)]
        relay.register.side_effect = [OSError("busy"), None]
        relay.send.side_effect = [OSError("busy"), None]
        ctl.tool = MagicMock(side_effect=ValueError("strange call"))
        ctl.read_air()
        relay.acknowledge.assert_not_called()
        ctl.air_beat = 0
        ctl.read_air()
        relay.acknowledge.assert_called_once()
        self.assertIn("strange call", relay.send.call_args.args[1])
        self.assertEqual(relay.register.call_count, 2)
        with patch("builtins.open", side_effect=OSError("busy")):
            air.Relay.log({"event": "test"})

    def test_group_polling_expires(self):
        ctl = ho.Controller(self.d)
        ctl.st = {"airGroup": {"name": "Test", "id": None}}
        ctl.working = {}
        ctl.group_until = time.monotonic() - 1
        ctl.air_call, ctl.emit = MagicMock(), MagicMock()
        ctl.group_tick()
        ctl.air_call.assert_not_called()
        ctl.emit.assert_called_once_with("air-group-none", refused=False)  # and nothing says any more that Air asks
        ctl.group_until = time.monotonic() + 60
        ctl.group_checked = time.monotonic() - 3
        ctl.group_tick()
        ctl.air_call.assert_not_called()  # do not poll again before five seconds

    def test_plan_declined_without_start(self):
        self.start()
        self.wait(lambda: self.state().get("mainTold"))
        self.assertTrue(all(x["attempt"] == 0 for x in self.state()["nodes"].values()))
        self.send("PLAN NO: do not start")
        self.wait(lambda: self.state()["over"] == "ENDED_BY_MAIN")
        self.assertFalse(list(self.play.glob("*.json")))

    def test_two_parallel_air_agents_and_gate(self):
        self.start(no_group=False)
        self.wait(lambda: self.state().get("mainTold"))
        plan_text = next(m["text"] for m in self.inbox(self.main) if "A new Hoghm plan" in m["text"])
        self.assertIn("- a: Title a", plan_text)
        self.assertIn("- ask: Title ask", plan_text)
        self.assertIn("after: a, b", plan_text)
        self.assertIn(self.controller, plan_text)
        self.assertTrue(all(x["attempt"] == 0 for x in self.state()["nodes"].values()))
        self.send("PLAN OK: proceed")
        self.wait(lambda: all(self.state()["nodes"][n].get("air") for n in ("a", "b")))
        state = self.state()
        for name in ("a", "b"):
            chat = state["nodes"][name]["air"]["chat"]
            (self.run / "out" / (name + ".txt")).write_text("made by scripted chat", encoding="utf-8")
            self.send("DONE", chat)
            self.register(chat, "idle")
        self.wait(lambda: self.state()["nodes"]["ask"]["state"] == "OPEN", seconds=35)
        self.wait(lambda: any("The user decides now:" in m["text"] for m in self.inbox(self.main)))
        gate_text = next(m["text"] for m in self.inbox(self.main) if "The user decides now:" in m["text"])
        self.assertIn("What now?", gate_text)
        self.assertIn(str(self.run / "out" / "a.txt"), gate_text)
        self.assertIn(str(self.run / "out" / "b.txt"), gate_text)
        self.assertIn("GATE ask CONTINUE", gate_text)
        self.assertIn("Asked in: 'Title ask', step 3 of 4.", gate_text)
        self.assertIn(":\n> made by scripted chat\n", gate_text)
        self.assertIn("- CONTINUE: 'Title fix' starts.\n- AGAIN: 'Title a' and 'Title b' work again with your words", gate_text)
        self.send("GATE ask CONTINUE: fix with_discount, so that 200, 10 = 180")
        self.wait(lambda: self.state()["over"] == "DONE", seconds=35)
        self.assertIn("10 = 180", self.state()["gates"]["ask"]["answer"]["words"])
        events = ho.EventLog(self.run / "events.jsonl").read()[0]
        names = [e["event"] for e in events]
        self.assertLess(names.index("plan-approved"), names.index("node-started"))
        self.assertTrue((self.run / "out" / "fix.txt").is_file())
        self.assertFalse(ho.view(*ho.load_run(self.run), self.run)["needsAir"])
        self.assertTrue((self.play / "group.json").exists())
        self.assertFalse((self.play / "allow-group").exists())  # group was never approved

    def test_two_chats_name_the_same_file(self):
        (self.project / "notes.txt").write_text("one\n", encoding="utf-8")
        self.start_agents()
        for name in ("a", "b"):
            (self.run / "out" / (name + ".txt")).write_text("made by scripted chat", encoding="utf-8")
        for name, files in (("a", "CHANGED: none\nCHANGED notes.txt"), ("b", "- CHANGED `notes.txt`, other.txt")):
            chat = self.state()["nodes"][name]["air"]["chat"]
            self.send("DONE. All is ready.\n" + files, chat)
            self.register(chat, "idle")
        self.wait(lambda: any("changed the same file" in m["text"] for m in self.inbox(self.main)), seconds=35)
        text = next(m["text"] for m in self.inbox(self.main) if "changed the same file" in m["text"])
        self.assertIn("notes.txt: the change of", text)
        self.assertNotIn("none", text)
        q = next(m for m in self.state()["messages"].values() if m.get("clash"))
        self.assertIn("ANSWER %s: CONTINUE" % q["id"], text)
        self.assertEqual(self.state()["nodes"]["ask"]["state"], "WAITING")
        self.send("ANSWER %s: CONTINUE: both are in" % q["id"])
        self.wait(lambda: self.state()["nodes"]["ask"]["state"] == "OPEN", seconds=35)

    def test_outside_air_and_sandbox(self):
        (self.play / "sandbox").touch()
        result = self.cli("air-run", self.plan(), "--project", self.project)
        self.assertEqual(result.returncode, 4)
        self.assertIn("outside the sandbox", result.stderr)
        (self.play / "sandbox").unlink()
        (self.hub / "agents" / (self.main + ".json")).unlink()
        result = self.cli("air-run", self.plan(), "--project", self.project)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not on the message bus", result.stderr)


if __name__ == "__main__":
    unittest.main()
