package dev.hoghm.idea;

import com.intellij.ui.components.ActionLink;
import dev.hoghm.idea.core.Model;
import java.awt.*;
import java.awt.event.*;
import java.util.*;
import java.util.List;
import java.util.function.Consumer;
import javax.swing.*;

/** The talk with Hoghm: its first words, what the user has asked, and the answers. Callbacks are delivered on the Swing thread. */
final class HoghmConsole extends JPanel {
    interface Backend {
        void history(Consumer<List<Model.ConsoleEntry>> done,Consumer<String> failed);
        /** hello: Hoghm's first words when they stand above the question, else "". */
        void ask(String words,String hello,Consumer<Model.ConsoleEntry> done,Consumer<String> failed);
        void decide(String ref,boolean yes,Consumer<Model.ConsoleEntry> done,Consumer<String> failed);
    }

    private static final String HINT="Ask about your workflows, or say what should happen: pause, go on, why does a step repeat?";
    private static final int SIDE=10, LOW=300;

    /** What was asked in this panel. The history of Hoghm has it a little later. */
    private static final class Pending {
        final String question;
        Model.ConsoleEntry answer;
        boolean emptyAnswer;

        Pending(String question) { this.question=question; }

        Model.ConsoleEntry entry() {
            if(answer==null) return new Model.ConsoleEntry(null,null,question,null,null,List.of());
            return new Model.ConsoleEntry(answer.id(),answer.at(),question,answer.text(),answer.problem(),answer.commands());
        }
    }

    /** helloAfter: so many entries stand above the first words. */
    private record Display(List<Model.ConsoleEntry> entries,String notice,String hello,int helloAfter) {}

    private final Backend backend;
    private final String projectDir;
    final HoghmTextArea field=new HoghmTextArea(2,30);
    final JScrollPane scroll;
    private final Column talk=new Column(8,8,SIDE,8);
    private final JButton ask=Ui.primary("Ask","hoghm.console.ask","Sends your words to Hoghm (Enter)");
    private final JScrollPane input=Ui.scroll(field);
    private final Flow offers=new Flow(6);
    private final ActionLink inAir;
    private final List<Pending> local=new ArrayList<>();
    private List<Model.ConsoleEntry> history=List.of();
    private final Set<String> busy=new HashSet<>();
    private String notice, hello;
    private int helloAfter=-1;
    private Display shown;
    private long historyVersion;
    private boolean firstView=true, following=true, historyRead;
    private int layouts;  // above 0 while Swing lays out the talk: then a moved scroll bar is not the user's doing
    private int scrollMaximum=-1, scrollExtent=-1;

    private Consumer<String> showRun=run->{};

    /** What the button of a plan does that Hoghm has made in this talk. */
    void whenShown(Consumer<String> action) { showRun=action; }

    HoghmConsole(Backend backend) { this(backend,null,null); }

    /** openInAir: null = this IDEA has no Air. */
    HoghmConsole(Backend backend,String projectDir,Runnable openInAir) {
        super(null);
        this.backend=backend;
        this.projectDir=projectDir;
        setName("hoghm.console");
        setOpaque(false);
        scroll=talkScroll();
        inAir=Ui.link("Open this chat in Air","hoghm.ask",openInAir==null?()->{}:openInAir);
        inAir.setToolTipText("The same chat with Hoghm, as a chat in Air");
        inAir.setVisible(openInAir!=null);
        offers.setName("hoghm.offers");
        field.inputStyle();
        field.setLineWrap(true);
        field.setWrapStyleWord(true);
        field.setName("hoghm.console.input");
        field.placeholder("Ask Hoghm, or say what should happen");
        keys();
        ask.addActionListener(e->send());
        add(scroll);
        add(inAir);
        add(offers);
        add(input);
        add(ask);
        render(true);
        refresh();
    }

    private JScrollPane talkScroll() {
        JScrollPane pane=new JScrollPane(talk) {
            @Override protected JViewport createViewport() {
                return new JViewport() {
                    @Override public void doLayout() { counted(super::doLayout); }
                };
            }
            @Override public void doLayout() { counted(super::doLayout); }
            @Override protected void validateTree() { counted(super::validateTree); }
        };
        pane.setBorder(BorderFactory.createEmptyBorder());
        pane.setHorizontalScrollBarPolicy(ScrollPaneConstants.HORIZONTAL_SCROLLBAR_NEVER);
        JScrollBar bar=pane.getVerticalScrollBar();
        scrollMaximum=bar.getMaximum();
        scrollExtent=bar.getVisibleAmount();
        bar.addAdjustmentListener(e->{
            int maximum=bar.getMaximum(), extent=bar.getVisibleAmount();
            if(maximum!=scrollMaximum || extent!=scrollExtent) {
                scrollMaximum=maximum;
                scrollExtent=extent;
                if(following) scrollToEnd();
            }
            else if(layouts==0) following=atEnd();
        });
        pane.getViewport().addComponentListener(new ComponentAdapter() {
            @Override public void componentResized(ComponentEvent e) {
                talk.revalidate();
                if(following) scrollToEnd();
            }
        });
        addHierarchyListener(e->{
            if(!firstView || (e.getChangeFlags() & HierarchyEvent.SHOWING_CHANGED)==0 || !isShowing()) return;
            firstView=false;
            scrollToEnd();
        });
        return pane;
    }

    private void counted(Runnable layout) {
        layouts++;
        try { layout.run(); }
        finally { layouts--; }
    }

    /** Enter sends, as in every chat; with Shift it makes a new line. */
    private void keys() {
        InputMap keys=field.getInputMap();
        keys.put(KeyStroke.getKeyStroke(KeyEvent.VK_ENTER,0),"ask");
        keys.put(KeyStroke.getKeyStroke(KeyEvent.VK_ENTER,InputEvent.CTRL_DOWN_MASK),"ask");
        keys.put(KeyStroke.getKeyStroke(KeyEvent.VK_ENTER,InputEvent.META_DOWN_MASK),"ask");  // Cmd on a Mac
        keys.put(KeyStroke.getKeyStroke(KeyEvent.VK_ENTER,InputEvent.SHIFT_DOWN_MASK),javax.swing.text.DefaultEditorKit.insertBreakAction);
        field.getActionMap().put("ask",new AbstractAction() {
            @Override public void actionPerformed(ActionEvent e) { send(); }
        });
    }

    // ---- Hoghm's first words
    /** text: null = there are none, as in versions before 0.6.0. The offers are buttons above the field. */
    void hello(String text,List<JButton> buttons) {
        hello=text;
        offers.removeAll();
        for(JButton b:buttons) offers.add(b);
        placeHello();
        render(false);
        revalidate();
        repaint();
    }

    private void placeHello() {
        if(hello!=null && helloAfter<0 && historyRead) helloAfter=history.size();
    }

    /** With these words Hoghm knows what it has said, as long as nothing else was asked after them. */
    private String above() {
        boolean fresh=hello!=null && helloAfter>=0 && history.size()<=helloAfter && local.isEmpty();
        return fresh?hello:"";
    }

    // ---- the talk
    void refresh() { refresh(()->{}); }

    private void refresh(Runnable finished) {
        long version=++historyVersion;
        backend.history(entries->{
            if(version!=historyVersion) {
                finished.run();
                return;
            }
            history=entries;
            historyRead=true;
            notice=null;
            placeHello();
            local.removeIf(this::known);
            finished.run();
            render(false);
        },error->{
            if(version==historyVersion) notice=error;
            finished.run();
            render(false);
        });
    }

    private boolean known(Pending p) {
        if(p.answer==null || p.answer.id()==null) return false;
        for(Model.ConsoleEntry e:history) {
            if(!Objects.equals(e.id(),p.answer.id()) || e.text()==null && e.problem()==null) continue;
            if(!p.emptyAnswer || there(e.text()) || there(e.problem()) || !e.commands().isEmpty()) return true;
        }
        return false;
    }

    private static boolean there(String s) { return s!=null && !s.isBlank(); }

    private void send() {
        String words=field.getText(), hello=above();
        if(words.isBlank()) return;
        field.setText("");
        Pending pending=new Pending(words);
        local.add(pending);
        render(true);
        backend.ask(words,hello,answer->{
            if(!there(answer.text()) && !there(answer.problem()) && answer.commands().isEmpty()) {
                pending.emptyAnswer=true;
                answer=new Model.ConsoleEntry(answer.id(),answer.at(),answer.question(),answer.text(),"Hoghm gave no answer.",answer.commands());
            }
            pending.answer=answer;
            if(there(answer.problem()) && field.getText().isEmpty()) field.setText(words);
            render(false);
            refresh();
        },error->{
            if(field.getText().isEmpty()) {
                local.remove(pending);
                notice=error;
                field.setText(words);
            }
            else pending.answer=new Model.ConsoleEntry(null,null,words,null,error,List.of());
            render(false);
        });
    }

    private void decide(Model.ConsoleCommand command,boolean yes) {
        if(command.ref()==null || !busy.add(command.ref())) return;
        updateButtons(talk);
        backend.decide(command.ref(),yes,answer->refresh(()->{
            busy.remove(command.ref());
            if(there(answer.problem())) notice=answer.problem();
        }),error->{
            busy.remove(command.ref());
            notice=error;
            render(false);
        });
    }

    private Display display() {
        List<Model.ConsoleEntry> entries=new ArrayList<>();
        int above=0;
        for(int i=0;i<history.size();i++) {
            Model.ConsoleEntry e=history.get(i);
            boolean waiting=e.text()==null && e.problem()==null && local.stream().anyMatch(p->Objects.equals(p.question,e.question()));
            boolean localAnswer=e.id()!=null && local.stream().anyMatch(p->p.answer!=null && Objects.equals(p.answer.id(),e.id()));
            if(waiting || localAnswer) continue;
            entries.add(e);
            if(i<helloAfter) above++;
        }
        for(Pending p:local) entries.add(p.entry());
        return new Display(List.copyOf(entries),notice,helloAfter<0?null:hello,above);
    }

    private boolean atEnd() {
        JScrollBar b=scroll.getVerticalScrollBar();
        return b.getValue()+b.getVisibleAmount()>=b.getMaximum()-12;
    }

    private void scrollToEnd() {
        following=true;
        SwingUtilities.invokeLater(()->{
            if(!following) return;  // the user can have scrolled up since
            JScrollBar b=scroll.getVerticalScrollBar();
            b.setValue(b.getMaximum());
        });
    }

    private void render(boolean forceEnd) {
        Display next=display();
        if(next.equals(shown)) {
            updateButtons(talk);
            if(forceEnd) scrollToEnd();
            return;
        }
        boolean follow=forceEnd || following || scroll.getViewport().getExtentSize().height==0 || atEnd();  // following: it may still be on its way to the end
        int position=scroll.getVerticalScrollBar().getValue();
        shown=next;
        talk.removeAll();
        if(next.entries().isEmpty() && next.notice()==null && next.hello()==null && historyRead) talk.add(HoghmLabelArea.colored(HINT,"grey"));
        for(int i=0;i<=next.entries().size();i++) {
            if(next.hello()!=null && i==next.helloAfter()) addHello(next.hello());
            if(i<next.entries().size()) addEntry(next.entries().get(i));
        }
        if(there(next.notice())) addProblem(next.notice());
        talk.revalidate();
        talk.repaint();
        revalidate();
        if(follow) scrollToEnd();
        else {
            following=false;
            SwingUtilities.invokeLater(()->scroll.getVerticalScrollBar().setValue(position));
        }
    }

    private void updateButtons(Container c) {
        for(Component x:c.getComponents()) {
            if(x instanceof JButton b && b.getClientProperty("hoghm.ref") instanceof String ref) b.setEnabled(!busy.contains(ref));
            else if(x instanceof Container inside) updateButtons(inside);
        }
    }

    private static Bubble bubble(String mood,int side,JComponent... parts) {
        Bubble b=new Bubble(mood,side);
        for(JComponent c:parts) b.add(c);
        return b;
    }

    private void addHello(String text) {
        Bubble b=bubble("",-1,new MarkdownPane(text,true));
        b.setName("hoghm.hello");
        talk.add(b);
    }

    private void addProblem(String text) { talk.add(bubble("bad",-1,new HoghmLabelArea(text))); }

    private void addEntry(Model.ConsoleEntry e) {
        if(e.projectDir()!=null && projectDir!=null && !e.projectDir().replace('\\','/').equalsIgnoreCase(projectDir.replace('\\','/')) && !dev.hoghm.idea.core.PanelRules.same(e.projectDir(),projectDir))
            talk.add(Ui.hint("in "+Objects.toString(e.project(),e.projectDir())));
        if(e.question()!=null) talk.add(bubble("you",1,new HoghmLabelArea(e.question())));
        if(e.text()!=null && !e.text().isEmpty()) talk.add(bubble("",-1,answer(e.text())));
        if(there(e.problem())) addProblem(e.problem());
        if(e.question()!=null && e.text()==null && e.problem()==null && e.commands().isEmpty()) talk.add(Ui.hint("Hoghm is thinking…"));
        for(Model.ConsoleCommand c:e.commands()) command(c);
    }

    /** A text with columns keeps them; everything else is Markdown. */
    private static JComponent answer(String text) {
        boolean columns=text.matches("(?s).*[^\\r\\n] {3,}[^\\r\\n].*");
        return columns?HoghmLabelArea.mono(text):new MarkdownPane(text,true);
    }

    private void command(Model.ConsoleCommand c) {
        String state=Objects.toString(c.state(),""), line=Objects.toString(c.line(),"");
        if("ASKS".equals(state)) {
            JButton yes=decision("Yes, do it","hoghm.console.yes","Hoghm does it now",c,true), no=decision("No","hoghm.console.no","Nothing happens",c,false);
            talk.add(bubble("waits",-1,Ui.title("Hoghm asks: may it do this?"),HoghmLabelArea.mono(line),new Flow(6,yes,no)));
            return;
        }
        if("DONE".equals(state) && there(c.run())) {  // a plan: the next thing is to look at it
            JButton look=Ui.button("Look at the plan","hoghm.console.plan","Opens it under Workflows, with its Start button");
            look.addActionListener(e->showRun.accept(c.run()));
            talk.add(bubble("waits",-1,new HoghmLabelArea(Objects.toString(c.said(),"The plan is under Workflows.")),new Flow(6,look)));
            return;
        }
        String before=switch(state) {
            case "DONE" -> "Done: ";
            case "REFUSED" -> "Refused: ";
            default -> "Not done: ";
        };
        boolean said=List.of("DONE","REFUSED").contains(state) && there(c.said());
        String after="DECLINED".equals(state)?" (you said no)":said?" ("+c.said()+")":"";
        talk.add(HoghmLabelArea.colored(before+line+after,"grey"));
    }

    private JButton decision(String text,String name,String tip,Model.ConsoleCommand c,boolean value) {
        JButton b=Ui.button(text,name,tip);
        b.putClientProperty("hoghm.ref",c.ref());
        b.setEnabled(c.ref()!=null && !busy.contains(c.ref()));
        b.addActionListener(e->decide(c,value));
        return b;
    }

    // ---- the place of everything
    @Override public void doLayout() {
        int width=getWidth(), height=getHeight(), inner=Math.max(1,width-2*SIDE);
        int line=field.getFontMetrics(field.getFont()).getHeight(), write=(height<LOW-60?1:2)*line+10;
        boolean talked=shown!=null && !shown.entries().isEmpty();
        offers.setVisible(offers.getComponentCount()>0 && (!talked || height>=LOW));
        int chips=offers.isVisible()?offers.heightFor(inner):0;
        int y=height-8-write;
        Dimension button=ask.getPreferredSize();
        ask.setBounds(width-SIDE-button.width,y+(write-button.height)/2,button.width,button.height);
        input.setBounds(SIDE,y,Math.max(1,inner-button.width-6),write);
        if(chips>0) offers.setBounds(SIDE,y-=chips+6,inner,chips);
        int top=0;
        if(inAir.isVisible()) {
            Dimension link=inAir.getPreferredSize();
            inAir.setBounds(Math.max(SIDE,width-SIDE-link.width),4,Math.min(inner,link.width),link.height);
            top=link.height+6;
        }
        scroll.setBounds(0,top,width,Math.max(0,y-6-top));
    }

    @Override public Dimension getMinimumSize() { return new Dimension(0,0); }
}
