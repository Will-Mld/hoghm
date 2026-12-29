package dev.hoghm.idea;

import com.intellij.notification.NotificationGroupManager;
import com.intellij.notification.NotificationType;
import com.intellij.openapi.Disposable;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.wm.ToolWindowManager;
import dev.hoghm.idea.core.*;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;

/** Per-project process ownership and off-EDT polling. */
public final class HoghmService implements Disposable {
    /** starting: a workflow was started a moment ago and is not in the list yet. */
    public record Snapshot(List<Model.Run> runs,Map<String,Model.View> views,String selected,String error,boolean starting) {}
    private final Project project;
    private final String projectPath;
    private final ScheduledExecutorService poll=Executors.newSingleThreadScheduledExecutor(r->{Thread t=new Thread(r,"hoghm-poll"); t.setDaemon(true); return t;});
    private final ExecutorService workers=Executors.newFixedThreadPool(3,r->{Thread t=new Thread(r,"hoghm-command");t.setDaemon(true);return t;});
    private final ExecutorService askWorkers=Executors.newFixedThreadPool(3,r->{Thread t=new Thread(r,"hoghm-ask");t.setDaemon(true);return t;});
    private final ExecutorService consoleWorkers=Executors.newSingleThreadExecutor(r->{Thread t=new Thread(r,"hoghm-console");t.setDaemon(true);return t;});
    private final Map<String,Model.View> views=new ConcurrentHashMap<>();
    private final Map<String,String> stamps=new ConcurrentHashMap<>();
    private final Set<String> owned=ConcurrentHashMap.newKeySet();
    private final NoticeTracker notices=new NoticeTracker();
    private final Set<String> roots=ConcurrentHashMap.newKeySet();
    private final java.util.concurrent.atomic.AtomicBoolean listing=new java.util.concurrent.atomic.AtomicBoolean();
    private final CopyOnWriteArrayList<Consumer<Snapshot>> listeners=new CopyOnWriteArrayList<>();
    private volatile List<Model.Run> runs=List.of();
    private volatile String selected;
    private final Object selectionLock=new Object();
    private final Errors errors=new Errors();
    private volatile boolean disposed,visible=true,refresh=true,listed,typing;
    private final CopyOnWriteArrayList<Consumer<String>> shows=new CopyOnWriteArrayList<>();
    private final Set<String> deleting=ConcurrentHashMap.newKeySet();
    private final Object listLock=new Object();
    private final java.util.concurrent.atomic.AtomicInteger starting=new java.util.concurrent.atomic.AtomicInteger();
    private final Map<String,Long> beginning=new ConcurrentHashMap<>();  // the run -> since when it is on its way
    private final Map<String,Map<String,Show>> drawn=new ConcurrentHashMap<>();
    private final IndexAnswers answers;
    private String wanted;
    private long lastList;
    public HoghmService(Project project) {
        this.project=project; answers=new IndexAnswers(project); projectPath=project.getBasePath(); if(projectPath!=null) roots.add(projectPath);
        poll.scheduleWithFixedDelay(this::tick,0,500,TimeUnit.MILLISECONDS);
    }
    public static HoghmService get(Project project) { return project.getService(HoghmService.class); }
    /** The project is on this system. On Windows a folder of WSL is not. */
    public boolean localProject() {
        return PanelRules.local(projectPath,HoghmSettings.WINDOWS);
    }
    private Commands commands() {
        return HoghmSettings.commands(HoghmSettings.get().getState());
    }
    public Snapshot snapshot() { return new Snapshot(runs,Map.copyOf(views),selected,errors.display(),starting.get()>0 || !beginning.isEmpty()); }
    /** The user has started this run: the panel says so until its controller is seen. */
    void begins(String run) { beginning.put(run,System.currentTimeMillis());deliver(); }
    boolean isBeginning(String run) { return run!=null && beginning.containsKey(run); }
    void begun(String run) { if(beginning.remove(run)!=null) deliver(); }
    public void addListener(Consumer<Snapshot> listener) { listeners.add(listener); deliver(); }
    public void removeListener(Consumer<Snapshot> listener) { listeners.remove(listener); }
    public void setVisible(boolean value) { visible=value; }
    public void select(String run) { synchronized(selectionLock){if(run!=null && runs.stream().anyMatch(r->Objects.equals(run,r.runDir()) && r.hidden()))return;selected=run;errors.select(run);}deliver(); }
    /** While the user is typing an answer, a run that somebody else starts doesn't push it aside. */
    public void typing(boolean value) { typing=value; }
    private volatile Consumer<Model.Run> held=run->{};
    /** What happens with a new run while the user is writing an answer. */
    void whenHeldBack(Consumer<Model.Run> action) { held=action; }
    private void holdBack(Model.Run run) { if(run!=null) show(()->{if(!disposed && !project.isDisposed())held.accept(run);}); }
    private final Set<String> startedHere=java.util.concurrent.ConcurrentHashMap.newKeySet();
    /** The user pressed Start on this plan in the panel, and may already look at another run when it begins. */
    void startedHere(String run) { startedHere.add(run); }
    /** A plan that waited in the list got its OK in Air or in a terminal: it is shown like a new one. */
    private void hasBegun(Model.Run run) {
        if(startedHere.remove(run.runDir()) || PanelRules.same(selected,run.runDir()) || run.hidden()) return;
        if(typing) holdBack(run); else select(run.runDir());
    }
    /** Chooses a run and brings its page to the front, also when the panel is only being made now. UI thread. */
    public void showRun(String run) { select(run);wanted=shows.isEmpty()?run:null;for(var l:shows)l.accept(run); }
    public String takeWanted() { String run=wanted;wanted=null;return run; }
    public void addShow(Consumer<String> listener) { shows.add(listener); }
    public void removeShow(Consumer<String> listener) { shows.remove(listener); }
    public void refresh() { refresh=true; }
    public void showError(String text) { errors.actionFailed(text); deliver(); }
    public void actionSucceeded() { errors.actionSucceeded(); deliver(); }
    /** Also while a window such as Check or Clean up is open; a plain invokeLater waits until it is closed. Only for things that are shown: no files, no editors. */
    private static void show(Runnable r) { ApplicationManager.getApplication().invokeLater(r,com.intellij.openapi.application.ModalityState.any()); }
    private void deliver() {
        if(disposed || project.isDisposed()) return; Snapshot state=snapshot();
        show(()->{ if(!disposed && !project.isDisposed()) for(var l:listeners) l.accept(state); });
    }
    /** What the steps of this run show, by step; the newest last. */
    Map<String,Show> shows(String run) { return run==null?Map.of():drawn.getOrDefault(run,Map.of()); }
    private void readShows(String run) {
        List<Path> files=new ArrayList<>();
        for(String[] x:new String[][]{{"show","*.json"},{"out","*.show.json"}}) {
            Path folder=Path.of(run,x[0]);
            if(!Files.isDirectory(folder)) continue;
            try(DirectoryStream<Path> found=Files.newDirectoryStream(folder,x[1])) { for(Path f:found) files.add(f); }
            catch(java.io.IOException | DirectoryIteratorException e) { return; }
        }
        if(files.isEmpty()) return;
        try {
            Map<Path,Long> age=new HashMap<>();
            StringBuilder stamp=new StringBuilder();
            for(Path f:files) {
                age.put(f,Files.getLastModifiedTime(f).toMillis());
                stamp.append(f.getFileName()).append('|').append(age.get(f)).append('|').append(Files.size(f)).append(';');
            }
            String key=run+"|show";
            if(stamp.toString().equals(stamps.get(key))) return;
            files.sort(Comparator.comparing(age::get));
            Map<String,Show> read=new LinkedHashMap<>();
            for(Path f:files) {
                String step=f.getFileName().toString().replaceFirst("(\\.show)?\\.json$","");
                read.remove(step);
                if(Files.size(f)<1_000_000) read.put(step,Show.read(Files.readString(f)));
            }
            drawn.put(run,Collections.unmodifiableMap(read));
            stamps.put(key,stamp.toString());
            deliver();
        } catch(java.io.IOException | RuntimeException ignored) { /* just being replaced, or wrongly written: the next look reads it again */ }
    }
    private void tick() {
        try {
            if(disposed || !localProject()) return;
            if(beginning.values().removeIf(since->System.currentTimeMillis()-since>60_000)) deliver();
            boolean active=visible || !owned.isEmpty() || runs.stream().anyMatch(r->"alive".equals(r.controller()));
            if((refresh || (active && System.currentTimeMillis()-lastList>3000)) && listing.compareAndSet(false,true)) {
                refresh=false; lastList=System.currentTimeMillis(); workers.execute(this::refreshRuns);
            }
            if(!active) return;
            for(Model.Run run:runs) {
                if(run.runDir()==null || deleting.contains(run.runDir()) || (!visible && !"alive".equals(run.controller()) && !Objects.equals(selected,run.runDir()))) continue;
                if(!"alive".equals(run.controller()) && !Objects.equals(selected,run.runDir()) && stamps.containsKey(run.runDir())) continue;
                if("alive".equals(run.controller()) || owned.contains(run.runDir())) answers.look(Path.of(run.runDir()),workers);
                readShows(run.runDir());
                try {
                    Path path=Path.of(run.runDir(),"view.json");
                    var attrs=Files.readAttributes(path,java.nio.file.attribute.BasicFileAttributes.class);
                    String stamp=attrs.lastModifiedTime()+"|"+attrs.size()+"|"+attrs.fileKey();
                    if(stamp.equals(stamps.get(run.runDir()))) continue;
                    String text=Files.readString(path);
                    Model.View v=Parser.view(text); Model.View prev=views.put(run.runDir(),v); stamps.put(run.runDir(),stamp);
                    if(prev!=null && !Objects.equals(prev.status(),v.status()) && Set.of("STOPPED","DONE","ENDED_BY_MAIN").contains(Objects.toString(v.status(),""))) refresh=true;
                    if(PanelRules.begins(prev,v)) hasBegun(run);
                    if("alive".equals(run.controller())) for(Model.Item item:v.forMain())
                        if(notices.item(run.runDir(),item,true)) notifyRun(run.runDir(),"Your workflow waits for you: "+Objects.toString(item.title(),Objects.toString(item.text(),item.kind())),false);
                    if(prev!=null && !"DONE".equals(prev.status()) && !"ENDED_BY_MAIN".equals(prev.status()) && ("DONE".equals(v.status()) || "ENDED_BY_MAIN".equals(v.status())) && notices.ended(run.runDir())) notifyRun(run.runDir(),"The workflow is over: "+v.title(),true);
                    deliver();
                } catch(Exception ignored) { /* atomic replacement or incomplete file: retry next tick */ }
            }
        } catch(Exception ex) { errors.listFailed(Objects.toString(ex.getMessage(),ex.toString())); deliver(); }
    }
    /** One after the other: a list that was asked for before a change must not be shown after it. */
    private void refreshRuns() { synchronized(listLock) { readRuns(); } }
    private void readRuns() {
        try {
            Commands c=commands(); Map<String,Model.Run> all=new LinkedHashMap<>();
            for(String root:roots) {
                Runner.Result result=Runner.shortCommand(c.runs(Path.of(root)),c.workingDirectory(),null,Duration.ofSeconds(15));
                if(result.exitCode()!=0) throw new IllegalStateException(result.stderr());
                for(Model.Run run:Parser.runs(result.stdout())) all.put(run.runDir(),run);
            }
            List<Model.Run> next=new ArrayList<>(all.values());
            next.sort(Comparator.comparing((Model.Run r)->Objects.toString(r.created(),"")).reversed());
            next=List.copyOf(next);
            boolean arrived=beginning.entrySet().removeIf(b->all.get(b.getKey())==null || "alive".equals(all.get(b.getKey()).controller()) || Set.of("DONE","ENDED_BY_MAIN").contains(Objects.toString(all.get(b.getKey()).status(),"")));
            boolean changed=arrived || !next.equals(runs) || !errors.display().isEmpty(); errors.listSucceeded();
            synchronized(selectionLock) {
                holdBack(PanelRules.heldBack(selected,runs,next,!listed,typing));
                String chosen=PanelRules.selection(selected,runs,next,!listed,typing);boolean selectionChanged=!Objects.equals(chosen,selected);
                runs=next;listed=true;if(selectionChanged){selected=chosen;errors.initializeSelection(selected);changed=true;}
            }
            if(changed) deliver();
        } catch(Exception ex) {errors.listFailed(Objects.toString(ex.getMessage(),ex.toString())); deliver();}
        finally {listing.set(false);}
    }
    private void notifyRun(String run,String message,boolean ended) {
        String clipped=message.length()>200?message.substring(0,199)+"…":message;
        String safe=clipped.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;");
        ApplicationManager.getApplication().invokeLater(()->{
            if(disposed || project.isDisposed()) return;
            NotificationGroupManager.getInstance().getNotificationGroup("Hoghm").createNotification("Hoghm",safe,NotificationType.INFORMATION)
                .addAction(OutsideNotices.button(ended?"Open":"Answer",()->{
                    showRun(run); var window=ToolWindowManager.getInstance(project).getToolWindow("Hoghm"); if(window!=null) window.activate(null);
                })).notify(project);
        });
    }
    /** name: null = the first one; a Hoghm before 0.6.0 knows only that. */
    public void startDemo(String name,boolean testAgents) { launch(c->c.demo(Path.of(projectPath),name,testAgents,ProcessHandle.current().pid())); }
    public void startPlan(Path plan,Path target,boolean testAgents) { roots.add(target.toAbsolutePath().normalize().toString()); launch(c->c.run(plan,target,testAgents,ProcessHandle.current().pid())); }
    public void continueRun(String run) {
        Model.Run row=runs.stream().filter(r->Objects.equals(run,r.runDir())).findFirst().orElse(null);
        Model.View view=views.get(run);
        if((row!=null && row.needsAir()) || (view!=null && view.needsAir())) {
            begun(run);  // it goes on from Air, not from here
            workers.execute(()->{try {
                String line="Continue this Hoghm run from this Air chat by running outside the sandbox: "+Commands.displayCommand(commands().airResume(Path.of(run)));
                ApplicationManager.getApplication().invokeLater(()->{if(!disposed && !project.isDisposed())copy(line,"Copied. The agents of this workflow are chats in Air, so it goes on from there: open a new Air chat with the agent &quot;Codex + messages&quot; in this project and paste the text.");});
            } catch(Exception e) { showError(Objects.toString(e.getMessage(),e.toString())); }});
            return;
        }
        launch(c->c.resume(Path.of(run),ProcessHandle.current().pid()),()->begun(run));
    }
    private void copy(String text,String notice) {
        com.intellij.openapi.ide.CopyPasteManager.getInstance().setContents(new java.awt.datatransfer.StringSelection(text));
        NotificationGroupManager.getInstance().getNotificationGroup("Hoghm").createNotification("Hoghm",notice,NotificationType.INFORMATION).notify(project);
    }
    public void planInAir() {
        workers.execute(()->{
            String text=null, failure=null;
            try {
                Commands c=commands(); Runner.Result r=Runner.shortCommand(c.guide(Path.of(projectPath)),c.workingDirectory(),null,Duration.ofSeconds(15));
                if(r.timedOut()) failure="The guide command timed out.";
                else if(r.exitCode()!=0) failure=r.stderr().isBlank()?r.stdout():r.stderr();
                else text=r.stdout();
            } catch(Exception e) { failure=Objects.toString(e.getMessage(),e.toString()); }
            String answer=text, error=failure;
            ApplicationManager.getApplication().invokeLater(()->{
                if(disposed || project.isDisposed()) return;
                if(error!=null) showError(error);
                else { actionSucceeded(); copy(answer,"Copied. Open a new Air session with the agent &quot;Codex + messages&quot;, paste it, and write what you want to do."); }
            });
        });
    }
    private void launch(java.util.function.Function<Commands,List<String>> args) { launch(args,()->{}); }
    /** over: when the program has ended, whatever came of it. */
    private void launch(java.util.function.Function<Commands,List<String>> args,Runnable over) {
        if(!localProject()) { over.run(); errors.actionFailed(PanelRules.NOT_LOCAL); deliver(); return; }
        starting.incrementAndGet(); deliver();
        Thread controller=new Thread(()->{
            java.util.concurrent.atomic.AtomicReference<String> started=new java.util.concurrent.atomic.AtomicReference<>();
            try {
                Commands c=commands(); Runner.Handle h=Runner.start(args.apply(c),c.workingDirectory(),null,line->{
                    if(line.startsWith("Run: ")) { String run=line.substring(5).trim(); if(started.getAndSet(run)==null)starting.decrementAndGet(); owned.add(run); synchronized(selectionLock){selected=run;errors.select(run);} errors.actionSucceeded(); refresh=true; deliver(); show(()->{if(!disposed && !project.isDisposed())showRun(run);}); if(disposed) stopOwned(run); }
                });
                Runner.Result r=h.await(null); if(r.exitCode()!=0) errors.actionFailed("Hoghm ended: "+String.join("\n",r.tail()));
                if(started.get()!=null) try { Model.View end=Parser.view(Path.of(started.get(),"view.json"));
                    if(("DONE".equals(end.status()) || "ENDED_BY_MAIN".equals(end.status())) && notices.ended(started.get())) notifyRun(started.get(),"The workflow is over: "+end.title(),true);
                } catch(Exception ignored) { /* view may be replaced: the poll will retry */ }
            } catch(Exception e) { errors.actionFailed(Objects.toString(e.getMessage(),e.toString())); }
            if(started.get()!=null) owned.remove(started.get()); else starting.decrementAndGet(); over.run(); refresh=true; deliver();
        },"hoghm-controller"); controller.setDaemon(true); controller.start();
    }
    public void request(java.util.function.Function<Commands,List<String>> command,Duration timeout,Consumer<Runner.Result> done,Consumer<String> failed) {
        workers.execute(()->{Runner.Result value=null;String error=null;try{Commands c=commands();value=Runner.shortCommand(command.apply(c),c.workingDirectory(),null,timeout);error=value.problem();}catch(Exception ex){error=Objects.toString(ex.getMessage(),ex.toString());}
            Runner.Result result=value;String problem=error;show(()->{if(!disposed && !project.isDisposed()){if(problem==null)done.accept(result);else failed.accept(problem);}});
        });
    }
    public void diagnose(Consumer<List<Model.DoctorLine>> done) {
        workers.execute(()->{List<Model.DoctorLine> lines=new ArrayList<>();Commands c=null;
            try{c=commands();if(!Files.isRegularFile(c.workingDirectory().resolve("hoghm.py")))throw new IllegalStateException("hoghm.py was not found in "+c.workingDirectory());lines.add(new Model.DoctorLine("Hoghm's files",true,c.workingDirectory().toString(),null));}
            catch(Exception ex){String msg=Objects.toString(ex.getMessage(),ex.toString());lines.add(new Model.DoctorLine("Hoghm's files",false,msg,null));lines.add(new Model.DoctorLine("Python starts",false,"Not checked: "+msg,null));}
            if(c!=null && Boolean.TRUE.equals(lines.getFirst().ok()))try{
                Runner.Result version=Runner.shortCommand(List.of(c.command().getFirst(),"--version"),c.workingDirectory(),null,Duration.ofSeconds(15));
                if(version.timedOut() || version.exitCode()!=0)throw new IllegalStateException(version.timedOut()?"Python timed out":version.stderr());
                lines.add(new Model.DoctorLine("Python starts",true,version.stdout().isBlank()?version.stderr():version.stdout(),null));
                Runner.Result r=Runner.shortCommand(c.doctor(Path.of(projectPath)),c.workingDirectory(),null,Duration.ofSeconds(15));
                if(r.timedOut())throw new IllegalStateException("Doctor timed out");
                if(r.stdout().isBlank() && r.exitCode()!=0)throw new IllegalStateException(r.stderr());
                lines.addAll(Parser.doctor(r.stdout()));
            }catch(Exception ex){String msg=Objects.toString(ex.getMessage(),ex.toString());if(lines.size()==1)lines.add(new Model.DoctorLine("Python starts",false,msg,null));else lines.add(new Model.DoctorLine("Doctor",false,msg,null));}
            List<Model.DoctorLine> result=List.copyOf(lines);show(()->{if(!disposed && !project.isDisposed())done.accept(result);});
        });
    }
    /** done: what Hoghm said, and whether it did it. Runs that are being deleted are not read meanwhile: Windows keeps a folder in which a file is open. */
    public void cleanup(String action,List<String> paths,java.util.function.BiConsumer<String,Boolean> done) {
        if("delete".equals(action))deleting.addAll(paths);
        workers.execute(()->{String message="";boolean good=false;try{Commands c=commands();for(List<String> batch:PanelRules.batches(paths)){
            Runner.Result r=Runner.shortCommand(c.clean(action,batch),c.workingDirectory(),null,Duration.ofSeconds(90));
            if(r.problem()!=null){good=false;message=r.problem();break;}message=r.stdout();good=true;
        }}catch(Exception ex){good=false;message=Objects.toString(ex.getMessage(),ex.toString());}deleting.removeAll(paths);refreshRuns();String answer=message;boolean did=good;show(()->{if(!disposed && !project.isDisposed())done.accept(answer,did);});});
    }
    public void consoleCommand(boolean ask,java.util.function.BiFunction<Commands,Path,List<String>> args,String words,Duration timeout,Consumer<Runner.Result> done,Consumer<String> failed) {
        (ask?askWorkers:consoleWorkers).execute(()->{ Runner.Result result=null; String problem=null;
            try { Commands c=commands(); result=Runner.shortCommand(args.apply(c,Path.of(projectPath)),c.workingDirectory(),words,timeout);
                if(result.timedOut()) problem="The command timed out.";
                else if(result.exitCode()!=0 && result.exitCode()!=1) problem=result.stderr().isBlank()?"Command failed (exit "+result.exitCode()+").":result.stderr();
            } catch(InterruptedException e) { Thread.currentThread().interrupt();return; }
            catch(Exception e) { problem=Objects.toString(e.getMessage(),e.toString()); }
            Runner.Result value=result; String error=problem;
            ApplicationManager.getApplication().invokeLater(()->{if(!disposed && !project.isDisposed()) {if(error!=null) failed.accept(error); else done.accept(value);}});
        });
    }
    public void command(java.util.function.Function<Commands,List<String>> args,String words,Consumer<String> done) { command(args,words,Duration.ofSeconds(15),done); }
    public void command(java.util.function.Function<Commands,List<String>> args,String words,Duration timeout,Consumer<String> done) { command(args,words,timeout,(failure,said)->done.accept(failure)); }
    /** done: what went wrong, or null; and what Hoghm said. */
    public void command(java.util.function.Function<Commands,List<String>> args,String words,Duration timeout,java.util.function.BiConsumer<String,String> done) {
        workers.execute(()->{ String failure=null, said=""; try {
            Commands c=commands(); Runner.Result r=Runner.shortCommand(args.apply(c),c.workingDirectory(),words,timeout);
            failure=r.problem(); said=r.stdout();
        } catch(Exception e) { failure=Objects.toString(e.getMessage(),e.toString()); }
        if(failure==null) errors.actionSucceeded(); else errors.actionFailed(failure); refresh=true; String result=failure, words1=said; deliver();
        ApplicationManager.getApplication().invokeLater(()->{if(!disposed && !project.isDisposed()) done.accept(result,words1);});
        });
    }
    private void stopOwned(String run) {
        Thread t=new Thread(()->{ try { Commands c=commands(); Runner.shortCommand(c.action("stop",Path.of(run)),c.workingDirectory(),null,Duration.ofSeconds(15)); } catch(Exception ignored) {} },"hoghm-stop"); t.setDaemon(true); t.start();
    }
    @Override public void dispose() {
        disposed=true; poll.shutdownNow(); listeners.clear();
        for(String run:List.copyOf(owned)) stopOwned(run);
        workers.shutdown(); askWorkers.shutdownNow(); consoleWorkers.shutdownNow();
    }
}
