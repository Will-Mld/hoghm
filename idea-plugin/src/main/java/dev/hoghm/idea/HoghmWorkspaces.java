package dev.hoghm.idea;

import dev.hoghm.idea.core.*;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

/** The way from a demo, an example or a saved file to a Main chat that knows it. One at a time; each step says what it is doing. */
final class HoghmWorkspaces {
    private final HoghmService service;
    private final Front front;
    private final HoghmAir air;
    private final Path project;
    private boolean busy;
    private String doing;  // the title of what is on its way

    HoghmWorkspaces(HoghmService service,Front front,HoghmAir air,Path project) {
        this.service=service;
        this.front=front;
        this.air=air;
        this.project=project;
    }

    /** what: the name of a demo or an example, or a file. */
    void use(String what,String title) {
        if(waits()) return;
        busy=true;
        doing=title;
        front.notice().put(HoghmNotice.Kind.WORKS,"Looking whether Air is ready…");
        service.request(Commands::airChats,Duration.ofSeconds(30),r->{
            busy=false;
            boolean old=false;
            try { old=Parser.mainChat(r.stdout()).old(); }
            catch(RuntimeException ex) { /* then it is simply tried */ }
            if(old) front.notice().put(HoghmNotice.Kind.PROBLEM,"Air still has “Codex + messages” of an older Hoghm. Main's chat and the agents' chats use it. Renew it first; IDEA must be restarted once after that.",
                new HoghmNotice.Choice("Renew it","hoghm.notice.renew",air::renew),
                new HoghmNotice.Choice("Go on without","hoghm.notice.goon",()->copy(what,title)));
            else copy(what,title);
        },error->{
            busy=false;
            copy(what,title);
        });
    }

    /** A chat for planning in Air: first whether Air has the agent for it. */
    void plan() {
        if(waits()) return;
        busy=true;
        doing="Plan your work in Air";
        front.notice().put(HoghmNotice.Kind.WORKS,"Looking whether Air is ready…");
        service.request(Commands::airChats,Duration.ofSeconds(30),r->{
            busy=false;
            Model.MainChat air=null;
            try { air=Parser.mainChat(r.stdout()); }
            catch(RuntimeException ex) { /* then it is simply tried */ }
            if(air!=null && !air.listed()) front.notice().put(HoghmNotice.Kind.PROBLEM,"Air doesn't have the agent “Codex + messages” yet. A chat for planning needs it.",
                new HoghmNotice.Choice("Add it…","hoghm.notice.add",()->this.air.add("air-chat","Codex + messages",this::plan)),
                new HoghmNotice.Choice("Plan it here","hoghm.notice.plan",front::planWork));
            else {
                front.notice().put(null);
                service.planInAir();
            }
        },error->{
            busy=false;
            front.notice().put(null);
            service.planInAir();
        });
    }

    private void copy(String what,String title) {
        if(waits()) return;
        busy=true;
        doing=title;
        front.notice().put(HoghmNotice.Kind.WORKS,"Copying “"+title+"” into your project…");
        service.request(c->c.openWorkspace(what,project),Duration.ofSeconds(90),r->{
            busy=false;
            Model.Workspace space;
            try { space=Parser.workspace(r.stdout()); }
            catch(RuntimeException ex) {
                sorry("It can't be opened: "+ex.getMessage());
                return;
            }
            talk(Path.of(space.folder()),Objects.toString(space.title(),title),space);
        },error->{
            busy=false;
            sorry(error);
        });
    }

    /** A plan that waits for its start is changed in the chat that made it. */
    void change(Model.Run run,String title) { talk(Path.of(run.runDir()),title,null); }

    /** source: a workspace or a run. space: the workspace, whose plan can be started here when there is no chat; null for a run. */
    private void talk(Path source,String title,Model.Workspace space) {
        if(waits()) return;
        busy=true;
        doing=title;
        front.notice().put(HoghmNotice.Kind.WORKS,"Main reads “"+title+"” and then says hello. The first time this can take three minutes…");
        service.request(c->c.mainChat(source,project),Duration.ofMinutes(4),r->{
            busy=false;
            Model.MainChat chat;
            try { chat=Parser.mainChat(r.stdout()); }
            catch(RuntimeException ex) {
                noChat(source,title,space,"Hoghm's answer can't be read.");
                return;
            }
            if(!chat.listed()) notListed(source,title,space);
            else if(chat.session()==null || chat.agent()==null) noChat(source,title,space,"There is no Main chat.");
            else air.show(chat.agent(),chat.session(),()->ready(chat,space),why->noChat(source,title,space,"Main is ready, but Air doesn't show its chat: "+why));
        },error->{
            busy=false;
            noChat(source,title,space,error);
        });
    }

    /** A press while another one is on its way: said, not dropped without a word. */
    private boolean waits() {
        if(busy) front.notice().put(HoghmNotice.Kind.WORKS,"Wait a moment: “"+doing+"” is still being opened. Then press again.");
        return busy;
    }

    private void ready(Model.MainChat chat,Model.Workspace space) {
        String said=chat.said()==null || chat.said().isBlank()?"":"\nMain says: "+chat.said().strip().lines().findFirst().orElse("");
        front.notice().put("Main's chat is open in Air. Tell it there what should be different, or that it may start."+said+group(space)+notes(space));
    }

    private static String group(Model.Workspace space) {
        return space==null || !space.group()?"":"\nWhen the plan starts, Air asks whether it may make a group. Choose “Allow for This Session”: then you see the chats of all agents together.";
    }

    /** What the user should know before its plan starts, such as the programs that it starts. */
    private static String notes(Model.Workspace space) {
        return space==null || space.notes().isEmpty()?"":"\n"+String.join("\n",space.notes());
    }

    private void notListed(Path source,String title,Model.Workspace space) {
        List<HoghmNotice.Choice> choices=new ArrayList<>();
        choices.add(new HoghmNotice.Choice("Add it…","hoghm.notice.add",()->air.add("air-chat","Codex + messages",()->talk(source,title,space))));
        startHere(choices,space);
        front.notice().put(HoghmNotice.Kind.PROBLEM,"Air doesn't have the agent “Codex + messages” yet. Main's chat needs it.",choices.toArray(HoghmNotice.Choice[]::new));
    }

    private void noChat(Path source,String title,Model.Workspace space,String why) {
        List<HoghmNotice.Choice> choices=new ArrayList<>();
        choices.add(new HoghmNotice.Choice("Try again","hoghm.notice.retry",()->talk(source,title,space)));
        startHere(choices,space);
        front.notice().put(HoghmNotice.Kind.PROBLEM,why,choices.toArray(HoghmNotice.Choice[]::new));
    }

    /** Without Air or Codex the plan can still be looked at and started in this panel. */
    private void startHere(List<HoghmNotice.Choice> choices,Model.Workspace space) {
        if(space==null || space.plan()==null) return;
        Path where=space.project()==null?project:Path.of(space.project());
        choices.add(new HoghmNotice.Choice("Look at the plan here","hoghm.notice.here",()->{
            front.notice().put(null);
            service.startPlan(Path.of(space.plan()),where,false);
        }));
    }

    private void sorry(String why) { front.notice().put(HoghmNotice.Kind.PROBLEM,why); }
}
