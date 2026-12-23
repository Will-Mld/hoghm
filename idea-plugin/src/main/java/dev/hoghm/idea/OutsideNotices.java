package dev.hoghm.idea;

import com.google.gson.*;
import com.intellij.notification.Notification;
import com.intellij.notification.Notifications;
import com.intellij.openapi.actionSystem.AnAction;
import com.intellij.openapi.project.Project;
import java.util.*;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.function.BooleanSupplier;

/** The notices of Hoghm in this IDEA, since the outside door was opened. Only Hoghm's own group. */
final class OutsideNotices {
    record Seen(String id,Notification n,Project project,long at) {}
    /** What each button of a Hoghm notice does, so that the door can do the same as a click without IDEA's internal or deprecated ways to run an action. */
    private static final Map<AnAction,Runnable> BUTTONS=Collections.synchronizedMap(new WeakHashMap<>());

    /** A button of a Hoghm notice: it does its work and closes the notice, as NotificationAction.createSimpleExpiring. */
    static AnAction button(String text,Runnable work) {
        AnAction a=com.intellij.notification.NotificationAction.createSimpleExpiring(text,work);
        BUTTONS.put(a,work);
        return a;
    }

    static Runnable work(AnAction a) { return BUTTONS.get(a); }
    private final List<Seen> all=new CopyOnWriteArrayList<>();
    private final BooleanSupplier on;
    private int next;

    OutsideNotices(BooleanSupplier on) { this.on=on; }

    Notifications listener(Project project) {
        return new Notifications() {
            @Override public void notify(Notification n) {
                if(!on.getAsBoolean() || !"Hoghm".equals(n.getGroupId()) || all.stream().anyMatch(x->x.n()==n)) return;
                synchronized(OutsideNotices.this) { all.add(new Seen("n"+(++next),n,project,System.currentTimeMillis())); }
                while(all.size()>200) all.removeFirst();
            }
        };
    }

    void clear() { all.clear(); }

    Seen find(String id) throws OutsideServer.Refused {
        for(Seen s:all) if(s.id().equals(id)) return s;
        throw new OutsideServer.Refused(404,"No notice “"+id+"”.");
    }

    JsonObject json() {
        JsonArray list=new JsonArray();
        for(Seen s:all) {
            JsonObject o=new JsonObject();
            o.addProperty("id",s.id());
            o.addProperty("project",s.project()==null?null:s.project().getName());
            o.addProperty("title",s.n().getTitle());
            o.addProperty("text",unescape(s.n().getContent()));
            o.addProperty("expired",s.n().isExpired());
            o.addProperty("at",s.at());
            JsonArray actions=new JsonArray();
            for(AnAction a:s.n().getActions()) actions.add(a.getTemplatePresentation().getText());
            o.add("actions",actions);
            list.add(o);
        }
        JsonObject o=new JsonObject();
        o.add("notices",list);
        return o;
    }

    /** The plugin writes its notices as HTML with escaped text; a program wants the text. */
    static String unescape(String html) {
        return Objects.toString(html,"").replaceAll("<[^>]*>","").replace("&lt;","<").replace("&gt;",">").replace("&quot;","\"").replace("&#39;","'").replace("&amp;","&");
    }
}
