package dev.hoghm.idea.core;

import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;

/** UI decisions kept independent of Swing and IDEA. */
public final class Presentation {
    private Presentation() {}
    public static Model.Run current(Model.Run run,Model.View view) {
        if(run==null || view==null || "DAMAGED".equals(run.status())) return run;
        return new Model.Run(run.run(),run.runDir(),run.title(),view.status(),view.statusWord(),run.controller(),run.created(),view.updated(),view.forMain().size(),run.problem(),view.needsAir() || run.needsAir(),run.hidden(),view.end()==null?run.end():view.end());
    }
    /** Main is the user in the panel: "waits for main" is "waits for you". */
    public static String you(String text) { return text==null?null:text.replaceAll("\\b[Mm]ain\\b","you"); }

    public static boolean compact(int height) { return height < 260; }
    /** Picture never exceeds its old allocation, but yields space to an active turn. */
    public static int pictureHeight(int height,int pictureNeed,int turnNeed,boolean waiting) {
        int old=Math.min(Math.max(0,pictureNeed),(int)(Math.max(0,height)*0.55));
        if(!waiting)return old;
        int minimum=(int)Math.ceil(Math.max(0,height)*0.25);
        return Math.min(old,Math.max(minimum,height-Math.max(0,turnNeed)));
    }
    public static int editorRows(int height,int header,int textLine,int otherFooter,int editorLine) {
        return height>=header+textLine+otherFooter+2*editorLine?2:1;
    }
    public static String time(String value,ZoneId zone) {
        if(value==null) return "";
        try { return DateTimeFormatter.ofPattern("dd MMM HH:mm",Locale.ENGLISH).format(OffsetDateTime.parse(value).atZoneSameInstant(zone)); }
        catch(RuntimeException e) { return value; }
    }
    public static String detail(Model.Run run,ZoneId zone) {
        String time=time(run.created(),zone); return (time.isBlank()?"":time+" · ")+run.displayStatus()+(run.forMain()>0?" · needs you":"");
    }
    public static Model.Item shown(List<Model.Item> items,String current,boolean hasDraft) {
        if(hasDraft && current!=null) for(Model.Item item:items) if(item.key().equals(current)) return item;
        return Selection.first(items).orElse(null);
    }
    public static int moreUrgent(List<Model.Item> items,Model.Item current) {
        if(current==null) return 0; int n=0; for(Model.Item i:items) if(Selection.priority(i)<Selection.priority(current)) n++; return n;
    }
    public static void forgetGone(Map<String,Long> pending,Map<String,String> messages,String run,String controller) {
        if(run==null || !"gone".equals(controller)) return;
        String prefix=run+"\0";
        pending.keySet().removeIf(k->k.startsWith(prefix));
        messages.keySet().removeIf(k->k.startsWith(prefix));
    }
    public static boolean expired(long sentAt,long now) { return sentAt>0 && now-sentAt>=20_000; }
}
