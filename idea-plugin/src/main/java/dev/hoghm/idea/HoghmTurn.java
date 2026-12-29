package dev.hoghm.idea;

import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.Messages;
import com.intellij.ui.components.ActionLink;
import com.intellij.ui.components.JBCheckBox;
import com.intellij.ui.components.JBLabel;
import com.intellij.ui.components.JBRadioButton;
import com.intellij.ui.components.JBScrollPane;
import dev.hoghm.idea.core.*;
import java.awt.*;
import java.awt.event.*;
import java.nio.file.Path;
import java.time.Duration;
import java.util.*;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Function;
import javax.swing.*;
import javax.swing.event.DocumentEvent;
import javax.swing.event.DocumentListener;

/** What waits for the user: who asks, the question, why, what it is about, and the answers with what each of them does. What is typed stays as long as its question is open. */
final class HoghmTurn extends JPanel {
    private static final int SIDE=10, BODY=84;
    private static final String TEXT="$text", COMMENT="$comment";
    private final Project project;
    private final HoghmService service;
    private final Consumer<String> open;
    private final Runnable changeWithMain;
    private final Runnable changed;

    private final Map<String,Map<String,String>> drafts=new HashMap<>();
    private final Map<String,Ticks> ticks=new HashMap<>();
    private final Map<String,Long> pending=new HashMap<>();
    private final Map<String,String> failures=new HashMap<>();

    private final JBLabel who=Ui.hint("");
    private final ActionLink more=Ui.link("","hoghm.turn.more",this::switchItem);
    private final Line header=new Line(8,100,who,more);
    private final Column body=new Column(8,2,SIDE,8);
    private final JBScrollPane bodyScroll=Ui.scroll(body);
    private final Column effects=new Column(2);
    private final Answers answers=new Answers();
    private final HoghmLabelArea error=HoghmLabelArea.colored("","bad");
    private HoghmTextArea editor;
    private JScrollPane editorPane;

    private final Map<JButton,String> actions=new LinkedHashMap<>();
    private JButton enter;
    private String shown="", forced="", pinned="", lastRun="";
    private Model.Run run;
    private Model.View view;
    private Model.Item item;
    private boolean editable, modern;
    private Map<String,Show> shows=Map.of(), builtWith=Map.of();

    HoghmTurn(Project project,HoghmService service,Consumer<String> open,Runnable changeWithMain,Runnable changed) {
        super(null);
        this.project=project;
        this.service=service;
        this.open=open;
        this.changeWithMain=changeWithMain;
        this.changed=changed;
        setName("hoghm.turn");
        setOpaque(false);
        who.setName("hoghm.turn.who");
        error.setName("hoghm.error");
        effects.setName("hoghm.turn.effects");
        header.setBorder(BorderFactory.createEmptyBorder(4,SIDE,2,SIDE));
        bodyScroll.setHorizontalScrollBarPolicy(ScrollPaneConstants.HORIZONTAL_SCROLLBAR_NEVER);
        add(header);
        add(bodyScroll);
        add(answers);
        add(error);
        javax.swing.Timer timer=new javax.swing.Timer(1000,e->expire());
        addHierarchyListener(e->{
            if((e.getChangeFlags() & HierarchyEvent.DISPLAYABILITY_CHANGED)==0) return;
            if(isDisplayable()) timer.start();
            else timer.stop();
        });
    }

    boolean hasItem() { return item!=null; }
    /** Something waits for the user, or there is a list of places to look at. */
    boolean shows() { return item!=null || !shows.isEmpty(); }
    String failedStep() { return item!=null && "failed".equals(item.kind())?item.failed():null; }
    void modern(boolean value) {
        if(modern==value) return;
        modern=value;
        availability();
    }

    // ---- what is shown
    void update(Model.Run nextRun,Model.View nextView) {
        String path=nextRun==null?"":nextRun.runDir();
        if(!Objects.equals(lastRun,path)) {
            failures.clear();
            lastRun=path;
        }
        run=nextRun;
        view=nextView;
        shows=service.shows(run==null?null:run.runDir());
        forget();
        Model.Item next=choose();
        String key=run==null || next==null?"":key(run.runDir(),next);
        boolean canEdit=TurnRules.answerable(run,next);
        item=next;
        if(!key.equals(shown) || !shows.equals(builtWith)) {
            builtWith=shows;
            shown=key;
            editable=canEdit;
            build();
        }
        editable=canEdit;
        if(item!=null) describe();
        else {
            who.setText(shows.isEmpty()?"":"“"+TurnRules.stepTitle(view,newest())+"”");
            more.setVisible(false);
        }
        availability();
        service.typing(hasDraft(shown));
        changed.run();
    }

    /** What is over needs no draft any more. */
    private void forget() {
        for(Model.Run r:service.snapshot().runs()) Presentation.forgetGone(pending,failures,r.runDir(),r.controller());
        if(run==null || view==null) return;
        Presentation.forgetGone(pending,failures,run.runDir(),run.controller());
        Set<String> present=new HashSet<>();
        for(Model.Item i:view.forMain()) present.add(key(run.runDir(),i));
        for(String k:List.copyOf(pending.keySet())) {
            if(!k.startsWith(run.runDir()+"\0") || present.contains(k)) continue;
            pending.remove(k);
            drafts.remove(k);
            failures.remove(k);
            ticks.keySet().removeIf(t->t.startsWith(k+"\0"));
        }
    }

    private Model.Item choose() {
        if(view==null || run==null) return null;
        String prefix=run.runDir()+"\0", before=shown.startsWith(prefix)?shown.substring(prefix.length()):null;
        Model.Item wanted=forced.isEmpty()?null:find(forced);
        forced="";
        if(wanted!=null) return wanted;
        if(!pinned.isEmpty() && pinned.equals(before) && find(pinned)!=null) return find(pinned);
        pinned="";
        return Presentation.shown(view.forMain(),before,hasDraft(shown));
    }

    private Model.Item find(String key) { return view.forMain().stream().filter(x->x.key().equals(key)).findFirst().orElse(null); }
    private static String key(String run,Model.Item item) { return run+"\0"+item.key(); }

    private boolean hasDraft(String key) {
        return drafts.getOrDefault(key,Map.of()).values().stream().anyMatch(s->s!=null && !s.isBlank());
    }

    /** The link to the other things that wait in this run. */
    private void switchItem() {
        if(view==null) return;
        Model.Item best=Selection.first(view.forMain()).orElse(null);
        if(best!=null && item!=null && best.key().equals(item.key())) best=view.forMain().stream().filter(x->!x.key().equals(item.key())).findFirst().orElse(null);
        if(best==null) return;
        forced=best.key();
        pinned=best.key();
        update(run,view);
    }

    private void describe() {
        who.setText(title());
        int urgent=Presentation.moreUrgent(view.forMain(),item), others=view.forMain().size()-1;
        more.setText(urgent>0?urgent+" more urgent":others>0?others+" more":"");
        more.setVisible(!more.getText().isEmpty());
    }

    private String title() {
        Model.Context c=item.context();
        String asker=switch(item.kind()) {
            case "question", "proposal" -> Objects.toString(c.asker(),TurnRules.stepTitle(view,item.step()));
            case "failed" -> Objects.toString(c.asker(),TurnRules.stepTitle(view,item.failed()));
            default -> Objects.toString(c.asker(),"");
        };
        String words=switch(item.kind()) {
            case "plan" -> "Look at the plan before it starts";
            case "question" -> item.clash()?"A change got lost":"“"+asker+"” asks";
            case "proposal" -> "“"+asker+"” suggests something";
            case "failed" -> "“"+asker+"”";  // the large text below says that it has failed
            default -> asker.isEmpty()?"You decide":"You decide: "+asker;
        };
        return words+(c.place()==null?"":" · "+c.place());
    }

    // ---- the parts of a question
    private void build() {
        body.removeAll();
        answers.clear();
        actions.clear();
        effects.removeAll();
        enter=null;
        dropEditor();
        error.setText("");
        if(item==null) {
            if(!shows.isEmpty()) drawing(newest()).fill(body,null);
            revalidate();
            repaint();
            return;
        }
        Map<String,String> draft=drafts.computeIfAbsent(shown,x->new HashMap<>());
        switch(item.kind()) {
            case "plan" -> plan();
            case "gate" -> gate(draft);
            case "failed" -> failed(draft);
            default -> question(draft);
        }
        for(Map.Entry<JButton,String> a:actions.entrySet()) {
            String then=a.getValue();
            answers.add(a.getKey(),then);
            if(then!=null && !then.isBlank()) effects.add(HoghmLabelArea.colored(a.getKey().getText()+": "+then,"grey"));
        }
        if(effects.getComponentCount()>0) body.add(effects);
        files();
        SwingUtilities.invokeLater(()->bodyScroll.getVerticalScrollBar().setValue(0));
        revalidate();
        repaint();
    }

    private void plan() {
        if(item.review()==null) {
            text(Objects.toString(item.text(),Objects.toString(item.title(),"Start this plan?")));
            answer("Start","hoghm.turn.plan.ok","The plan starts",item.context().effect("Start"),true,()->decide(true,"Start"));
            answer("Discard","hoghm.turn.plan.no","The plan is put away",item.context().effect("Discard"),false,()->decide(false,"Discard"));
            return;
        }
        text(Objects.toString(item.title(),view.title()));
        HoghmReview.fill(body,item,view);
        answer("Start","hoghm.turn.plan.ok","The plan starts now",item.context().effect("Start"),true,()->decide(true,"Start"));
        answer("Change it with Main","hoghm.turn.plan.change","Opens the chat with Main, where you can say what should be different",item.context().effect("Change it with Main"),false,changeWithMain);
        answer("Discard","hoghm.turn.plan.no","The plan is put away, nothing starts",item.context().effect("Discard"),false,()->decide(false,"Discard"));
    }

    private void gate(Map<String,String> draft) {
        String own=TurnRules.footerEditor(item);
        boolean loop=isLoop(), ticked=item.questions().stream().anyMatch(q->!q.items().isEmpty());
        if(item.questions().isEmpty()) text(Objects.toString(item.title(),""));
        why();
        int number=0;
        for(Model.Question q:item.questions()) {
            HoghmLabelArea title=HoghmLabelArea.large(Objects.toString(q.text(),q.id())+(q.required() && item.questions().size()>1?" *":""));
            title.setName(number==0?"hoghm.turn.text":"hoghm.turn.text."+(number+1));
            body.add(title,number==0?0:-1);
            number++;
            if(!q.items().isEmpty()) findings(q);
            if(q.choices()!=null) choices(q,draft);
            else if(!q.id().equals(own)) body.add(box(editor(draft,q.id(),"hoghm.answer."+number,"Write your answer")));
        }
        background();
        if(COMMENT.equals(own)) footer(editor(draft,COMMENT,"hoghm.answer",loop?"Your own words, if you like":"Your own words, if you like. “Do it again” needs them"));
        else if(own!=null) footer(editor(draft,own,"hoghm.answer",ticked?"Your own words, if you like":"Write your answer"));
        if(item.actions().contains("RESUME")) {
            String then=item.context().effect("RESUME"), label=loop?"Accept as it is":"Yes, go on";
            answer(label,"hoghm.gate.continue",loop?"Goes on with the work as it is now":"Your answer is taken, and the work goes on",then==null?TurnRules.starts(item):then,true,()->sendGate("RESUME",label));
        }
        if(item.actions().contains("REWORK")) {
            String label=loop?"Allow more rounds":"Do it again";
            answer(label,"hoghm.gate.again",loop?"The steps of this loop may repeat some more times":"The work before this question is done again, with your words",item.context().effect("REWORK"),false,()->sendGate("REWORK",label));
        }
        if(item.actions().contains("STOP")) answer("End for good","hoghm.gate.stop","Ends this workflow. It can't go on later",item.context().effect("STOP"),false,()->{if(sure()) sendGate("STOP","End for good");});
    }

    private String newest() { return shows.keySet().stream().reduce("",(a,b)->b); }
    private HoghmShow drawing(String step) { return new HoghmShow(project,service,run.runDir(),step,shows.get(step)); }
    /** What the failed step shows, when it shows something that waits for the user. */
    private Show shown() {
        Show s=item==null || item.failed()==null?null:shows.get(item.failed());
        return s!=null && s.waits()?s:null;
    }

    /** The step has failed and shows why: the user sees the places in the code, not the output of a command. */
    private void shown(Map<String,String> draft) {
        Model.Context c=item.context();
        String path=run.runDir(), step=item.failed();
        footer(editor(draft,TEXT,"hoghm.answer",shown().words().isEmpty()?"What should the agent do? For “Send back”":"Your words to the agent, if you like. For “Send back”"));
        drawing(step).fill(body,way->editor.setText(way));
        answer("Check again","hoghm.retry","You have changed the code yourself: only the check works once more","Only the check works once more, with the code as it is now.",true,()->send(x->x.retry(Path.of(path),step),null));
        enter=answer("Send back","hoghm.failed.again","The agent works again, with your words",c.effect("AGAIN"),false,this::sendBack);
        if(c.effect("STOP")!=null) answer("End for good","hoghm.gate.stop","Ends this workflow. It can't go on later",c.effect("STOP"),false,this::endForGood);
    }

    private void failed(Map<String,String> draft) {
        if(shown()!=null && !item.again().isEmpty()) {
            shown(draft);
            return;
        }
        Model.Context c=item.context();
        String run=this.run.runDir(), step=item.failed();
        text("“"+Objects.toString(item.title(),TurnRules.stepTitle(view,step))+"” has failed");
        if(item.error()!=null && !item.error().isBlank()) body.add(new HoghmLabelArea(item.error().strip()));
        why();
        background();
        if(!item.again().isEmpty()) footer(editor(draft,TEXT,"hoghm.answer","What should be done differently? For “Send back with words”"));
        answer("Try again","hoghm.retry","Only this step works once more",c.effect("RETRY"),true,()->send(x->x.retry(Path.of(run),step),null));
        if(!item.again().isEmpty()) {
            String then=c.effect("AGAIN");
            enter=answer("Send back with words","hoghm.failed.again","The work is done again, and the agent gets your words",then==null?"Works again: "+String.join(", ",item.again())+".":then,false,this::sendBack);
        }
        Model.Step s=TurnRules.step(view,step);
        if(s!=null && "agent".equals(s.kind())) answer("I did it by hand","hoghm.failed.byhand","You have made the result files of this step yourself",c.effect("BY-HAND"),false,this::byHand);
        if(c.effect("STOP")!=null) answer("End for good","hoghm.gate.stop","Ends this workflow. It can't go on later",c.effect("STOP"),false,this::endForGood);
    }

    private void question(Map<String,String> draft) {
        String words=item.choices().isEmpty()?item.text():Objects.toString(item.about(),item.text());
        text(Objects.toString(words,Objects.toString(item.title(),"")));
        why();
        background();
        Model.Context c=item.context();
        boolean suggestion="proposal".equals(item.kind());
        footer(editor(draft,TEXT,"hoghm.answer",!item.choices().isEmpty()?"Your own words, if you like":suggestion?"Write what you think of it":"Write your answer"));
        int number=0;
        for(Model.Choice choice:item.choices()) {
            String name="hoghm.choice.send."+(++number);
            answer(choice.label(),name,"Sends this answer, with your own words if you have written some",c.effect(choice.words()),false,()->reply(TurnRules.choiceWords(choice,typed(TEXT))));
        }
        if(item.choices().isEmpty() || !item.clash()) {
            String then=item.choices().isEmpty()?c.effects().stream().map(Model.Effect::text).findFirst().orElse(null):null;
            JButton send=answer("Send","hoghm.send","Sends your words to the agent",then,item.choices().isEmpty(),()->reply(typed(TEXT)));
            enter=send;
        }
    }

    /** The question itself, as large as its length allows. */
    private void text(String words) {
        boolean small=words.length()>260 || words.strip().lines().count()>3;
        JComponent text=small?new MarkdownPane(words,true):HoghmLabelArea.large(words.strip());
        text.setName("hoghm.turn.text");
        body.add(text);
    }

    private void why() {
        String why=item.context().why();
        if(why==null || why.isBlank()) return;
        JComponent text=why.length()>200 || why.contains("\n")?new MarkdownPane(why,true):HoghmLabelArea.colored(why,"grey");
        text.setName("hoghm.turn.why");
        body.add(text);
    }

    private void findings(Model.Question q) {
        Ticks chosen=ticks.computeIfAbsent(shown+"\0"+q.id(),x->new Ticks());
        JBLabel count=Ui.hint("");
        count.setName("hoghm.findings.count");
        List<JToggleButton> boxes=new ArrayList<>();
        Runnable show=()->{
            for(int i=0;i<boxes.size();i++) boxes.get(i).setSelected(chosen.has(q.items().get(i).id()));
            count.setText(chosen.count(q.items()));
        };
        ActionLink all=Ui.link("All","hoghm.findings.all",()->{chosen.all(q.items());show.run();});
        ActionLink none=Ui.link("None","hoghm.findings.none",()->{chosen.none();show.run();});
        body.add(new Flow(10,count,all,none));
        Column list=new Column(5);
        for(Model.Finding f:q.items()) {
            JBCheckBox box=new JBCheckBox();
            boxes.add(box);
            MarkdownPane text=new MarkdownPane("**"+f.id()+".** "+TurnRules.brief(f.text()),false);
            text.setToolTipText(null);
            list.add(new Option(box,"hoghm.finding."+f.id(),text,null));
            box.getAccessibleContext().setAccessibleName(f.id()+". "+TurnRules.brief(f.text()));
            box.addActionListener(e->{
                chosen.set(f.id(),box.isSelected());
                count.setText(chosen.count(q.items()));
            });
        }
        show.run();
        body.add(list);
    }

    private void choices(Model.Question q,Map<String,String> draft) {
        ButtonGroup group=new ButtonGroup();
        String key=shown;
        int number=0;
        for(String choice:q.choices()) {
            JBRadioButton circle=new JBRadioButton();
            group.add(circle);
            circle.setSelected(choice.equals(draft.get(q.id())));
            circle.getAccessibleContext().setAccessibleName(choice);
            circle.addActionListener(e->{
                draft.put(q.id(),choice);
                draftChanged(key);
            });
            body.add(new Option(circle,"hoghm.choice."+(++number),new HoghmLabelArea(choice),item.context().effect(choice)));
        }
    }

    /** What the decision is about. The first one is open when nothing else needs the place. */
    private void background() {
        int number=0;
        for(Model.Background b:item.context().background()) {
            String path=b.path(), name=path==null?"":fileName(path);
            ActionLink link=path==null?null:Ui.link(name,"hoghm.background.open",()->open.accept(path));
            if(link!=null) link.setToolTipText("Opens the whole file");
            Fold fold=new Fold(Objects.toString(b.title(),name),"hoghm.background."+(++number),link,()->content(b,name));
            fold.head.setToolTipText("What this decision is about");
            body.add(fold);
            if(number==1 && item.questions().stream().allMatch(q->q.items().isEmpty())) fold.open(true);
        }
    }

    private static JComponent content(Model.Background b,String name) {
        boolean markdown=name.isEmpty() || name.toLowerCase(Locale.ROOT).matches(".*\\.(md|markdown|txt)") && !name.matches(".*\\.(out|err)\\.txt");
        Column all=new Column(4);
        all.add(markdown?new MarkdownPane(b.text(),!name.endsWith(".md")):HoghmLabelArea.mono(b.text().stripTrailing()));
        if(b.more()) all.add(Ui.hint("The file has more. Its name opens it."));
        return all;
    }

    /** Files that are not shown as a background: all of them in runs of older versions. */
    private void files() {
        Set<String> there=new HashSet<>();
        for(Model.Background b:item.context().background()) there.add(b.path());
        Flow links=new Flow(10);
        for(Model.FileRef f:item.files()) if(f.path()!=null && there.add(f.path())) links.add(Ui.link(fileName(f.path()),"hoghm.turn.file",()->open.accept(f.path())));
        if(links.getComponentCount()>0) body.add(links);
    }

    static String fileName(String path) {
        String name=path.replace('\\','/');
        return name.substring(name.lastIndexOf('/')+1);
    }

    // ---- where the user writes
    private HoghmTextArea editor(Map<String,String> draft,String id,String name,String placeholder) {
        HoghmTextArea a=new HoghmTextArea(draft.getOrDefault(id,""),2,24);
        String key=shown;
        a.inputStyle();
        a.setLineWrap(true);
        a.setWrapStyleWord(true);
        a.setName(name);
        a.placeholder(placeholder);
        a.getDocument().addDocumentListener(new DocumentListener() {
            private void save() {
                draft.put(id,a.getText());
                draftChanged(key);
            }
            @Override public void insertUpdate(DocumentEvent e) { save(); }
            @Override public void removeUpdate(DocumentEvent e) { save(); }
            @Override public void changedUpdate(DocumentEvent e) { save(); }
        });
        a.getInputMap().put(KeyStroke.getKeyStroke(KeyEvent.VK_ENTER,InputEvent.CTRL_DOWN_MASK),"send");
        a.getInputMap().put(KeyStroke.getKeyStroke(KeyEvent.VK_ENTER,InputEvent.META_DOWN_MASK),"send");  // Cmd on a Mac
        a.getActionMap().put("send",new AbstractAction() {
            @Override public void actionPerformed(ActionEvent e) { if(enter!=null && enter.isEnabled()) enter.doClick(); }
        });
        return a;
    }

    private static JComponent box(HoghmTextArea a) {
        JBScrollPane pane=Ui.scroll(a);
        Dimension size=new Dimension(100,2*a.getFontMetrics(a.getFont()).getHeight()+8);
        pane.setPreferredSize(size);
        return pane;
    }

    /** The main field stands below the text, beside the answers, so it is always in sight. */
    private void footer(HoghmTextArea a) {
        editor=a;
        editorPane=Ui.scroll(a);
        add(editorPane);
    }

    private void dropEditor() {
        if(editorPane!=null) remove(editorPane);
        editor=null;
        editorPane=null;
    }

    private void draftChanged(String key) {
        if(Objects.equals(shown,key)) service.typing(hasDraft(key));
        if(failures.remove(key)!=null && Objects.equals(shown,key) && editable) showError("");
    }

    private String typed(String id) { return drafts.getOrDefault(shown,Map.of()).getOrDefault(id,"").trim(); }

    // ---- the answers
    private JButton answer(String text,String name,String tip,String then,boolean first,Runnable action) {
        JButton b=first?Ui.primary(text,name,tip):Ui.button(text,name,tip);
        b.addActionListener(e->{if(item!=null && run!=null) action.run();});
        actions.put(b,then);
        if(first) enter=b;
        return b;
    }

    private void fail(String why) {
        failures.put(shown,why);
        showError(why);
    }

    private void decide(boolean approve,String label) {
        String path=run.runDir();
        boolean alone=approve && !"alive".equals(run.controller());  // nothing waits for the OK: the run is started after it
        if(alone) service.begins(path);  // it is seen at once; the program may need some seconds
        if(approve) service.startedHere(path);
        send(c->c.decide(Path.of(path),approve,Commands.messageId()),label,Duration.ofSeconds(15),said->{
            if(!alone && !(approve && PanelRules.standsStill(said))) return;  // the list can be some seconds old: what Hoghm says now counts
            if(!alone) service.begins(path);
            service.continueRun(path);
        });
    }

    private void reply(String words) {
        if(words.isBlank()) {
            fail("Write an answer first.");
            return;
        }
        String path=run.runDir(), id=item.question()!=null?item.question():item.proposal();
        send(c->c.reply(Path.of(path),id,Commands.messageId()),words);
    }

    private boolean isLoop() {
        return view.steps().stream().anyMatch(s->Objects.equals(s.step(),item.gate()) && "OPEN".equals(s.state()) && "loop".equals(s.kind()));
    }

    private void sendGate(String action,String label) {
        String path=run.runDir(), gate=item.gate();
        int round=item.round();
        Map<String,String> given=new LinkedHashMap<>();
        for(Model.Question q:item.questions()) {
            Ticks chosen=ticks.get(shown+"\0"+q.id());
            String value=TurnRules.ticked(chosen==null?null:chosen.answer(q.items()),typed(q.id()));
            if(!value.isEmpty()) given.put(q.id(),value);
            else if("RESUME".equals(action) && q.required()) {
                fail(q.items().isEmpty()?q.choices()==null?"Write your answer first.":"Choose one of the answers first.":"Tick what you want first, or press All or None.");
                return;
            }
        }
        boolean said=!typed(COMMENT).isBlank() || item.questions().stream().anyMatch(q->q.choices()==null && given.containsKey(q.id()));
        if("REWORK".equals(action) && !isLoop() && !said) {
            fail("Say what should be different first.");
            return;
        }
        String words=TurnRules.words(item,given,typed(COMMENT),label);
        send(c->c.answer(Path.of(path),gate,round,action,Commands.messageId()),Commands.answerJson(words,given));
    }

    private void sendBack() {
        String own=typed(TEXT), words=own.isEmpty() && shown()!=null?shown().words():own, path=run.runDir(), step=item.failed();
        if(words.isEmpty()) {
            fail("Say what should be different first.");
            return;
        }
        send(c->c.again(Path.of(path),step,Commands.messageId()),words);
    }

    private void byHand() {
        Model.Step step=TurnRules.step(view,item.failed());
        String path=run.runDir(), key=shown;
        if(step==null) return;
        String words=HoghmDialogs.byHand(project,step);
        if(words==null || words.isBlank() || !Objects.equals(shown,key)) return;
        send(c->c.byHand(Path.of(path),step.step(),Commands.messageId()),words,Duration.ofSeconds(45));
    }

    /** A step that can never work must not keep its run waiting for ever. */
    private void endForGood() {
        if(!sure()) return;
        String path=run.runDir(), step=item.failed();
        send(c->c.endFailed(Path.of(path),step,Commands.messageId()),"End for good");
    }

    /** False too when something else is shown after the question: the yes was not meant for that. */
    private boolean sure() {
        String key=shown;
        int answer=Messages.showYesNoDialog(project,"End this workflow for good? What is done stays, but it can't go on later.","End for good",null);
        return answer==Messages.YES && Objects.equals(shown,key) && item!=null && run!=null;
    }

    private void send(Function<Commands,List<String>> command,String words) { send(command,words,Duration.ofSeconds(15)); }

    private void send(Function<Commands,List<String>> command,String words,Duration timeout) { send(command,words,timeout,said->{}); }

    private void send(Function<Commands,List<String>> command,String words,Duration timeout,Consumer<String> then) {
        if(pending.containsKey(shown)) return;
        String key=shown, path=run.runDir();
        pending.put(key,0L);
        failures.remove(key);
        availability();
        service.command(command,words,timeout,(failure,said)->{
            if(failure==null) then.accept(said);  // whatever the page shows by now: what belongs to a saved answer is done
            if(!pending.containsKey(key)) {
                if(failure!=null) service.begun(path);
                return;
            }
            if(failure==null) pending.put(key,System.currentTimeMillis());
            else {
                pending.remove(key);
                failures.put(key,failure);
                service.begun(path);
            }
            if(Objects.equals(service.snapshot().selected(),path)) update(run,service.snapshot().views().get(path));
        });
    }

    private void expire() {
        boolean some=false;
        long now=System.currentTimeMillis();
        for(String k:List.copyOf(pending.keySet())) {
            if(!Presentation.expired(pending.get(k),now)) continue;
            pending.remove(k);
            failures.put(k,"No reaction yet. You can send it again.");
            some=true;
        }
        if(some) update(run,view);
    }

    private void availability() {
        boolean busy=pending.containsKey(shown) || run!=null && service.isBeginning(run.runDir());
        for(JButton b:actions.keySet()) {
            boolean possible=!"hoghm.turn.plan.change".equals(b.getName()) || modern || HoghmAir.chat(view,HoghmAir.MAIN)!=null;
            b.setVisible(editable && possible);
            b.setEnabled(!busy);
        }
        if(editorPane!=null) editorPane.setVisible(editable);
        if(item!=null && !editable) showError(TurnRules.canContinue(run)?"It is stopped. “Go on” lets you answer.":"");
        else showError(Objects.toString(failures.get(shown),""));
    }

    private void showError(String value) {
        error.setText(value.strip());
        error.setVisible(!value.isBlank());
        revalidate();
        repaint();
    }

    // ---- the place of everything
    @Override public void doLayout() {
        int width=getWidth(), height=getHeight(), inner=Math.max(1,width-2*SIDE);
        int head=Ui.height(header,width);
        int rows=2, foot=foot(inner,rows,false), least=Math.max(BODY,height*2/5);  // what is asked about needs the room more than the words beside the buttons
        boolean tight=head+least+foot>height;
        if(tight) {
            foot=foot(inner,rows,true);
            if(head+BODY/2+foot>height) foot=foot(inner,rows=1,true);
        }
        answers.tight(tight);
        if(editor!=null && editor.getRows()!=rows) editor.setRows(rows);  // else it would be higher than its place
        effects.setVisible(tight && editable);
        int below=Math.max(head,height-foot);
        header.setBounds(0,0,width,head);
        bodyScroll.setBounds(0,head,width,Math.max(0,below-head));
        int y=below+4;
        if(editorPane!=null && editorPane.isVisible()) {
            int high=editorHeight(rows);
            editorPane.setBounds(SIDE,y,inner,high);
            y+=high+6;
        }
        int buttons=editable?Ui.height(answers,inner):0;
        answers.setBounds(SIDE,y,inner,buttons);
        y+=buttons+(buttons>0?4:0);
        if(error.isVisible()) error.setBounds(SIDE,y,inner,Ui.height(error,inner));
    }

    private int editorHeight(int rows) { return editor==null?0:rows*editor.getFontMetrics(editor.getFont()).getHeight()+10; }

    private int foot(int width,int rows,boolean tight) {
        int buttons=editable?answers.heightFor(width,tight):0;
        return 4+(editorPane!=null && editorPane.isVisible()?editorHeight(rows)+6:0)+buttons+(buttons>0?4:0)+(error.isVisible()?Ui.height(error,width)+4:0);
    }

    @Override public Dimension getMinimumSize() { return new Dimension(0,0); }
}
