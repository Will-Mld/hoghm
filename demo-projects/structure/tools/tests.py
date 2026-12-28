"""Compiles the project and runs its tests. Usage: tests.py [TestClass ...]; without names all of them."""
import subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
import jdk

ROOT = Path(__file__).resolve().parents[1]


def run(names=()):
    files = sorted(str(f) for top in ("modules", "tests") for f in (ROOT / top).rglob("*.java"))
    names = list(names) or sorted("parcels." + f.stem for f in (ROOT / "tests").rglob("*Test.java"))
    with tempfile.TemporaryDirectory(prefix="parcels-") as d:
        c = subprocess.run([jdk.java("javac"), *("-J" + x for x in jdk.SMALL), "-encoding", "UTF-8", "-proc:none", "-d", d, *files], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if c.returncode:
            return 1, "It doesn't compile:\n" + (c.stdout + c.stderr).replace(str(ROOT), "")
        t = subprocess.run([jdk.java(), *jdk.SMALL, "-cp", d, "parcels.Check", *names], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return t.returncode, (t.stdout + t.stderr).strip()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    code, text = run(sys.argv[1:])
    print(text)
    sys.exit(code)
