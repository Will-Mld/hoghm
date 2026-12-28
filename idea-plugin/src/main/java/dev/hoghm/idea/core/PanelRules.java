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
    /** The run that would be shown now if the user were not writing an answer; null: nothing new. */
    public static Model.Run heldBack(String selected,List<Model.Run> previous,List<Model.Run> next,boolean first,boolean busy) {
        if(!busy) return null;
        String shown=selection(selected,previous,next,first,true), wanted=selection(selected,previous,next,first,false);
        return Objects.equals(shown,wanted)?null:find(next,wanted);
    }
    private static boolean offered(Model.View v) { return v.forMain().stream().anyMatch(Model.Item::plan); }
    /** The plan has got its OK. Its first step can come some seconds later, when the tool servers have been tried. */
    public static boolean approved(Model.View v) { return v!=null && !offered(v) && !Set.of("ENDED_BY_MAIN","STOPPED").contains(Objects.toString(v.status(),"")); }
    /** The plan waited for its OK a moment ago and has it now. */
    public static boolean begins(Model.View before,Model.View now) { return before!=null && offered(before) && approved(now); }
    public static final String NOT_LOCAL="Hoghm needs a project folder on this computer. A folder in WSL doesn't work yet.";
    public static boolean local(String project,boolean windows) {
        if(project==null) return false;
        String p=project.replace('\\','/').toLowerCase(Locale.ROOT);
        return windows!=p.startsWith("/");  // on Windows neither WSL nor another computer
    }
    /** Hoghm has saved an answer, and no program works on the run: it must be started again. */
    public static boolean standsStill(String said) { return said!=null && said.contains("No controller is working on this run now"); }
    /** The same folder can be written in two ways on Windows, and reached through a link on Linux and macOS. */
    public static boolean same(String a,String b) {
        if(a==null || b==null)return false;
        if(a.equals(b))return true;
        try {
            java.nio.file.Path x=java.nio.file.Path.of(a).normalize(),y=java.nio.file.Path.of(b).normalize();
            return x.equals(y) || java.io.File.separatorChar=='/' && x.toRealPath().equals(y.toRealPath());
        }catch(java.nio.file.InvalidPathException | java.io.IOException ex){return false;}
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
