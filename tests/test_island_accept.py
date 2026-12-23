"""The Island example continues after Main accepts an answer at a loop limit."""
import json
import runpy
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_library import Lib, ho, work  # noqa: E402


class IslandAccept(Lib):
    def open_gates(self):
        return [question.get("gate", question) for question in ho.open_questions(*ho.load_run(self.rd))]

    def test_day_two_reaches_camp_after_accepting_scout_and_boat(self):
        workspace = work.open_it("island", self.project)
        project = Path(workspace["project"])
        self.rd = ho.new_run(workspace["plan"], project, test_agents=True, start_now=True)
        world = project / "world"
        day_two = world / "day-2"
        island = runpy.run_path(str(project / "island" / "lib.py"))
        puzzles = island["day"](island["seed_of"](project), 2)["steps"]
        scout = next(name for name, puzzle in puzzles.items() if len(puzzle.get("rules", [])) == 4)
        gate = "hoghm-loop-check-" + scout.rsplit("-", 1)[1]
        prompt = ho.Controller.prompt

        def scripted_prompt(controller, name, attempt, old=None):
            if name not in (scout, "boat") or (world / "current").read_text().strip() != "2":
                return prompt(controller, name, attempt, old)
            puzzle = puzzles[name]
            if name == scout:
                ledger = day_two / (name + ".ledger")
                given = len(json.loads(ledger.read_text(encoding="utf-8"))) if ledger.exists() else 0
                answer = puzzle["base"] + sum(rule["delta"] for rule in puzzle["rules"][:given])
            else:
                # Keep giving a wrong numeric answer so the boat also reaches its limit.
                answer = puzzle["base"] + attempt
            return "FAKE: json " + json.dumps({"write": str(self.rd / "out" / (name + ".md")),
                                               "text": "ANSWER: %d\n" % answer}) + "\n"

        with mock.patch.object(ho.Controller, "prompt", scripted_prompt):
            self.assertEqual(self.go(), "WAITING_FOR_MAIN")
            self.assertEqual(self.open_gates(), [gate])
            scout_rows = json.loads((day_two / (scout + ".ledger")).read_text(encoding="utf-8"))
            self.assertEqual([row["verdict"] for row in scout_rows], ["refused"] * 4)
            self.assertFalse((day_two / (scout + ".accepted")).exists())
            self.answer(gate, action="RESUME", words="Accept the scout's answer.")

            self.assertEqual(self.go(), "WAITING_FOR_MAIN", self.states())
            boat_gate = "hoghm-loop-boat-check"
            self.assertEqual(self.open_gates(), [boat_gate])
            boat_rows = json.loads((day_two / "boat.ledger").read_text(encoding="utf-8"))
            self.assertEqual([row["verdict"] for row in boat_rows], ["wrong"] * 4)
            self.assertFalse((day_two / "boat.accepted").exists())
            self.answer(boat_gate, action="RESUME", words="Accept the boat's answer.", messageId="msg-2")

            self.assertEqual(self.go(), "DONE", self.states())

        total = scout_rows[-1]["answer"] + sum(puzzle["final"] for name, puzzle in puzzles.items()
                                               if name.startswith("scout-") and name != scout)
        self.assertEqual((day_two / "compass.txt").read_text(), "south\nsum %d\n" % total)
        camp = json.loads((day_two / "camp.json").read_text(encoding="utf-8"))
        self.assertEqual(set(camp["ran"]), {"boat", "dive", "shelter"})
        self.assertEqual(camp["ran"]["boat"], boat_rows[-1]["answer"])


del Lib
