package dev.hoghm.idea;

import com.intellij.notification.Notifications;
import com.intellij.openapi.Disposable;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.diagnostic.Logger;
import com.intellij.openapi.project.Project;
import java.io.IOException;
import java.nio.file.Path;
import java.util.Collections;
import java.util.Set;
import java.util.WeakHashMap;

/** Opens and closes the outside door (OUTSIDE.md): off unless the settings or -Dhoghm.outside=on say so. One per IDEA; it closes with it. */
public final class OutsideService implements Disposable {
    private static final Logger LOG=Logger.getInstance(OutsideService.class);
    private final OutsideNotices notices=new OutsideNotices(this::on);
    private final Set<Project> heard=Collections.synchronizedSet(Collections.newSetFromMap(new WeakHashMap<>()));
    private OutsideServer server;
    private Path folder;

    static OutsideService get() { return ApplicationManager.getApplication().getService(OutsideService.class); }

    static boolean forced() { return "on".equalsIgnoreCase(System.getProperty("hoghm.outside","")); }

    synchronized boolean on() { return server!=null; }

    /** A project that is opened: its notices are heard, and the door opens when it should be open. */
    void opened(Project project) {
        if(heard.add(project)) project.getMessageBus().connect(HoghmService.get(project)).subscribe(Notifications.TOPIC,notices.listener(project));
        apply();
    }

    /** After a change of the settings too: at once, no restart. */
    synchronized void apply() {
        HoghmSettings.Data d=HoghmSettings.get().getState();
        boolean wanted=forced() || d.outside;
        Path where=HoghmSettings.home(d).toAbsolutePath().normalize().resolve("outside");
        if(server!=null && (!wanted || !where.equals(folder))) stop();
        if(!wanted || server!=null) return;
        try {
            server=new OutsideServer(new OutsideIde(notices),where,OutsideIde.version());
            folder=where;
            LOG.info("Hoghm: programs on this PC can use the panel, port "+server.port());
        } catch(IOException | RuntimeException e) { LOG.warn("Hoghm: the outside door did not open: "+e.getMessage()); }
    }

    private void stop() {
        server.stop();
        server=null;
        notices.clear();
    }

    @Override public synchronized void dispose() { if(server!=null) stop(); }
}
