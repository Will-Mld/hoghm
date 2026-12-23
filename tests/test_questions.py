"""What stands beside a question to the user: who asks, why, what it is about, what each answer does, and a list that can be ticked.
    python3 -B -m unittest tests.test_questions"""
import json, os, unittest

import agent_flow as af
import hoghm as ho
import hoghm_air as air
import hoghm_bus as bus
import hoghm_context as context
import hoghm_make as maker
from tests.test_hoghm import Base, Build, diamond
from tests.test_steer import loop, says
from tests.test_talk import Talk, send

LIST = "# Findings\n\n1. **shop.py** takes the percent off as money.\n   Fix: divide by 100.\n2. All carts share one list.\n3. An empty cart crashes.\n"


class Ask(Base):
    def item(self):
        return af.read_json(self.rd / "view.json")["forMain"][0]

    def texts(self, item=None):
        return {e["answer"]: e["text"] for e in (item or self.item())["effects"]}

    def answer(self, words, action="RESUME", gate="ask"):
        return self.cli("answer", self.rd, gate, "--action", action, "--words", words, "--message-id", "m", "--round", self.item().get("round", 1))

    def picking(self, prompt="Which ones?", text=LIST, **asks):
        b = Build().agent("look", [], 'json "{{out:look}}" {"text": %s}' % json.dumps(text), write=False).gate("ask", ["look"], "fix").agent("fix", ["ask"])
        b.sd["gates"][0]["questions"][0]["prompt"] = prompt
        if asks:
            b.sd["policies"]["asks"] = {"ask": asks}
        self.new(b)
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")


class Gates(Ask):
    def test_a_gate(self):
        b = diamond()
        b.sd["policies"]["asks"] = {"ask": {"why": "Two people have read the code, and they don't agree."}}
        self.new(b)
        self.go()
        x = self.item()
        self.assertEqual((x["asker"], x["why"]), ({"title": "Title ask", "place": "step 4 of 6"}, "Two people have read the code, and they don't agree."))
        self.assertEqual(self.texts(), {"RESUME": "'Title fix' starts.", "REWORK": "'Title merge' works again with your words, and then everything after it.", "STOP": "The run ends for good. What is done stays, nothing more starts."})
        self.assertEqual([(f["title"], f["text"].strip(), f["path"], f["more"]) for f in x["background"]], [("Title merge", "result of merge", str(self.rd / "out" / "merge.txt"), False)])
        self.assertNotIn("items", x["questions"][0])
        out = self.cli("where", self.rd).stdout
        for words in ("Asked in: 'Title ask', step 4 of 6.", "Why: Two people", "- RESUME: 'Title fix' starts.", str(self.rd / "out" / "merge.txt")):
            self.assertIn(words, out)

    def test_choices_say_what_starts_and_what_is_left_out(self):
        b = Build().agent("a").gate("ask", ["a"], "big", "choice", choices=["big", "small", "none"]).agent("big", ["ask"], condition="ask is big").agent("small", ["ask"], condition="ask is small").node("j", "fan-in", ["big", "small"]).agent("last", ["j"])
        self.new(b)
        self.go()
        t = self.texts()
        self.assertEqual((t["big"], t["small"]), ("'Title big' starts. Left out: 'Title small'.", "'Title small' starts. Left out: 'Title big'."))
        self.assertIn("Left out: 'Title big' and 'Title small'", t["none"])

    def test_the_last_decision(self):
        self.new(Build().agent("a").gate("ask", ["a"], "end").node("end", "terminal", ["ask"]))
        self.go()
        self.assertEqual(self.texts()["RESUME"], "The run is done then.")

    def test_a_loop_that_has_asked_often_enough(self):
        b = Build().agent("work").agent("judge", ["work"], 'lines "{{out:judge}}" REWORK | The date is wrong.', write=False)
        self.new(says(loop(b, "again", ["judge"], ["work"], "judge is PASS", 2).agent("after", ["again"]), judge=["PASS", "REWORK"]))
        self.assertEqual(self.go(), "WAITING_FOR_MAIN")
        x = self.item()
        self.assertEqual(x["asker"]["title"], "Title judge")
        self.assertRegex(x["asker"]["place"], r"^step \d of \d$")
        self.assertEqual(x["why"], "'Title judge' says REWORK, after 2 more rounds. More rounds need your word.")
        self.assertIn("The date is wrong.", x["background"][0]["text"])
        t = self.texts()
        self.assertIn("At most 2 more times, then you are asked again.", t["REWORK"])
        self.assertTrue(t["RESUME"].startswith("The work is accepted as it is. "), t)

    def test_a_failed_step(self):
        self.new(Build().agent("a").check("test", ["a"], "print('three tests are red'); raise SystemExit(1)"))
        self.go()
        x = self.item()
        self.assertEqual((x["asker"], list(self.texts())), ({"title": "Title test", "place": "step 2 of 2"}, ["RETRY", "AGAIN", "STOP"]))
        self.assertIn("three tests are red", x["background"][0]["text"])
        self.assertIn("'Title a' works again", self.texts()["AGAIN"])

    def test_long_and_strange_files(self):
        f = self.d / "x.md"
        f.write_text("# Title\n" + "word " * 2000, encoding="utf-8")
        x = context.content(f, "t")
        self.assertEqual((x["text"][:8], len(x["text"]), x["more"]), ("# Title\n", 4000, True))
        self.assertTrue(context.content(f, "t", end=True)["text"].endswith("word "))
        f.write_bytes(b"# Title\r\nwords\r\n")  # written on Windows
        self.assertEqual(context.content(f, "t")["text"], "# Title\nwords\n")
        f.write_bytes(b"\0\1\2")
        self.assertEqual(context.content(f, "t")["text"], "(This is no text file.)")
        f.write_text("€" * 6000, encoding="utf-8")  # cut in the middle of a letter
        self.assertEqual(context.content(f, "t")["text"], "€" * 4000)


class Lists(Ask):
    def test_a_list_can_be_ticked(self):
        if os.name != "nt":
            self.rd = self.d / "a\\run"  # a path with a backslash, as on Windows: it isn't JSON as it is
        self.picking()
        q = self.item()["questions"][0]
        self.assertEqual(q["items"], [{"id": "1", "text": "**shop.py** takes the percent off as money.\n   Fix: divide by 100."}, {"id": "2", "text": "All carts share one list."}, {"id": "3", "text": "An empty cart crashes."}])
        self.assertEqual(self.answer("1, 3").returncode, 0)
        self.assertEqual(self.go(), "DONE")
        prompt = (self.rd / "logs" / "fix-1.prompt.md").read_text(encoding="utf-8")
        self.assertIn("Main's answer: 1, 3\nThat means only these points of the list 'Title look':\n> 1. **shop.py** takes the percent off as money.\n>    Fix: divide by 100.\n> 3. An empty cart crashes.", prompt)
        self.assertNotIn("carts share", prompt)

    def test_all_none_and_own_words(self):
        for words, there, missing in (("all", "all points of the list", "That means nothing"), ("none", "That means nothing from the list 'Title look'", "> 1."), ("2: but ask first", "2: but ask first\nThat means only this point of the list 'Title look':\n> 2. All carts share one list.", "> 1."),
                                      ("3 and 1", "> 1. **shop.py**", "> 2."), ("only the first one", "Main's answer: only the first one\n", "That means")):
            with self.subTest(words):
                self.rd = self.d / words.replace(" ", "-").replace(":", "")
                self.picking()
                self.assertEqual(self.answer(words).returncode, 0)
                self.go()
                prompt = (self.rd / "logs" / "fix-1.prompt.md").read_text(encoding="utf-8")
                self.assertIn(there, prompt)
                self.assertNotIn(missing, prompt)

    def test_a_number_that_is_not_there(self):
        self.picking("What next?", pick="look")
        r = self.answer("2, 7")
        self.assertEqual((r.returncode, r.stderr.strip()), (2, "Refused: there is no number 7 in the list 'Title look', it goes from 1 to 3."))

    def test_only_when_it_is_clear(self):
        self.picking("Publish it now?")
        self.assertNotIn("items", self.item()["questions"][0])
        self.rd = self.d / "two lists"
        self.picking(text="1. a\n2. b\n\nThen:\n\n1. c\n2. d")
        self.assertNotIn("items", self.item()["questions"][0])
        self.rd = self.d / "pick"
        self.picking("What next?", pick="look")
        self.assertEqual(len(self.item()["questions"][0]["items"]), 3)

    def test_kinds_of_lists(self):
        for text, want in (("1) a\n2) b", {1: "a", 2: "b"}), ("**1.** a\n**2.** b", {1: "a", 2: "b"}), ("- 1. a\n- 2. b", {1: "a", 2: "b"}), ("x\n\n## 1. One\n\nwhy\n\n- more\n\n## 2. Two\n\n## Summary\n\nbye", {1: "One\n\nwhy\n\n- more", 2: "Two"}),
                           ("1. a\n```\n2. code\n```\n2. b\n\nThe end.", {1: "a\n```\n2. code\n```", 2: "b"}), ("2. a\n3. b", {}), ("1. a\n3. b", {}), ("no list", {}), ("", {}), ("1. a", {1: "a"})):
            self.assertEqual(context.findings(text), want, text)


class Agents(Talk):
    def item(self):
        return af.read_json(self.rd / "view.json")["forMain"][0]

    def test_a_question_needs_a_reason(self):
        ask = send("QUESTION", "Which colour?", "main", blocking=True)
        self.new(self.two([ask, "refused :: " + send("QUESTION", "Which colour?", "main", blocking=True, why="The plan names two.", answers=[{"answer": "Blue", "then": "I paint the door."}, {"answer": "Red", "then": "I stop here."}]), "later write {{out:a}} x"], [], write=False))
        self.go()
        self.assertIn("flow_send ERROR: Not sent yet. The user sees only your question", self.said("a"))
        self.assertEqual(len(self.msgs(type="QUESTION")), 1)
        x = self.item()
        self.assertEqual((x["asker"], x["why"]), ({"title": "Title a", "place": "step 1 of 2"}, "The plan names two."))
        self.assertEqual(x["effects"], [{"answer": "Blue", "text": "I paint the door."}, {"answer": "Red", "text": "I stop here."}])
        self.assertEqual(x["choices"], [{"label": "Blue", "words": "Blue"}, {"label": "Red", "words": "Red"}])
        self.assertEqual(self.cli("reply", self.rd, x["question"], "--words", "Blue", "--message-id", "m").returncode, 0)

    def test_the_second_time_it_goes_through(self):
        ask = send("QUESTION", "Which colour?", "main")
        self.new(self.two([ask, ask, send("QUESTION", "And which size?", "main"), "sleep 1"], []))
        self.go()
        self.assertEqual(self.said("a").count("Not sent yet"), 2)  # each question once
        self.assertEqual([m["text"] for m in self.msgs(type="QUESTION")], ["Which colour?"])

    def test_the_agent_is_told_and_others_hear_the_reason(self):
        self.new(self.two([send("QUESTION", "Which colour?", "b", blocking=True, why="You have the paint."), "later write {{out:a}} x"], ["sleep 1", send("ANSWER", "blue", replyTo="{id}"), "later " + send("ANSWER", "blue", replyTo="{id}")], write=False))
        self.go()
        self.assertIn("A question to 'main' needs 'why'", (self.rd / "logs" / "a-1.prompt.md").read_text(encoding="utf-8"))
        self.assertIn("> Why: You have the paint.", self.said("b"))

    def test_wrong_reasons(self):
        self.new(self.two([send("QUESTION", "x?", "main", why=3), send("QUESTION", "x?", "main", why="y", answers=[{"answer": "a"}]), "sleep 1"], []))
        self.go()
        self.assertEqual(self.said("a").count("ERROR: 'why' must be a text"), 2)


class Texts(unittest.TestCase):
    def test_air(self):
        self.assertEqual(air.parse_agent("QUESTION: Which colour?\nThere are two.\nWHY: The plan names both.\nI have looked twice.\nIF blue: I paint the door.\nIF red, or pink: I stop."),
                         ("flow_send", {"type": "QUESTION", "to": "main", "blocking": True, "text": "Which colour?\nThere are two.", "why": "The plan names both.\nI have looked twice.",
                                        "answers": [{"answer": "blue", "then": "I paint the door."}, {"answer": "red, or pink", "then": "I stop."}]}))
        self.assertEqual(air.parse_agent("QUESTION to b: Why: is it so? If not: say it."), ("flow_send", {"type": "QUESTION", "to": "b", "blocking": True, "text": "Why: is it so? If not: say it."}))

    def test_the_tool_knows_the_fields(self):
        import flow_tools
        fields = next(t for t in flow_tools.TOOLS if t["name"] == "flow_send")["inputSchema"]["properties"]
        self.assertEqual((fields["why"]["type"], fields["answers"]["items"]["required"]), ("string", ["answer", "then"]))

    def test_an_old_question_without_a_reason(self):
        self.assertEqual(bus.with_why({"text": "x?"}), "x?")


class Plans(Ask):
    def make(self, **ask):
        f = self.d / "plan" / "short.json"
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps({"name": "p", "title": "P", "agents": {"w": {"agent": "codex", "where": "direct"}}, "steps": [{"step": "look", "title": "Look", "task": "Look."}, {"step": "choose", "title": "You choose", "after": ["look"], "ask": "What next?", **ask},
                                                                                                                         {"step": "fix", "title": "Fix", "after": ["choose"], "task": "Fix."}]}), encoding="utf-8")
        return json.loads(maker.make(f, ho.check_plan)[0].read_text(encoding="utf-8"))

    def test_why_and_pick(self):
        self.assertEqual(self.make(why="Each costs an hour.", pick="look")["policies"]["asks"], {"choose": {"why": "Each costs an hour.", "pick": "look"}})
        self.assertNotIn("asks", self.make()["policies"])
        for ask, words in (({"pick": "fix"}, "'pick' must be an earlier task"), ({"pick": "look", "choices": ["a", "b"]}, "not both"), ({"why": " "}, "'why' must be")):
            with self.assertRaisesRegex(maker.BadPlan, words):
                self.make(**ask)

    def test_a_wrong_plan_is_refused(self):
        for asks in ([], {"no": {"why": "x"}}, {"ask": {"what": "x"}}, {"ask": {"why": ""}}, {"ask": {"pick": "fix"}}, {"ask": {"pick": "no"}}):
            b = diamond()
            b.sd["policies"]["asks"] = asks
            errors = ho.check_plan(b.sd, self.save(b).parent)[0]
            self.assertEqual(bool([e for e in errors if "policies.asks" in e]), asks != [], (asks, errors))


if __name__ == "__main__":
    unittest.main()
