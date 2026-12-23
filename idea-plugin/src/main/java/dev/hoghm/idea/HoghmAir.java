package dev.hoghm.idea;

import com.intellij.openapi.Disposable;
import com.intellij.openapi.actionSystem.ActionManager;
import com.intellij.openapi.actionSystem.ActionUiKind;
import com.intellij.openapi.actionSystem.AnAction;
import com.intellij.openapi.actionSystem.AnActionEvent;
import com.intellij.openapi.actionSystem.CommonDataKeys;
import com.intellij.openapi.actionSystem.DataContext;
import com.intellij.openapi.actionSystem.DataKey;
import com.intellij.openapi.actionSystem.ex.ActionUtil;
import com.intellij.openapi.actionSystem.impl.SimpleDataContext;
import com.intellij.openapi.ide.CopyPasteManager;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.Messages;
import com.intellij.openapi.wm.ToolWindowManager;
import dev.hoghm.idea.core.*;
import java.awt.datatransfer.StringSelection;
import java.nio.file.Path;
import java.time.Duration;
import java.util.Objects;
import java.util.function.Consumer;
import javax.swing.JMenuItem;
import javax.swing.JPopupMenu;

/** Everything that is shown in JetBrains Air: the chat with Hoghm, the Main chats, and the chats of the steps. */
final class HoghmAir implements Disposable {
    static final String MAIN="main";
    private static final String NO_AIR="Air has no such service";
    private final Project project;
    private final HoghmService service;
    private final Front front;
    private final Path folder;
    private javax.swing.Timer hello, waiting;
    private boolean disposed, busy;

    HoghmAir(Project project,HoghmService service,Front front) {
        this.project=project;
        this.service=service;
        this.front=front;
        folder=Path.of(project.getBasePath());
    }

    // ---- the one chat with Hoghm
    void hoghm() {
        if(busy) return;
        busy=true;
        front.notice().put(HoghmNotice.Kind.WORKS,"Looking for Hoghm's chat…");
        hello=later(3000,()->front.notice().put(HoghmNotice.Kind.WORKS,"Hoghm says hello first. This takes a minute or two, only once."));
        service.request(c->c.helpersChat(folder),Duration.ofMinutes(12),r->{
            hello.stop();
            busy=false;
            try {
                Model.HelperChat chat=Parser.helperChat(r.stdout());
                if(!chat.listed()) notListed();
                else if(chat.session()==null || chat.agent()==null) throw new IllegalArgumentException("it gave no chat.");
                else show(chat.agent(),chat.session(),()->front.notice().put(null),this::noHoghm);
            } catch(RuntimeException ex) { noHoghm(Objects.toString(ex.getMessage(),ex.toString())); }
        },error->{
            hello.stop();
            busy=false;
            noHoghm(error);
        });
    }

    private void noHoghm(String why) {
        front.notice().put(HoghmNotice.Kind.PROBLEM,PanelRules.helperChatFailure(why),new HoghmNotice.Choice("Try again","hoghm.notice.retry",this::hoghm));
    }

    private void notListed() {
        front.notice().put(HoghmNotice.Kind.PROBLEM,PanelRules.notListed(),new HoghmNotice.Choice("Add it…","hoghm.notice.add",()->add("air-hoghm","Hoghm",()->{})));
    }

    /** Puts an agent into Air's own list, after a yes. */
    void add(String fix,String agent,Runnable then) {
        String question="Put the agent \""+agent+"\" into Air's list? The list is the file .jetbrains\\acp.json in your user folder; a copy of the old one stays beside it.";
        if(Messages.showYesNoDialog(project,question,"Add "+agent,null)!=Messages.YES) return;
        front.notice().put(HoghmNotice.Kind.WORKS,"Adding "+agent+" to Air's list…");
        service.request(c->c.fix(folder,fix),Duration.ofSeconds(90),r->{
            front.notice().put(r.stdout());
            then.run();
        },error->front.notice().put(HoghmNotice.Kind.PROBLEM,error));
    }

    /** The messages program behind "Codex + messages" in the version of this Hoghm. Air takes it at the next start of IDEA. */
    void renew() {
        front.notice().put(HoghmNotice.Kind.WORKS,"Renewing “Codex + messages”…");
        service.request(c->c.fix(folder,"air-chat"),Duration.ofSeconds(90),
            r->front.notice().put("“Codex + messages” is renewed. Restart IDEA once, then press the button again."),
            error->front.notice().put(HoghmNotice.Kind.PROBLEM,error));
    }

    // ---- showing a chat
    /** Air loads its list slowly after a start, so this is tried for half a minute. */
    void show(String agent,String session,Runnable shown,Consumer<String> failed) {
        if(waiting!=null) waiting.stop();
        front.notice().put(HoghmNotice.Kind.WORKS,"Waiting until Air shows the chat…");
        var window=ToolWindowManager.getInstance(project).getToolWindow("air.threads");
        if(window!=null) window.show();
        long end=System.nanoTime()+Duration.ofSeconds(30).toNanos();
        waiting=new javax.swing.Timer(700,null);
        waiting.addActionListener(e->{
            if(disposed || project.isDisposed()) {
                waiting.stop();
                return;
            }
            String reason=AirChats.door.open(project,agent,session);
            boolean over=reason==null || NO_AIR.equals(reason) || System.nanoTime()>=end;
            if(!over) return;
            waiting.stop();
            if(reason!=null) failed.accept(reason);
            else {
                service.actionSucceeded();
                shown.run();
            }
        });
        waiting.setInitialDelay(0);
        waiting.start();
    }

    /** The chat of a step, or the Main chat of a run. */
    void open(Model.Run run,Model.View view,String step) {
        if(run==null) return;
        if(chat(view,step)!=null) openKnown(run,view,step);
        else if(front.modern()) session(run,step,x->openSession(x),this::sorry);
        else airFallback(run,step,title(view,step));
    }

    private void openSession(Model.Session x) {
        if(x.air()==null) sorry(Objects.toString(x.note(),"Air can't show this chat."));
        else show(x.air().agent(),x.air().session(),()->front.notice().put(null),why->sorry("Air doesn't show this chat: "+why));
    }

    private void sorry(String why) { front.notice().put(HoghmNotice.Kind.PROBLEM,why); }

    static Model.Chat chat(Model.View view,String step) {
        if(view==null) return null;
        if(MAIN.equals(step)) return view.air()==null?null:view.air().mainChat();
        Model.Step s=TurnRules.step(view,step);
        return s==null?null:s.air();
    }

    private static String title(Model.View view,String step) {
        Model.Chat chat=chat(view,step);
        if(chat!=null && chat.title()!=null && !chat.title().isBlank()) return chat.title();
        return MAIN.equals(step)?"Main":TurnRules.stepTitle(view,step);
    }

    /** A chat that Air itself has made for this run. */
    private void openKnown(Model.Run run,Model.View view,String step) {
        String title=title(view,step), agent=view.air()==null?null:view.air().agent(), directory=view.project(), session=chat(view,step).session();
        boolean live="alive".equals(run.controller());
        AnAction action=ActionManager.getInstance().getAction("AgentThreads.OpenThreadByRef");
        if(!"action".equals(PanelRules.chatRoute(action!=null,agent,directory,session,live))) {
            airFallback(run,step,title);
            return;
        }
        if(airAction(action,agent,directory,session)) return;
        Runnable again=()->{
            var window=ToolWindowManager.getInstance(project).getToolWindow("air.threads");
            if(window!=null) window.show();
            later(3000,()->{if(!airAction(action,agent,directory,session)) service.showError(PanelRules.missingChat(title));});
        };
        if(live) service.command(c->c.open(Path.of(run.runDir()),step),null,error->{if(error!=null) again.run();});
        else again.run();
    }

    private boolean airAction(AnAction action,String agent,String directory,String session) {
        DataContext context=SimpleDataContext.builder().add(CommonDataKeys.PROJECT,project)
            .add(DataKey.<String>create("AgentThreads.openThreadByRef.agentId"),agent)
            .add(DataKey.<String>create("AgentThreads.openThreadByRef.projectDirectory"),directory)
            .add(DataKey.<String>create("AgentThreads.openThreadByRef.localSessionId"),session).build();
        AnActionEvent event=AnActionEvent.createEvent(context,action.getTemplatePresentation().clone(),"Hoghm",ActionUiKind.NONE,null);
        ActionUtil.updateAction(action,event);
        if(!event.getPresentation().isEnabled() || !ActionUtil.performAction(action,event).isPerformed()) return false;
        service.actionSucceeded();
        return true;
    }

    private void airFallback(Model.Run run,String step,String title) {
        if("alive".equals(run.controller())) service.command(c->c.open(Path.of(run.runDir()),step),null,error->{if(error!=null) service.showError(error);});
        else if(MAIN.equals(step)) service.showError("This IDEA can't open the chat from here. In Air it is the chat in which you started this workflow.");
        else service.showError("This IDEA can't open the chat from here. In Air's list it is '"+title+"'.");
    }

    // ---- where a chat is kept
    private void session(Model.Run run,String step,Consumer<Model.Session> done,Consumer<String> failed) {
        service.request(c->c.session(Path.of(run.runDir()),step),Duration.ofSeconds(20),r->{
            Model.Session value;
            try { value=Parser.session(r.stdout()); }
            catch(RuntimeException ex) {
                failed.accept("Hoghm's answer can't be read.");
                return;
            }
            done.accept(value);
        },failed);
    }

    /** Two entries of a menu. What is possible is asked when the menu opens, so that it never waits. */
    void entries(JPopupMenu menu,Model.Run run,Model.View view,String step) {
        boolean main=MAIN.equals(step), known=chat(view,step)!=null;
        JMenuItem open=Ui.item("Open its chat in Air","hoghm.session.open",()->open(run,view,step));
        JMenuItem copy=Ui.item(main?"Copy the path of Main's session":"Copy the path of its session","hoghm.session.copy",()->{});
        if(!main && (known || front.modern())) menu.add(open);
        open.setEnabled(known);
        if(!front.modern()) return;
        menu.add(copy);
        copy.setEnabled(false);
        JMenuItem note=Ui.item("Looking for it…","hoghm.session.note",()->{});
        note.setEnabled(false);
        menu.add(note);
        session(run,step,x->{
            open.setEnabled(known || x.air()!=null);
            copy.setEnabled(x.file()!=null);
            copy.addActionListener(e->copy(x.file()));
            fill(note,x.note());
            menu.pack();
        },error->{
            fill(note,error);
            menu.pack();
        });
    }

    private static void fill(JMenuItem note,String text) {
        note.setText(Objects.toString(text,"").lines().findFirst().orElse(""));
        note.setVisible(!note.getText().isBlank());
    }

    private void copy(String file) {
        CopyPasteManager.getInstance().setContents(new StringSelection(file));
        front.notice().put("Copied: "+file);
    }

    private javax.swing.Timer later(int ms,Runnable action) {
        javax.swing.Timer timer=new javax.swing.Timer(ms,e->{if(!disposed && !project.isDisposed()) action.run();});
        timer.setRepeats(false);
        timer.start();
        return timer;
    }

    @Override public void dispose() {
        disposed=true;
        if(hello!=null) hello.stop();
        if(waiting!=null) waiting.stop();
    }
}
