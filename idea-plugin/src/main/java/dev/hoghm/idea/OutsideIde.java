package dev.hoghm.idea;

import com.google.gson.*;
import com.intellij.notification.Notification;
import com.intellij.openapi.actionSystem.AnAction;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.application.ModalityState;
import com.intellij.openapi.editor.Editor;
import com.intellij.openapi.fileEditor.FileEditorManager;
import com.intellij.openapi.options.ShowSettingsUtil;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.DialogWrapper;
import com.intellij.openapi.project.ProjectManager;
import com.intellij.openapi.vfs.VirtualFile;
import com.intellij.openapi.wm.ToolWindow;
import com.intellij.openapi.wm.ToolWindowManager;
import com.intellij.openapi.wm.WindowManager;
import com.intellij.ui.content.Content;
import dev.hoghm.idea.OutsideParts.Part;
import dev.hoghm.idea.OutsideServer.Refused;
import java.awt.*;
import java.util.*;
import java.util.List;
import java.util.concurrent.*;
import javax.swing.*;

/** What the outside door can do in this IDEA: only what a person can do with the panel, its windows and its notices. All Swing work on the Swing thread, each with a time limit. */
final class OutsideIde implements OutsideServer.Ide {
    private static final long LIMIT=10;
    private final OutsideNotices notices;
    private final Map<Window,String> ids=new WeakHashMap<>();
    private int next;

    OutsideIde(OutsideNotices notices) { this.notices=notices; }

    static String version() {
        // from the plugin's own description: IDEA's ways to look up a plugin are internal API
        try(var in=OutsideIde.class.getResourceAsStream("/META-INF/plugin.xml")) {
            var m=java.util.regex.Pattern.compile("<version>\\s*([^<\\s]+)\\s*</version>").matcher(in==null?"":new String(in.readAllBytes(),java.nio.charset.StandardCharsets.UTF_8));
            return m.find()?m.group(1):"";
        } catch(java.io.IOException e) { return ""; }
    }

    @Override public Object call(String method,String route,Map<String,String> q,JsonObject b) throws Refused {
        boolean post="POST".equals(method);
        if(post!=Set.of("show","press","type","choose","dialog","settings","notice").contains(route) && Set.of("hello","show","panel","press","type","choose","dialogs","dialog","settings","notices","notice","editor","picture").contains(route))
            throw new Refused(405,(post?"GET ":"POST ")+"/v1/"+route+".");
        return switch(route) {
            case "hello" -> edt(this::hello);
            case "show" -> show(s(b,"project"),s(b,"page"));
            case "panel" -> edt(()->panel(project(q.get("project"))));
            case "press" -> later(()->{
                Holder h=holder(project(s(b,"project")));
                Integer column=b.has("column")?b.get("column").getAsInt():null;
                return OutsideParts.press(h.part(s(b,"name")),h.panel,h.showing,s(b,"row"),b.has("clicks")?b.get("clicks").getAsInt():0,b.has("right") && b.get("right").getAsBoolean(),column);
            },"pressed",s(b,"name"));
            case "type" -> later(()->{
                Holder h=holder(project(s(b,"project")));
                return OutsideParts.type(h.part(s(b,"name")),h.panel,h.showing,s(b,"text"),b.has("enter") && b.get("enter").getAsBoolean());
            },"typed",s(b,"name"));
            case "choose" -> later(()->{
                Holder h=holder(project(s(b,"project")));
                return OutsideParts.choose(h.part(s(b,"name")),h.panel,h.showing,s(b,"item"));
            },"chosen",s(b,"item"));
            case "dialogs" -> edt(this::dialogs);
            case "dialog" -> later(()->dialog(b),"answered",!b.has("press")?null:b.get("press").isJsonPrimitive()?b.get("press").getAsString():b.get("press").toString());
            case "settings" -> later(()->{
                Project p=project(s(b,"project"));
                return ()->ShowSettingsUtil.getInstance().showSettingsDialog(p,HoghmConfigurable.class);
            },"opened","settings");
            case "notices" -> notices.json();
            case "notice" -> notice(s(b,"id"),s(b,"action"));
            case "editor" -> edt(()->editor(project(q.get("project"))));
            case "picture" -> edt(()->picture(q.get("project"),Objects.toString(q.get("what"),"panel"),q.get("name")));
            default -> throw new Refused(404,"No such call: /v1/"+route);
        };
    }

    private static String s(JsonObject b,String key) { return b.has(key) && !b.get(key).isJsonNull()?b.get(key).getAsString():null; }

    // ---- the Swing thread, with a time limit
    interface Work<T> { T run() throws Exception; }

    static <T> T edt(Work<T> work) throws Refused {
        CompletableFuture<T> f=new CompletableFuture<>();
        ApplicationManager.getApplication().invokeLater(()->{
            try { f.complete(work.run()); }
            catch(Throwable t) { f.completeExceptionally(t); }
        },ModalityState.any());
        try { return f.get(LIMIT,TimeUnit.SECONDS); }
        catch(TimeoutException e) { throw new Refused(503,"IDEA did not answer within "+LIMIT+" seconds."); }
        catch(InterruptedException e) { Thread.currentThread().interrupt(); throw new Refused(503,"Interrupted."); }
        catch(ExecutionException e) {
            if(e.getCause() instanceof Refused r) throw r;
            throw new IllegalStateException(Objects.toString(e.getCause().getMessage(),e.getCause().toString()),e.getCause());
        }
    }

    /** Checks at once, and does it a moment later: a window that it opens doesn't keep the answer. */
    private static JsonObject later(Work<Runnable> check,String key,String value) throws Refused {
        Runnable action=edt(check);
        ApplicationManager.getApplication().invokeLater(action,ModalityState.any());
        JsonObject o=new JsonObject();
        o.addProperty(key,Objects.toString(value,""));
        return o;
    }

    // ---- projects and the panel
    static Project project(String wanted) throws Refused {
        Project[] open=ProjectManager.getInstance().getOpenProjects();
        if(wanted==null || wanted.isBlank()) {
            if(open.length==1) return open[0];
            throw new Refused(400,open.length==0?"No project is open.":"Which project? Give its name or its folder.");
        }
        for(Project p:open) if(wanted.equals(p.getName()) || same(wanted,p.getBasePath())) return p;
        throw new Refused(404,"No open project “"+wanted+"”.");
    }

    private static boolean same(String a,String b) { return b!=null && a.replace('\\','/').replaceAll("/+$","").equalsIgnoreCase(b.replace('\\','/').replaceAll("/+$","")); }

    private static ToolWindow window(Project p) throws Refused {
        ToolWindow w=ToolWindowManager.getInstance(p).getToolWindow("Hoghm");
        if(w==null) throw new Refused(404,"This project has no Hoghm window.");
        return w;
    }

    static HoghmPanel panel(Project p,boolean must) throws Refused {
        for(Content c:window(p).getContentManager().getContents()) if(c.getComponent() instanceof HoghmPanel h) return h;
        if(must) throw new Refused(409,"The Hoghm window has not been opened yet: POST /v1/show first.");
        return null;
    }

    /** The panel with its parts and its open menus. A window that is open in front of it comes first. */
    private record Holder(HoghmPanel panel,boolean showing,List<Part> parts) {
        Part part(String ref) throws Refused {
            Part p=OutsideParts.find(parts,ref);
            if(!p.menu() && modal()!=null) throw new Refused(409,"The window “"+Objects.toString(modal().getTitle(),"")+"” is open in front of the panel: answer it first (GET /v1/dialogs).");
            return p;
        }
    }

    private static Holder holder(Project p) throws Refused {
        HoghmPanel h=panel(p,true);
        return new Holder(h,h.isShowing(),OutsideParts.walk(h,OutsideParts.popups(h)));
    }

    static Dialog modal() {
        for(Window w:Window.getWindows()) if(w instanceof Dialog d && d.isShowing() && d.isModal()) return d;
        return null;
    }

    private JsonObject hello() {
        JsonObject o=new JsonObject();
        o.addProperty("version",version());
        JsonArray projects=new JsonArray();
        for(Project p:ProjectManager.getInstance().getOpenProjects()) {
            JsonObject x=new JsonObject();
            x.addProperty("name",p.getName());
            x.addProperty("folder",p.getBasePath());
            ToolWindow w=ToolWindowManager.getInstance(p).getToolWindow("Hoghm");
            x.addProperty("shown",w!=null && w.isVisible());
            projects.add(x);
        }
        o.add("projects",projects);
        return o;
    }

    private JsonObject show(String project,String page) throws Refused {
        if(page!=null && !Set.of(Front.HOGHM,Front.WORKFLOWS,Front.LIBRARY).contains(page)) throw new Refused(400,"page: hoghm, workflows or library.");
        return later(()->{
            Project p=project(project);
            ToolWindow w=window(p);
            if(modal()!=null) throw new Refused(409,"A window is open in front of the panel: answer it first (GET /v1/dialogs).");
            return ()->w.show(()->{
                if(page==null) return;
                try {
                    HoghmPanel h=panel(p,true);
                    for(Part x:OutsideParts.walk(h,List.of())) if(("hoghm.tab."+page).equals(x.ref()) && x.c() instanceof AbstractButton tab) tab.doClick();
                } catch(Refused ignored) { /* the page stays as it is */ }
            });
        },"shown",Objects.toString(page,""));
    }

    private JsonObject panel(Project p) throws Refused {
        JsonObject o=new JsonObject();
        o.addProperty("project",p.getName());
        ToolWindow w=window(p);
        o.addProperty("shown",w.isVisible());
        HoghmPanel h=panel(p,false);
        Dialog d=modal();
        o.addProperty("dialog",d==null?null:d.getTitle());
        if(h==null) {
            o.add("parts",new JsonArray());
            return o;
        }
        boolean showing=h.isShowing();
        o.addProperty("page",h.page());
        JsonArray lines=new JsonArray();
        for(HoghmNotice n:List.of(h.status(),h.notice())) {
            JsonObject x=new JsonObject();
            x.addProperty("name",n.getName());
            x.addProperty("shown",n.isVisible() && showing);
            x.addProperty("kind",n.kind().name().toLowerCase(Locale.ROOT));
            x.addProperty("text",n.words());
            JsonArray choices=new JsonArray();
            for(AbstractButton c:n.choiceButtons()) {
                JsonObject y=new JsonObject();
                y.addProperty("name",c.getName());
                y.addProperty("text",c.getText());
                choices.add(y);
            }
            x.add("choices",choices);
            lines.add(x);
        }
        o.add("notices",lines);
        o.add("parts",OutsideParts.json(OutsideParts.walk(h,OutsideParts.popups(h)),h,showing));
        return o;
    }

    // ---- windows of this IDEA
    private String id(Window w) { return ids.computeIfAbsent(w,x->"d"+(++next)); }

    private static List<Dialog> open() {
        List<Dialog> out=new ArrayList<>();
        for(Window w:Window.getWindows()) if(w instanceof Dialog d && d.isShowing()) out.add(d);
        return out;
    }

    private static Component root(Dialog d) { return d instanceof RootPaneContainer r?r.getRootPane():d; }

    private JsonObject dialogs() {
        JsonArray all=new JsonArray();
        for(Dialog d:open()) {
            Component root=root(d);
            List<Part> parts=OutsideParts.walk(root,OutsideParts.popups(root));
            JsonObject x=new JsonObject();
            x.addProperty("id",id(d));
            x.addProperty("title",d.getTitle());
            x.addProperty("modal",d.isModal());
            x.addProperty("text",OutsideParts.text(root));
            JsonArray buttons=new JsonArray();
            for(Part p:parts) if(p.c() instanceof AbstractButton b && !(b instanceof JMenuItem) && OutsideParts.shown(b,root,true) && b.getText()!=null && !b.getText().isBlank()) {
                JsonObject y=new JsonObject();
                y.addProperty("text",b.getText());
                y.addProperty("name",b.getName());
                y.addProperty("enabled",b.isEnabled());
                buttons.add(y);
            }
            x.add("buttons",buttons);
            x.add("parts",OutsideParts.json(parts,root,true));
            all.add(x);
        }
        JsonObject o=new JsonObject();
        o.add("dialogs",all);
        return o;
    }

    private Dialog dialog(String wanted) throws Refused {
        List<Dialog> open=open();
        if(open.isEmpty()) throw new Refused(404,"No window is open.");
        if(wanted==null || wanted.isBlank()) {
            if(open.size()==1) return open.getFirst();
            List<Dialog> modal=open.stream().filter(Dialog::isModal).toList();
            if(modal.size()==1) return modal.getFirst();
            throw new Refused(400,"Which window? Give its id or title.");
        }
        for(Dialog d:open) if(wanted.equals(id(d)) || wanted.equals(d.getTitle())) return d;
        throw new Refused(404,"No open window “"+wanted+"”.");
    }

    private static String plain(String text) { return Objects.toString(text,"").replace("&","").replace("_","").replaceAll("(…|\\.\\.\\.)$","").strip(); }

    /** Types into a field of a window, chooses in it, then presses a button of it: by its name, or by the words on it. */
    private Runnable dialog(JsonObject b) throws Refused {
        Dialog d=dialog(s(b,"dialog"));
        Component root=root(d);
        List<Part> parts=OutsideParts.walk(root,OutsideParts.popups(root));
        List<Runnable> steps=new ArrayList<>();
        if(b.has("type")) {
            JsonObject t=b.getAsJsonObject("type");
            String name=s(t,"name");
            List<Part> fields=parts.stream().filter(p->"field".equals(p.kind()) && OutsideParts.shown(p.c(),root,true)).toList();
            if(name==null && fields.size()!=1) throw new Refused(fields.isEmpty()?404:400,fields.isEmpty()?"This window has no field.":"This window has more than one field: give its name.");
            Part field=name!=null?OutsideParts.find(parts,name):fields.getFirst();
            steps.add(OutsideParts.type(field,root,true,s(t,"text"),t.has("enter") && t.get("enter").getAsBoolean()));
        }
        if(b.has("choose")) {
            JsonObject c=b.getAsJsonObject("choose");
            steps.add(OutsideParts.choose(OutsideParts.find(parts,s(c,"name")),root,true,s(c,"item")));
        }
        if(b.has("press") && b.get("press").isJsonObject()) {  // a part of the window as /v1/press does it: {name, row?, clicks?, right?, column?}
            JsonObject q=b.getAsJsonObject("press");
            steps.add(OutsideParts.press(OutsideParts.find(parts,s(q,"name")),root,true,s(q,"row"),q.has("clicks")?q.get("clicks").getAsInt():0,
                q.has("right") && q.get("right").getAsBoolean(),q.has("column")?q.get("column").getAsInt():null));
        }
        String press=b.has("press") && b.get("press").isJsonPrimitive()?b.get("press").getAsString():null;
        if(press!=null) {
            Part button=parts.stream().filter(p->p.ref().equals(press)).findFirst().orElse(null);
            if(button==null) for(Part p:parts) if(p.c() instanceof AbstractButton x && OutsideParts.shown(x,root,true) && plain(x.getText()).equalsIgnoreCase(plain(press))) { button=p; break; }
            if(button==null) throw new Refused(404,"The window “"+Objects.toString(d.getTitle(),"")+"” has no button “"+press+"”.");
            steps.add(OutsideParts.press(button,root,true,null,0,false,null));
        }
        if(b.has("close") && b.get("close").getAsBoolean()) steps.add(()->{  // as the key Escape, or the cross of the window
            DialogWrapper w=DialogWrapper.findInstance(root);
            if(w!=null) w.doCancelAction(); else d.dispatchEvent(new java.awt.event.WindowEvent(d,java.awt.event.WindowEvent.WINDOW_CLOSING));
        });
        if(steps.isEmpty()) throw new Refused(400,"What should be done: press, type, choose or close?");
        return ()->steps.forEach(Runnable::run);
    }

    // ---- the notices of Hoghm, the editor, pictures
    private JsonObject notice(String id,String action) throws Refused {
        OutsideNotices.Seen n=notices.find(id);
        if(n.n().isExpired()) throw new Refused(409,"This notice is over.");
        AnAction chosen=n.n().getActions().stream().filter(a->Objects.equals(a.getTemplatePresentation().getText(),action)).findFirst().orElseThrow(()->new Refused(404,"The notice has no “"+action+"”."));
        Runnable work=OutsideNotices.work(chosen);  // as a click: the button's own work, then the notice closes (IDEA's ways to run an action are internal or deprecated)
        if(work==null) throw new Refused(409,"The button “"+action+"” is not one of Hoghm's.");
        ApplicationManager.getApplication().invokeLater(()->{n.n().expire();work.run();},ModalityState.any());
        JsonObject o=new JsonObject();
        o.addProperty("pressed",action);
        return o;
    }

    private JsonObject editor(Project p) {
        FileEditorManager m=FileEditorManager.getInstance(p);
        JsonObject o=new JsonObject();
        JsonArray files=new JsonArray();
        for(VirtualFile f:m.getOpenFiles()) files.add(f.getPath());
        o.add("open",files);
        VirtualFile[] chosen=m.getSelectedFiles();
        o.addProperty("chosen",chosen.length==0?null:chosen[0].getPath());
        Editor e=m.getSelectedTextEditor();
        o.addProperty("line",e==null?null:e.getCaretModel().getLogicalPosition().line+1);
        return o;
    }

    private byte[] picture(String project,String what,String name) throws Exception {
        Component c=switch(what) {
            case "panel" -> {
                HoghmPanel h=panel(project(project),true);
                yield name==null?h:OutsideParts.find(OutsideParts.walk(h,OutsideParts.popups(h)),name).c();
            }
            case "dialog" -> root(dialog(name));
            case "ide" -> {
                JFrame f=WindowManager.getInstance().getFrame(project(project));
                if(f==null) throw new Refused(404,"This project has no window.");
                yield f.getRootPane();
            }
            default -> throw new Refused(400,"what: panel, dialog or ide.");
        };
        return OutsideParts.png(c);
    }
}
