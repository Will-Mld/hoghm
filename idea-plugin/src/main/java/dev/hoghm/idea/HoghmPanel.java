package dev.hoghm.idea;

import com.intellij.icons.AllIcons;
import com.intellij.ide.util.PropertiesComponent;
import com.intellij.openapi.Disposable;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.fileChooser.FileChooser;
import com.intellij.openapi.fileChooser.FileChooserDescriptorFactory;
import com.intellij.openapi.fileEditor.OpenFileDescriptor;
import com.intellij.openapi.options.ShowSettingsUtil;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.vfs.LocalFileSystem;
import com.intellij.openapi.vfs.VirtualFile;
import com.intellij.ui.JBColor;
import dev.hoghm.idea.core.*;
import java.awt.*;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.*;
import java.util.List;
import java.util.function.BiFunction;
import java.util.function.Consumer;
import javax.swing.*;

/** The tool window: three pages with their names on top, a menu for the rest, and one line for what is being done now. */
public final class HoghmPanel extends JPanel implements Disposable, Front {
    private static final String TAB="hoghm.tab";
    private final Project project;
    private final HoghmService service;
    private final Path folder;
    private final Map<String,HoghmTab> tabs=new LinkedHashMap<>();
    private final JButton gear=Ui.icon(AllIcons.General.GearPlain,"hoghm.gear","Check this PC, start a plan file, clean up, settings");
    private final HoghmNotice status=new HoghmNotice("hoghm.status"), notice=new HoghmNotice("hoghm.notice");
    private final JPanel pages=new JPanel(new CardLayout());
    private final Consumer<HoghmService.Snapshot> listener=this::update;
    private final Consumer<String> shows=run->page(WORKFLOWS);
    /** The user writes an answer, so the panel stays where it is and only says it. */
    private final Consumer<Model.Run> heldBack=this::sayNew;
    private String newRun, newWords;  // the run that this line is about, and the line
    private HoghmDemoHere demo;
    private boolean demoAway;
    private HoghmAir air;
    private HoghmWorkspaces workspaces;
    private HoghmConsole console;
    private HoghmWorkflows workflows;
    private HoghmLibrary library;
    private String page="", lastError="";
    private boolean modern=true, first, chosen, starting, disposed;

    public HoghmPanel(Project project) {
        super(null);
        this.project=project;
        service=HoghmService.get(project);
        folder=Path.of(Objects.toString(project.getBasePath(),"."));
        setName("hoghm.panel");
        if(!service.localProject()) {
            setLayout(new BorderLayout());
            add(Ui.label(PanelRules.NOT_LOCAL),BorderLayout.NORTH);
            return;
        }
        demo=new HoghmDemoHere(folder,service);
        air=new HoghmAir(project,service,this);
        workspaces=new HoghmWorkspaces(service,this,air,folder);
        console=new HoghmConsole(backend(),project.getBasePath(),air::hoghm);
        console.whenShown(this::showPlan);
        workflows=new HoghmWorkflows(project,service,this,air,workspaces);
        library=new HoghmLibrary(service,folder,libraryActions());
        pages.add(console,HOGHM);
        pages.add(workflows,WORKFLOWS);
        pages.add(library,LIBRARY);
        top();
        status.whenClosed(service::actionSucceeded);
        notice.whenClosed(()->demoAway=true);
        add(status);
        add(notice);
        add(pages);
        modern(true);  // every page begins like this; only an answer of an older Hoghm changes it
        page(PropertiesComponent.getInstance(project).getValue(TAB,HOGHM),false);
        hello();
        addHierarchyListener(e->{if((e.getChangeFlags() & java.awt.event.HierarchyEvent.SHOWING_CHANGED)!=0) service.setVisible(isShowing());});
        service.addShow(shows);
        service.whenHeldBack(heldBack);
        service.addListener(listener);
        String wanted=service.takeWanted();
        if(wanted!=null) page(WORKFLOWS);
        service.refresh();
    }

    // ---- the names of the pages, and the menu
    private void top() {
        ButtonGroup group=new ButtonGroup();
        tab(HOGHM,"Hoghm","The talk with Hoghm: ask anything about your workflows",group);
        tab(WORKFLOWS,"Workflows","Your workflows: what works, what waits for you, what is done",group);
        tab(LIBRARY,"Library","Demos, examples, agents and rules that plans can use",group);
        gear.addActionListener(e->gearMenu().show(gear,0,gear.getHeight()));
        add(gear);
    }

    private void tab(String name,String text,String tip,ButtonGroup group) {
        HoghmTab t=new HoghmTab(text,"hoghm.tab."+name,tip);
        t.addActionListener(e->page(name,true));
        group.add(t);
        tabs.put(name,t);
        add(t);
    }

    JPopupMenu gearMenu() {
        JPopupMenu menu=new JPopupMenu();
        menu.add(Ui.item("Check this PC…","hoghm.check","Is everything there that Hoghm needs? Repairs what it can",()->{new HoghmCheck(project,service).show();hello();}));  // a repair can change what the first words say
        menu.addSeparator();
        menu.add(Ui.item("Plan your work in Air…","hoghm.air","Copies a line for a new chat in Air. That chat becomes Main: it makes the plan with you, and the agents work as chats in Air",this::planInAir));
        menu.add(Ui.item("Start a plan file…","hoghm.start","Choose a plan file and start it as a workflow",()->HoghmDialogs.start(project,service)));
        if(modern) menu.add(Ui.item("Open a workspace file…","hoghm.open","A workspace that somebody has saved as one file",this::openWorkspace));
        menu.add(Ui.item("Clean up…","hoghm.clean","Hide or delete old workflows, and old files of Hoghm",()->new HoghmClean(project,service).show()));
        menu.addSeparator();
        menu.add(Ui.item("Refresh","hoghm.refresh","Reads everything again",this::refresh));
        menu.add(Ui.item("Settings…","hoghm.settings","Where Hoghm and its home are",()->ShowSettingsUtil.getInstance().showSettingsDialog(project,HoghmConfigurable.class)));
        return menu;
    }

    /** The talk is one for all projects, and a plan can have been replaced since. */
    private void showPlan(String run) {
        Path path=Path.of(run);
        if(!path.startsWith(folder)) notice.put(HoghmNotice.Kind.PROBLEM,"This plan belongs to another project. Open that project to see it.");
        else if(!Files.isRegularFile(path.resolve("view.json")) || Files.exists(path.resolve("hidden"))) notice.put(HoghmNotice.Kind.PROBLEM,"This plan is not there any more: another one has taken its place, or it was hidden or deleted.");
        else {
            service.refresh();
            service.showRun(run);
        }
    }

    private void sayNew(Model.Run run) {
        newRun=run.runDir();
        newWords="“"+Objects.toString(run.title(),run.run())+"” is new. Your answer here stays as it is.";
        notice.put(HoghmNotice.Kind.GOOD,newWords,new HoghmNotice.Choice("Show it","hoghm.notice.show",()->showNew(run)));
    }

    /** The line is no longer needed when its run is shown. */
    private void newIsShown(HoghmService.Snapshot state) {
        if(newRun==null || !PanelRules.same(newRun,state.selected())) return;
        if(notice.words().equals(newWords)) notice.put(null);
        newRun=null;
    }

    private void showNew(Model.Run run) {
        notice.put(null);
        service.showRun(run.runDir());
    }

    private void planInAir() {
        if(modern) workspaces.plan();
        else service.planInAir();
    }

    private void openWorkspace() {
        FileChooser.chooseFile(FileChooserDescriptorFactory.singleFile(),project,null,file->workspaces.use(file.toNioPath().toString(),file.getName()));
    }

    private void refresh() {
        service.refresh();
        library.refresh();
        console.refresh();
        hello();
    }

    // ---- pages
    @Override public void page(String name) { page(name,false); }

    /** byUser: the user has chosen it, so the first words don't come by themselves any more. */
    private void page(String name,boolean byUser) {
        if(!tabs.containsKey(name)) name=HOGHM;
        if(byUser && !chosen) {
            chosen=true;
            if(first && !HOGHM.equals(name)) service.request(c->c.helloAway(folder),Duration.ofSeconds(20),r->{},error->{});
        }
        tabs.get(name).setSelected(true);
        if(name.equals(page)) return;
        if(HOGHM.equals(page) && notice.words().equals(PLAN_HINT)) notice.put(null);  // it is about the field on that page
        page=name;
        ((CardLayout)pages.getLayout()).show(pages,name);
        PropertiesComponent.getInstance(project).setValue(TAB,name);
        if(HOGHM.equals(name)) console.refresh();
        if(LIBRARY.equals(name)) library.refresh();
        if(HOGHM.equals(name)) SwingUtilities.invokeLater(()->console.field.requestFocusInWindow());
    }

    String page() { return page; }

    // ---- Hoghm's first words; they also tell whether this Hoghm is 0.6.0 or newer
    private int tries;  // without an answer
    private javax.swing.Timer later;

    /** The first start after an update can be slow. No answer in time says nothing about the version, so it is asked again. */
    private void hello() {
        if(later!=null) later.stop();
        service.request(c->c.hello(folder),Duration.ofSeconds(20),r->{
            Model.Hello h;
            try { h=Parser.hello(r.stdout()); }
            catch(RuntimeException ex) {
                older();
                return;
            }
            modern(true);
            if(tries>0) library.refresh();
            tries=0;
            first=h.first();
            console.hello(h.text(),offers(h.offers()));
            if(first && !chosen) page(HOGHM);
        },error->{
            if(PanelRules.unknownCommand(error)) older();
            else again();
        });
    }

    private void again() {
        if(tries++==0) console.hello(null,offers(List.of(new Model.Offer("demo","Try the demo"),new Model.Offer("plan","Plan your own work"))));
        later=new javax.swing.Timer(Math.min(60,3<<Math.min(tries,5))*1000,e->{if(!disposed) hello();});
        later.setRepeats(false);
        later.start();
    }

    /** A Hoghm before 0.6.0: then the panel hides what it can't do. */
    private void older() {
        modern(false);
        console.hello(null,offers(List.of(new Model.Offer("demo","Try the demo"),new Model.Offer("plan","Plan your own work"))));
    }

    private void modern(boolean value) {
        modern=value;
        workflows.modern(value);
        library.modern(value);
    }

    @Override public boolean modern() { return modern; }

    private List<JButton> offers(List<Model.Offer> offers) {
        List<JButton> out=new ArrayList<>();
        for(Model.Offer o:offers) {
            Runnable action=switch(o.id()) {
                case "demo" -> this::chooseDemo;
                case "library" -> ()->libraryOf("Examples");
                case "plan" -> this::planWork;
                case "air" -> air::hoghm;
                default -> null;
            };
            if(action==null) continue;
            JButton b=Ui.button(o.label(),"hoghm.offer."+o.id(),offerTip(o.id()));
            b.addActionListener(e->action.run());
            out.add(b);
        }
        return out;
    }

    private static String offerTip(String id) {
        return switch(id) {
            case "demo" -> "The demos are in the Library: they show a whole workflow, played without an account";
            case "library" -> "Examples that you can use as they are, or change";
            case "plan" -> "You say what you want, here in the talk, and I make the plan";
            default -> "Opens the chat with Hoghm in Air";
        };
    }

    @Override public void chooseDemo() { libraryOf("Demos"); }

    /** The Library, with the first entry of this group chosen. */
    void libraryOf(String group) {
        page(LIBRARY,true);
        library.choose(group);
    }

    private static final String PLAN_HINT="Write below what you want to get done, for example: “One agent writes a short text about our product, a second one checks it.” I make a plan from it. Nothing works before you press Start.";

    /** The plan is made in the talk with Hoghm; it needs neither Air nor a file. */
    @Override public void planWork() {
        talkWith("");
        notice.put(PLAN_HINT);
    }

    @Override public void talkWith(String helper) {
        page(HOGHM,true);
        if(!helper.isBlank()) {
            String prefix="@"+helper+" ";
            if(!console.field.getText().startsWith(prefix)) console.field.setText(prefix+console.field.getText());
        }
        console.field.requestFocusInWindow();
    }

    @Override public HoghmNotice notice() { return notice; }
    HoghmNotice status() { return status; }

    private HoghmLibrary.Actions libraryActions() {
        return new HoghmLibrary.Actions() {
            @Override public void play(Model.Demo demo) { service.startDemo(modern?demo.name():null,true); }
            @Override public void real(Model.Demo demo) {
                if(modern && demo.name()!=null) workspaces.use(demo.name(),Objects.toString(demo.title(),demo.name()));
                else if(!modern) service.startDemo(null,false);
            }
            @Override public void use(Model.LibraryEntry example) { workspaces.use(example.workspace(),example.shownName()); }
            @Override public void get(String name) {
                notice.put(HoghmNotice.Kind.WORKS,"Getting the project…");
                service.command(c->c.getProject(name),"",Duration.ofMinutes(2),(failure,said)->{
                    notice.put(null);
                    if(failure==null) com.intellij.ide.impl.ProjectUtil.openOrImport(Path.of(said.trim()),project,true);
                });
            }
            @Override public void open(String file) { openFile(file); }
            @Override public void ask(String helper) {
                if("hoghm".equals(helper)) air.hoghm();
                else talkWith(helper);
            }
        };
    }

    private HoghmConsole.Backend backend() {
        return new HoghmConsole.Backend() {
            @Override public void history(Consumer<List<Model.ConsoleEntry>> done,Consumer<String> failed) {
                service.consoleCommand(false,(c,p)->c.history(p),null,Duration.ofSeconds(15),r->{
                    try {
                        if(r.exitCode()!=0) throw new IllegalArgumentException(r.stderr());
                        done.accept(Parser.consoleHistory(r.stdout()));
                    } catch(RuntimeException ex) { failed.accept(Objects.toString(ex.getMessage(),ex.toString())); }
                },failed);
            }
            @Override public void ask(String words,String hello,Consumer<Model.ConsoleEntry> done,Consumer<String> failed) {
                if(modern) answer(true,(c,p)->c.askHello(p),Commands.askJson(words,hello),done,failed);
                else answer(true,(c,p)->c.ask(p),words,done,failed);
            }
            @Override public void decide(String ref,boolean yes,Consumer<Model.ConsoleEntry> done,Consumer<String> failed) {
                answer(false,(c,p)->yes?c.yes(p,ref):c.no(p,ref),null,done,failed);
            }
            private void answer(boolean ask,BiFunction<Commands,Path,List<String>> command,String words,Consumer<Model.ConsoleEntry> done,Consumer<String> failed) {
                service.consoleCommand(ask,command,words,Duration.ofMinutes(16),r->{
                    try { done.accept(Parser.consoleAnswer(r.stdout())); }
                    catch(RuntimeException ex) { failed.accept(Objects.toString(ex.getMessage(),ex.toString())); }
                },failed);
            }
        };
    }

    @Override public void openFile(String file) {
        ApplicationManager.getApplication().executeOnPooledThread(()->{
            try {
                Path path=Path.of(file);
                VirtualFile vf=Files.isRegularFile(path)?LocalFileSystem.getInstance().refreshAndFindFileByNioFile(path):null;
                if(vf==null) {
                    service.showError("File not found: "+file);
                    return;
                }
                vf.refresh(false,false);
                service.actionSucceeded();
                ApplicationManager.getApplication().invokeLater(()->{if(!project.isDisposed()) new OpenFileDescriptor(project,vf).navigate(true);});
            } catch(RuntimeException e) { service.showError("Can't open the file: "+Objects.toString(e.getMessage(),file)); }
        });
    }

    // ---- what Hoghm says
    private void update(HoghmService.Snapshot state) {
        if(disposed) return;
        workflows.update(state);
        workspaces.update(state);
        newIsShown(state);
        tabs.get(WORKFLOWS).number(workflows.waiting());
        demoHere(state);
        String error=state.error();
        if(!error.equals(lastError)) {
            lastError=error;
            status.put(HoghmNotice.Kind.PROBLEM,error.isBlank()?null:error);
        }
        if(state.starting() && !notice.works()) notice.put(HoghmNotice.Kind.WORKS,"Starting the workflow…");
        else if(!state.starting() && starting && notice.works()) notice.put(null);
        starting=state.starting();
    }

    /** A project that is a demo says so, as long as none of its runs is working. */
    private void demoHere(HoghmService.Snapshot state) {
        if(!demo.there()) return;
        if(state.runs().stream().anyMatch(r->!r.hidden() && "alive".equals(r.controller()))) demoAway=false;
        else if(!demoAway && !state.starting() && notice.words().isEmpty()) sayDemo(state);
    }

    private void sayDemo(HoghmService.Snapshot state) {
        notice.put(HoghmNotice.Kind.GOOD,demo.about(),new HoghmNotice.Choice(state.runs().isEmpty()?"Play it":"Play it again","hoghm.demo.here",()->{
            demoAway=true;
            notice.put(null);
            demo.play();
        }));
    }

    // ---- the place of everything
    @Override public void doLayout() {
        if(console==null) {
            super.doLayout();
            return;
        }
        int width=getWidth(), height=getHeight(), x=6, top=32;
        Dimension g=gear.getPreferredSize();
        int room=width-g.width-12, needed=0;
        for(HoghmTab t:tabs.values()) { t.tight(false); needed+=t.getPreferredSize().width+2; }
        for(HoghmTab t:tabs.values()) t.tight(needed>room);
        if(needed>room) x=2;
        for(HoghmTab t:tabs.values()) {
            Dimension size=t.getPreferredSize();
            t.setBounds(x,(top-size.height)/2,size.width,size.height);
            x+=size.width+2;
        }
        gear.setBounds(width-g.width-(needed>room?2:6),(top-g.height)/2,g.width,g.height);
        int y=top+1;
        for(HoghmNotice n:List.of(status,notice)) {
            if(!n.isVisible()) continue;
            int high=n.heightFor(width);
            n.setBounds(0,y,width,high);
            y+=high;
        }
        pages.setBounds(0,y,width,Math.max(0,height-y));
    }

    @Override protected void paintChildren(Graphics g) {
        super.paintChildren(g);
        if(console==null) return;
        g.setColor(JBColor.border());
        g.fillRect(0,32,getWidth(),1);
    }

    @Override public void dispose() {
        disposed=true;
        if(later!=null) later.stop();
        if(air==null) return;
        air.dispose();
        service.removeListener(listener);
        service.removeShow(shows);
        service.setVisible(false);
    }
}
