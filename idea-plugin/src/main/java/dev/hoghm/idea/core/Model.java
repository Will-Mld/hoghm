package dev.hoghm.idea.core;

import java.util.List;

/** Values read from Hoghm; unknown fields are ignored. */
public final class Model {
    private Model() {}
    public record ConsoleCommand(String line,String state,String said,String ref,String run) {
        public ConsoleCommand(String line,String state,String said,String ref) { this(line,state,said,ref,null); }
    }
    public record ConsoleEntry(String id,String at,String question,String text,String problem,List<ConsoleCommand> commands,String project,String projectDir) {
        public ConsoleEntry(String id,String at,String question,String text,String problem,List<ConsoleCommand> commands){this(id,at,question,text,problem,commands,null,null);}
    }
    /** title, needs and workspace: only for examples, since 0.6.0. */
    public record LibraryEntry(String group,String name,String about,String file,String source,String agent,boolean onCall,String rules,String state,String title,String needs,String workspace) {
        public String shownName() { return title==null || title.isBlank()?name:title; }
    }
    /** Hoghm's first words; first: the panel opens with them. */
    public record Hello(boolean first,String text,List<Offer> offers) {}
    public record Offer(String id,String label) {}
    /** group: with real agents its agents are chats in Air, together in one group. */
    public record Demo(String name,String title,String about,boolean group) {}
    public record Talk(String who,String text) {}
    /** project: where its plan works; notes: what the user should know before it starts. */
    public record Workspace(String folder,String title,String about,String plan,String project,String task,String needs,List<String> notes,List<Talk> talk,boolean group) {}
    /** old: Air starts another version of "Codex + messages" than the one of this Hoghm. */
    public record MainChat(String session,String agent,boolean listed,String said,boolean old) {}
    /** Where a chat is kept. air: null = Air can't show it now, and note says why. */
    public record Session(String agent,String id,String file,AirRef air,String note) {}
    public record AirRef(String session,String agent) {}
    public record Home(String home,String version,String app,String python,String note,List<String> also,List<String> missing) {}
    public record HelperChat(String session,String agent,boolean listed) {}
    public record DoctorLine(String name,Boolean ok,String text,String fix) {}
    public record FileRef(String what, String path) {}
    public record Chat(String session, String chat, String title) {}
    /** asks: Air asks the user about the group of this run, or will do it soon. */
    public record Air(String controller, Chat mainChat,String agent,boolean asks) { public Air(String controller,Chat mainChat){this(controller,mainChat,null,false);} }
    public record Step(String step, String title, String kind, String by, String phase,
                       String state, String word, int attempt, String started, String ended,
                       String error, String progress, String result, List<FileRef> files,
                       double x, double y, double w, double h, String where, Chat air,
                       String outcome, String onlyIf, List<String> tools, Integer wentBack, Integer atMost, String session, String sessionNow, List<String> skills, List<String> instructions, List<String> makes, String card, boolean bad) {
        public Step(String step, String title, String kind, String by, String phase, String state, String word, int attempt, String started, String ended, String error, String progress, String result, List<FileRef> files, double x, double y, double w, double h, String where, Chat air) {
            this(step,title,kind,by,phase,state,word,attempt,started,ended,error,progress,result,files,x,y,w,h,where,air,null,null,List.of(),null,null,null,null,List.of(),List.of(),null,null,false);
        }
    }
    public record Point(double x, double y) {}
    public record Line(String from, String to, boolean back, List<Point> points) {}
    public record Label(String step, double x, double y, String text, boolean end) {
        public Label(double x, double y, String text, boolean end) { this(null,x,y,text,end); }
    }
    public record Edge(String from, String to) {}
    public record Choice(String label,String words) {}
    public record Finding(String id,String text) {}
    public record Question(String id, String text, List<String> choices, boolean required, List<Finding> items) {
        public Question(String id, String text, List<String> choices, boolean required) { this(id,text,choices,required,List.of()); }
    }
    public record Effect(String answer,String text) {}
    public record Background(String title,String text,String path,boolean more) {}
    /** What a question is about; all of it can be missing in runs of older versions. */
    public record Context(String asker,String place,String why,List<Effect> effects,List<Background> background) {
        public static final Context NONE=new Context(null,null,null,List.of(),List.of());
        public String effect(String answer) {
            return effects.stream().filter(e->answer!=null && answer.equals(e.answer())).map(Effect::text).findFirst().orElse(null);
        }
    }
    public record PlanStep(String step,String title,String kind,String by,String task,List<String> after,String onlyIf,String back) {}
    /** What a plan will do, before it starts. Null in runs of older versions. */
    public record Review(List<PlanStep> steps,List<String> decides,String costs,List<String> changed) {}
    public record Item(String gate, String title, int round, List<Question> questions,
                       List<String> actions, String question, String step, String text,
                       boolean blocking, String proposal, String failed, String error,
                       int attempts, List<FileRef> files, boolean plan, List<String> starts, List<String> again, List<Choice> choices, String about, boolean clash,
                       Context context, Review review) {
        public Item(String gate, String title, int round, List<Question> questions, List<String> actions, String question, String step, String text, boolean blocking, String proposal, String failed, String error, int attempts, List<FileRef> files) {
            this(gate,title,round,questions,actions,question,step,text,blocking,proposal,failed,error,attempts,files,false,List.of(),List.of(),List.of(),null,false,Context.NONE,null);
        }
        public String kind() {
            if (plan) return "plan";
            if (gate != null) return "gate";
            if (question != null) return "question";
            if (failed != null) return "failed";
            if (proposal != null) return "proposal";
            return "unknown";
        }
        public String key() {
            return switch (kind()) {
                case "plan" -> "plan";
                case "gate" -> "gate:" + gate + ":" + round;
                case "question" -> "question:" + question;
                case "failed" -> "failed:" + failed + ":" + attempts;
                case "proposal" -> "proposal:" + proposal;
                default -> "unknown";
            };
        }
    }
    public record Message(String id, String at, String type, String from, String to,
                          String replyTo, String text, boolean blocking, boolean open,
                          String delivered) {}
    public record View(int viewVersion, String title, String status, String statusWord, double width, double height,
                       List<Step> steps, List<Edge> edges, List<Item> forMain, String run,
                       String runDir, String project, String created, String updated,
                       long stateSeq, boolean testAgents, List<Message> messages, boolean needsAir, Air air,
                       List<Line> lines, List<Label> labels, String end, Workspace workspace) {
        public View(int viewVersion, String title, String status, String statusWord, double width, double height, List<Step> steps, List<Edge> edges, List<Item> forMain, String run, String runDir, String project, String created, String updated, long stateSeq, boolean testAgents, List<Message> messages, boolean needsAir, Air air) {
            this(viewVersion,title,status,statusWord,width,height,steps,edges,forMain,run,runDir,project,created,updated,stateSeq,testAgents,messages,needsAir,air,null,List.of(),null,null);
        }
        public boolean newer() { return viewVersion > 1; }
    }
    public record Run(String run, String runDir, String title, String status, String statusWord, String controller,
                      String created, String updated, int forMain, String problem, boolean needsAir, boolean hidden, String end) {
        public Run(String run, String runDir, String title, String status, String statusWord, String controller, String created, String updated, int forMain, String problem) {
            this(run,runDir,title,status,statusWord,controller,created,updated,forMain,problem,false,false,null);
        }
        public Run(String run,String runDir,String title,String status,String statusWord,String controller,String created,String updated,int forMain,String problem,boolean needsAir) {this(run,runDir,title,status,statusWord,controller,created,updated,forMain,problem,needsAir,false,null);}
        public boolean ended() { return "DONE".equals(status) || "ENDED_BY_MAIN".equals(status); }
        public boolean canContinue() { return "gone".equals(controller) && !ended() && !"DAMAGED".equals(status); }
        public String displayStatus() {
            String word = statusWord == null ? status : Presentation.you(statusWord);
            return word + (!"alive".equals(controller) && ("RUNNING".equals(status) || "WAITING_FOR_MAIN".equals(status) || "PAUSED".equals(status)) ? " (not running)" : "");
        }
    }
    public record Check(List<String> errors, List<String> warnings, View view) {
        public boolean valid() { return errors.isEmpty() && view != null; }
    }
}
