"""Claude as an agent: the adapter claude_acp.py with a played 'claude' program. No model calls."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

import agent_flow as af
import claude_acp
import hoghm as ho
import hoghm_bus as bus

PLAYED = r'''
import json, os, subprocess, sys
opt = {a: b for a, b in zip(sys.argv, sys.argv[1:]) if a.startswith("--")}
say = lambda **o: print(json.dumps(o), flush=True)
servers = json.loads(opt["--mcp-config"])["mcpServers"]
hook = json.loads(opt["--settings"])["hooks"]["PreToolUse"][0]["hooks"][0]
first = True
for line in sys.stdin:
    words = json.loads(line)["message"]["content"][0]["text"]
    if first:
        say(type="system", subtype="init", model=opt.get("--model"), claude_code_version="0", mcp_servers=[{"name": s, "status": "failed" if s == "broken" else "connected"} for s in servers])
        first = False
    if words == "die":
        sys.stderr.write("out of luck\n"); sys.exit(3)
    if words == "limit":
        say(type="result", subtype="success", is_error=True, result="You've hit your session limit"); continue
    if words == "sign in":
        say(type="result", subtype="success", is_error=True, result="Not logged in. Please run /login"); continue
    if words == "see":
        text = json.dumps({"argv": sys.argv[1:], "env": sorted(k for k in os.environ if k.startswith(("CLAUDE", "ANTHROPIC"))), "servers": servers})
    else:
        answers = []
        for tool, given in json.loads(words):
            p = subprocess.run([hook["command"], *hook["args"]], input=json.dumps({"tool_name": tool, "tool_input": given}), capture_output=True, text=True, encoding="utf-8")
            answers.append(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"])
        text = json.dumps(answers)
    say(type="assistant", message={"content": [{"type": "text", "text": text}]})
    say(type="result", subtype="success", is_error=False, result=text)
'''


class ClaudeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="claude հայերեն space ")
        self.project = Path(self.tmp.name).resolve() / "project"
        self.run = self.project / ".hoghm" / "r1"
        (self.run / "out").mkdir(parents=True)
        played = Path(self.tmp.name) / "played.py"
        played.write_text(PLAYED, encoding="utf-8")
        # the adapter starts one program file, so the played one gets a small starter
        if os.name == "nt":
            self.skipTest("the played program needs a starter file that Windows can't run directly")
        exe = Path(self.tmp.name) / "claude"
        exe.write_text('#!/bin/sh\nexec "%s" -B "%s" "$@"\n' % (sys.executable, played), encoding="utf-8")
        exe.chmod(0o755)
        self.lines = []
        env = dict(os.environ, ANTHROPIC_API_KEY="x", CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="x", CLAUDE_CONFIG_DIR="kept")
        self.acp = af.Acp([sys.executable, "-X", "utf8", "-B", str(Path(claude_acp.__file__)), str(exe)], env, str(self.project),
                          ho.project_rights(str(self.project), self.run, self.lines.append, ["docs"]), self.lines.append)
        self.stop = threading.Event()

    def tearDown(self):
        if hasattr(self, "acp"):
            self.acp.kill()
        self.tmp.cleanup()

    def call(self, method, **p):
        return self.acp.request(method, p, time.time() + 30, self.stop)

    def chat(self, *servers):
        self.call("initialize", protocolVersion=1)
        new = self.call("session/new", cwd=str(self.project), mcpServers=[{"name": s, "command": "x", "args": ["1"], "env": [{"name": "A", "value": "b"}]} for s in servers])
        return new["sessionId"]

    def say(self, chat, words):
        self.acp.text.clear()
        self.call("session/prompt", sessionId=chat, prompt=[{"type": "text", "text": words}])
        return "".join(self.acp.text)

    def test_rights(self):
        chat, p = self.chat("flow", "docs"), str(self.project)
        cases = [(True, "Read", {"file_path": p + "/a.py"}), (True, "Write", {"file_path": p + "/new/b.py"}), (True, "Edit", {"file_path": str(self.run / "out/x.md")}),
                 (True, "Grep", {"pattern": "x"}), (True, "Glob", {"pattern": "src/**/*.py"}), (True, "Read", {"file_path": "a.py"}),
                 (True, "mcp__flow__flow_send", {"type": "INFO", "text": "x"}), (True, "mcp__docs__search", {"q": "/etc/passwd"}),
                 (False, "Read", {"file_path": "/etc/passwd"}), (False, "Write", {"file_path": p + "/../b.py"}), (False, "Edit", {"file_path": str(self.run / "events.jsonl")}),
                 (False, "Glob", {"pattern": "/etc/*"}), (False, "Glob", {"pattern": "../*"}), (False, "Glob", {"pattern": "*/../../*"}), (False, "Glob", {"pattern": "x", "path": "/etc"}),
                 (False, "Grep", {"pattern": "x", "path": "/etc"}), (False, "NotebookEdit", {"notebook_path": "/tmp/n.ipynb"}),
                 (False, "Bash", {"command": "ls"}), (False, "WebFetch", {"url": "https://example.com"}), (False, "mcp__other__search", {}), (False, "mcp__flow__flow_other", {})]
        got = json.loads(self.say(chat, json.dumps([[t, g] for _, t, g in cases])))
        self.assertEqual([(("allow" if ok else "deny"), t, g) for ok, t, g in cases], [(a, t, g) for a, (_, t, g) in zip(got, cases)])

    def test_several_turns_and_options(self):
        chat = self.chat("flow")
        self.call("session/set_config_option", sessionId=chat, configId="model", value="opus")
        self.call("session/set_config_option", sessionId=chat, configId="effort", value="low")
        with self.assertRaisesRegex(af.AgentError, "effort must be one of"):
            self.call("session/set_config_option", sessionId=chat, configId="effort", value="huge")
        seen = json.loads(self.say(chat, "see"))
        self.assertEqual(json.loads(self.say(chat, "see"))["argv"], seen["argv"])  # the second turn goes to the same program
        self.assertEqual([x for x in self.lines if "Claude Code" in x], ["tool: (Claude Code 0, opus, flow connected)"])
        for a, b in (("--model", "opus"), ("--effort", "low"), ("--session-id", chat), ("--permission-mode", "dontAsk")):
            self.assertEqual(seen["argv"][seen["argv"].index(a) + 1], b)
        self.assertNotIn("Bash", seen["argv"][seen["argv"].index("--tools") + 1])
        self.assertEqual(seen["env"], ["CLAUDE_CODE_DISABLE_AUTO_MEMORY", "CLAUDE_CONFIG_DIR"])  # no key, no marks of another session
        self.assertEqual(seen["servers"], {"flow": {"command": "x", "args": ["1"], "env": {"A": "b"}}})

    def test_an_old_session_goes_on(self):
        old = "00000000-0000-4000-8000-000000000001"
        self.call("initialize", protocolVersion=1)
        with self.assertRaisesRegex(af.AgentError, "has no session"):  # said at once, so a new one can start
            self.call("session/resume", sessionId=old, cwd=str(self.project), mcpServers=[])
        with self.assertRaises(af.AgentError):
            self.call("session/resume", sessionId="../" + old, cwd=str(self.project), mcpServers=[])
        kept = self.project / "kept" / "projects" / "p" / (old + ".jsonl")
        kept.parent.mkdir(parents=True)
        kept.touch()
        self.call("session/resume", sessionId=old, cwd=str(self.project), mcpServers=[])
        argv = json.loads(self.say(old, "see"))["argv"]
        self.assertEqual(argv[argv.index("--resume") + 1], old)
        self.assertNotIn("--session-id", argv)

    def test_troubles_have_their_reason(self):
        chat = self.chat("flow")
        for words, reason in (("limit", "hit your session limit"), ("sign in", "authentication required"), ("die", "exit code 3. out of luck")):
            with self.assertRaisesRegex(af.AgentError, reason):
                self.say(chat, words)

    def test_tool_server_that_does_not_start(self):
        with self.assertRaisesRegex(af.AgentError, "could not start these tool servers: broken"):
            self.say(self.chat("flow", "broken"), "[]")

    def test_the_hook_says_no_without_a_controller(self):
        import subprocess
        p = subprocess.run([sys.executable, "-B", claude_acp.__file__, "--ask", "nobody"], input="{}", capture_output=True, text=True, env=dict(os.environ, HOGHM_ASK="00"))
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")


class RightsTest(unittest.TestCase):
    def test_a_run_folder_outside_the_project(self):
        """Its reports can be read; only out/ can be written. The same for every agent that asks."""
        with tempfile.TemporaryDirectory() as d:
            project, run = Path(d).resolve() / "project", Path(d).resolve() / "run"
            may = ho.project_rights(str(project), run, lambda m: None)
            def ok(kind, path):
                return may({"toolCall": {"kind": kind, "title": "x", "locations": [{"path": str(path)}]}, "options": [{"optionId": "y", "kind": "allow_once"}, {"optionId": "n", "kind": "reject_once"}]})["optionId"] == "y"
            got = [(k, p, ok(k, Path(d).resolve() / p)) for k in ("read", "edit") for p in ("project/a.py", "run/logs/check-1.out.txt", "run/out/a.md", "run/events.jsonl", "other/a.py")]
        self.assertEqual([x[2] for x in got], [True, True, True, True, False, True, False, True, False, False], got)


class PlanTest(unittest.TestCase):
    def test_short_plan(self):
        import hoghm_make as make
        short = {"name": "x", "title": "X", "agents": {"o": {"agent": "claude", "model": "opus", "effort": "low"}}, "steps": [{"step": "a", "title": "A", "task": "Do it."}]}
        self.assertEqual(make.validate(short), [])
        self.assertEqual(make.build(short)[0]["policies"]["agents"]["o"]["where"], "direct")
        short["agents"]["o"]["where"] = "air"
        self.assertEqual(make.validate(short), ["Agent 'o': claude cannot work in Air."])


if __name__ == "__main__":
    unittest.main()
