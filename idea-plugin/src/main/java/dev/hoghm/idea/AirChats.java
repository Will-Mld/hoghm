package dev.hoghm.idea;

import com.intellij.openapi.actionSystem.ActionManager;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.diagnostic.Logger;
import com.intellij.openapi.project.Project;
import java.lang.reflect.*;
import java.util.concurrent.atomic.AtomicBoolean;

/** The Air implementation is optional and is never linked at compile time. */
final class AirChats {
    interface Door { String open(Project project,String agent,String session); }
    static Door door=AirChats::openReflectively;
    private static final AtomicBoolean logged=new AtomicBoolean();
    private AirChats() {}

    /** Air's command air-ide in the Air of this IDEA, or null: PLUGIN/lib/air-plugin.jar and beside it the programs. */
    static java.nio.file.Path program() {
        try {
            var action=ActionManager.getInstance().getAction("AgentThreads.OpenThreadByRef");
            java.nio.file.Path jar=action==null?null:com.intellij.openapi.application.PathManager.getJarForClass(action.getClass());
            for(java.nio.file.Path p=jar==null?null:jar.getParent();p!=null;p=p.getParent()) {
                java.nio.file.Path exe=p.resolve("air-session").resolve("windows-x86_64").resolve("air-ide.exe");
                if(java.nio.file.Files.isRegularFile(exe)) return exe;
            }
        } catch(RuntimeException | LinkageError ex) { Logger.getInstance(AirChats.class).warn("Air's program was not found: "+ex.getClass().getName()); }
        return null;
    }

    private static String openReflectively(Project project,String agent,String session) {
        try {
            var action=ActionManager.getInstance().getAction("AgentThreads.OpenThreadByRef");if(action==null)throw new ClassNotFoundException("Air action");
            ClassLoader loader=action.getClass().getClassLoader();
            Class<?> nav=Class.forName("com.intellij.air.thread.view.AgentSessionLinkNavigationService",true,loader);
            Class<?> target=Class.forName("com.intellij.air.thread.view.AgentSessionLinkTarget",true,loader);
            Class<?> sid=Class.forName("com.intellij.air.shared.core.identity.AgentSessionId",true,loader);
            Object service=ApplicationManager.getApplication().getService(nav);if(service==null)throw new IllegalStateException("Air service");
            Object id=sid.getDeclaredConstructor(String.class).newInstance(session);Constructor<?> constructor=null;
            for(Constructor<?> c:target.getDeclaredConstructors())if(c.getParameterCount()==3 && c.getParameterTypes()[0]==String.class && c.getParameterTypes()[1]==sid){constructor=c;break;}
            if(constructor==null)throw new NoSuchMethodException("Air target");constructor.setAccessible(true);Object t=constructor.newInstance(agent,id,null);
            Object result=nav.getMethod("openSession",target,Project.class).invoke(service,t,project);
            if(result!=null && "Opened".equals(result.toString()))return null;
            if(result!=null && result.getClass().getName().endsWith("AgentSessionOpenResult$Failed"))return String.valueOf(result.getClass().getMethod("getMessage").invoke(result));
            return result==null?"Air returned no result":result.toString();
        } catch(ReflectiveOperationException | RuntimeException | LinkageError ex) {
            if(logged.compareAndSet(false,true))Logger.getInstance(AirChats.class).warn("Air chat service: "+ex.getClass().getName());
            return "Air has no such service";
        }
    }
}
