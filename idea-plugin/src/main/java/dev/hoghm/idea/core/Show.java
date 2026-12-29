package dev.hoghm.idea.core;

import com.google.gson.*;
import java.util.*;

/** What a step shows in the panel, made of a few kinds of blocks: texts, rows that lead to a place, and choices. See guide/pages/show.md. */
public record Show(String title,boolean waits,String words,List<Block> blocks) {
    /** One of text, row and choices is there. */
    public record Block(String text,String kind,int in,Row row,List<String> choices) {}
    /** say: the user can say why this stays as it is. stop: the name at which the debugger can stop, or nothing. */
    public record Row(String mood,String text,String file,int line,String note,List<Compare> compare,Say say,String stop) {}
    /** left and right: files of the run; without right it is the file as it is now. */
    public record Compare(String file,String left,String right,String leftName,String rightName) {}
    public record Say(String id,String label,String ask) {}

    private static final int MOST=200;

    public static Show read(String text) {
        JsonObject o=JsonParser.parseString(text).getAsJsonObject();
        List<Block> blocks=new ArrayList<>();
        for(JsonElement e:list(o,"blocks")) if(e instanceof JsonObject b && blocks.size()<MOST) blocks.add(block(b));
        return new Show(text(o,"title"),yes(o,"waits"),text(o,"words"),List.copyOf(blocks));
    }

    private static Block block(JsonObject b) {
        List<String> choices=strings(b,"choices");
        if(!(b.get("row") instanceof JsonObject r)) return new Block(text(b,"text"),text(b,"kind"),number(b,"in"),null,choices);
        List<Compare> compare=new ArrayList<>();
        for(JsonElement e:list(r,"compare")) if(e instanceof JsonObject c) {
            List<String> names=strings(c,"names");
            compare.add(new Compare(text(c,"file"),text(c,"left"),text(c,"right"),names.size()>0?names.get(0):"Before",names.size()>1?names.get(1):"Now"));
        }
        Say say=r.get("say") instanceof JsonObject s?new Say(text(s,"id"),text(s,"label"),text(s,"ask")):null;
        return new Block("","",Math.max(number(b,"in"),number(r,"in")),new Row(text(r,"mood"),text(r,"text"),text(r,"file"),Math.max(1,number(r,"line")),text(r,"note"),List.copyOf(compare),say,text(r,"stop")),List.of());
    }

    private static JsonArray list(JsonObject o,String key) { return o.get(key) instanceof JsonArray a?a:new JsonArray(); }
    private static String text(JsonObject o,String key) { return o.get(key) instanceof JsonPrimitive p?p.getAsString():""; }
    private static int number(JsonObject o,String key) { return o.get(key) instanceof JsonPrimitive p && p.isNumber()?p.getAsInt():0; }
    private static boolean yes(JsonObject o,String key) { return o.get(key) instanceof JsonPrimitive p && p.isBoolean() && p.getAsBoolean(); }
    private static List<String> strings(JsonObject o,String key) {
        List<String> out=new ArrayList<>();
        for(JsonElement e:list(o,key)) if(e.isJsonPrimitive()) out.add(e.getAsString());
        return List.copyOf(out);
    }
}
