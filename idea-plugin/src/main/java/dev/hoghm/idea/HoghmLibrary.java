package dev.hoghm.idea;

import com.intellij.ui.OnePixelSplitter;
import com.intellij.ui.components.JBList;
import dev.hoghm.idea.core.*;
import java.awt.*;
import java.nio.file.Path;
import java.time.Duration;
import java.util.*;
import java.util.List;
import java.util.function.Consumer;
import javax.swing.*;

/** What plans can use: the demos and examples first, then agents, tool servers, pages and rules. Hoghm says what is there for this project. */
final class HoghmLibrary extends JPanel {
    /** One line of the list: a group's name, a demo, or an entry of the Library. */
    record Row(String group,Model.Demo demo,Model.LibraryEntry entry) {
        String name() { return demo!=null?demo.name():entry!=null?entry.name():group; }
        String title() { return demo!=null?Objects.toString(demo.title(),demo.name()):entry!=null?Objects.toString(entry.shownName(),""):group; }
    }
    /** What the buttons do. */
    interface Actions {
        void play(Model.Demo demo);
        void real(Model.Demo demo);
        void use(Model.LibraryEntry example);
        void get(String project);
        void open(String file);
        void ask(String helper);
    }
    private static final Model.Demo OLD_DEMO=new Model.Demo(null,"The demo","A small piece of work that shows how agents work together and where you decide. No account is needed.",false);

    private final HoghmService service;
    private final Path project;
    private final Actions actions;
    private final DefaultListModel<Row> model=new DefaultListModel<>();
    private final JBList<Row> list=new JBList<>(model);
    private final Column details=new Column(8,10,12,10);
    private final OnePixelSplitter split=new OnePixelSplitter(false,0.38f);
    private boolean modern, vertical;
    private List<Model.Demo> demos=List.of();
    private String wanted;  // a group to choose from as soon as the list is there

    HoghmLibrary(HoghmService service,Path project,Actions actions) {
        super(new BorderLayout());
        this.service=service;
        this.project=project;
        this.actions=actions;
        setName("hoghm.library");
        list.setName("hoghm.library.list");
        list.getEmptyText().setText("Loading…");
        list.setSelectionMode(ListSelectionModel.SINGLE_SELECTION);
        list.setCellRenderer((l,row,index,selected,focus)->cell(l,row,selected));
        list.addListSelectionListener(e->{if(!e.getValueIsAdjusting()) show(list.getSelectedValue());});
        details.setName("hoghm.library.details");
        JScrollPane right=Ui.scroll(details);
        right.setHorizontalScrollBarPolicy(ScrollPaneConstants.HORIZONTAL_SCROLLBAR_NEVER);
        split.setFirstComponent(Ui.scroll(list));
        split.setSecondComponent(right);
        add(split,BorderLayout.CENTER);
        show(null);
    }

    void modern(boolean value) { modern=value; }

    /** Narrow: the list above, what is chosen below. */
    @Override public void doLayout() {
        boolean narrow=getWidth()<560;
        if(narrow!=vertical) {
            vertical=narrow;
            split.setOrientation(narrow);
            split.setProportion(narrow?0.45f:0.38f);
        }
        super.doLayout();
    }

    private static JComponent cell(JList<? extends Row> l,Row row,boolean selected) {
        Column cell=new Column(0,row.entry()==null && row.demo()==null?8:3,8,3);
        cell.setOpaque(true);
        cell.setBackground(selected?l.getSelectionBackground():l.getBackground());
        if(row.entry()==null && row.demo()==null) {
            JLabel head=Ui.hint(row.group().toUpperCase(Locale.ROOT));
            cell.add(head);
            cell.setBackground(l.getBackground());
            return size(cell,l);
        }
        JLabel title=Ui.label(row.title());
        title.setForeground(selected?l.getSelectionForeground():l.getForeground());
        cell.add(title);
        String sub=row.entry()!=null && "agents".equals(row.entry().group())?Objects.toString(row.entry().agent(),"")+" · "+(row.entry().onCall()?"can be asked":"works as a step"):"";
        if(!sub.isEmpty()) cell.add(Ui.hint(sub));
        return size(cell,l);
    }

    private static JComponent size(Column cell,JList<?> l) {
        int width=Math.max(120,l.getWidth());
        cell.setSize(width,cell.heightFor(width));
        cell.doLayout();
        return cell;
    }

    private static final Duration PATIENCE=Duration.ofSeconds(60);  // on a slow PC, while IDEA starts, Hoghm can need more than 15 seconds
    private static final int TRIES=3;
    private boolean reading, again;  // one reading at a time; again: something has changed since it began

    void refresh() {
        if(reading) {
            again=true;
            return;
        }
        reading=true;
        if(model.isEmpty()) list.getEmptyText().setText("Loading…");
        if(modern) readDemos(1);
        else {
            demos=List.of(OLD_DEMO);
            readLibrary(1);
        }
    }

    private void readDemos(int turn) {
        service.request(Commands::demos,PATIENCE,r->{
            try { demos=Parser.demos(r.stdout()); }
            catch(RuntimeException ex) { demos=List.of(OLD_DEMO); }
            readLibrary(1);
        },error->{
            if(PanelRules.unknownCommand(error)) demos=List.of(OLD_DEMO);  // a Hoghm without the list of demos has one
            else if(turn<TRIES) {
                slow();
                readDemos(turn+1);
                return;
            }
            readLibrary(1);
        });
    }

    private void readLibrary(int turn) {
        service.request(c->c.library(project),PATIENCE,r->{
            try { fill(Parser.library(r.stdout())); }
            catch(RuntimeException ex) { problem(Objects.toString(ex.getMessage(),ex.toString())); }
            read();
        },error->{
            if(turn<TRIES) {
                slow();
                readLibrary(turn+1);
                return;
            }
            problem(error);
            read();
        });
    }

    private void read() {
        reading=false;
        if(!again) return;
        again=false;
        refresh();
    }

    private void slow() { if(model.isEmpty()) list.getEmptyText().setText("Still loading. This PC is busy…"); }

    /** What was read before stays; without it the words say why, and a button tries again. */
    private void problem(String why) {
        if(!model.isEmpty()) return;
        list.getEmptyText().setText("The list could not be read");
        details.removeAll();
        details.add(HoghmLabelArea.colored(why,"bad"));
        details.add(Ui.link("Try again","hoghm.library.again",this::refresh));
        details.revalidate();
        details.repaint();
    }

    private void fill(List<Model.LibraryEntry> entries) {
        String chosen=list.getSelectedValue()==null?null:list.getSelectedValue().title();
        list.getEmptyText().setText("Nothing is here yet");
        model.clear();
        if(!demos.isEmpty()) model.addElement(new Row("Demos",null,null));
        for(Model.Demo d:demos) model.addElement(new Row("Demos",d,null));
        Map<String,List<Model.LibraryEntry>> groups=new LinkedHashMap<>();
        groups.put("examples",new ArrayList<>());
        groups.put("projects",new ArrayList<>());
        for(Model.LibraryEntry e:entries) groups.computeIfAbsent(e.group(),x->new ArrayList<>()).add(e);
        for(var g:groups.entrySet()) {
            if(g.getValue().isEmpty()) continue;
            model.addElement(new Row(groupName(g.getKey()),null,null));
            for(Model.LibraryEntry e:g.getValue()) model.addElement(new Row(groupName(g.getKey()),null,e));
        }
        for(int i=0;i<model.size();i++) if(Objects.equals(chosen,model.get(i).title())) list.setSelectedIndex(i);
        if(wanted!=null) choose(wanted);
        if(list.getSelectedIndex()<0) show(null);
    }

    private static String groupName(String group) {
        return switch(group) {
            case "agents" -> "Agents";
            case "servers" -> "Tool servers";
            case "examples" -> "Examples";
            case "pages" -> "Pages";
            case "rules" -> "Rules";
            case "checks" -> "Checks";
            case "projects" -> "Hoghm with your code";
            case "skills" -> "Skills";
            default -> "Packages";
        };
    }

    /** Chooses the first demo or the first example; when the list is still being read, as soon as it is there. */
    void choose(String group) {
        wanted=group;
        for(int i=0;i<model.size();i++) {
            Row r=model.get(i);
            if(group.equals(r.group()) && (r.demo()!=null || r.entry()!=null)) {
                wanted=null;
                list.setSelectedIndex(i);
                list.ensureIndexIsVisible(i);
                return;
            }
        }
    }

    private void show(Row row) {
        details.removeAll();
        if(row==null || row.demo()==null && row.entry()==null) {
            details.add(HoghmLabelArea.colored("Choose something on the left. The demos and the examples can be tried at once.","grey"));
            if(row!=null) list.clearSelection();
        }
        else if(row.demo()!=null) demo(row.demo());
        else entry(row.entry());
        details.revalidate();
        details.repaint();
    }

    private void demo(Model.Demo d) {
        details.add(HoghmLabelArea.large(Objects.toString(d.title(),d.name())));
        if(d.about()!=null) details.add(new MarkdownPane(d.about(),true));
        JButton play=Ui.primary("Play it (no account needed)","hoghm.library.play","Test agents play the work. You see the plan first, and nothing is sent to a model");
        play.addActionListener(e->actions.play(d));
        JButton real=Ui.button("With real agents","hoghm.library.real",modern?"Opens it with a Main chat in Air. The agents use your accounts":"The agents use your accounts. You see the plan first");
        real.addActionListener(e->actions.real(d));
        details.add(new Flow(8,play,real));
        if(modern && d.name()!=null) details.add(HoghmLabelArea.colored(d.group()?"With real agents, Main opens as a chat in Air. When you tell it to start, Air asks whether it may make a group: allow it, and you see the chats of all agents together.":"With real agents, Main opens as a chat in Air. The other agents work in the background; you see them in Workflows.","grey"));
    }

    private void entry(Model.LibraryEntry x) {
        details.add(HoghmLabelArea.large(x.shownName()));
        String from=switch(Objects.toString(x.source(),"")) {
            case "hoghm" -> "comes with Hoghm";
            case "home" -> "yours";
            case "project" -> "this project";
            default -> x.source()==null || x.source().isBlank()?"":"from "+x.source();
        };
        if(!from.isEmpty()) details.add(Ui.hint(from));
        if(x.about()!=null) details.add(new MarkdownPane(x.about(),true));
        if(x.needs()!=null && !x.needs().isBlank()) details.add(HoghmLabelArea.colored("Needs: "+x.needs(),"grey"));
        Flow buttons=new Flow(8);
        if(modern && x.workspace()!=null) {
            JButton use=Ui.primary("Use this example","hoghm.library.use","Copies it into your project and opens a Main chat that knows it. You see the plan before anything starts");
            use.addActionListener(e->actions.use(x));
            buttons.add(use);
        }
        if("projects".equals(x.group())) {
            JButton get=Ui.primary("Get it and open it","hoghm.library.get","Gets the project from GitHub and opens it in a window of its own");
            get.addActionListener(e->actions.get(x.name()));
            buttons.add(get);
        }
        if(x.file()!=null) {
            JButton file=Ui.button("Open","hoghm.library.open","Shows its file in the editor");
            file.addActionListener(e->actions.open(x.file()));
            buttons.add(file);
        }
        if(x.rules()!=null) {
            JButton rules=Ui.button("Open its rules","hoghm.library.rules","Shows the rules that it follows");
            rules.addActionListener(e->actions.open(x.rules()));
            buttons.add(rules);
        }
        if(x.onCall()) {
            JButton ask=Ui.button("Ask","hoghm.library.ask","Write to it in the talk with Hoghm");
            ask.addActionListener(e->actions.ask(Objects.toString(x.name(),"")));
            buttons.add(ask);
        }
        if(buttons.getComponentCount()>0) details.add(buttons);
    }

    String detailText() {
        StringBuilder b=new StringBuilder();
        for(Component c:details.getComponents()) {
            if(c instanceof MarkdownPane m) b.append(m.source()).append('\n');
            else if(c instanceof javax.swing.text.JTextComponent t) b.append(t.getText()).append('\n');
            else if(c instanceof JLabel l) b.append(l.getText()).append('\n');
        }
        return b.toString();
    }
}
