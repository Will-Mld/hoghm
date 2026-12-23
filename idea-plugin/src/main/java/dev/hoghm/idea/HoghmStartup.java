package dev.hoghm.idea;

import com.google.gson.JsonObject;
import com.intellij.ide.util.PropertiesComponent;
import com.intellij.notification.NotificationGroupManager;
import com.intellij.notification.NotificationType;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.diagnostic.Logger;
import com.intellij.openapi.project.DumbAware;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.startup.StartupActivity;
import com.intellij.openapi.wm.ToolWindowManager;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

/** Prepare the shared home even when the tool window is never opened. */
public final class HoghmStartup implements StartupActivity, DumbAware {
    @Override public void runActivity(Project project) {
        OutsideService.get().opened(project);
        ApplicationManager.getApplication().executeOnPooledThread(()->{
            try {
                HoghmSettings.commands(HoghmSettings.get().getState());
                noteAir();
                welcome(project);
            }
            catch(Exception ex){Logger.getInstance(HoghmStartup.class).warn("Hoghm home startup failed",ex);}
        });
    }

    /** Air's command air-ide lies in the plugin Air: the one of the user, or the one that comes with IDEA. Hoghm's program can't see which one this IDEA uses, so it is written down in its home. */
    private static void noteAir() {
        Path exe=AirChats.program();
        if(exe==null) return;
        try {
            Path home=HoghmSettings.home(HoghmSettings.get().getState()), note=home.resolve("air-ide.json");
            JsonObject o=new JsonObject();
            o.addProperty("path",exe.toString());
            if(Files.isDirectory(home) && (!Files.isRegularFile(note) || !Files.readString(note).equals(o.toString()))) Files.writeString(note,o.toString());
        } catch(IOException | RuntimeException ex) { Logger.getInstance(HoghmStartup.class).warn("Air's place could not be noted",ex); }
    }

    /** Once after the installation: a small button at the edge of the window is easily overlooked. */
    private static void welcome(Project project) {
        PropertiesComponent kept=PropertiesComponent.getInstance();
        if(kept.getBoolean("hoghm.welcomed") || "off".equals(System.getProperty("hoghm.welcome"))) return;
        ApplicationManager.getApplication().invokeLater(()->{
            if(project.isDisposed() || kept.getBoolean("hoghm.welcomed")) return;
            kept.setValue("hoghm.welcomed",true);
            NotificationGroupManager.getInstance().getNotificationGroup("Hoghm")
                .createNotification("Hoghm is ready","Say what you want to get done, and several AI agents work on it together. Hoghm has its button at the edge of this window.",NotificationType.INFORMATION)
                .addAction(OutsideNotices.button("Open Hoghm",()->{
                    var window=ToolWindowManager.getInstance(project).getToolWindow("Hoghm");
                    if(window!=null) window.activate(null);
                })).notify(project);
        });
    }
}
