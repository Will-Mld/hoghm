package dev.hoghm.idea.core;

import java.time.*;
import java.util.*;

public final class PanelRules {
    private PanelRules() {}
    /** A Hoghm that doesn't know a command says so; every other failure, such as no answer in time, tells nothing about its version. */
    public static boolean unknownCommand(String problem) {
        return problem!=null && (problem.contains("invalid choice") || problem.contains("unrecognized arguments") || problem.contains("arguments are required"));
    }
    /**
     * Which run is shown. A run that is new in the list is shown at once, whatever waited before, but not while the user is typing an answer (busy).
     * Else the chosen one stays as long as it is in the list. first: nothing was listed before, so nothing is new.
     */
    public static String selection(String selected,List<Model.Run> previous,List<Model.Run> next,boolean first,boolean busy) {
        Model.Run listed=find(next,selected);
        boolean started=selected!=null && listed==null && find(previous,selected)==null;  // the panel has just started it, the list doesn't know it yet
        if(started)return selected;
        boolean stays=listed!=null && !listed.hidden();
        if(!first && !(busy && stays)) {
            Model.Run fresh=next.stream().filter(r->r.runDir()!=null && !r.hidden() && !r.ended() && find(previous,r.runDir())==null).findFirst().orElse(null);
            if(fresh!=null)return fresh.runDir();
        }
        return stays?listed.runDir():null;
    }
    /** The same folder can be written in two ways on Windows. */
    public static boolean same(String a,String b) {
        if(a==null || b==null)return false;
        if(a.equals(b))return true;
        try {return java.nio.file.Path.of(a).normalize().equals(java.nio.file.Path.of(b).normalize());}catch(java.nio.file.InvalidPathException ex){return false;}
    }
    private static Model.Run find(List<Model.Run> runs,String path) {
        return runs.stream().filter(r->same(path,r.runDir())).findFirst().orElse(null);
    }
    public static boolean tickable(Model.Run run) { return run!=null && !"alive".equals(run.controller()) && !"other-os".equals(run.controller()); }
    public static boolean older(Model.Run run,int days,Instant now) {
        if(!tickable(run) || days<0 || !Set.of("DONE","ENDED_BY_MAIN","STOPPED","DAMAGED").contains(Objects.toString(run.status(),"")))return false;
        try {return Instant.parse(run.created()).isBefore(now.minus(Duration.ofDays(days)));}catch(RuntimeException ex){return false;}
    }
    public static <T> List<List<T>> batches(List<T> values) {
        List<List<T>> result=new ArrayList<>();for(int i=0;i<values.size();i+=40)result.add(List.copyOf(values.subList(i,Math.min(values.size(),i+40))));return List.copyOf(result);
    }
    public static String missingChat(String title) {return "Air doesn't have the chat '"+title+"' in its list. If you deleted or archived it there, it can't be opened from here; the run's results and messages are still in this panel.";}
    public static String helperChatFailure(String reason) {return "Air doesn't show Hoghm's chat: "+reason.strip().replaceAll("[.]+$","")+". You can ask here too; it is the same chat.";}
    public static String notListed() {return "Hoghm is not in Air's list of agents yet.";}
    public static String chatRoute(boolean action,String agent,String project,String session,boolean live) {
        if(action && agent!=null && !agent.isBlank() && project!=null && !project.isBlank() && session!=null && !session.isBlank())return "action";
        return live?"command":"message";
    }
}
