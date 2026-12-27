package dev.hoghm.idea.core;

import java.nio.file.*;
import java.time.Duration;
import java.util.*;

/** On Linux and macOS Hoghm works with the Python of the computer. On Windows the plugin brings its own. */
public final class SystemPython {
    private SystemPython() {}
    public static final String MISSING="Hoghm needs Python 3.10 or newer, and there is none on this computer. Install Python (on macOS from python.org or with \"brew install python\", "
        +"on Linux with your package manager), then open Hoghm again. If you have one in another place, name it in Settings | Tools | Hoghm.";
    private static final List<String> NAMES=List.of("python3","python3.14","python3.13","python3.12","python3.11","python3.10","python");
    /** The programs that may be a Python, the most likely first. mac: /usr/bin/python3 is only a stand-in there. It is too old, and without Apple's developer tools it opens a window that offers them. */
    public static List<Path> places(String path,String home,boolean mac) {
        List<String> folders=new ArrayList<>();
        for(String x:Objects.toString(path,"").split(":")) if(x.startsWith("/")) folders.add(x);
        folders.addAll(List.of("/opt/homebrew/bin","/usr/local/bin","/Library/Frameworks/Python.framework/Versions/Current/bin",home+"/.local/bin","/usr/bin"));
        Set<Path> out=new LinkedHashSet<>();
        for(String folder:folders) for(String name:NAMES) {
            Path p=Path.of(folder,name).normalize();
            if(!(mac && p.startsWith("/usr/bin"))) out.add(p);
        }
        return List.copyOf(out);
    }
    /** The first one that starts and is new enough, or null. Off the UI thread. */
    public static Path find(List<Path> places) throws InterruptedException {
        for(Path p:places) if(Files.isRegularFile(p) && Files.isExecutable(p) && good(p.toString())) return p;
        return null;
    }
    public static boolean good(String python) throws InterruptedException {
        try {
            Runner.Result r=Runner.shortCommand(List.of(python,"-I","-c","import sys, ssl, ctypes; print(sys.version_info >= (3, 10))"),Path.of(System.getProperty("java.io.tmpdir")),null,Duration.ofSeconds(20));
            return r.problem()==null && r.stdout().strip().equals("True");
        } catch(java.io.IOException ex) { return false; }
    }
}
