"""Finds a Java with its compiler: JAVA_HOME, the search path, or the one inside a JetBrains IDE."""
import glob, os, shutil, sys
from pathlib import Path

EXE = ".exe" if os.name == "nt" else ""


def places():
    yield os.environ.get("JAVA_HOME")
    on_path = shutil.which("javac")
    yield on_path and Path(os.path.realpath(on_path)).parents[1]
    for p in (r"C:\Program Files\JetBrains\*\jbr", os.path.expandvars(r"%LOCALAPPDATA%\Programs\*\jbr"), "/Applications/*.app/Contents/jbr/Contents/Home", "/opt/*/jbr"):
        yield from sorted(glob.glob(p), key=lambda x: ("IDEA" in x, x), reverse=True)  # IDEA's own first


def home():
    for p in places():
        if p and (Path(p) / "bin" / ("javac" + EXE)).is_file() and (Path(p) / "bin" / ("java" + EXE)).is_file():
            return Path(p)
    sys.exit("This demo needs a Java compiler, and none was found. Install a JDK, or set JAVA_HOME.")


SMALL = ["-Xmx96m", "-XX:+UseSerialGC", "-XX:TieredStopAtLevel=1", "-XX:ReservedCodeCacheSize=24m", "-XX:CompressedClassSpaceSize=32m"]  # these programs are tiny


def java(name="java"):
    return str(home() / "bin" / (name + EXE))
