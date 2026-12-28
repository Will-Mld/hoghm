package dev.hoghm.idea.core;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;

public final class CoreChecks {
    private static int checks;
    private static final Path ROOT=Path.of(System.getProperty("hoghm.plugin"));
    private static final Path HOME=ROOT.resolveSibling("app");
    private static final String PY=System.getProperty("hoghm.python");
    private static void ok(boolean b,String label) { checks++; if(!b) throw new AssertionError(label); System.out.println("PASS " + label); }
    private static String sample(String name) throws IOException { return Files.readString(ROOT.resolve("samples").resolve(name),StandardCharsets.UTF_8); }
    private static void systems() throws Exception {
        for(String p:List.of("C:\\work\\x","C:/work/x")) ok(PanelRules.local(p,true),"a project on Windows "+p);
        for(String p:List.of("\\\\wsl$\\Ubuntu\\x","//wsl.localhost/Ubuntu/x","\\\\WSL.LOCALHOST\\U","//server/share/x","/lin")) ok(!PanelRules.local(p,true),"no project for Windows "+p);
        ok(PanelRules.local("/mac/work",false) && PanelRules.local("/lin",false) && !PanelRules.local(null,false) && !PanelRules.local(null,true),"projects on Linux and macOS");
        ok(new Commands("p",Path.of("a")).homeInstall(Path.of("h"),null).stream().noneMatch("--python"::equals),"without a Python that came along the home takes the one that runs");
        ok(Commands.quote("/a/R&D's $x",false).equals("'/a/R&D'\"'\"'s $x'") && Commands.quote("/a/b-c.d",false).equals("/a/b-c.d") && Commands.quote("C:\\a b",true).equals("\"C:\\a b\""),"a command to paste, for each system");
        ok(SystemPython.good(PY) && !SystemPython.good("no-such-python-here"),"a good Python and none");
        if(!System.getProperty("os.name","").startsWith("Windows")) {
            List<Path> linux=SystemPython.places("/my/bin:relative:/usr/bin","/lin",false), mac=SystemPython.places("/usr/bin:/bin","/mac",true);
            ok(linux.getFirst().equals(Path.of("/my/bin/python3")) && linux.contains(Path.of("/usr/bin/python3")) && linux.contains(Path.of("/lin/.local/bin/python3")) && linux.stream().allMatch(Path::isAbsolute),"the user's PATH comes first");
            ok(mac.stream().noneMatch(x->x.startsWith("/usr/bin")) && mac.contains(Path.of("/opt/homebrew/bin/python3")) && !SystemPython.places(null,"/h",true).isEmpty(),"macOS: not Apple's stand-in");
            Path d=Files.createTempDirectory("hoghm-python"), old=d.resolve("python3"), fine=d.resolve("python3.13");
            try {
                Path link=d.resolve("link"); Files.createSymbolicLink(link,d);
                ok(PanelRules.standsStill("Saved. No controller is working on this run now; it takes the message at: resume") && !PanelRules.standsStill("Saved.") && !PanelRules.standsStill(null),"after an OK Hoghm says whether the run must be started");
                ok(PanelRules.same(link.toString(),d.toString()) && !PanelRules.same(link.toString(),"/no/such"),"a folder behind a link is the same one"); Files.delete(link);
                Files.writeString(old,"#!/bin/sh\necho False\n"); Files.writeString(fine,"#!/bin/sh\necho True\n");
                ok(old.toFile().setExecutable(true) && fine.toFile().setExecutable(true) && fine.equals(SystemPython.find(List.of(d,d.resolve("none"),old,fine))),"an old Python is passed over");
                ok(SystemPython.find(List.of(old))==null,"only an old one is none");
                Runner.environment=env->Runner.asInTerminal(env,Map.of("HOGHM_CHECK","from the shell"),"/ide");
                ok(Runner.shortCommand(List.of("/bin/sh","-c","echo $HOGHM_CHECK"),d,null,Duration.ofSeconds(20)).stdout().strip().equals("from the shell"),"programs get the environment of the user's shell");
                Map<String,String> env=new HashMap<>(Map.of("LD_LIBRARY_PATH","/ide/lib:/my/lib:/idea2/lib","PATH","/bin","FONTCONFIG_FILE","/ide/x"));
                Runner.asInTerminal(env,Map.of("PATH","/shell"),"/ide");
                ok(env.equals(Map.of("LD_LIBRARY_PATH","/my/lib:/idea2/lib","PATH","/shell")),"IDEA's own libraries are not for other programs");
                env.put("LD_LIBRARY_PATH","/ide/lib"); Runner.asInTerminal(env,Map.of(),"/ide"); ok(!env.containsKey("LD_LIBRARY_PATH"),"only IDEA's libraries: none");
            } finally { Runner.environment=env->{}; for(Path x:List.of(old,fine,d)) Files.deleteIfExists(x); }
        }
    }
    private static void parsing() throws Exception {
        for(String name:List.of("view-running.json","view-question.json","view-gate.json","view-done.json","view-failed-and-proposal.json")) {
            Model.View v=Parser.view(sample(name)); ok(!v.steps().isEmpty() && v.viewVersion()==1,"sample "+name);
        }
        Model.View loops=Parser.view(sample("view-loops.json"));
        ok(loops.lines()!=null && loops.lines().stream().anyMatch(Model.Line::back) && !loops.labels().isEmpty(),"loop lines and labels parse");
        ok(loops.labels().stream().allMatch(x->x.step()!=null),"each label names its step");
        Model.View labels=Parser.view("{\"labels\":[{\"text\":\"old\"},{\"step\":null}]}");
        ok(labels.labels().stream().allMatch(x->x.step()==null),"missing and null label step");
        Model.Step loop=loops.steps().stream().filter(x->"hoghm-loop-tests".equals(x.step())).findFirst().orElseThrow();
        ok(loop.wentBack()==3 && loop.atMost()==3 && loops.steps().stream().anyMatch(x->"judge is clean".equals(x.onlyIf())) && loops.steps().stream().anyMatch(x->"FAIL".equals(x.outcome())),"loop step fields parse");
        Model.View old=Parser.view(sample("view-gate.json")); ok(old.lines()==null && old.labels().isEmpty() && old.steps().getFirst().tools().isEmpty(),"old optional fields absent");
        Model.View nullable=Parser.view("{\"lines\":null,\"labels\":null,\"steps\":[{\"tools\":null,\"wentBack\":null,\"atMost\":{}}]}");
        ok(nullable.lines()==null && nullable.steps().getFirst().wentBack()==null && nullable.steps().getFirst().atMost()==null,"null and wrong scalar types");
        for(String bad:List.of("{\"lines\":{}}","{\"labels\":4}","{\"steps\":[{\"tools\":{}}]}","{\"lines\":[{\"points\":[[1]]}]}")) {
            boolean rejected=false; try {Parser.view(bad);} catch(IllegalArgumentException ex) {rejected=true;} ok(rejected,"wrong collection types rejected");
        }
        for(int count:List.of(2,6,4)) {
            Model.Line line=loops.lines().stream().filter(x->x.points().size()==count).findFirst().orElseThrow();
            java.awt.geom.PathIterator path=Geometry.line(line,0.5).getPathIterator(null); double[] coords=new double[6];
            ok(path.currentSegment(coords)==java.awt.geom.PathIterator.SEG_MOVETO && coords[0]==line.points().getFirst().x()*0.5 && coords[1]==line.points().getFirst().y()*0.5,"line geometry starts scaled "+count);
            int curve=0; double x=0,y=0; while(!path.isDone()) {int type=path.currentSegment(coords); int idx=type==java.awt.geom.PathIterator.SEG_CUBICTO?4:type==java.awt.geom.PathIterator.SEG_QUADTO?2:0; if(type==java.awt.geom.PathIterator.SEG_QUADTO || type==java.awt.geom.PathIterator.SEG_CUBICTO) curve++; x=coords[idx];y=coords[idx+1];path.next();}
            ok(curve>0 && x==line.points().getLast().x()*0.5 && y==line.points().getLast().y()*0.5,"line geometry ends scaled with curves "+count);
        }
        ok(Parser.runs(sample("runs.json")).size()==1,"runs sample");
        ok(Parser.runs(sample("runs-two.json")).size()==2,"runs two sample");
        ok(Parser.check(sample("check-good.json")).valid(),"good check sample");
        ok(!Parser.check(sample("check-refused.json")).valid(),"refused check sample");
        Model.View future=Parser.view(sample("view-gate.json").replace("\"viewVersion\": 1","\"viewVersion\": 7, \"newField\": {\"x\":1}"));
        ok(future.newer() && !future.steps().isEmpty(),"future version and unknown fields");
        for(String bad:List.of("","{\"steps\": [")) { boolean failed=false; try { Parser.view(bad); } catch(IllegalArgumentException e) { failed=true; } ok(failed,"invalid JSON rejected"); }
        boolean missing=false; try { Parser.view(ROOT.resolve("samples/absent-view.json")); } catch(IOException e) { missing=true; } ok(missing,"missing file retry");
        Model.View airView=Parser.view("{\"viewVersion\":1,\"needsAir\":true,\"air\":{\"controller\":\"hoghm-abcd\",\"mainChat\":{\"session\":\"main-session\",\"chat\":\"codex-main\"}},\"steps\":[{\"step\":\"a\",\"where\":\"air\",\"air\":{\"session\":\"session-a\",\"chat\":\"codex-a\",\"title\":\"The chat\"}}],\"forMain\":[{\"plan\":true,\"title\":\"My plan\",\"text\":\"Start this plan?\"}]}");
        Model.Item plan=airView.forMain().getFirst();
        ok(airView.needsAir() && airView.air().mainChat().chat().equals("codex-main") && airView.steps().getFirst().air().title().equals("The chat"),"Air view and step fields");
        ok(plan.kind().equals("plan") && TurnRules.urgent(plan) && Selection.first(List.of(plan)).orElseThrow()==plan,"plan is urgent");
        NoticeTracker planNotices=new NoticeTracker();ok(planNotices.item("run",plan,true) && !planNotices.item("run",plan,true),"plan notification once");
        ok(Parser.runs("[{\"needsAir\":true}]").getFirst().needsAir(),"runs needsAir");
        Model.Item starts=Parser.view("{\"forMain\":[{\"gate\":\"g\",\"starts\":[\"Publish\"]}]}").forMain().getFirst();
        ok(starts.starts().equals(List.of("Publish")),"gate Continue starts");
        ok(Presentation.pictureHeight(400,300,250,true)==150 && Presentation.pictureHeight(400,300,390,true)==100 && Presentation.pictureHeight(400,300,100,true)==220 && Presentation.pictureHeight(400,300,390,false)==220 && Presentation.pictureHeight(400,40,390,true)==40,"picture yields to turn within old and minimum bounds");
        ok(Presentation.editorRows(150,25,16,70,16)==2 && Presentation.editorRows(142,25,16,70,16)==1,"editor rows leave header text and buttons room");
        ok(Presentation.compact(170) && Presentation.compact(259) && !Presentation.compact(260),"compact layout threshold");
        ok(Math.abs(Geometry.compactScale(800,150,1000,200)-0.75)<0.001 && Geometry.compactScale(100,40,1000,200)==0.55,"compact picture fits height with minimum scale");
        Commands commands=new Commands(PY,HOME);Path r=Path.of("C:\\project space\\run");
        ok(commands.guide(r).containsAll(List.of("guide","--start-line","--project")),"guide command");
        ok(commands.decide(r,true,"id").containsAll(List.of("approve","--words","-","--message-id")) && commands.decide(r,false,"id").contains("decline"),"plan commands use stdin");
        ok(commands.again(r,"step","id").containsAll(List.of("again","step","--words","-","--message-id")),"redo work uses stdin");
        ok(commands.open(r,"main").containsAll(List.of("open","main")) && Commands.displayCommand(commands.airResume(r)).contains(Commands.quote("C:\\project space\\run")) && !Commands.quote("a b").equals("a b"),"open and quoted Air resume commands");
        Model.View failed=Parser.view(sample("view-failed-and-proposal.json"));
        ok(Selection.first(failed.forMain()).orElseThrow().kind().equals("failed"),"failed beats proposal");
        Model.Item gate=Parser.view(sample("view-gate.json")).forMain().getFirst();
        Model.Item question=Parser.view(sample("view-question.json")).forMain().getFirst();
        ok(Selection.first(List.of(failed.forMain().getLast(),question)).orElseThrow()==question,"blocking question beats proposal");
        Selection.Drafts drafts=new Selection.Drafts(); drafts.put("run-a",gate,"half text");
        Model.Item next=new Model.Item(gate.gate(),gate.title(),gate.round()+1,gate.questions(),gate.actions(),null,null,null,false,null,null,null,0,List.of());
        ok(drafts.get("run-a",gate).equals("half text") && drafts.get("run-a",next).isEmpty() && drafts.get("run-b",gate).isEmpty(),"draft belongs to run and gate round");
        NoticeTracker notices=new NoticeTracker();
        ok(!notices.item("a",gate,false) && notices.item("a",gate,true) && !notices.item("a",gate,true) && notices.item("a",next,true),"notifications once per live item and round");
        Model.Run stopped=Parser.runs(sample("runs-two.json")).getFirst();
        ok(TurnRules.canContinue(stopped) && !TurnRules.active(stopped),"gone controller permits continue but not send");
        var free=new Model.Question("q1","First",null,true); var free2=new Model.Question("q2","Second",null,true);
        var multiple=new Model.Item("g","Gate",1,List.of(free,free2),List.of("RESUME"),null,null,null,false,null,null,null,0,List.of());
        ok(TurnRules.words(multiple,Map.of("q1","one","q2","two"),"","Continue").equals("First: one\nSecond: two"),"compose multiple free gate answers");
        ok(TurnRules.words(gate,Map.of(),"","Continue").equals("Continue"),"empty gate falls back to button label");
        ok(!notices.item("a",failed.forMain().getLast(),true),"proposal does not notify as urgent");
        com.google.gson.JsonObject large=new com.google.gson.JsonObject(); large.addProperty("viewVersion",1);
        com.google.gson.JsonArray manySteps=new com.google.gson.JsonArray(), manyMessages=new com.google.gson.JsonArray();
        for(int n=0;n<60;n++) { com.google.gson.JsonObject x=new com.google.gson.JsonObject(); x.addProperty("step","s"+n); x.addProperty("w",220); x.addProperty("h",74); manySteps.add(x); }
        for(int n=0;n<100;n++) { com.google.gson.JsonObject x=new com.google.gson.JsonObject(); x.addProperty("id","m"+n); x.addProperty("text","x".repeat(8000)); manyMessages.add(x); }
        large.add("steps",manySteps); large.add("messages",manyMessages); Model.View largeView=Parser.view(large.toString());
        ok(largeView.steps().size()==60 && largeView.messages().size()==100 && largeView.messages().getLast().text().length()==8000,"60 steps and 100 long messages");
        ok(Presentation.time("2026-12-15T19:26:00Z",java.time.ZoneId.of("Asia/Yerevan")).equals("15 Dec 23:26"),"run time uses local zone");
        Model.Item proposal=failed.forMain().getLast();
        ok(Presentation.shown(failed.forMain(),proposal.key(),true)==proposal && Presentation.moreUrgent(failed.forMain(),proposal)==1 && Presentation.shown(failed.forMain(),proposal.key(),false).kind().equals("failed"),"unsent draft keeps current item and reports more urgent");
        ok(!Presentation.expired(1000,20999) && Presentation.expired(1000,21000) && !Presentation.expired(0,999999),"pending timeout starts after acceptance");
        Model.Run stale=Parser.runs(sample("runs-two.json")).getFirst();Model.Run newest=Presentation.current(stale,Parser.view(sample("view-done.json")));
        ok("DONE".equals(newest.status()) && newest.forMain()==0 && newest.controller().equals(stale.controller()),"view is source of current state and list supplies liveness");
        ok(Presentation.detail(stale,java.time.ZoneId.of("UTC")).contains("needs you"),"run detail includes needs you");
        for(String state:List.of("RUNNING","WAITING_FOR_MAIN","PAUSED","STOPPED","DONE","ENDED_BY_MAIN","DAMAGED")) {
            Model.Run row=new Model.Run("r","p","title",state,"word","gone",null,null,0,null);
            boolean needs=List.of("RUNNING","WAITING_FOR_MAIN","PAUSED").contains(state);
            ok(row.displayStatus().equals("word"+(needs?" (not running)":"")),"not-running suffix for "+state);
        }
        Model.Run live=new Model.Run("live","a","Live","RUNNING","running","alive",null,null,0,null);
        Model.Run attention=new Model.Run("wait","b","Wait","STOPPED","stopped","gone",null,null,1,null);
        Model.Run finished=new Model.Run("done","c","Done","DONE","done","gone",null,null,0,null);
        ok(Dashboard.visible(live) && Dashboard.visible(attention) && !Dashboard.visible(finished),"dashboard includes live and stopped attention, excludes completed");
        Model.View activeView=Parser.view("{\"statusWord\":\"running\",\"steps\":[{\"step\":\"a\",\"title\":\"Implementation\",\"state\":\"RUNNING\",\"word\":\"running\"},{\"step\":\"b\",\"title\":\"Tests\",\"state\":\"ASKING\",\"word\":\"asks Main\"}]}");
        ok(Dashboard.activity(live,activeView).contains("Implementation") && Dashboard.activity(live,activeView).contains("Tests") && Dashboard.activity(attention,activeView).contains("Stopped"),"dashboard shows concurrent activity and stopped status");
        ok(Dashboard.activity(live,null).contains("Loading"),"dashboard handles a view not yet available");
        Model.Run damaged=new Model.Run("bad","x","bad","DAMAGED","damaged","gone",null,null,0,"problem");ok(!damaged.canContinue(),"damaged run cannot continue");
        Errors feedback=new Errors(); feedback.listFailed("list bad"); feedback.actionFailed("start bad");feedback.listSucceeded();
        ok(feedback.display().equals("start bad"),"successful list keeps action error");feedback.actionSucceeded();ok(feedback.display().isEmpty(),"successful action clears action error");
        feedback.actionFailed("existing");feedback.initializeSelection("a");ok(feedback.display().equals("existing"),"automatic initial selection keeps action error");feedback.actionSucceeded();
        feedback.select("a");feedback.actionFailed("failure");feedback.select("a");ok(feedback.display().equals("failure"),"same selection keeps action error");feedback.select("b");ok(feedback.display().isEmpty(),"new run clears action error");
        Map<String,Long> waiting=new HashMap<>();waiting.put("a\0q",10L);waiting.put("b\0q",20L);Map<String,String> errors=new HashMap<>();errors.put("a\0q","failed");
        Presentation.forgetGone(waiting,errors,"a","alive");ok(waiting.size()==2 && errors.size()==1,"live controller keeps pending");
        Presentation.forgetGone(waiting,errors,"a","gone");ok(!waiting.containsKey("a\0q") && waiting.containsKey("b\0q") && errors.isEmpty(),"gone controller clears only its pending and messages");
        Model.Step step=future.steps().getFirst();
        ok(Geometry.scale(2168,2168)==1 && Geometry.scale(100,2168)==0.6 && Geometry.box(step,0.6).getX()==step.x()*0.6,"geometry 60 and 100 percent");
    }
    private static void panel021() {
        Model.View v=Parser.view("""
          {"steps":[{"step":"merge","title":"Codex makes one list","kind":"agent","makes":["C:/missing.txt"],"files":[{"what":"result","path":"C:/old.txt"}]},{"step":"old","files":[{"what":"result","path":"C:/old.txt"}]},{"step":"none","makes":[],"files":[{"what":"result","path":"C:/old.txt"}]}],
           "forMain":[{"question":"q","step":"merge","text":"Full","about":"Short","clash":["a","b"],"choices":[{"label":"Continue","words":"CONTINUE"},{"label":"Again","words":"AGAIN merge"}]}]}
          """);
        Model.Item item=v.forMain().getFirst();
        ok(item.clash() && "Short".equals(item.about()) && item.choices().size()==2,"parse clash choices and about");
        ok(TurnRules.choiceWords(item.choices().getFirst(),"").equals("CONTINUE") && TurnRules.choiceWords(item.choices().getLast(),"  fix this  ").equals("AGAIN merge:   fix this  "),"choice words with optional input");
        ok(TurnRules.resultPaths(v.steps().get(0)).equals(List.of("C:/missing.txt")) && TurnRules.resultPaths(v.steps().get(1)).equals(List.of("C:/old.txt")) && TurnRules.resultPaths(v.steps().get(2)).isEmpty(),"makes present, missing and empty");
        ok(TurnRules.stepTitle(v,"merge").equals("Codex makes one list") && TurnRules.stepTitle(v,"unknown").equals("unknown"),"step title and fallback");
        ok("$text".equals(TurnRules.footerEditor(item)),"question has footer editor");
        Model.View gates=Parser.view("""
          {"forMain":[{"gate":"a","questions":[{"id":"q","text":"Explain"}]},{"gate":"b","questions":[{"id":"q","text":"Choose","choices":["yes"]}]},{"gate":"c","questions":[{"id":"q1"},{"id":"q2"}]},{"gate":"d","questions":[{"id":"q"},{"id":"c","choices":["x"]}]}]}
          """);
        ok("q".equals(TurnRules.footerEditor(gates.forMain().get(0))) && "$comment".equals(TurnRules.footerEditor(gates.forMain().get(1))) && TurnRules.footerEditor(gates.forMain().get(2))==null && TurnRules.footerEditor(gates.forMain().get(3))==null,"footer only for one final free editor");
        Model.View invalid=Parser.view("{\"steps\":[{\"makes\":4}],\"forMain\":[{\"question\":\"q\",\"choices\":[{},null,{\"label\":\"x\",\"words\":4}]}]}");
        ok(invalid.steps().getFirst().makes()==null && invalid.forMain().getFirst().choices().isEmpty(),"wrong makes and choices types are safe");
    }
    private static void consoleChecks() throws Exception {
        Commands c=new Commands("python",Path.of("folder"));Path project=Path.of("project"),run=Path.of("run");
        ok(c.ask(project).subList(5,c.ask(project).size()).equals(List.of("ask","-","--project",project.toString(),"--json")),"ask uses stdin");
        ok(c.yes(project,"ref").containsAll(List.of("yes","ref","--json")) && c.no(project,"ref").contains("no"),"confirmation commands");
        ok(c.history(project).containsAll(List.of("helpers","history","--json")),"history command");
        ok(c.end(run,"step","id").containsAll(List.of("end","--words","-","--message-id")) && c.byHand(run,"step","id").contains("by-hand"),"step commands use stdin");
        var history=Parser.consoleHistory(sample("console-history.json"));var answer=Parser.consoleAnswer(sample("console-answer.json"));
        ok(history.size()==4 && "ASKS".equals(history.getLast().commands().getFirst().state()) && "ASKS".equals(answer.commands().getFirst().state()),"console samples");
        var session=Parser.view(sample("view-sessions.json")).steps().get(1);ok("again".equals(session.sessionNow()) && "same".equals(session.session()),"session sample");
        ok("id-1".equals(Parser.consoleAnswer("{\"id\":\"id-1\",\"text\":\"ok\"}").id()),"answer id matches history identifier");
        var bad=Parser.consoleAnswer("{\"text\":{},\"commands\":[null,1,{\"state\":[],\"line\":false}]} ");
        ok(bad.text()==null && bad.commands().size()==1 && bad.commands().getFirst().line()==null,"bad console types");
        var badStep=Parser.view("{\"steps\":[{\"session\":[],\"sessionNow\":{},\"skills\":42,\"instructions\":[null,3,\"safe\"]}]}").steps().getFirst();
        ok(badStep.session()==null && badStep.sessionNow()==null && badStep.skills().isEmpty() && badStep.instructions().equals(List.of("safe")),"bad session types");
    }
    private static void panel030(Path temp) throws Exception {
        Model.Run old=new Model.Run("a","a","A","DONE","done","gone","2020-01-01T00:00:00Z",null,0,null,false,true,null);
        Model.Run running=new Model.Run("b","b","B","DONE","done","alive","2020-01-01T00:00:00Z",null,0,null);
        Model.Run visible=new Model.Run("v","v","Visible","DONE","done","gone",null,null,0,null);
        Model.Run fresh=new Model.Run("f","f","Fresh","RUNNING","running","alive",null,null,0,null);
        ok("new".equals(PanelRules.selection("new",List.of(visible),List.of(visible),false,false)),"a run that the panel has just started stays chosen before the list knows it");
        ok(PanelRules.selection("a",List.of(old,visible),List.of(old,visible),false,false)==null && PanelRules.selection("deleted",List.of(new Model.Run("deleted","deleted","Old","DONE","done","gone",null,null,0,null)),List.of(visible),false,false)==null,"a hidden or deleted run: nothing is chosen, all runs are shown at a glance");
        ok(PanelRules.selection(null,List.of(),List.of(old,visible,fresh),true,false)==null,"the first list chooses nothing by itself");
        ok("f".equals(PanelRules.selection("v",List.of(visible),List.of(fresh,visible),false,false)) && "f".equals(PanelRules.selection(null,List.of(visible),List.of(fresh,visible),false,false)),"a new run is chosen at once, whatever waited before (from Air or a terminal too)");
        ok("v".equals(PanelRules.selection("v",List.of(visible),List.of(fresh,visible),false,true)),"while the user writes an answer, a new run doesn't take the place");
        ok("f".equals(PanelRules.heldBack("v",List.of(visible),List.of(fresh,visible),false,true).runDir()) && PanelRules.heldBack("v",List.of(visible),List.of(fresh,visible),false,false)==null && PanelRules.heldBack("v",List.of(visible),List.of(visible),false,true)==null,"the new run that has to wait for the user's answer is known");
        Model.View offered=Parser.view("{\"status\":\"WAITING_FOR_MAIN\",\"steps\":[{\"step\":\"a\",\"state\":\"WAITING\"}],\"forMain\":[{\"plan\":true}]}"), begun=Parser.view("{\"status\":\"RUNNING\",\"steps\":[{\"step\":\"a\",\"state\":\"WAITING\"}]}"), declined=Parser.view("{\"status\":\"ENDED_BY_MAIN\",\"steps\":[{\"step\":\"a\",\"state\":\"WAITING\"}]}");
        ok(PanelRules.begins(offered,begun) && !PanelRules.begins(begun,begun) && !PanelRules.begins(null,begun) && !PanelRules.begins(offered,offered) && !PanelRules.begins(offered,declined),"a plan that gets its OK elsewhere is noticed, once, also before its first step works; a declined one isn't");
        Model.View over=Parser.view("""
          {"edges":[["select","solve"],["solve","review"],["solve","draw"],["review","picture"],["draw","picture"],["picture","loop"],["loop","end"]],
           "steps":[{"step":"select","kind":"agent","files":[{"what":"result","path":"select.md"}]},{"step":"solve","kind":"agent","files":[{"what":"result","path":"solve.md"},{"what":"log","path":"solve.log"}]},
                    {"step":"review","kind":"agent","files":[{"what":"result","path":"review.md"}]},{"step":"draw","kind":"agent","files":[{"what":"result","path":"draw.md"}]},
                    {"step":"picture","title":"The picture","kind":"deterministic-check","files":[{"what":"log","path":"picture.log"},{"what":"output","path":"picture.out.txt"}]},{"step":"loop","kind":"loop"},{"step":"end","kind":"terminal"}]}
          """);
        ok(RunState.results(over).stream().map(Model.FileRef::path).toList().equals(List.of("picture.out.txt","select.md","solve.md","review.md","draw.md")),"results: what the last step made comes first");
        ok(Parser.view("{\"air\":{\"controller\":\"c\",\"asks\":true}}").air().asks() && !Parser.view("{\"air\":{\"controller\":\"c\"}}").air().asks(),"whether Air asks about the group; an older Hoghm doesn't say it");
        ok(PanelRules.tickable(old) && !PanelRules.tickable(running) && PanelRules.older(old,7,java.time.Instant.parse("2026-01-01T00:00:00Z")) && !PanelRules.older(running,7,java.time.Instant.now()),"cleanup eligibility and age");
        ok(PanelRules.batches(java.util.stream.IntStream.range(0,81).boxed().toList()).stream().map(List::size).toList().equals(List.of(40,40,1)),"cleanup batches of 40");
        ok(PanelRules.chatRoute(true,"agent","project","local:id",false).equals("action") && PanelRules.chatRoute(false,null,null,null,true).equals("command") && PanelRules.chatRoute(false,null,null,null,false).equals("message"),"chat routes");
        ok(Parser.runs("[{\"hidden\":true}]").getFirst().hidden() && !Dashboard.visible(new Model.Run("h","h","hidden","RUNNING","running","alive",null,null,0,null,false,true,null)),"hidden run and dashboard exclusion");
        var library=Parser.library(sample("library.json"));var doctor=Parser.doctor(sample("doctor.json"));
        ok(library.stream().anyMatch(x->"hoghm".equals(x.name()) && x.onCall() && "asleep".equals(x.state())) && doctor.stream().anyMatch(x->x.ok()==null && x.fix()!=null),"library and doctor samples");
        var v=Parser.view("{\"air\":{\"agent\":\"codex\"},\"steps\":[{\"card\":\"writer\",\"bad\":true}]}");
        ok("codex".equals(v.air().agent()) && v.steps().getFirst().bad() && "writer".equals(v.steps().getFirst().card()),"air agent and step fields");
        ok("p".equals(Parser.consoleHistory("[{\"projectDir\":\"p\"}]").getFirst().projectDir()),"console project path");
    }
    private static void panel040() throws Exception {
        Model.Home h=Parser.home(sample("home.json"));Model.HelperChat chat=Parser.helperChat(sample("chat.json"));
        ok(h.home()!=null && h.version().equals("0.4.0") && h.also().size()==1 && h.missing().isEmpty(),"home sample");
        ok(chat.listed() && chat.agent()!=null && chat.session()!=null,"helper chat sample");
        Commands c=new Commands("python",Path.of("app"));Path home=Path.of("home"),p=Path.of("python");
        ok(c.homeInstall(home,p).subList(5,c.homeInstall(home,p).size()).equals(List.of("home","install","--hoghm-home",home.toString(),"--python",p.toString(),"--json")),"home install arguments");
        ok(c.homeShow().containsAll(List.of("home","show","--json")) && c.homeAdd(home).containsAll(List.of("home","add",home.toString())) && c.homeDrop(home).contains("drop"),"home list and changes");
        ok(c.helpersChat(home).containsAll(List.of("helpers","chat","--json","--project",home.toString())),"helpers chat command");
        Commands manual=new Commands("python",Path.of("app"),"custom home");var command=manual.runs(home);ok(command.subList(command.size()-2,command.size()).equals(List.of("--hoghm-home","custom home")),"manual folder passes home last");
        ok(PanelRules.notListed().equals("Hoghm is not in Air's list of agents yet.") && PanelRules.helperChatFailure("offline").contains("offline") && PanelRules.missingChat("Title").contains("'Title'"),"chat result sentences");
        ok(!Parser.helperChat("{\"listed\":null}").listed() && Parser.home("{\"also\":42}").also().isEmpty(),"home and chat wrong types");
        Model.Home missing=Parser.home("{\"also\":[\"D:/missing/home\"],\"missing\":[\"D:/missing/home\"]}");
        ok(missing.also().equals(missing.missing()) && c.homeDrop(Path.of(missing.also().getFirst())).contains(Path.of("D:/missing/home").toString()),"remove a missing further home by its original path");
        ok("newer home".equals(Parser.home("{\"home\":\"h\",\"app\":\"a\",\"python\":\"p\",\"note\":\"newer home\"}").note()) && !new Commands("python",Path.of("app"),"").homeShow().contains("--hoghm-home"),"install note and default home");
    }
    private static void panel060() throws Exception {
        ok(PanelRules.unknownCommand("hoghm: error: argument cmd: invalid choice: 'hello'") && PanelRules.unknownCommand("error: unrecognized arguments: --list") && !PanelRules.unknownCommand("The command timed out.") && !PanelRules.unknownCommand(null),"only an unknown command tells that Hoghm is older");
        Model.Hello hello=Parser.hello(sample("hello.json"));
        ok(hello.first() && hello.text().startsWith("Hello") && hello.offers().stream().map(Model.Offer::id).toList().equals(List.of("demo","library","plan","air")),"first words and their offers");
        ok(Parser.demos(sample("demo-list.json")).size()==3 && "checkers".equals(Parser.demos(sample("demo-list.json")).getFirst().name()),"list of demos");
        Model.Workspace ws=Parser.workspace(sample("workspace-open.json"));
        ok(ws.folder().endsWith("puzzle") && ws.plan().endsWith(".scenario.json") && ws.project().endsWith("project") && ws.needs().startsWith("Played") && ws.notes().isEmpty() && ws.talk().size()==4 && "main".equals(ws.talk().get(1).who()),"workspace open");
        ok(Parser.library(sample("library.json")).stream().filter(x->"examples".equals(x.group())).allMatch(x->x.workspace()!=null && x.needs()!=null),"every example names its workspace and what it needs");
        Model.MainChat main=Parser.mainChat(sample("main.json"));
        ok(main.listed() && main.session()!=null && main.said()!=null,"Main chat");
        Model.Session session=Parser.session(sample("session-air.json")), direct=Parser.session(sample("session-direct.json")), none=Parser.session(sample("session-none.json"));
        ok(session.file().endsWith(".jsonl") && session.air()!=null && session.air().session()!=null && direct.air().agent()!=null && none.air()==null && none.file()==null && none.note().contains("no session"),"session of a step");
        ok(Parser.doctor(sample("doctor-old.json")).stream().anyMatch(x->"old-files".equals(x.fix()) && Boolean.FALSE.equals(x.ok())),"old files in the check");
        Model.Item real=Parser.view(sample("view-review.json")).forMain().getFirst();
        ok(real.plan() && real.review().steps().size()==6 && real.review().steps().get(2).after().equals(List.of("codex-review","gemini-review")) && real.context().effect("Change it with Main")!=null,"review of the demo: its steps, their order, the effects");
        Model.View review=Parser.view(sample("view-review-talk.json"));
        Model.Item plan=review.forMain().getFirst();
        ok(plan.plan() && plan.review()!=null && plan.review().steps().size()==3 && plan.review().steps().get(1).back()!=null && plan.review().steps().get(1).after().equals(List.of("build")),"review: the steps with task, order and what repeats");
        ok(plan.review().decides().equals(List.of("You look at the game")) && plan.review().costs().contains("account") && plan.review().changed().isEmpty(),"review: decisions, costs, nothing changed");
        ok("Main".equals(plan.context().asker()) && plan.context().effect("Discard")!=null && review.workspace()!=null && review.workspace().talk().size()==2,"review: who asks, effects, the talk of the workspace");
        ok(RunState.of(new Model.Run("r","r","R","WAITING_FOR_MAIN","waits","alive",null,null,1,null),review)==RunState.REVIEW && RunState.of(new Model.Run("r","r","R","WAITING_FOR_MAIN","waits","gone",null,null,1,null),review)==RunState.REVIEW,"a plan that waits for its start, also when nothing works on it");
        ok(TurnRules.answerable(new Model.Run("r","r","R","WAITING_FOR_MAIN","waits","gone",null,null,1,null),plan) && !TurnRules.answerable(new Model.Run("r","r","R","WAITING_FOR_MAIN","waits","gone",null,null,1,null),Parser.view(sample("view-gate.json")).forMain().getFirst()),"a plan can be started without a controller, a gate can't be answered");
        Model.Item choose=Parser.view(sample("view-gate-items.json")).forMain().getFirst(), why=Parser.view(sample("view-question-why.json")).forMain().getFirst();
        ok(choose.questions().getFirst().items().size()==4 && "step 4 of 6".equals(choose.context().place()) && choose.context().effect("RESUME")!=null && choose.context().background().size()==1,"a gate of the demo: findings, place, effects, background");
        ok(why.context().why().contains("50") && why.choices().size()==2 && why.context().effect(why.choices().getFirst().words())!=null && why.context().background().size()==2,"a question of the demo: why, choices with what each does");
        Model.View asks=Parser.view(sample("view-asks.json"));
        Model.Item gate=asks.forMain().get(0), question=asks.forMain().get(1), failed=asks.forMain().get(2);
        ok("step 3 of 3".equals(gate.context().place()) && gate.questions().getFirst().items().size()==3 && gate.context().background().getFirst().text().contains("FAIL") && gate.context().effect("REWORK").contains("again"),"gate: place, findings, background, effects");
        ok("The task says “in the browser” but not which one.".equals(question.context().why()) && "Test it in the browser".equals(question.context().asker()),"question: who asks and why");
        ok(failed.context().effect("STOP")!=null && failed.context().effect("BY-HAND")!=null,"failed step: what each answer does");
        Model.Item older=Parser.view(sample("view-gate.json")).forMain().getFirst();
        ok(older.context()==Model.Context.NONE || older.context().asker()==null && older.context().effects().isEmpty(),"an old item has no context, and that is fine");
        Ticks ticks=new Ticks();
        List<Model.Finding> items=gate.questions().getFirst().items();
        ok(ticks.answer(items)==null,"untouched findings say nothing");
        ticks.set("1",true);ticks.set("3",true);
        ok("1, 3".equals(ticks.answer(items)) && "1, 3: and the colours".equals(TurnRules.ticked(ticks.answer(items),"and the colours")),"ticked findings with own words behind them");
        ticks.all(items);ok("all".equals(ticks.answer(items)),"all findings");
        ticks.none();ok("none".equals(ticks.answer(items)) && "none".equals(TurnRules.ticked("none","")),"no finding");
        Map<RunState,List<RunState.Button>> expected=new LinkedHashMap<>();
        expected.put(RunState.WORKS,List.of(RunState.Button.PAUSE,RunState.Button.STOP));
        expected.put(RunState.PAUSED,List.of(RunState.Button.GO_ON,RunState.Button.STOP));
        expected.put(RunState.STOPPED,List.of(RunState.Button.GO_ON));
        expected.put(RunState.OVER,List.of(RunState.Button.RESULTS,RunState.Button.SAVE,RunState.Button.HIDE));
        expected.put(RunState.REVIEW,List.of());
        for(var e:expected.entrySet()) ok(e.getKey().buttons().equals(e.getValue()),"buttons of a run that "+e.getKey().name().toLowerCase(Locale.ROOT));
        ok(RunState.of(new Model.Run("r","r","R","RUNNING","running","alive",null,null,0,null),null)==RunState.WORKS && RunState.of(new Model.Run("r","r","R","PAUSED","paused","alive",null,null,0,null),null)==RunState.PAUSED
            && RunState.of(new Model.Run("r","r","R","RUNNING","running","gone",null,null,0,null),null)==RunState.STOPPED && RunState.of(new Model.Run("r","r","R","DONE","done","gone",null,null,0,null),null)==RunState.OVER,"state of a run");
        ok("bad".equals(RunState.mood(new Model.Run("r","r","R","DONE","done","gone",null,null,0,null,false,false,"bad"),null)) && "untested".equals(RunState.mood(new Model.Run("r","r","R","DONE","done","gone",null,null,0,null,false,false,"untested"),null)),"a run that ended bad or untested is painted so");
        ok("waits for you".equals(Presentation.you("waits for main")) && "you".equals(Presentation.you("Main")) && "domain".equals(Presentation.you("domain")),"Main is “you” in the panel");
        ok(TurnRules.brief("First line\nstill first\n\nsecond").equals("First line still first") && TurnRules.brief("x".repeat(300)).length()==240,"short form of a finding");
        Commands c=new Commands("python",Path.of("app"));Path run=Path.of("run"),project=Path.of("p");
        ok(c.endFailed(run,"build","m1").equals(List.of("python","-X","utf8","-B",Path.of("app").resolve("hoghm.py").toString(),"answer","run","build","--action","STOP","--words","-","--message-id","m1")),"a failed step as the end: no round");
        ok(c.session(run,"main").containsAll(List.of("session","run","main","--json")) && c.mainShown(run,project).contains("--show") && !c.mainChat(run,project).contains("--show"),"session and Main commands");
        ok(c.openWorkspace("island",project).containsAll(List.of("workspace","open","island","--project","--json")) && c.demo(project,"island",true,1).containsAll(List.of("--name","island","--test-agents")) && !c.demo(project,null,false,1).contains("--name"),"workspace and demo commands");
        List<String> save=c.save(run,Path.of("out.json"),true,List.of("secret one"),List.of("ok text"));
        ok(save.containsAll(List.of("workspace","save","--out","--hide","secret one","--allow","ok text")) && c.save(run,Path.of("out.json"),false,List.of(),List.of()).containsAll(List.of("export","--results")),"saving a run, with what is hidden");
        ok(Commands.askJson("hi \"you\"","Hello").equals("{\"words\":\"hi \\\"you\\\"\",\"hello\":\"Hello\"}"),"the question with the first words above it");
    }
    private static void runner(Path temp) throws Exception {
        Path script=temp.resolve("fake script.py");
        Files.writeString(script,"import sys,json,time\nif '--slow' in sys.argv: time.sleep(30)\nif '--many' in sys.argv:\n for i in range(1200): print('line',i)\nprint(json.dumps({'args':sys.argv[1:],'words':sys.stdin.read()},ensure_ascii=False))\n",StandardCharsets.UTF_8);
        String words="quoted \"word\" & %VAR% բարի օր привет\nsecond line";
        List<String> cmd=List.of(PY,"-X","utf8","-B",script.toString(),"space argument","Հայերեն");
        Runner.Result r=Runner.shortCommand(cmd,temp,words,Duration.ofSeconds(10));
        ok(r.exitCode()==0 && r.stdout().contains("բարի օր") && r.stdout().contains("Հայերեն") && r.stdout().contains("space argument") && !cmd.contains(words),"UTF-8 words through stdin and arguments");
        boolean quoteRefused=false;
        try { Runner.start(List.of(PY,script.toString(),"quoted \"argument\""),temp,"",null); }
        catch(IllegalArgumentException e) { quoteRefused=true; }
        ok(quoteRefused || !System.getProperty("os.name").startsWith("Windows"),"quoted arguments refused on Windows; words use stdin");
        r=Runner.shortCommand(List.of(PY,script.toString(),"--many"),temp,"",Duration.ofSeconds(10));
        ok(r.exitCode()==0 && r.stdout().contains("line 1199") && r.tail().size()==200,"large output drained, 200-line tail");
        r=Runner.shortCommand(List.of(PY,script.toString(),"--slow"),temp,"",Duration.ofMillis(300));
        ok(r.timedOut() && r.problem().contains("timed out"),"short command timeout");
        ok(new Runner.Result(3,false,"","  ",List.of()).problem().contains("code 3") && new Runner.Result(1,false,"","why",List.of()).problem().equals("why") && new Runner.Result(0,false,"","note",List.of()).problem()==null,"a failed command never has empty words");
        boolean missing=false; try { Runner.start(List.of(temp.resolve("no-program.exe").toString()),temp,"",null); } catch(IOException e) { missing=true; }
        ok(missing,"missing program reports IOException");
    }
    private static void demo(Path temp) throws Exception {
        Commands c=new Commands(PY,HOME); Path project=temp.resolve("Project with spaces հայերեն"); Files.createDirectories(project);
        Path spaced=temp.resolve("space path հայերեն"); Files.createDirectories(spaced);
        Runner.Result spacedRuns=Runner.shortCommand(c.runs(spaced),HOME,null,Duration.ofSeconds(20));
        ok(spacedRuns.exitCode()==0 && Parser.runs(spacedRuns.stdout()).isEmpty(),"real runs with spaces and Armenian path");
        Runner.Result before=Runner.shortCommand(c.runs(project),HOME,null,Duration.ofSeconds(20));
        ok(before.exitCode()==0 && Parser.runs(before.stdout()).isEmpty(),"real runs --json before demo");
        Runner.Result check=Runner.shortCommand(c.check(ROOT.resolveSibling("tests").resolve("example/example-review.scenario.json"),project),HOME,null,Duration.ofSeconds(20));
        ok(check.exitCode()==0 && Parser.check(check.stdout()).valid(),"real check --json");
        AtomicReference<Path> runDir=new AtomicReference<>();
        Runner.Handle h=Runner.start(c.demo(project,"puzzle",true,ProcessHandle.current().pid()),HOME,null,line->{ if(line.startsWith("Run: ")) runDir.set(Path.of(line.substring(5))); });
        boolean answered=false,gated=false,done=false; String sent="Yes, others too. Հայերեն привет \"yes\" & 2";
        long deadline=System.nanoTime()+Duration.ofSeconds(150).toNanos();
        try {
            while(System.nanoTime()<deadline && h.alive()) {
                Path run=runDir.get(); if(run!=null) {
                    try {
                        Model.View view=Parser.view(run.resolve("view.json"));
                        for(Model.Item item:view.forMain()) if(item.plan()) Runner.shortCommand(c.decide(run,true,Commands.messageId()),HOME,"Start",Duration.ofSeconds(15));
                        if(!answered) for(Model.Item item:view.forMain()) if(item.question()!=null) {
                            Runner.Result reply=Runner.shortCommand(c.reply(run,item.question(),Commands.messageId()),HOME,sent,Duration.ofSeconds(15));
                            ok(reply.exitCode()==0,"real question reply: "+reply.stderr()); answered=true; break;
                        }
                        if(answered && !gated) for(Model.Item item:view.forMain()) if(item.gate()!=null) {
                            Map<String,String> answers=new LinkedHashMap<>();
                            for(Model.Question q:item.questions()) answers.put(q.id(),q.choices()!=null && !q.choices().isEmpty() ? q.choices().getFirst() : "2");
                            Runner.Result reply=Runner.shortCommand(c.answer(run,item.gate(),"RESUME",Commands.messageId()),HOME,Commands.answerJson("2",answers),Duration.ofSeconds(15));
                            ok(reply.exitCode()==0,"real gate answer: "+reply.stderr()); gated=true; break;
                        }
                        if("DONE".equals(view.status())) { done=true; break; }
                    } catch(NoSuchFileException | AccessDeniedException e) { /* atomic replacement */ }
                      catch(IllegalArgumentException e) { /* retry partial read */ }
                }
                Thread.sleep(200);
            }
            Runner.Result result=h.await(Duration.ofSeconds(10));
            if (runDir.get()!=null) done = done || "DONE".equals(Parser.view(runDir.get().resolve("view.json")).status());
            ok(answered && gated && done && result.exitCode()==0,"scripted demo question, gate and DONE; exit="+result.exitCode()+" stderr="+result.stderr());
            Model.View finalView=Parser.view(runDir.get().resolve("view.json"));
            ok(finalView.messages().stream().anyMatch(m->sent.equals(m.text())),"real demo preserves multilingual stdin");
            Runner.Result listed=Runner.shortCommand(c.runs(project),HOME,null,Duration.ofSeconds(20));
            ok(listed.exitCode()==0 && Parser.runs(listed.stdout()).stream().anyMatch(x->"DONE".equals(x.status())),"real runs lists completed demo");
        } finally {
            if(h.alive() && runDir.get()!=null) Runner.shortCommand(c.action("stop",runDir.get()),HOME,null,Duration.ofSeconds(10));
            h.close();
        }
    }
    private static void concern() {
        Concern c=Concern.read("""
            {"project":"/p","name":"a.b.Tariff.price","file":"T.java","line":3,"targetChanged":true,"checked":true,"changedFiles":["U.java"],
             "callers":[{"name":"a.b.Page.show","file":"P.java","line":1,"test":false,"state":"changed","why":"changed: Page.show","usedBy":[{"name":"a.b.Up.x","file":"U.java"}]},
              {"name":"a.b.Refund.amount","file":"R.java","line":5,"test":false,"state":"open","why":null,"usedBy":[]},{"name":"a.b.T.t","file":"X.java","line":5,"test":true,"state":"open"}]}""");
        ok(c.places().size()==2 && c.places().getFirst().name().endsWith("Refund.amount"),"what nobody has looked at stands first, without tests");
        ok(c.headline().equals("Nobody has looked at Refund.amount yet") && c.words().contains("Refund.amount") && c.words().contains("Tariff.price"),"the headline and the words name the place");
        ok("U.java".equals(c.changedFile(c.places().get(1))) && c.changedFile(c.places().getFirst())==null,"a change in the user of a result is found");
        Concern t=Concern.read("{\"done\":true,\"tries\":[{\"number\":1},{\"number\":2}]}");
        ok(!t.stuck() && t.headline().equals("It works now, after 2 failed tries"),"tries that ended well");
        ok(!c.stuck() && Concern.read("{}").places().isEmpty(),"an empty list is no error");
    }
    public static void main(String[] args) throws Exception {
        systems();
        Path temp=Files.createTempDirectory("hoghm-core-");
        try { concern(); parsing(); panel021(); consoleChecks(); panel030(temp); panel040(); panel060(); runner(temp); boolean skipDemo=Boolean.getBoolean("hoghm.skipDemo");if(!skipDemo)demo(temp); System.out.println("PASS all " + checks + " checks"+(skipDemo?" (scripted demo skipped)":"")); }
        finally { try(var s=Files.walk(temp)) { for(Path p:s.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(p); } }
    }
}














