package dev.hoghm.idea.core;

import com.google.gson.*;
import java.util.*;

/** What stands in concerned.json of a run: the method that changes, its callers and whether somebody has looked at them, and the tries that failed. */
public record Concern(String project,String name,String file,int line,String ide,boolean changed,boolean checked,boolean done,List<Place> callers,List<Try> tries,Question question,List<String> changedFiles) {
    /** state: untouched, open, changed or fine. usedIn: the files of those who use its result. */
    public record Place(String name,String file,int line,boolean test,String state,String why,List<String> usedIn) {}
    public record Try(int number,List<String> failed,List<String> files) {}
    /** ways: the answers that one can give. */
    public record Question(String text,String why,List<String> ways) {}

    public static String brief(String name) {
        String[] parts=name.split("\\.");
        return parts.length<2?name:parts[parts.length-2]+"."+parts[parts.length-1];
    }

    /** The callers outside the tests, those that nobody has looked at first. */
    public List<Place> places() { return callers.stream().filter(p->!p.test()).sorted(Comparator.comparing(p->!"open".equals(p.state()))).toList(); }
    public List<Place> open() { return changed?places().stream().filter(p->"open".equals(p.state())).toList():List.of(); }
    public boolean stuck() { return !done && !tries.isEmpty(); }

    /** The file in which a caller, or the one who uses its result, has changed. */
    public String changedFile(Place p) {
        if(changedFiles.contains(p.file())) return p.file();
        return p.usedIn().stream().filter(changedFiles::contains).findFirst().orElse(null);
    }

    public String headline() {
        List<Place> left=open();
        if(left.size()==1) return "Nobody has looked at "+brief(left.getFirst().name())+" yet";
        if(!left.isEmpty()) return "Nobody has looked at "+left.size()+" places yet";
        if(done && !tries.isEmpty()) return "It works now, after "+tries.size()+(tries.size()==1?" failed try":" failed tries");
        if(checked && changed) return "Every place that uses "+brief(name)+" has been looked at";
        return "Who uses "+brief(name);
    }

    /** What the agent hears when the user has written nothing. */
    public String words() {
        List<String> names=open().stream().map(p->brief(p.name())).toList();
        return names.isEmpty()?"":"Look at "+String.join(", ",names)+": it still uses the old meaning of "+brief(name)+". Change it, or say why it is fine.";
    }

    public static Concern read(String text) {
        JsonObject o=JsonParser.parseString(text).getAsJsonObject();
        List<Place> callers=new ArrayList<>();
        for(JsonElement e:list(o,"callers")) {
            JsonObject c=e.getAsJsonObject();
            List<String> used=new ArrayList<>();
            for(JsonElement u:list(c,"usedBy")) used.add(text(u.getAsJsonObject(),"file"));
            callers.add(new Place(text(c,"name"),text(c,"file"),number(c,"line"),yes(c,"test"),text(c,"state"),text(c,"why"),List.copyOf(used)));
        }
        List<Try> tries=new ArrayList<>();
        for(JsonElement e:list(o,"tries")) tries.add(new Try(number(e.getAsJsonObject(),"number"),strings(e.getAsJsonObject(),"failed"),strings(e.getAsJsonObject(),"files")));
        Question q=null;
        if(o.get("question") instanceof JsonObject x) q=new Question(text(x,"text"),text(x,"why"),strings(x,"ways"));
        return new Concern(text(o,"project"),text(o,"name"),text(o,"file"),number(o,"line"),text(o,"ide"),yes(o,"targetChanged"),yes(o,"checked"),yes(o,"done"),List.copyOf(callers),List.copyOf(tries),q,strings(o,"changedFiles"));
    }

    private static JsonArray list(JsonObject o,String key) { return o.get(key) instanceof JsonArray a?a:new JsonArray(); }
    private static String text(JsonObject o,String key) { return o.get(key) instanceof JsonPrimitive p?p.getAsString():""; }
    private static int number(JsonObject o,String key) { return o.get(key) instanceof JsonPrimitive p && p.isNumber()?p.getAsInt():0; }
    private static boolean yes(JsonObject o,String key) { return o.get(key) instanceof JsonPrimitive p && p.isBoolean() && p.getAsBoolean(); }
    private static List<String> strings(JsonObject o,String key) {
        List<String> out=new ArrayList<>();
        for(JsonElement e:list(o,key)) out.add(e.getAsString());
        return List.copyOf(out);
    }
}
