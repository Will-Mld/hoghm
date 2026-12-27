package dev.hoghm.idea;

import com.intellij.icons.AllIcons;
import com.intellij.openapi.fileChooser.FileChooserFactory;
import com.intellij.openapi.fileChooser.FileSaverDescriptor;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.Messages;
import com.intellij.openapi.vfs.VirtualFileWrapper;
import com.intellij.ui.JBColor;
import com.intellij.ui.OnePixelSplitter;
import com.intellij.ui.components.JBList;
import dev.hoghm.idea.core.*;
import java.awt.*;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;
import java.nio.file.Path;
import java.time.Duration;
import java.time.ZoneId;
import java.util.*;
import java.util.List;
import javax.swing.*;

/** The page Workflows: the list on the left; on the right the chosen run with its picture, what waits for the user and the messages, or all runs at a glance. */
final class HoghmWorkflows extends JPanel {
    private static final int NARROW=700;
    private static final String QUESTION="question", PICTURE="picture", MESSAGES="messages";
    private final Project project;
    private final HoghmService service;
    private final Front front;
    private final HoghmAir air;
    private final HoghmWorkspaces workspaces;

    private final DefaultListModel<Model.Run> listModel=new DefaultListModel<>();
    private final JBList<Model.Run> list=new JBList<>(listModel);
    private final JScrollPane listPane=Ui.scroll(list);
    private final OnePixelSplitter split=new OnePixelSplitter(false,0.22f);
    private final JPanel right=new JPanel(new CardLayout());
    private final HoghmDashboard glance;
    private final Column empty=new Column(10,24,24,24);

    private final JButton back=Ui.icon(AllIcons.Actions.Back,"hoghm.back","All workflows at a glance");
    private final JLabel title=Ui.title(""), state=Ui.hint("");
    private final Map<RunState.Button,JButton> stateButtons=new EnumMap<>(RunState.Button.class);
    private final JButton mainChat=Ui.button("Open Main chat","hoghm.mainchat","The chat in Air in which this workflow is planned and decided");
    private final JButton more=Ui.icon(AllIcons.Actions.More,"hoghm.run.more","More for this workflow");
    private final Flow buttons=new Flow(6);
    private final HoghmLabelArea note=HoghmLabelArea.colored("","grey");
    private final HoghmTurn turn;
    private final HoghmPicture picture=new HoghmPicture();
    private final JScrollPane pictureScroll=Ui.scroll(picture);
    private final MarkdownPane messages=new MarkdownPane("",true);
    private final JScrollPane messageScroll=Ui.scroll(messages);
    private final JPanel talk=new JPanel(new BorderLayout(0,2));
    private final Map<String,HoghmTab> parts=new LinkedHashMap<>();
    private final Flow partRow=new Flow(2);
    private final Detail detail;

    private Model.Run run;
    private Model.View view;
    private String lastRun="", part="", messagesText="", mainSession, mainAgent;
    private boolean updating, modern;
    private List<Model.Run> runs=List.of();
    private Map<String,Model.View> views=Map.of();

    HoghmWorkflows(Project project,HoghmService service,Front front,HoghmAir air,HoghmWorkspaces workspaces) {
        super(new BorderLayout());
        this.project=project;
        this.service=service;
        this.front=front;
        this.air=air;
        this.workspaces=workspaces;
        setName("hoghm.workflows");
        turn=new HoghmTurn(project,service,front::openFile,this::changeWithMain,this::relayout);
        detail=new Detail();
        glance=new HoghmDashboard(this::choose);
        makeList();
        header();
        body();
        empty();
        right.add(glance,"glance");
        right.add(detail,"detail");
        right.add(Ui.scroll(empty),"empty");
        split.setFirstComponent(listPane);
        split.setSecondComponent(right);
        split.setHonorComponentsMinimumSize(false);
        add(split,BorderLayout.CENTER);
    }

    void modern(boolean value) {
        modern=value;
        turn.modern(value);
    }

    // ---- the list
    private void makeList() {
        list.setName("hoghm.runs");
        list.setSelectionMode(ListSelectionModel.SINGLE_SELECTION);
        list.setFixedCellHeight(44);
        list.setCellRenderer((l,value,index,selected,focus)->row(l,value,selected));
        list.addListSelectionListener(e->{if(!e.getValueIsAdjusting() && !updating && list.getSelectedValue()!=null) choose(list.getSelectedValue().runDir());});
        list.addMouseListener(new MouseAdapter() {
            @Override public void mousePressed(MouseEvent e) { popup(e); }
            @Override public void mouseReleased(MouseEvent e) { popup(e); }
            private void popup(MouseEvent e) {
                int i=list.locationToIndex(e.getPoint());
                if(!e.isPopupTrigger() || i<0 || !list.getCellBounds(i,i).contains(e.getPoint())) return;
                rowMenu(listModel.get(i)).show(list,e.getX(),e.getY());
            }
        });
        listPane.setHorizontalScrollBarPolicy(ScrollPaneConstants.HORIZONTAL_SCROLLBAR_NEVER);
    }

    private JComponent row(JList<? extends Model.Run> l,Model.Run value,boolean selected) {
        Model.View v=views.get(value.runDir());
        Column cell=new Column(1,5,8,4);
        cell.setOpaque(true);
        cell.setBackground(selected?l.getSelectionBackground():l.getBackground());
        JLabel name=Ui.label(Objects.toString(value.title(),value.run()));
        name.setIcon(Ui.dot(RunState.mood(value,v)));
        name.setForeground(selected?l.getSelectionForeground():l.getForeground());
        JLabel detail=Ui.hint(Presentation.detail(value,ZoneId.systemDefault()));
        detail.setBorder(BorderFactory.createEmptyBorder(0,16,0,0));
        cell.add(name);
        cell.add(detail);
        cell.setSize(Math.max(80,l.getWidth()),44);
        cell.doLayout();
        return cell;
    }

    /** Right click on a run of the list. */
    JPopupMenu rowMenu(Model.Run r) {
        JPopupMenu menu=new JPopupMenu();
        JMenuItem hide=Ui.item("Hide","hoghm.run.hide",()->hide(r));
        JMenuItem delete=Ui.item("Delete for good…","hoghm.run.delete",()->delete(r));
        hide.setEnabled(PanelRules.tickable(r));
        delete.setEnabled(PanelRules.tickable(r));
        menu.add(hide);
        menu.add(delete);
        return menu;
    }

    private void hide(Model.Run r) {
        service.cleanup("hide",List.of(r.runDir()),(said,done)->{if(!done) front.notice().put(HoghmNotice.Kind.PROBLEM,said);});
        if(r==run || run!=null && Objects.equals(r.runDir(),run.runDir())) service.select(null);
    }

    private void delete(Model.Run r) {
        if(!HoghmClean.confirmDelete(project,1)) return;
        service.cleanup("delete",List.of(r.runDir()),(said,done)->{if(!done) front.notice().put(HoghmNotice.Kind.PROBLEM,said);});
    }

    /** null: all runs at a glance. */
    void choose(String path) {
        service.select(path);
        front.page(Front.WORKFLOWS);
    }

    // ---- the line above a run
    private void header() {
        back.addActionListener(e->service.select(null));
        more.addActionListener(e->{if(run!=null) moreMenu().show(more,0,more.getHeight());});
        title.setName("hoghm.run.title");
        state.setName("hoghm.run.state");
        note.setName("hoghm.run.note");
        stateButton(RunState.Button.GO_ON,"Go on","hoghm.run.continue","Goes on where it stopped",this::goOn);
        stateButton(RunState.Button.PAUSE,"Pause","hoghm.run.pause","Nothing new starts. Steps that work now finish",()->action("pause"));
        stateButton(RunState.Button.STOP,"Stop for now","hoghm.run.stop","The agents end now. “Go on” continues later",()->action("stop"));
        stateButton(RunState.Button.RESULTS,"Open the results","hoghm.run.results","Shows the files that the steps have made",this::results);
        stateButton(RunState.Button.SAVE,"Save as a file…","hoghm.run.save","Everything of this workflow in one file, to keep or to give to somebody",()->save(run));
        stateButton(RunState.Button.HIDE,"Hide","hoghm.run.hidebutton","Takes it out of the list. Clean up can show it again",()->hide(run));
        mainChat.addActionListener(e->openMain());
        buttons.add(mainChat);
        buttons.add(more);
    }

    private void stateButton(RunState.Button which,String text,String name,String tip,Runnable action) {
        JButton b=Ui.button(text,name,tip);
        b.addActionListener(e->{if(run!=null) action.run();});
        stateButtons.put(which,b);
        buttons.add(b);
    }

    private void goOn() {
        if("PAUSED".equals(run.status()) && "alive".equals(run.controller())) action("unpause");
        else service.continueRun(run.runDir());
    }

    private void action(String what) {
        String path=run.runDir();
        service.command(c->c.action(what,Path.of(path)),null,error->{if(error!=null) service.showError(error);});
    }

    private void changeWithMain() {
        if(run==null) return;
        if(HoghmAir.chat(view,HoghmAir.MAIN)!=null) air.open(run,view,HoghmAir.MAIN);
        else workspaces.change(run,Objects.toString(run.title(),"the plan"));
    }

    private void openMain() {
        if(HoghmAir.chat(view,HoghmAir.MAIN)!=null) air.open(run,view,HoghmAir.MAIN);
        else if(mainSession!=null) air.show(mainAgent,mainSession,()->front.notice().put(null),why->front.notice().put(HoghmNotice.Kind.PROBLEM,"Air doesn't show Main's chat: "+why));
    }

    /** Whether a run that was made from a workspace has a Main chat. Asked once for each run that is chosen. */
    private void askMain(Model.Run r) {
        mainSession=null;
        mainAgent=null;
        if(!modern || r==null) return;
        String path=r.runDir();
        service.request(c->c.mainShown(Path.of(path),Path.of(project.getBasePath())),Duration.ofSeconds(20),x->{
            try {
                Model.MainChat chat=Parser.mainChat(x.stdout());
                if(run==null || !Objects.equals(run.runDir(),path)) return;
                mainSession=chat.session();
                mainAgent=chat.agent();
                showState();
            } catch(RuntimeException ignored) { /* a Hoghm that can't tell has no such chat */ }
        },error->{});
    }

    private void relayout() { detail.revalidate(); }

    JPopupMenu moreMenu() {
        JPopupMenu menu=new JPopupMenu();
        if(HoghmAir.chat(view,HoghmAir.MAIN)!=null || mainSession!=null) {
            air.entries(menu,run,view,HoghmAir.MAIN);
            menu.addSeparator();
        }
        List<RunState.Button> shown=RunState.of(run,view).buttons();
        JPopupMenu rows=rowMenu(run);
        for(Component c:rows.getComponents()) if(!(c instanceof JMenuItem i && "hoghm.run.hide".equals(i.getName()) && shown.contains(RunState.Button.HIDE))) menu.add(c);
        return menu;
    }

    // ---- results and saving
    private List<Model.FileRef> resultFiles() { return view==null?List.of():RunState.results(view).stream().filter(f->Path.of(f.path()).toFile().length()>0).toList(); }

    private void results() {
        List<Model.FileRef> files=resultFiles();
        if(files.isEmpty()) front.notice().put("This workflow has made no result files.");
        else if(files.size()==1) front.openFile(files.getFirst().path());
        else resultsMenu().show(stateButtons.get(RunState.Button.RESULTS),0,stateButtons.get(RunState.Button.RESULTS).getHeight());
    }

    JPopupMenu resultsMenu() {
        JPopupMenu menu=new JPopupMenu();
        List<Model.FileRef> files=resultFiles();
        Set<String> last=new HashSet<>();
        for(Model.Step s:view==null?List.<Model.Step>of():view.steps()) if(RunState.last(view,s)) for(Model.FileRef f:s.files()) last.add(f.path());
        boolean before=true;
        for(Model.FileRef f:files) {
            boolean now=last.contains(f.path());
            if(before && !now && menu.getComponentCount()>0) menu.addSeparator();
            before=now;
            menu.add(Ui.item(f.what()+": "+HoghmTurn.fileName(f.path()),"hoghm.result",()->front.openFile(f.path())));
        }
        return menu;
    }

    private void save(Model.Run r) {
        var descriptor=new FileSaverDescriptor("Save as a File","Everything of this workflow in one file. Hoghm looks for private things before it writes it.","json");
        String name=Objects.toString(r.run(),"workflow").replaceAll("[^\\w.-]+","-")+".hoghm";
        VirtualFileWrapper target=FileChooserFactory.getInstance().createSaveFileDialog(descriptor,project).save(Path.of(project.getBasePath()),name);
        if(target!=null) saveTo(r,target.getFile().toPath(),List.of(),List.of());
    }

    /** When Hoghm finds something private, the user says what is hidden and what may stay, and it is tried again. */
    void saveTo(Model.Run r,Path out,List<String> hide,List<String> allow) {
        String path=r.runDir();
        boolean whole=modern;
        front.notice().put(HoghmNotice.Kind.WORKS,"Saving “"+Objects.toString(r.title(),r.run())+"”…");
        service.request(c->c.save(Path.of(path),out,whole,hide,allow),Duration.ofMinutes(2),x->front.notice().put("Saved: "+out),why->{
            if(!HoghmPrivate.found(why)) {
                front.notice().put(HoghmNotice.Kind.PROBLEM,"It was not saved: "+why);
                return;
            }
            front.notice().put(null);
            HoghmPrivate ask=new HoghmPrivate(project,why);
            if(ask.showAndGet()) saveTo(r,out,ask.hide(),ask.allow());
        });
    }

    // ---- the parts of a run
    private void body() {
        picture.handlers(this::stepMenu,this::doubleClick);
        picture.observeScroll(pictureScroll);
        messages.setName("hoghm.messages");
        messageScroll.setHorizontalScrollBarPolicy(ScrollPaneConstants.HORIZONTAL_SCROLLBAR_NEVER);
        JLabel head=Ui.hint("Messages");
        head.setBorder(BorderFactory.createEmptyBorder(4,10,0,0));
        messages.setBorder(BorderFactory.createEmptyBorder(0,10,6,10));
        talk.setOpaque(false);
        talk.add(head,BorderLayout.NORTH);
        talk.add(messageScroll,BorderLayout.CENTER);
        for(String[] p:new String[][]{{QUESTION,"Question","What waits for you"},{PICTURE,"Picture","The steps of the workflow"},{MESSAGES,"Messages","What the agents and you have written"}}) {
            HoghmTab tab=new HoghmTab(p[1],"hoghm.part."+p[0],p[2]);
            tab.addActionListener(e->{
                part=p[0];
                detail.revalidate();
                detail.repaint();
            });
            parts.put(p[0],tab);
            partRow.add(tab);
        }
    }

    /** One click on a step. */
    JPopupMenu stepMenu(Model.Step step) {
        JPopupMenu menu=new JPopupMenu();
        if(run==null) return menu;
        String path=run.runDir(), name=step.step(), now=Objects.toString(step.state(),"");
        boolean live="alive".equals(run.controller()), agent="agent".equals(step.kind()), works=List.of("RUNNING","ASKING").contains(now);
        for(Model.FileRef f:step.files()) if(f.path()!=null) menu.add(Ui.item(fileWord(f.what())+": "+HoghmTurn.fileName(f.path()),"hoghm.step.file",()->front.openFile(f.path())));
        if(live && agent && works) menu.add(Ui.item("Write to this agent…","hoghm.step.write",()->write(path,step)));
        if(live && works) menu.add(Ui.item("End this step…","hoghm.step.end",()->end(path,name)));
        if(live && agent && (works || "FAILED".equals(now) && !Objects.equals(name,turn.failedStep()))) menu.add(Ui.item("I did it by hand…","hoghm.step.byhand",()->byHand(path,step)));
        if(agent && step.attempt()>0) {
            if(menu.getComponentCount()>0) menu.addSeparator();
            air.entries(menu,run,view,name);
        }
        return menu;
    }

    private static String fileWord(String what) {
        return switch(Objects.toString(what,"")) {
            case "result" -> "The result";
            case "prompt" -> "Its task";
            case "log" -> "What it has done";
            default -> what==null?"File":what.substring(0,1).toUpperCase(Locale.ROOT)+what.substring(1);
        };
    }

    private void doubleClick(Model.Step step) {
        if(run!=null && step.air()!=null) air.open(run,view,step.step());
    }

    private void write(String path,Model.Step step) {
        String words=Messages.showMultilineInputDialog(project,"What should “"+Objects.toString(step.title(),step.step())+"” know?","Write to This Agent","",null,null);
        if(words!=null && !words.isBlank()) service.command(c->c.tell(Path.of(path),step.step(),Commands.messageId(),false),words,error->{if(error!=null) service.showError(error);});
    }

    private void end(String path,String step) {
        String words=Messages.showMultilineInputDialog(project,"It counts as failed; then you can try it again or send it back. Why do you end it?","End This Step","",null,null);
        if(words!=null && !words.isBlank()) service.command(c->c.end(Path.of(path),step,Commands.messageId()),words,Duration.ofSeconds(45),error->{if(error!=null) service.showError(error);});
    }

    private void byHand(String path,Model.Step step) {
        String words=HoghmDialogs.byHand(project,step);
        if(words!=null && !words.isBlank()) service.command(c->c.byHand(Path.of(path),step.step(),Commands.messageId()),words,Duration.ofSeconds(45),error->{if(error!=null) service.showError(error);});
    }

    private void empty() {
        empty.setName("hoghm.workflows.empty");
        empty.add(HoghmLabelArea.large("No workflows yet"));
        empty.add(HoghmLabelArea.colored("A workflow is a plan that agents carry out step by step. You see the plan before it starts, and you decide on the way.","grey"));
        JButton demo=Ui.primary("Try the demo","hoghm.empty.demo","A small workflow that test agents play. No account is needed");
        demo.addActionListener(e->front.chooseDemo());
        JButton plan=Ui.button("Plan your own work","hoghm.empty.plan","You tell Hoghm what you want, and it makes the plan");
        plan.addActionListener(e->front.planWork());
        empty.add(new Flow(8,demo,plan));
    }

    // ---- what is shown
    /** How many runs wait for the user. */
    int waiting() {
        int n=0;
        for(Model.Run r:runs) if(Dashboard.waits(r,views.get(r.runDir()))) n++;
        return n;
    }

    void update(HoghmService.Snapshot snapshot) {
        views=snapshot.views();
        List<Model.Run> shown=new ArrayList<>();
        for(Model.Run r:snapshot.runs()) if(!r.hidden()) shown.add(Presentation.current(r,views.get(r.runDir())));
        runs=List.copyOf(shown);
        glance.update(runs,views);
        fillList();
        run=runs.stream().filter(r->PanelRules.same(snapshot.selected(),r.runDir())).findFirst().orElse(null);
        view=run==null?null:views.get(run.runDir());
        String path=run==null?"":run.runDir();
        if(!Objects.equals(path,lastRun)) {
            lastRun=path;
            picture.resetFollow();
            part="";
            askMain(run);
        }
        picture.setView(view);
        turn.update(run,view);
        showState();
        showMessages();
        showPage(snapshot.starting());
        detail.revalidate();
        detail.repaint();
    }

    private void fillList() {
        updating=true;
        for(int i=0;i<runs.size();i++) {
            Model.Run wanted=runs.get(i);
            int found=-1;
            for(int j=i;j<listModel.size();j++) if(Objects.equals(wanted.runDir(),listModel.get(j).runDir())) { found=j; break; }
            if(found<0) listModel.add(i,wanted);
            else if(found!=i) { listModel.remove(found); listModel.add(i,wanted); }
            else if(!wanted.equals(listModel.get(i))) listModel.set(i,wanted);
        }
        while(listModel.size()>runs.size()) listModel.remove(listModel.size()-1);
        int index=-1;
        String chosen=service.snapshot().selected();
        for(int i=0;i<listModel.size();i++) if(PanelRules.same(chosen,listModel.get(i).runDir())) index=i;
        if(index<0) list.clearSelection();
        else if(list.getSelectedIndex()!=index) list.setSelectedIndex(index);
        list.repaint();
        updating=false;
    }

    private void showPage(boolean starting) {
        String card=run!=null?"detail":runs.isEmpty() && !starting?"empty":"glance";
        ((CardLayout)right.getLayout()).show(right,card);
        boolean narrow=getWidth()>0 && getWidth()<NARROW;
        listPane.setVisible(!runs.isEmpty() && (!narrow || run==null));
        right.setVisible(!narrow || run!=null || runs.isEmpty());
        back.setVisible(run!=null);
        split.revalidate();
    }

    @Override public void doLayout() {
        boolean before=listPane.isVisible(), after=right.isVisible();
        boolean narrow=getWidth()<NARROW;
        listPane.setVisible(!runs.isEmpty() && (!narrow || run==null));
        right.setVisible(!narrow || run!=null || runs.isEmpty());
        if(before!=listPane.isVisible() || after!=right.isVisible()) split.revalidate();
        super.doLayout();
    }

    private void showState() {
        RunState now=RunState.of(run,view);
        title.setText(run==null?"":Objects.toString(run.title(),run.run()));
        title.setIcon(run==null?null:Ui.dot(RunState.mood(run,view)));
        state.setText(run==null?"":Presentation.detail(run,ZoneId.systemDefault()));
        for(var b:stateButtons.entrySet()) b.getValue().setVisible(now.buttons().contains(b.getKey()));
        if(now==RunState.PAUSED) stateButtons.get(RunState.Button.GO_ON).setToolTipText("New steps may start again");
        else if(run!=null && (run.needsAir() || view!=null && view.needsAir())) stateButtons.get(RunState.Button.GO_ON).setToolTipText("Its agents are chats in Air: this copies the line for a new Main chat there");
        else stateButtons.get(RunState.Button.GO_ON).setToolTipText("Goes on where it stopped");
        boolean main=HoghmAir.chat(view,HoghmAir.MAIN)!=null || mainSession!=null;
        mainChat.setVisible(run!=null && main && now!=RunState.REVIEW);
        more.setVisible(run!=null);
        String problem=now==RunState.DAMAGED?Objects.toString(run.problem(),"This workflow is damaged."):null;
        String text=problem!=null?problem:view!=null && view.newer()?"This workflow comes from a newer Hoghm than this panel. Some of it may not be shown.":
            now==RunState.STOPPED && !turn.hasItem() && TurnRules.canContinue(run)?"It is stopped. “Go on” starts it again where it stopped.":
            now==RunState.ELSEWHERE?"It works on another system of this PC, so it can only be watched here.":"";
        note.setText(text);
        note.setForeground(problem!=null?Ui.mood("bad"):Ui.grey());
        note.setVisible(!text.isEmpty());
        detail.revalidate();
    }

    private void showMessages() {
        StringBuilder b=new StringBuilder();
        List<Model.Message> all=view==null?List.of():view.messages();
        for(Model.Message m:all.subList(Math.max(0,all.size()-200),all.size())) {
            b.append("**").append(who(m.from())).append(" → ").append(who(m.to())).append("**");
            if(m.type()!=null) b.append(" · ").append(m.type().toLowerCase(Locale.ROOT));
            b.append("\n").append(Objects.toString(m.text(),"").strip()).append("\n\n");
        }
        String value=b.toString();
        if(value.equals(messagesText)) return;
        JScrollBar bar=messageScroll.getVerticalScrollBar();
        boolean atEnd=bar.getValue()+bar.getVisibleAmount()>=bar.getMaximum()-12;
        int position=bar.getValue();
        messagesText=value;
        messages.show(value);
        SwingUtilities.invokeLater(()->bar.setValue(atEnd?bar.getMaximum():position));
    }

    private String who(String id) {
        if(id==null) return "?";
        if("main".equals(id)) return "you";
        return TurnRules.stepTitle(view,id);
    }

    String messagesText() { return messagesText; }

    // ---- the place of the parts
    /** The chosen run: its line on top, below the question, the picture and the messages, arranged after the room there is. */
    private final class Detail extends JPanel {
        private final Line head=new Line(8,170,new Column(0) {{ add(title); add(state); }},buttons);
        private final List<Rectangle> lines=new ArrayList<>();

        Detail() {
            super(null);
            setName("hoghm.detail");
            head.setBorder(BorderFactory.createEmptyBorder(6,0,6,10));
            add(back);
            add(head);
            add(note);
            add(partRow);
            add(turn);
            add(pictureScroll);
            add(talk);
        }

        @Override public void doLayout() {
            int w=getWidth(), h=getHeight();
            lines.clear();
            boolean beside=h<260 && w>=900 && turn.hasItem();  // low and wide: what waits for the user gets the whole height
            int x=beside?(int)(w*0.55):0, y=header(x,w-x);
            if(!beside) {
                lines.add(new Rectangle(0,y,w,1));
                place(new Rectangle(0,y+1,w,Math.max(0,h-y-1)));
                return;
            }
            for(Component c:List.of(turn,pictureScroll,talk,partRow)) c.setBounds(0,0,0,0);
            picture.setCompact(true);
            turn.setBounds(0,0,x-1,h);
            lines.add(new Rectangle(x-1,0,1,h));
            lines.add(new Rectangle(x,y,w-x,1));
            Rectangle rest=new Rectangle(x,y+1,w-x,Math.max(0,h-y-1));
            if(messagesText.isEmpty()) pictureScroll.setBounds(rest);
            else columns(rest,new double[]{0.6,0.4},pictureScroll,talk);
        }

        /** The title of the run, its state and buttons, and the note below them. Returns where they end. */
        private int header(int x,int w) {
            Dimension arrow=back.isVisible()?back.getPreferredSize():new Dimension(0,0);
            int headHeight=Ui.height(head,w-arrow.width-6);
            back.setBounds(x+4,6+Math.max(0,(Math.min(headHeight,40)-arrow.height)/2-4),arrow.width,arrow.height);
            head.setBounds(x+arrow.width+6,0,Math.max(1,w-arrow.width-6),headHeight);
            int y=headHeight;
            if(note.isVisible()) {
                int high=Ui.height(note,w-20);
                note.setBounds(x+10,y,w-20,high);
                y+=high+6;
            }
            return y;
        }

        private void place(Rectangle r) {
            boolean asks=turn.hasItem(), said=!messagesText.isEmpty(), narrow=r.width<560, low=r.height<430;
            List<String> there=new ArrayList<>();
            if(asks) there.add(QUESTION);
            there.add(PICTURE);
            if(said) there.add(MESSAGES);
            if(!there.contains(part)) part=asks?QUESTION:PICTURE;
            for(Component c:List.of(turn,pictureScroll,talk,partRow)) c.setBounds(0,0,0,0);
            picture.setCompact(low || narrow);
            if(narrow && low) tabs(r,there);
            else if(narrow) {
                int ph=pictureHeight(r,asks?0.28:0.45);
                pictureScroll.setBounds(r.x,r.y,r.width,ph);
                lines.add(new Rectangle(r.x,r.y+ph,r.width,1));
                List<String> rest=new ArrayList<>(there);
                rest.remove(PICTURE);
                if(part.equals(PICTURE)) part=rest.isEmpty()?PICTURE:rest.getFirst();
                Rectangle below=new Rectangle(r.x,r.y+ph+1,r.width,r.height-ph-1);
                if(rest.size()>1) tabs(below,rest);
                else if(!rest.isEmpty()) show(rest.getFirst(),below);
            }
            else if(low) {
                if(asks && said && r.width>=1000) columns(r,new double[]{0.46,0.30,0.24},turn,pictureScroll,talk);
                else if(asks) columns(r,new double[]{0.58,0.42},turn,said?null:pictureScroll);
                else if(said) columns(r,new double[]{0.62,0.38},pictureScroll,talk);
                else pictureScroll.setBounds(r);
            }
            else {
                int ph=pictureHeight(r,asks?0.45:said?0.6:1);
                pictureScroll.setBounds(r.x,r.y,r.width,ph);
                lines.add(new Rectangle(r.x,r.y+ph,r.width,1));
                Rectangle below=new Rectangle(r.x,r.y+ph+1,r.width,Math.max(0,r.height-ph-1));
                if(asks && said) columns(below,new double[]{0.64,0.36},turn,talk);
                else if(asks) turn.setBounds(below);
                else if(said) talk.setBounds(below);
            }
        }

        /** In two columns: what is on the right is the picture above the messages. */
        private void columns(Rectangle r,double[] shares,JComponent... parts) {
            int x=r.x;
            for(int i=0;i<shares.length;i++) {
                int wide=i==shares.length-1?r.x+r.width-x:(int)(r.width*shares[i]);
                Rectangle box=new Rectangle(x,r.y,wide,r.height);
                if(i>0) lines.add(new Rectangle(x-1,r.y,1,r.height));
                if(parts[i]==null) {
                    int ph=(int)(r.height*0.55);
                    pictureScroll.setBounds(box.x,box.y,box.width,ph);
                    lines.add(new Rectangle(box.x,box.y+ph,box.width,1));
                    talk.setBounds(box.x,box.y+ph+1,box.width,box.height-ph-1);
                }
                else parts[i].setBounds(box);
                x+=wide;
            }
        }

        /** Only one part at a time, chosen with the names above it. */
        private void tabs(Rectangle r,List<String> shown) {
            for(var p:parts.entrySet()) {
                p.getValue().setVisible(shown.contains(p.getKey()));
                p.getValue().setSelected(p.getKey().equals(part));
            }
            int high=partRow.heightFor(r.width-12);
            partRow.setBounds(r.x+6,r.y,r.width-12,high);
            show(part,new Rectangle(r.x,r.y+high,r.width,r.height-high));
        }

        private void show(String which,Rectangle r) {
            switch(which) {
                case QUESTION -> turn.setBounds(r);
                case MESSAGES -> talk.setBounds(r);
                default -> pictureScroll.setBounds(r);
            }
        }

        private int pictureHeight(Rectangle r,double share) {
            int need=picture.heightFor(r.width,pictureScroll.getHorizontalScrollBar().getPreferredSize().height);
            return Math.max(Math.min(60,r.height),Math.min(need,(int)(r.height*share)));
        }

        @Override protected void paintChildren(Graphics g) {
            super.paintChildren(g);
            g.setColor(JBColor.border());
            for(Rectangle line:lines) g.fillRect(line.x,line.y,line.width,line.height);
        }
    }
}
