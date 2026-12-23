"""A controller whose test agents are stubborn_agent.py. Only for tests. Usage: stubborn_controller.py run|resume ARGS... (the arguments of hoghm.py)
Environment: STUB_DIE=process-started: the controller ends without a trace just BEFORE this event is written;
STUB_SH=1: the agent is started through a shell that runs `exec` a moment later (the program name changes)."""
import os, sys
from pathlib import Path
AF = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(AF))
import hoghm, hoghm_bus
orig = hoghm_bus.agent_command
def cmd(kind):
    if kind in hoghm_bus.TEST:
        st = str(AF.parent / "tests/stubborn_agent.py")
        if os.environ.get("STUB_SH"):
            return ["sh", "-c", 'sleep 0.3; exec "$0" -B "$1" --late-exec', sys.executable, st]
        return [sys.executable, "-B", st]
    return orig(kind)
hoghm_bus.agent_command = cmd
die = os.environ.get("STUB_DIE")
if die:
    real = hoghm.Controller.emit
    def emit(self, kind, **kw):
        if kind == die: os._exit(9)
        return real(self, kind, **kw)
    hoghm.Controller.emit = emit
sys.argv = ["hoghm"] + sys.argv[1:]
hoghm.main()
