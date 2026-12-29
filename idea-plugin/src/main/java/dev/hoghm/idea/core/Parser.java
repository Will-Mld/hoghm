package dev.hoghm.idea.core;

import com.google.gson.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;

/** Parsing is independent of the IDE; a missing or half-written file is retryable. */
public final class Parser {
    private Parser() {}
    private static JsonObject obj(JsonElement e) {
        if (e == null || !e.isJsonObject()) throw new IllegalArgumentException("Expected an object");
        return e.getAsJsonObject();
    }
    private static JsonElement parse(String text) {
        try { return JsonParser.parseString(text); }
        catch (JsonParseException e) { throw new IllegalArgumentException("Invalid JSON", e); }
    }
    private static String s(JsonObject o, String k) {
        JsonElement e = o.get(k); return e != null && e.isJsonPrimitive() ? e.getAsString() : null;
    }
    private static double d(JsonObject o, String k) {
        try { JsonElement e=o.get(k); return e == null || e.isJsonNull() ? 0 : e.getAsDouble(); }
        catch (RuntimeException e) { return 0; }
    }
    private static Integer optionalInt(JsonObject o, String k) {
        JsonElement e=o.get(k); if(e==null || e.isJsonNull() || !e.isJsonPrimitive() || !e.getAsJsonPrimitive().isNumber()) return null;
        try { return e.getAsInt(); } catch(RuntimeException ex) { return null; }
    }
    private static int i(JsonObject o, String k) { return (int)d(o,k); }
    private static long l(JsonObject o, String k) {
        try { JsonElement e=o.get(k); return e == null || e.isJsonNull() ? 0 : e.getAsLong(); }
        catch (RuntimeException e) { return 0; }
    }
    private static boolean b(JsonObject o, String k) {
        JsonElement e=o.get(k); return e != null && e.isJsonPrimitive() && e.getAsBoolean();
    }
    private static <T> List<T> arr(JsonObject o, String k, Function<JsonElement,T> f) {
        JsonElement e=o.get(k); if (e == null || e.isJsonNull()) return List.of();
        if (!e.isJsonArray()) throw new IllegalArgumentException("Expected array: " + k);
        List<T> result=new ArrayList<>(); for (JsonElement x:e.getAsJsonArray()) result.add(f.apply(x));
        return List.copyOf(result);
    }
    private static List<String> strings(JsonObject o, String k) {
        return arr(o,k,e -> e.isJsonPrimitive() ? e.getAsString() : "");
    }
    private static List<String> safeStrings(JsonObject o,String key) {
        JsonElement a=o.get(key); if(a==null || !a.isJsonArray()) return List.of();
        List<String> out=new ArrayList<>(); for(JsonElement e:a.getAsJsonArray())
            if(e.isJsonPrimitive() && e.getAsJsonPrimitive().isString()) out.add(e.getAsString());
        return List.copyOf(out);
    }
    private static String safeString(JsonObject o,String key) {
        JsonElement e=o.get(key); return e!=null && e.isJsonPrimitive() && e.getAsJsonPrimitive().isString()?e.getAsString():null;
    }
    private static Model.ConsoleEntry console(JsonElement e) {
        JsonObject o=e!=null && e.isJsonObject()?e.getAsJsonObject():new JsonObject();
        List<Model.ConsoleCommand> commands=new ArrayList<>(); JsonElement a=o.get("commands");
        if(a!=null && a.isJsonArray()) for(JsonElement x:a.getAsJsonArray()) if(x.isJsonObject()) {
            JsonObject c=x.getAsJsonObject(); commands.add(new Model.ConsoleCommand(safeString(c,"line"),safeString(c,"state"),safeString(c,"said"),safeString(c,"ref"),safeString(c,"run")));
        }
        return new Model.ConsoleEntry(safeString(o,"id"),safeString(o,"at"),safeString(o,"question"),safeString(o,"text"),safeString(o,"problem"),List.copyOf(commands),safeString(o,"project"),safeString(o,"projectDir"));
    }
    public static Model.ConsoleEntry consoleAnswer(String text) { return console(parse(text)); }
    public static List<Model.ConsoleEntry> consoleHistory(String text) {
        JsonElement e=parse(text); if(!e.isJsonArray()) return List.of();
        List<Model.ConsoleEntry> out=new ArrayList<>(); for(JsonElement x:e.getAsJsonArray()) if(x.isJsonObject()) out.add(console(x)); return List.copyOf(out);
    }
    private static Model.FileRef file(JsonElement e) {
        JsonObject o=obj(e); return new Model.FileRef(s(o,"what"),s(o,"path"));
    }
    private static Model.Chat chat(JsonElement e) {
        if(e==null || !e.isJsonObject()) return null;
        JsonObject o=e.getAsJsonObject(); return new Model.Chat(s(o,"session"),s(o,"chat"),s(o,"title"));
    }
    private static Model.Air air(JsonElement e) {
        if(e==null || !e.isJsonObject()) return null;
        JsonObject o=e.getAsJsonObject(); return new Model.Air(s(o,"controller"),chat(o.get("mainChat")),safeString(o,"agent"),b(o,"asks"));
    }
    private static Model.Step step(JsonElement e) {
        JsonObject o=obj(e);
        return new Model.Step(s(o,"step"),s(o,"title"),s(o,"kind"),s(o,"by"),s(o,"phase"),
            s(o,"state"),s(o,"word"),i(o,"attempt"),s(o,"started"),s(o,"ended"),s(o,"error"),
            s(o,"progress"),s(o,"result"),arr(o,"files",Parser::file),d(o,"x"),d(o,"y"),d(o,"w"),d(o,"h"),s(o,"where"),chat(o.get("air")),s(o,"outcome"),s(o,"onlyIf"),strings(o,"tools"),optionalInt(o,"wentBack"),optionalInt(o,"atMost"),safeString(o,"session"),safeString(o,"sessionNow"),safeStrings(o,"skills"),safeStrings(o,"instructions"),o.has("makes") && o.get("makes").isJsonArray()?safeStrings(o,"makes"):null,safeString(o,"card"),b(o,"bad"));
    }
    private static Model.Edge edge(JsonElement e) {
        if (!e.isJsonArray() || e.getAsJsonArray().size() != 2) throw new IllegalArgumentException("Bad edge");
        JsonArray a=e.getAsJsonArray(); return new Model.Edge(a.get(0).getAsString(),a.get(1).getAsString());
    }
    private static Model.Point point(JsonElement e) {
        if(!e.isJsonArray() || e.getAsJsonArray().size()!=2) throw new IllegalArgumentException("Bad point");
        try { return new Model.Point(e.getAsJsonArray().get(0).getAsDouble(),e.getAsJsonArray().get(1).getAsDouble()); }
        catch(RuntimeException ex) { throw new IllegalArgumentException("Bad point",ex); }
    }
    private static Model.Line line(JsonElement e) {
        JsonObject o=obj(e); return new Model.Line(s(o,"from"),s(o,"to"),b(o,"back"),arr(o,"points",Parser::point));
    }
    private static Model.Label label(JsonElement e) {
        JsonObject o=obj(e); return new Model.Label(s(o,"step"),d(o,"x"),d(o,"y"),s(o,"text"),b(o,"end"));
    }
    private static Model.Question question(JsonElement e) {
        JsonObject o=obj(e); JsonElement choices=o.get("choices");
        return new Model.Question(s(o,"id"),s(o,"text"),choices == null || choices.isJsonNull() ? null : strings(o,"choices"),b(o,"required"),
            objects(o,"items",x->new Model.Finding(safeString(x,"id"),Objects.toString(safeString(x,"text"),""))).stream().filter(x->x.id()!=null).toList());
    }
    private static List<Model.Choice> choices(JsonObject o) {
        JsonElement a=o.get("choices");if(a==null || !a.isJsonArray())return List.of();
        List<Model.Choice> result=new ArrayList<>();for(JsonElement e:a.getAsJsonArray())if(e.isJsonObject()) {
            String label=safeString(e.getAsJsonObject(),"label"),words=safeString(e.getAsJsonObject(),"words");
            if(label!=null && words!=null && !words.isBlank())result.add(new Model.Choice(label,words));
        }return List.copyOf(result);
    }
    private static Model.Item item(JsonElement e) {
        JsonObject o=obj(e);
        return new Model.Item(s(o,"gate"),s(o,"title"),i(o,"round"),arr(o,"questions",Parser::question),strings(o,"actions"),
            s(o,"question"),s(o,"step"),s(o,"text"),b(o,"blocking"),s(o,"proposal"),s(o,"failed"),s(o,"error"),i(o,"attempts"),arr(o,"files",Parser::file),b(o,"plan"),o.has("starts")?strings(o,"starts"):null,strings(o,"again"),choices(o),safeString(o,"about"),o.has("clash") && !o.get("clash").isJsonNull(),
            context(o),b(o,"plan") && o.has("steps")?review(o):null);
    }
    /** Fields that came later than the rest: one with a wrong form is left out, it never hides the question itself. */
    private static <T> List<T> objects(JsonObject o,String key,Function<JsonObject,T> read) {
        JsonElement a=o.get(key);
        if(a==null || !a.isJsonArray()) return List.of();
        List<T> out=new ArrayList<>();
        for(JsonElement e:a.getAsJsonArray()) if(e.isJsonObject()) out.add(read.apply(e.getAsJsonObject()));
        return List.copyOf(out);
    }
    private static Model.Context context(JsonObject o) {
        JsonObject asker=o.get("asker")!=null && o.get("asker").isJsonObject()?o.getAsJsonObject("asker"):new JsonObject();
        return new Model.Context(safeString(asker,"title"),safeString(asker,"place"),safeString(o,"why"),
            objects(o,"effects",x->new Model.Effect(safeString(x,"answer"),safeString(x,"text"))).stream().filter(x->x.text()!=null).toList(),
            objects(o,"background",x->new Model.Background(safeString(x,"title"),Objects.toString(safeString(x,"text"),""),safeString(x,"path"),b(x,"more"))));
    }
    private static Model.Review review(JsonObject o) {
        return new Model.Review(objects(o,"steps",x->new Model.PlanStep(safeString(x,"step"),safeString(x,"title"),safeString(x,"kind"),safeString(x,"by"),safeString(x,"task"),
            safeStrings(x,"after"),safeString(x,"onlyIf"),safeString(x,"back"))),safeStrings(o,"decides"),safeString(o,"costs"),safeStrings(o,"changed"));
    }
    private static List<Model.Talk> talk(JsonObject o) {
        return objects(o,"talk",x->new Model.Talk(safeString(x,"who"),Objects.toString(safeString(x,"text"),"")));
    }
    private static Model.Workspace workspace(JsonElement e) {
        if(e==null || !e.isJsonObject()) return null;
        JsonObject o=e.getAsJsonObject();
        return new Model.Workspace(safeString(o,"folder"),safeString(o,"title"),safeString(o,"about"),safeString(o,"plan"),safeString(o,"project"),safeString(o,"task"),safeString(o,"needs"),safeStrings(o,"notes"),talk(o),b(o,"group"));
    }
    private static Model.Message message(JsonElement e) {
        JsonObject o=obj(e); return new Model.Message(s(o,"id"),s(o,"at"),s(o,"type"),s(o,"from"),s(o,"to"),
            s(o,"replyTo"),s(o,"text"),b(o,"blocking"),b(o,"open"),s(o,"delivered"));
    }
    private static Model.View view(JsonElement e) {
        JsonObject o=obj(e);
        return new Model.View(i(o,"viewVersion"),s(o,"title"),s(o,"status"),s(o,"statusWord"),d(o,"width"),d(o,"height"),
            arr(o,"steps",Parser::step),arr(o,"edges",Parser::edge),arr(o,"forMain",Parser::item),s(o,"run"),s(o,"runDir"),
            s(o,"project"),s(o,"created"),s(o,"updated"),l(o,"stateSeq"),b(o,"testAgents"),arr(o,"messages",Parser::message),b(o,"needsAir"),air(o.get("air")),o.has("lines") && !o.get("lines").isJsonNull()?arr(o,"lines",Parser::line):null,arr(o,"labels",Parser::label),
            safeString(o,"end"),workspace(o.get("workspace")));
    }
    public static Model.View view(String text) { return view(parse(text)); }
    public static Model.View view(Path file) throws IOException { return view(Files.readString(file,StandardCharsets.UTF_8)); }
    public static Model.Check check(String text) {
        JsonObject o=obj(parse(text)); JsonElement v=o.get("view");
        return new Model.Check(strings(o,"errors"),strings(o,"warnings"),v == null || v.isJsonNull() ? null : view(v));
    }
    public static Model.Home home(String text) {JsonObject o=obj(parse(text));return new Model.Home(safeString(o,"home"),safeString(o,"version"),safeString(o,"app"),safeString(o,"python"),safeString(o,"note"),safeStrings(o,"also"),safeStrings(o,"missing"));}
    public static Model.Hello hello(String text) {
        JsonObject o=obj(parse(text));
        return new Model.Hello(b(o,"first"),Objects.toString(safeString(o,"text"),""),
            objects(o,"offers",x->new Model.Offer(safeString(x,"id"),safeString(x,"label"))).stream().filter(x->x.id()!=null && x.label()!=null).toList());
    }
    public static List<Model.Demo> demos(String text) {
        JsonObject o=new JsonObject();
        o.add("demos",parse(text));
        return objects(o,"demos",x->new Model.Demo(safeString(x,"name"),safeString(x,"title"),safeString(x,"about"),b(x,"group"))).stream().filter(x->x.name()!=null).toList();
    }
    /** The answer of "workspace open". */
    public static Model.Workspace workspace(String text) {
        Model.Workspace value=workspace(parse(text));
        if(value==null || value.folder()==null) throw new IllegalArgumentException("Hoghm named no folder for it.");
        return value;
    }
    public static Model.MainChat mainChat(String text) {
        JsonObject o=obj(parse(text));
        return new Model.MainChat(safeString(o,"session"),safeString(o,"agent"),b(o,"listed"),safeString(o,"said"),b(o,"old"));
    }
    public static Model.Session session(String text) {
        JsonObject o=obj(parse(text)), air=o.get("air")!=null && o.get("air").isJsonObject()?o.getAsJsonObject("air"):null;
        Model.AirRef ref=air==null || safeString(air,"session")==null || safeString(air,"agent")==null?null:new Model.AirRef(safeString(air,"session"),safeString(air,"agent"));
        return new Model.Session(safeString(o,"agent"),safeString(o,"id"),safeString(o,"file"),ref,safeString(o,"note"));
    }
    public static Model.HelperChat helperChat(String text) {JsonObject o=obj(parse(text));return new Model.HelperChat(safeString(o,"session"),safeString(o,"agent"),b(o,"listed"));}
    public static List<Model.LibraryEntry> library(String text) {
        JsonObject o=obj(parse(text));List<Model.LibraryEntry> out=new ArrayList<>();
        Set<String> groups=new LinkedHashSet<>(List.of("agents","servers","examples","checks","pages","rules","skills","packages"));
        groups.addAll(o.keySet());  // a group that is new in Hoghm is shown, too
        for(String group:groups) {
            JsonElement a=o.get(group);if(a==null || !a.isJsonArray())continue;
            for(JsonElement e:a.getAsJsonArray())if(e.isJsonObject()) {JsonObject x=e.getAsJsonObject();out.add(new Model.LibraryEntry(group,safeString(x,"name"),safeString(x,"about"),safeString(x,"file"),safeString(x,"source"),safeString(x,"agent"),b(x,"onCall"),safeString(x,"rules"),safeString(x,"state"),
                safeString(x,"title"),safeString(x,"needs"),safeString(x,"workspace")));}
        }return List.copyOf(out);
    }
    public static List<Model.DoctorLine> doctor(String text) {
        JsonElement a=parse(text);if(!a.isJsonArray())throw new IllegalArgumentException("Expected doctor array");List<Model.DoctorLine> out=new ArrayList<>();
        for(JsonElement e:a.getAsJsonArray())if(e.isJsonObject()){JsonObject x=e.getAsJsonObject();JsonElement ok=x.get("ok");Boolean value=ok!=null && ok.isJsonPrimitive() && ok.getAsJsonPrimitive().isBoolean()?ok.getAsBoolean():null;out.add(new Model.DoctorLine(safeString(x,"name"),value,safeString(x,"text"),safeString(x,"fix")));}return List.copyOf(out);
    }
    public static List<Model.Run> runs(String text) {
        JsonElement e=parse(text); if (!e.isJsonArray()) throw new IllegalArgumentException("Expected runs array");
        List<Model.Run> out=new ArrayList<>();
        for (JsonElement x:e.getAsJsonArray()) { JsonObject o=obj(x); out.add(new Model.Run(s(o,"run"),s(o,"runDir"),s(o,"title"),
            s(o,"status"),s(o,"statusWord"),s(o,"controller"),s(o,"created"),s(o,"updated"),i(o,"forMain"),s(o,"problem"),b(o,"needsAir"),b(o,"hidden"),safeString(o,"end"))); }
        return List.copyOf(out);
    }
}

