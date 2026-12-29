package dev.hoghm.idea.core;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;

/** Argument arrays only: user words are supplied to the process on stdin. */
public final class Commands {
    private final String python;
    private final Path folder;
    private final String home;
    public Commands(String python, Path folder) { this(python,folder,null); }
    public Commands(String python,Path folder,String home) { this.python=Objects.requireNonNull(python);this.folder=folder;this.home=home; }
    public Path workingDirectory() { return folder; }
    public List<String> command(String... args) {
        List<String> out=new ArrayList<>(List.of(python,"-X","utf8","-B",folder.resolve("hoghm.py").toString()));
        out.addAll(List.of(args));if(home!=null && !home.isBlank()){out.add("--hoghm-home");out.add(home);} return List.copyOf(out);
    }
    /** pythonFolder: the Python that came along, or null: the one that runs this command. */
    public List<String> homeInstall(Path home,Path pythonFolder) {
        return pythonFolder==null?command("home","install","--hoghm-home",home.toString(),"--json"):command("home","install","--hoghm-home",home.toString(),"--python",pythonFolder.toString(),"--json");
    }
    public List<String> homeShow() {return command("home","show","--json");}
    public List<String> homeAdd(Path path) {return command("home","add",path.toString(),"--json");}
    public List<String> homeDrop(Path path) {return command("home","drop",path.toString(),"--json");}
    public List<String> helpersChat(Path project) {return command("helpers","chat","--json","--project",project.toString());}
    public List<String> ask(Path project) { return command("ask","-","--project",project.toString(),"--json"); }
    /** Since 0.6.0: stdin carries the words and what Hoghm had said above them. */
    public List<String> askHello(Path project) { return command("ask","--stdin-json","--project",project.toString(),"--json"); }
    public static String askJson(String words,String hello) {
        com.google.gson.JsonObject object=new com.google.gson.JsonObject();
        object.addProperty("words",words);
        object.addProperty("hello",Objects.toString(hello,""));
        return object.toString();
    }
    public List<String> hello(Path project) { return command("helpers","hello","--project",project.toString(),"--json"); }
    public List<String> helloAway(Path project) { return command("helpers","hello","--away","--project",project.toString(),"--json"); }
    public List<String> demos() { return command("demo","--list","--json"); }
    /** what: the name of a demo or an example, a folder, or a file that somebody has saved. */
    public List<String> openWorkspace(String what,Path project) { return command("workspace","open",what,"--project",project.toString(),"--json"); }
    /** Only a look: has Air "Codex + messages", and is it the version of this Hoghm? */
    public List<String> airChats() { return command("main","air","--show","--json"); }
    public List<String> mainChat(Path runOrWorkspace,Path project) { return command("main",runOrWorkspace.toString(),"--project",project.toString(),"--json"); }
    /** Only looks: no chat is made. */
    public List<String> mainShown(Path run,Path project) { return command("main",run.toString(),"--project",project.toString(),"--json","--show"); }
    public List<String> session(Path run,String step) { return command("session",run.toString(),step,"--json"); }
    /** One file with everything of a run. whole: with its workspace (0.6.0), else the package of 0.5. */
    public List<String> save(Path run,Path out,boolean whole,List<String> hide,List<String> allow) {
        List<String> a=new ArrayList<>(whole?List.of("workspace","save",run.toString()):List.of("export",run.toString(),"--results"));
        a.addAll(List.of("--out",out.toString()));
        for(String text:hide) a.addAll(List.of("--hide",text));
        for(String text:allow) a.addAll(List.of("--allow",text));
        return command(a.toArray(String[]::new));
    }
    public List<String> yes(Path project,String ref) { return command("yes",ref,"--project",project.toString(),"--json"); }
    public List<String> no(Path project,String ref) { return command("no",ref,"--project",project.toString(),"--json"); }
    public List<String> history(Path project) { return command("helpers","history","--json","--project",project.toString()); }
    public List<String> end(Path run,String step,String id) { return command("end",run.toString(),step,"--words","-","--message-id",id); }
    public List<String> byHand(Path run,String step,String id) { return command("by-hand",run.toString(),step,"--words","-","--message-id",id); }
    public List<String> library(Path project) {return command("library","--json","--project",project.toString());}
    public List<String> doctor(Path project) {return command("doctor","--project",project.toString(),"--json");}
    public List<String> fix(Path project,String name) {return command("fix",name,"--project",project.toString());}
    public List<String> clean(String action,List<String> paths) {
        if(!List.of("hide","unhide","delete").contains(action) || paths.size()>40 || paths.isEmpty())throw new IllegalArgumentException("Invalid cleanup request");
        List<String> a=new ArrayList<>();a.add(action);a.addAll(paths);if("delete".equals(action))a.add("--yes");return command(a.toArray(String[]::new));
    }
    public List<String> runs(Path project) { return command("runs","--project",project.toString(),"--json"); }
    public List<String> check(Path plan, Path project) { return command("check",plan.toString(),"--project",project.toString(),"--json"); }
    public List<String> run(Path plan, Path project, boolean test, long pid) {
        List<String> a=new ArrayList<>(List.of("run",plan.toString(),"--project",project.toString()));
        if(test) a.add("--test-agents"); a.add("--stop-with"); a.add(Long.toString(pid)); return command(a.toArray(String[]::new));
    }
    public List<String> demo(Path project, String name, boolean test, long pid) {
        List<String> a=new ArrayList<>(List.of("demo","--home",project.resolve(".hoghm").toString()));
        if(name!=null) { a.add("--name"); a.add(name); }
        if(test) a.add("--test-agents"); a.add("--stop-with"); a.add(Long.toString(pid)); return command(a.toArray(String[]::new));
    }
    public List<String> resume(Path run, long pid) { return command("resume",run.toString(),"--stop-with",Long.toString(pid)); }
    public List<String> reply(Path run,String message,String id) {
        return command("reply",run.toString(),message,"--words","-","--message-id",id);
    }
    public List<String> tell(Path run,String step,String id,boolean question) {
        if(question) return command("tell",run.toString(),step,"--words","-","--message-id",id,"--question");
        return command("tell",run.toString(),step,"--words","-","--message-id",id);
    }
    public List<String> answer(Path run,String gate,String action,String id) {
        return answer(run,gate,1,action,id);
    }
    public List<String> answer(Path run,String gate,int round,String action,String id) {
        return command("answer",run.toString(),gate,"--round",Integer.toString(round),"--action",action,"--stdin-json","--message-id",id);
    }
    /** A failed step as the end of its run. */
    public List<String> endFailed(Path run,String step,String id) {
        return command("answer",run.toString(),step,"--action","STOP","--words","-","--message-id",id);
    }
    public static String answerJson(String words, Map<String,String> answers) {
        com.google.gson.JsonObject object = new com.google.gson.JsonObject();
        object.addProperty("words", words);
        object.add("answers", new com.google.gson.Gson().toJsonTree(answers));
        return object.toString();
    }
    public List<String> action(String action,Path run) {
        if (!List.of("pause","unpause","stop").contains(action)) throw new IllegalArgumentException("Unknown action");
        return command(action,run.toString());
    }
    public List<String> guide(Path project) { return command("guide","--start-line","--project",project.toString()); }
    public List<String> decide(Path run,boolean approve,String id) { return command(approve?"approve":"decline",run.toString(),"--words","-","--message-id",id); }
    public List<String> open(Path run,String step) { return command("open",run.toString(),step); }
    public List<String> airResume(Path run) { return command("air-resume",run.toString()); }
    /** A command line for the user to paste into an Air chat. */
    public static String displayCommand(List<String> args) {
        return args.stream().map(Commands::quote).collect(java.util.stream.Collectors.joining(" "));
    }
    static String quote(String arg) { return quote(arg,System.getProperty("os.name","").startsWith("Windows")); }
    static String quote(String arg,boolean windows) {
        if(!windows) return arg.matches("[\\w@%+=:,./-]+")?arg:"'"+arg.replace("'","'\"'\"'")+"'";  // like Python's shlex.quote
        if(arg.isEmpty()) return "\"\"";
        if(arg.chars().noneMatch(c->Character.isWhitespace(c) || c=='\"')) return arg;
        StringBuilder b=new StringBuilder("\""); int slashes=0;
        for(char c:arg.toCharArray()) {
            if(c=='\\') { slashes++; continue; }
            if(c=='\"') { b.append("\\".repeat(slashes*2+1)).append(c); slashes=0; continue; }
            b.append("\\".repeat(slashes)).append(c); slashes=0;
        }
        return b.append("\\".repeat(slashes*2)).append('\"').toString();
    }
    public List<String> again(Path run,String step,String id) { return command("again",run.toString(),step,"--words","-","--message-id",id); }
    public List<String> getProject(String name) { return command("get",name); }
    public List<String> placeFine(Path run,String step,String place) { return command("places",run.toString(),step,"--fine",place,"--words","-"); }
    public List<String> placeDebug(Path run,String step,String place) { return command("places",run.toString(),step,"--debug",place); }
    public List<String> retry(Path run,String step) { return command("retry",run.toString(),step); }
    public static String messageId() { return "idea-" + System.currentTimeMillis() + "-" + UUID.randomUUID(); }
}
