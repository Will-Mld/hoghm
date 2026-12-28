"""Runs a Hoghm controller that dies without any clean-up after N more events. Only for tests.
Usage: crash_controller.py RUN_DIR N whole|half      half = the last event is written only in part"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import hoghm  # noqa: E402

run_dir, left, how = sys.argv[1], int(sys.argv[2]), sys.argv[3]
real = hoghm.EventLog.add


def add(self, ev):
    global left
    left -= 1
    if left <= 0 and how == "half":
        line = (json.dumps(ev, ensure_ascii=False) + "\n").encode()
        with open(self.path, "ab") as f:
            f.write(line[:len(line) // 2])
        os._exit(9)
    real(self, ev)
    if left <= 0:
        os._exit(9)


hoghm.EventLog.add = add
status = hoghm.Controller(run_dir, wait=False).run()
print(status)
hoghm.af.leave(0)
