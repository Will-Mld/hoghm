package dev.hoghm.idea.core;

import java.util.*;

public final class TurnRules {
    private TurnRules() {}
    public static List<String> resultPaths(Model.Step step) {
        if(step==null)return List.of();
        if(step.makes()!=null)return step.makes();
        return step.files().stream().filter(f->"result".equals(f.what()) && f.path()!=null).map(Model.FileRef::path).toList();
    }
    public static Model.Step step(Model.View view,String id) {
        if(view==null || id==null)return null;
        return view.steps().stream().filter(s->id.equals(s.step())).findFirst().orElse(null);
    }
    public static String stepTitle(Model.View view,String id) {
        Model.Step step=step(view,id);return step==null || step.title()==null || step.title().isBlank()?Objects.toString(id,""):step.title();
    }
    public static String choiceWords(Model.Choice choice,String typed) {
        return choice.words()+(typed==null || typed.isBlank()?"":": "+typed);
    }
    /** ID of the only editor when it is the last part, otherwise null. */
    public static String footerEditor(Model.Item item) {
        if(item==null)return null;
        if("gate".equals(item.kind())) {
            long free=item.questions().stream().filter(q->q.choices()==null).count();
            if(free==0)return "$comment";
            if(free==1 && !item.questions().isEmpty() && item.questions().getLast().choices()==null)return item.questions().getLast().id();
            return null;
        }
        if("failed".equals(item.kind()) && item.again().isEmpty())return null;
        return List.of("question","proposal","failed").contains(item.kind())?"$text":null;
    }
    /** The numbers that were ticked, and the user's own words below them. */
    public static String ticked(String numbers,String typed) {
        String own=typed==null?"":typed.strip();
        return numbers==null?own:own.isEmpty()?numbers:numbers+": "+own;
    }
    /** The beginning of a long finding; all of it stands in its file. */
    public static String brief(String text) {
        String first=text.strip().split("\\R\\s*\\R",2)[0].replaceAll("\\s*\\R\\s*"," ");
        return first.length()<=240?first:first.substring(0,239).stripTrailing()+"…";
    }
    /** For runs of older versions, which don't say what an answer does. */
    public static String starts(Model.Item item) {
        if(item.starts()==null)return null;
        return item.starts().isEmpty()?"The run is done then.":"Starts: "+String.join(", ",item.starts())+".";
    }
    public static boolean active(Model.Run run) { return run!=null && "alive".equals(run.controller()) && !run.ended() && !"DAMAGED".equals(run.status()); }
    /** A plan that waits for its OK can be started or put away also when nothing works on it; other items need a controller. */
    public static boolean answerable(Model.Run run,Model.Item item) {
        if(item!=null && item.plan()) return run!=null && !run.ended() && !"DAMAGED".equals(run.status()) && !"other-os".equals(run.controller());
        return active(run);
    }
    public static boolean canPause(Model.Run run) { return active(run); }
    public static boolean canContinue(Model.Run run) { return run!=null && run.canContinue(); }
    public static boolean urgent(Model.Item item) { return Selection.priority(item)==0; }
    public static String words(Model.Item item,Map<String,String> answers,String comment,String label) {
        List<String> typed=new ArrayList<>(), choices=new ArrayList<>();
        for(Model.Question q:item.questions()) { String v=answers.getOrDefault(q.id(),"").trim(); if(v.isEmpty()) continue;
            if(q.choices()==null) typed.add(q.text()+": "+v); else choices.add(v);
        }
        if(typed.size()==1) { String id=item.questions().stream().filter(q->q.choices()==null && !answers.getOrDefault(q.id(),"").trim().isEmpty()).findFirst().orElseThrow().id(); return answers.get(id).trim(); }
        if(typed.size()>1) return String.join("\n",typed);
        if(comment!=null && !comment.isBlank()) return comment.trim();
        if(!choices.isEmpty()) return String.join(", ",choices);
        return label;
    }
}

