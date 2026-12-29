package dev.hoghm.idea;

import com.intellij.openapi.vfs.VirtualFile;
import java.nio.file.Path;

/** Runs the tests of a check in IDEA's debugger and stops at a line. There is one only where the debugger for this language is there. */
interface Stopper {
    void stop(Path run,String step,String place,VirtualFile file,int line);
}
