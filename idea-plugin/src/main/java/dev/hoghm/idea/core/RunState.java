package dev.hoghm.idea.core;

import java.util.*;

/** What a run is doing, as far as its user has to know it. The buttons beside its title follow from this. */
public enum RunState {
    NONE, REVIEW, WORKS, WAITS, PAUSED, STOPPED, OVER, DAMAGED, ELSEWHERE;

    public enum Button { GO_ON, PAUSE, STOP, RESULTS, SAVE, HIDE }

    public static RunState of(Model.Run run,Model.View view) {
        if(run==null) return NONE;
        if("DAMAGED".equals(run.status())) return DAMAGED;
        if(run.ended()) return OVER;
        if("other-os".equals(run.controller())) return ELSEWHERE;
        if(view!=null && view.forMain().stream().anyMatch(Model.Item::plan)) return REVIEW;
        if(!"alive".equals(run.controller())) return STOPPED;
        if("PAUSED".equals(run.status())) return PAUSED;
        return "WAITING_FOR_MAIN".equals(run.status())?WAITS:WORKS;
    }

    public List<Button> buttons() {
        return switch(this) {
            case WORKS -> List.of(Button.PAUSE,Button.STOP);
            case WAITS -> List.of(Button.STOP);
            case PAUSED -> List.of(Button.GO_ON,Button.STOP);
            case STOPPED -> List.of(Button.GO_ON);
            case OVER -> List.of(Button.RESULTS,Button.SAVE,Button.HIDE);
            case DAMAGED -> List.of(Button.HIDE);
            case NONE, REVIEW, ELSEWHERE -> List.of();
        };
    }

    /** The files to open when a run is over: first what its last steps made (of a command: what it printed), then the results of the steps before, in their order. */
    public static List<Model.FileRef> results(Model.View view) {
        List<Model.FileRef> out=new ArrayList<>(), before=new ArrayList<>();
        for(Model.Step s:view.steps()) for(Model.FileRef f:s.files()) {
            if(f.path()==null) continue;
            boolean last=last(view,s);
            if("result".equals(f.what()) || last && !"agent".equals(s.kind()) && "output".equals(f.what())) (last?out:before).add(new Model.FileRef(Objects.toString(s.title(),s.step()),f.path()));
        }
        out.addAll(before);
        return out;
    }

    /** No agent and no command comes after it. */
    public static boolean last(Model.View view,Model.Step step) {
        if(!work(step)) return false;
        Set<String> seen=new HashSet<>();
        Deque<String> todo=new ArrayDeque<>(List.of(step.step()));
        while(!todo.isEmpty()) {
            String from=todo.pop();
            for(Model.Edge e:view.edges()) if(from.equals(e.from()) && seen.add(e.to())) {
                if(view.steps().stream().anyMatch(s->s.step().equals(e.to()) && work(s))) return false;
                todo.push(e.to());
            }
        }
        return true;
    }

    private static boolean work(Model.Step s) { return Set.of("agent","tool","deterministic-check").contains(Objects.toString(s.kind(),"")); }

    /** For the colour of a run: "good", "bad", "untested", "waits", "works" or "rests". */
    public static String mood(Model.Run run,Model.View view) {
        String end=view!=null && view.end()!=null?view.end():run.end();
        return switch(of(run,view)) {
            case WORKS -> Dashboard.waits(run,view)?"waits":"works";
            case WAITS, REVIEW -> "waits";
            case DAMAGED -> "bad";
            case OVER -> "bad".equals(end) || "untested".equals(end)?end:"DONE".equals(run.status())?"good":"rests";
            default -> "rests";
        };
    }
}
