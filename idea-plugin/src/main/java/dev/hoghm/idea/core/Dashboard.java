package dev.hoghm.idea.core;

import java.util.List;
import java.util.Objects;

/** The dashboard shows live runs and stopped runs that still need a decision. */
public final class Dashboard {
    private Dashboard() {}
    public static boolean visible(Model.Run run) {
        return run!=null && !run.hidden() && !run.ended() && ("alive".equals(run.controller()) || run.forMain()>0);
    }
    /** Must the user do something before this run can go on? A mere suggestion can wait. */
    public static boolean waits(Model.Run run,Model.View view) {
        if(run==null || run.hidden() || run.ended()) return false;
        return view==null?run.forMain()>0:view.forMain().stream().anyMatch(x->Selection.priority(x)<2);
    }
    public static String activity(Model.Run run,Model.View view) {
        if(run==null) return "";
        if(run.ended()) return run.displayStatus();
        if(!"alive".equals(run.controller())) return run.forMain()>0 ? "Stopped · waits for you" : "Stopped";
        if(view==null) return "Loading…";
        if(view.forMain().stream().anyMatch(i->i.plan())) return "Ready · waits for your review";
        List<String> work=view.steps().stream()
            .filter(s->List.of("RUNNING","ASKING","OPEN","FAILED").contains(Objects.toString(s.state(),"")))
            .map(s->Objects.toString(s.title(),s.step())+" · "+Objects.toString(s.word(),s.state()))
            .toList();
        if(!work.isEmpty()) return String.join(" | ",work);
        return Objects.toString(view.statusWord(),"Running");
    }
}
