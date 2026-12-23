package dev.hoghm.idea.core;

import java.util.List;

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
