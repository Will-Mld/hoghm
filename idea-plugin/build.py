"""Build the Hoghm IDEA plugin on Windows or Linux, without downloads or Gradle.
HOGHM_IDE = folder of an installed IDEA 2026.2 or newer. Its own JDK is used if it has javac, else HOGHM_JDK = folder of a JDK."""
import argparse
import ctypes
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
IDE = Path(os.environ.get("HOGHM_IDE") or "HOGHM_IDE is not set")
JDK = Path(os.environ["HOGHM_JDK"]) / "bin" if os.environ.get("HOGHM_JDK") else IDE / "jbr" / "bin"
PY = Path(sys.executable)
JAVAC, JAVA = (JDK / (x + ".exe" if WINDOWS else x) for x in ("javac", "java"))
JOB_HANDLE = None


def set_limits():
    """Put this build and every child in one 2-CPU, 2-GiB Windows job."""
    global JOB_HANDLE
    if not WINDOWS:
        return  # there the caller sets the limits
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    k.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    k.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]
    class Io(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]
    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", Io), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]
    current = k.GetCurrentProcess()
    process_mask, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
    if not k.GetProcessAffinityMask(current, ctypes.byref(process_mask), ctypes.byref(system_mask)):
        raise ctypes.WinError(ctypes.get_last_error())
    mask = process_mask.value
    selected = 0
    for _ in range(2):
        bit = mask & -mask
        selected |= bit
        mask &= ~bit
    if not selected or not k.SetProcessAffinityMask(current, selected):
        raise ctypes.WinError(ctypes.get_last_error())
    JOB_HANDLE = k.CreateJobObjectW(None, None)
    if not JOB_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = Extended()
    limits.BasicLimitInformation.LimitFlags = 0x200  # JOB_OBJECT_LIMIT_JOB_MEMORY
    limits.JobMemoryLimit = 2 * 1024 ** 3
    if not k.SetInformationJobObject(JOB_HANDLE, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not k.AssignProcessToJobObject(JOB_HANDLE, current):
        raise ctypes.WinError(ctypes.get_last_error())
    print("Resource limits: 2 CPUs (affinity), 2 GiB shared job memory", flush=True)


def execute(args, **kw):
    print("+", subprocess.list2cmdline([str(x) for x in args]), flush=True)
    with subprocess.Popen([str(x) for x in args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace",
                          creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0, **kw) as child:
        for line in child.stdout:
            print(line, end="", flush=True)
        code = child.wait()
        if code:
            raise subprocess.CalledProcessError(code, args)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("version", nargs="?", default="0.4.0")
    parser.add_argument("--app", type=Path)
    parser.add_argument("--python", type=Path)
    args = parser.parse_args()
    version = args.version
    for label, folder, required in (("app", args.app, "hoghm.py"), ("python", args.python, "python.exe")):
        if folder is not None and (not (folder / "BUILD").is_file() or not (folder / required).is_file()):
            raise ValueError(label + " folder needs BUILD and " + required)
    if args.app is None: print("No --app supplied; building without bundled Hoghm", flush=True)
    if not all(x.isdigit() for x in version.split(".")) or len(version.split(".")) != 3:
        raise ValueError("Version must be MAJOR.MINOR.PATCH")
    set_limits()
    gson = IDE / "lib" / "intellij.libraries.gson.jar"
    if not JAVAC.is_file() or not gson.is_file() or not PY.is_file():
        raise FileNotFoundError("IDEA JDK, Gson or Windows Python is missing")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    base = ROOT / "build"
    base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="part-a-", dir=base) as t:
        tmp = Path(t)
        classes, tests, temp = (tmp / x for x in ("classes", "tests", "temp"))
        for d in (classes, tests, temp): d.mkdir()
        own, fonts = IDE / "plugins/remote-dev-server/selfcontained", {}
        if not WINDOWS and own.is_dir():  # a server without fonts: the checks use the libraries and fonts that IDEA brings for this
            (tmp / "fonts.conf").write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig><dir>%s</dir><dir>%s</dir><cachedir>%s</cachedir></fontconfig>' % (IDE / "jbr/lib/fonts", own, temp))
            fonts.update(os.environ, FONTCONFIG_FILE=str(tmp / "fonts.conf"), LD_LIBRARY_PATH=str(own / "lib"))
        sources = sorted((ROOT / "src/main/java").rglob("*.java"))
        test_sources = sorted((ROOT / "src/test/java").rglob("*.java"))
        if not sources or not test_sources: raise RuntimeError("Missing sources or core checks")
        cp = os.pathsep.join(str(IDE / x) for x in ("lib/*", "lib/modules/*", "plugins/java/lib/*", "plugins/java/lib/modules/*"))
        execute([JAVAC, "-J-Xmx512m", "-J-XX:ActiveProcessorCount=2", "--release", "21",
                 "-Xlint:deprecation,removal", "-encoding", "UTF-8", "-cp", cp, "-d", classes, *sources])
        execute([JAVAC, "-J-Xmx512m", "-J-XX:ActiveProcessorCount=2", "--release", "21",
                 "-Xlint:deprecation,removal", "-encoding", "UTF-8", "-cp", str(classes)+os.pathsep+str(gson),
                 "-d", tests, *test_sources])
        execute([JAVA, "-Xmx256m", "-XX:ActiveProcessorCount=2", "-Djava.io.tmpdir="+str(temp),
                 "-Dhoghm.plugin="+str(ROOT), "-Dhoghm.python="+str(PY), "-cp",
                 str(classes)+os.pathsep+str(tests)+os.pathsep+str(gson), "dev.hoghm.idea.core.CoreChecks"])
        swing = [JAVA, "-Xmx256m", "-XX:ActiveProcessorCount=2", "--add-opens=java.desktop/javax.swing=ALL-UNNAMED", "--add-opens=java.desktop/javax.swing.plaf.basic=ALL-UNNAMED",
                 "-Djava.awt.headless=true", "-Dhoghm.plugin="+str(ROOT), "-cp", str(classes)+os.pathsep+str(tests)+os.pathsep+cp]  # IDEA's scroll panes reach into Swing
        for checks in ("TextAreaChecks", "PictureChecks", "ConsoleChecks", "OutsideChecks"):
            execute([*swing, "dev.hoghm.idea." + checks], env=fonts or None)
        manifest = (ROOT / "src/main/resources/META-INF/plugin.xml").read_text(encoding="utf-8-sig")
        manifest = manifest.replace("<version>0.1.0</version>", "<version>"+version+"</version>")
        jar = tmp / "hoghm-idea.jar"
        with zipfile.ZipFile(jar, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(classes.rglob("*")):
                if f.is_file(): z.write(f, f.relative_to(classes).as_posix())
            for f in sorted((ROOT / "src/main/resources").rglob("*")):
                if f.is_file():
                    name = f.relative_to(ROOT / "src/main/resources").as_posix()
                    if name == "META-INF/plugin.xml": z.writestr(name, manifest)
                    else: z.write(f, name)
        dist = ROOT / "dist"
        dist.mkdir(exist_ok=True)
        target = dist / ("hoghm-idea-"+version+".zip")
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(jar, "hoghm-idea/lib/hoghm-idea.jar")
            for name in ("LICENSE.md", "PRIVACY.md", "THIRD-PARTY-NOTICES.md"):
                if (ROOT.parent / name).is_file(): z.write(ROOT.parent / name, "hoghm-idea/" + name)
            for label, folder in (("app", args.app), ("python", args.python)):
                if folder is not None:
                    for f in sorted(folder.rglob("*")):
                        if f.is_symlink(): raise ValueError("Symlink in " + label + " bundle")
                        if f.is_file(): z.write(f, "hoghm-idea/" + label + "/" + f.relative_to(folder).as_posix())
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        target.with_suffix(target.suffix+".sha256").write_text(digest+"  "+target.name+"\n", encoding="utf-8")
        print("Built", target, "sha256", digest, flush=True)


if __name__ == "__main__":
    main()



