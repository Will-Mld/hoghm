package dev.hoghm.idea;

import com.intellij.openapi.application.ModalityState;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.debugger.ui.breakpoints.JavaLineBreakpointType;
import com.intellij.execution.*;
import com.intellij.execution.executors.DefaultDebugExecutor;
import com.intellij.execution.remote.*;
import com.intellij.openapi.application.WriteAction;
import com.intellij.openapi.fileEditor.FileDocumentManager;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.vfs.VirtualFile;
import com.intellij.xdebugger.*;
import java.nio.file.Path;
import java.time.Duration;

/** Hoghm runs the tests until a Java program uses the class; this program waits then, and IDEA's debugger connects to it. */
final class JavaStopper implements Stopper {
    private final Project project;

    JavaStopper(Project project) { this.project=project; }

    @Override public void stop(Path run,String step,String place,VirtualFile file,int line) {
        HoghmService service=HoghmService.get(project);
        FileDocumentManager.getInstance().saveAllDocuments();
        service.command(c->c.placeDebug(run,step,place),"",Duration.ofMinutes(10),(failure,said)->{
            if(failure!=null) { service.showError(failure); return; }
            ApplicationManager.getApplication().invokeLater(()->{
                try { if(!project.isDisposed()) connect(said.trim(),file,line); }
                catch(RuntimeException e) { service.showError("The debugger can't start: "+e.getMessage()); }
            },ModalityState.nonModal());
        });
    }

    private void connect(String port,VirtualFile file,int line) {
        breakpoint(file,line-1);
        var settings=RunManager.getInstance(project).createConfiguration("Hoghm: "+file.getName()+":"+line,RemoteConfigurationType.getInstance());
        RemoteConfiguration c=(RemoteConfiguration)settings.getConfiguration();
        c.USE_SOCKET_TRANSPORT=true;
        c.SERVER_MODE=false;
        c.HOST="127.0.0.1";
        c.PORT=port;
        ProgramRunnerUtil.executeConfiguration(settings,DefaultDebugExecutor.getDebugExecutorInstance());
    }

    /** It goes away by itself when the program has stopped there. */
    private void breakpoint(VirtualFile file,int line) {
        JavaLineBreakpointType type=XDebuggerUtil.getInstance().findBreakpointType(JavaLineBreakpointType.class);
        var all=XDebuggerManager.getInstance(project).getBreakpointManager();
        if(all.findBreakpointsAtLine(type,file,line).isEmpty())
            WriteAction.run(()->all.addLineBreakpoint(type,file.getUrl(),line,type.createBreakpointProperties(file,line)).setTemporary(true));
    }
}
