"""A test agent that does what some real ones do: it ignores that its stdin was closed and has a child of its own.
It is fake_agent.py with a stdin that never ends. Only for tests. Usage: stubborn_agent.py [CHILD-SECONDS] [--late-exec]
--late-exec: first wait a moment, then replace this program by itself with another name (like a starter script that runs `exec`)."""
import io, os, runpy, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "app"
if "--late-exec" in sys.argv:  # the name of the process changes here: sh -> python
    sys.argv.remove("--late-exec")
    os.execv(sys.executable, [sys.executable, "-B", str(Path(__file__).resolve())] + sys.argv[1:])
seconds = sys.argv[1] if len(sys.argv) > 1 else "600"
r, w = os.pipe()


def pump():
    while True:
        b = os.read(0, 65536)
        if not b:
            return  # stdin ended: do not pass this on, keep w open
        os.write(w, b)


threading.Thread(target=pump, daemon=True).start()
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(%s)" % seconds])
sys.stdin = io.TextIOWrapper(os.fdopen(r, "rb"), encoding="utf-8")
sys.argv = [str(HERE / "fake_agent.py")]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
except BaseException:
    pass  # e.g. the pipe to the controller is gone
while True:  # and still it does not end
    time.sleep(1)
