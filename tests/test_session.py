"""From a step to its chat: the file of the session, found by its name only, and whether Air can show it.
    python3 -B -m unittest tests.test_session"""
import json, os, unittest
from unittest import mock

import agent_flow as af
import hoghm as ho
import hoghm_air as air
import hoghm_bus as bus
from pathlib import Path
from tests.test_hoghm import Base, Build

ID = "test-chat-0001"


class Session(Base):
    def setUp(self):
        super().setUp()
        self.codex, self.claude = self.d / "codex home", self.d / "claude home"
        env = mock.patch.dict(os.environ, CODEX_HOME=str(self.d / "nowhere"), CLAUDE_CONFIG_DIR=str(self.d / "nowhere"))
        env.start()
        self.addCleanup(env.stop)

    def put(self, f):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("not read", encoding="utf-8")
        return str(f)

    def plan(self, adapter="codex"):
        b = Build().agent("a").gate("ask", ["a"], "b").agent("b", ["ask"]).check("test", ["b"], "print(1)")
        b.sd["roles"][0]["adapter"] = adapter
        return b

    def happened(self, *events):
        """What the controller would have written while the agents worked."""
        log, seq = ho.EventLog(self.rd / "events.jsonl"), len(ho.EventLog(self.rd / "events.jsonl").read()[0])
        for i, (kind, kw) in enumerate(events):
            log.add(dict(kw, event=kind, seq=seq + i + 1, at=af.now()))

    def of(self, step):
        return ho.session_of(self.rd, step)

    def test_codex_started_by_hoghm(self):
        f = self.put(self.codex / "sessions/2026/12/21" / ("rollout-2026-12-21T10-00-00-%s.jsonl" % ID))
        self.new(self.plan())
        self.happened(("node-started", {"node": "a", "attempt": 1, "messages": []}), ("session", {"node": "a", "attempt": 1, "key": None, "session": ID, "how": "new", "home": str(self.codex)}))
        self.assertEqual(self.of("a"), {"agent": "codex", "id": ID, "file": f, "air": None, "note": "Hoghm has started this chat itself, outside Air's Codex home, so Air can't show it. The file has all of it."})
        r = self.cli("session", self.rd, "a", "--json")
        self.assertEqual(json.loads(r.stdout)["file"], f, r.stderr)
        self.assertIn("file: " + f, self.cli("session", self.rd, "a").stdout)
        with mock.patch.object(air, "codex_home", lambda: str(self.codex)):  # Air's Codex keeps its chats there too
            self.assertEqual(self.of("a")["note"][:61], "Air can show this chat when its step doesn't work: now its ag")
            self.happened(("node-done", {"node": "a", "attempt": 1, "files": {}}))
            self.assertEqual((self.of("a")["air"], self.of("a")["note"]), ({"session": ID, "agent": air.dynamic("Codex + messages")}, None))

    def test_an_old_and_a_packed_one(self):
        old = self.put(self.codex / "archived_sessions" / ("rollout-2026-11-01T10-00-00-%s.jsonl.zst" % ID))
        self.assertEqual(ho.session_file("codex", ID, str(self.codex)), old)
        with mock.patch.dict(os.environ, CODEX_HOME=str(self.codex)):  # the home was not written down: the usual places
            self.assertEqual(ho.session_file("codex", ID), old)
        for bad in ("*", "../x", "a" * 7, None, ID + "/x"):
            self.assertIsNone(ho.session_file("codex", bad, str(self.codex)))

    def test_claude(self):
        f = self.put(self.claude / "projects/-srv-shop" / (ID + ".jsonl"))
        self.new(self.plan("claude"))
        self.happened(("node-started", {"node": "a", "attempt": 1, "messages": []}), ("session", {"node": "a", "attempt": 1, "key": None, "session": ID, "how": "new", "home": str(self.claude)}))
        self.assertEqual(self.of("a")["file"], f)
        self.assertEqual(ho.home_of("claude", {"CLAUDE_CONFIG_DIR": str(self.claude)}), str(self.claude))

    def test_a_step_in_air(self):
        f = self.put(self.codex / "sessions/2026/12/21" / ("rollout-2026-12-21T10-00-00-%s.jsonl" % ID))
        self.new(self.plan())
        agent = air.dynamic("Codex + messages")
        self.happened(("node-started", {"node": "a", "attempt": 1, "messages": []}), ("air-session", {"node": "a", "attempt": 1, "chat": "codex-ab12", "session": "local-1", "title": "A", "thread": ID, "agent": agent}),
                      ("session", {"node": "a", "attempt": 1, "key": None, "session": "local-1", "how": "new", "chat": "codex-ab12"}))
        with mock.patch.dict(os.environ, CODEX_HOME=str(self.codex)):
            self.assertEqual(self.of("a"), {"agent": "codex", "id": ID, "file": f, "air": {"session": "local-1", "agent": agent}, "note": None})

    def test_main(self):
        info = {"controller": "hoghm-1", "mainChat": {"session": "local-main", "chat": "codex-1234", "agent": "codex-messages", "thread": ID}}
        f = self.put(self.codex / "sessions/2026/12/21" / ("rollout-2026-12-21T09-00-00-%s.jsonl" % ID))
        ho.new_run(self.save(self.plan()), self.project, self.rd, air_info=info)
        with mock.patch.dict(os.environ, CODEX_HOME=str(self.codex)):
            self.assertEqual(self.of("main"), {"agent": "codex", "id": ID, "file": f, "air": {"session": "local-main", "agent": "codex-messages"}, "note": None})
        self.rd = self.d / "two"
        self.new(self.plan())
        self.assertEqual(self.of("main")["note"], "This run was not started from a Main chat in Air.")

    def test_what_has_no_chat(self):
        self.new(self.plan())
        self.assertEqual([self.of(n)["note"] for n in ("a", "ask", "test")], ["This step has not started a chat yet.", "The user decides here; there is no chat.", "A command has no chat; what it has printed is in its output file."])
        self.happened(("node-started", {"node": "a", "attempt": 1, "messages": []}), ("session", {"node": "a", "attempt": 1, "key": None, "session": ID, "how": "new", "home": str(self.codex)}))
        self.assertEqual((self.of("a")["note"], self.of("a")["file"]), ("Hoghm has started this chat itself, outside Air's Codex home, so Air can't show it. Its file was not found on this PC.", None))
        r = self.cli("session", self.rd, "nothing")
        self.assertEqual((r.returncode, r.stderr.strip()), (2, "There is no step 'nothing' in this run."))

    def test_agy_keeps_our_chats_apart(self):
        """Air's own agent "Antigravity" lists the chats of agy's usual folder: ours go into a folder of their own, and agy's settings are copied there once."""
        home = self.d / ".gemini"
        (home / "antigravity-cli").mkdir(parents=True)
        (home / "antigravity-cli/settings.json").write_text('{"a": 1}')
        bus.agy_apart(home, apart=False)
        self.assertFalse((home / bus.AGY_DATA).exists())
        bus.agy_apart(home, apart=True)
        (home / "antigravity-cli/settings.json").write_text('{"b": 2}')
        bus.agy_apart(home, apart=True)
        self.assertEqual((home / bus.AGY_DATA / "settings.json").read_text(), '{"a": 1}')
        relay = (Path(__file__).parents[1] / "app/agent-relay/agent-relay.mjs").read_text(encoding="utf-8")
        self.assertIn('export const AGY_DATA = "%s";' % bus.AGY_DATA, relay)  # the same folder for Hoghm's steps and for "Antigravity + messages"

    def test_other_programs_and_test_agents(self):
        self.new(self.plan("agy"))
        self.happened(("node-started", {"node": "a", "attempt": 1, "messages": []}), ("session", {"node": "a", "attempt": 1, "key": None, "session": ID, "how": "new"}))
        self.assertEqual((self.of("a")["agent"], self.of("a")["note"][-45:]), ("agy", "Hoghm doesn't know where agy keeps its chats."))
        self.rd = self.d / "played"
        self.new(Build().agent("a"))
        self.go()
        self.assertEqual(self.of("a"), {"agent": "test agent", "id": None, "file": None, "air": None, "note": "A test agent played this step; it keeps no chat."})


if __name__ == "__main__":
    unittest.main()
