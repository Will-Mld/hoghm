package dev.hoghm.idea;

import dev.hoghm.idea.core.Model;
import dev.hoghm.idea.core.Parser;
import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.event.ActionEvent;
import java.awt.image.BufferedImage;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

/** Exercises the console without an IDE or a Hoghm process. */
public final class ConsoleChecks {
    private static final class Fake implements HoghmConsole.Backend {
        List<Model.ConsoleEntry> history; final List<Consumer<Model.ConsoleEntry>> answers=new ArrayList<>(); final List<Consumer<String>> failures=new ArrayList<>();
        final List<String> hellos=new ArrayList<>(); Consumer<Model.ConsoleEntry> decision; boolean failHistory; int asks,yes;
        Fake(List<Model.ConsoleEntry> history) { this.history=history; }
        public void history(Consumer<List<Model.ConsoleEntry>> done,Consumer<String> failed) {if(failHistory)failed.accept("History failed");else done.accept(history);}
        public void ask(String words,String hello,Consumer<Model.ConsoleEntry> done,Consumer<String> failed) {asks++;hellos.add(hello);answers.add(done);failures.add(failed);}
        public void decide(String ref,boolean accepted,Consumer<Model.ConsoleEntry> done,Consumer<String> failed) {if(accepted)yes++;decision=done;}
    }
    private static void collect(Container parent,List<Component> out) {
        for(Component c:parent.getComponents()) {out.add(c);if(c instanceof Container child)collect(child,out);}
    }
    private static List<Component> components(Container c) {List<Component> all=new ArrayList<>();collect(c,all);return all;}
    private static List<JButton> buttons(HoghmConsole c,String name) {
        return components(c).stream().filter(x->x instanceof JButton b && name.equals(b.getName())).map(x->(JButton)x).toList();
    }
    private static List<JTextArea> texts(HoghmConsole c) {
        return components(c).stream().filter(x->x instanceof JTextArea && x!=c.field).map(x->(JTextArea)x).toList();
    }
    /** The words that the talk shows: plain texts, Markdown in its source, small labels. */
    private static List<String> words(HoghmConsole c) {
        List<String> out=new ArrayList<>();
        for(Component x:components(c)) {
            if(x==c.field || !x.isVisible()) continue;
            if(x instanceof MarkdownPane m) out.add(m.source());
            else if(x instanceof JTextArea t) out.add(t.getText());
            else if(x instanceof JLabel l) out.add(l.getText());
        }
        return out;
    }
    private static JScrollPane talkScroll(HoghmConsole c) {return c.scroll;}
    private static void layout(Container c) {c.doLayout();for(Component x:c.getComponents())if(x instanceof Container child)layout(child);}
    private static void size(HoghmConsole c,int width) {c.setSize(width,800);for(int i=0;i<4;i++)layout(c);}
    /** Everything that the last event has queued, and what that queues, is done. */
    private static void settle() throws Exception {for(int i=0;i<4;i++)SwingUtilities.invokeAndWait(()->{});}
    private static void checkHeights(HoghmConsole c) {
        for(JTextArea t:texts(c)) {int h=t.getHeight(),width=t.getWidth(),need=t instanceof ForWidth f?f.heightFor(width):t.getPreferredSize().height;if(width<=0 || h<need)throw new AssertionError("Text clipped at width "+width+": "+h+" < "+need);}
    }
    private static void paint(HoghmConsole c,Path path,int width) throws Exception {
        size(c,width);checkHeights(c);BufferedImage image=new BufferedImage(width,800,BufferedImage.TYPE_INT_ARGB);Graphics2D g=image.createGraphics();c.paint(g);g.dispose();ImageIO.write(image,"png",path.toFile());
    }
    private static long count(HoghmConsole c,String text) {return words(c).stream().filter(text::equals).count();}
    /** Enter sends, as in every chat; Ctrl+Enter too; Shift+Enter makes a new line. */
    private static void send(HoghmConsole c,String words) {
        InputMap keys=c.field.getInputMap();
        if(!"ask".equals(keys.get(KeyStroke.getKeyStroke(java.awt.event.KeyEvent.VK_ENTER,0))) || !"ask".equals(keys.get(KeyStroke.getKeyStroke(java.awt.event.KeyEvent.VK_ENTER,java.awt.event.InputEvent.CTRL_DOWN_MASK))))throw new AssertionError("Enter binding");
        if("ask".equals(keys.get(KeyStroke.getKeyStroke(java.awt.event.KeyEvent.VK_ENTER,java.awt.event.InputEvent.SHIFT_DOWN_MASK))))throw new AssertionError("Shift+Enter must make a new line");
        c.field.setText(words);c.field.getActionMap().get("ask").actionPerformed(new ActionEvent(c.field,ActionEvent.ACTION_PERFORMED,"ask"));
    }
    public static void main(String[] args) throws Exception {
        Path root=Path.of(System.getProperty("hoghm.plugin"));
        List<Model.ConsoleEntry> sample=Parser.consoleHistory(Files.readString(root.resolve("samples/console-history.json")));
        Fake fake=new Fake(sample);HoghmConsole[] holder=new HoghmConsole[1];
        SwingUtilities.invokeAndWait(()->{holder[0]=new HoghmConsole(fake);size(holder[0],800);});
        SwingUtilities.invokeAndWait(()->{try {
            HoghmConsole c=holder[0];size(c,800);JScrollBar bar=talkScroll(c).getVerticalScrollBar();
            if(bar.getValue()+bar.getVisibleAmount()<bar.getMaximum()-1)throw new AssertionError("Opening must show the newest line");
            paint(c,root.resolve("build/console.png"),800);paint(c,root.resolve("build/console-narrow.png"),320);
            if(buttons(c,"hoghm.console.yes").size()!=1 || buttons(c,"hoghm.console.no").size()!=1)throw new AssertionError("Only ASKS has two decision buttons");
            List<Component> before=components(c);c.refresh();if(!before.equals(components(c)))throw new AssertionError("Unchanged history replaced components");
            send(c,"first question");if(fake.asks!=1 || fake.yes!=0)throw new AssertionError("Enter must ask once and never confirm");
            c.field.setText("draft survives");fake.answers.getFirst().accept(new Model.ConsoleEntry("new",null,null,"answer",null,List.of()));
            if(!c.field.getText().equals("draft survives"))throw new AssertionError("Answer erased draft");
            JButton yes=buttons(c,"hoghm.console.yes").getFirst();yes.doClick();
            if(fake.yes!=1 || yes.isEnabled() || buttons(c,"hoghm.console.no").getFirst().isEnabled())throw new AssertionError("Both confirmation buttons must be disabled");
            List<Model.ConsoleEntry> changed=new ArrayList<>(sample);Model.ConsoleEntry last=changed.getLast();
            changed.set(changed.size()-1,new Model.ConsoleEntry(last.id(),last.at(),last.question(),last.text(),last.problem(),List.of(new Model.ConsoleCommand("stop game-news-20260105-100000","DONE","Saved.",last.commands().getFirst().ref()))));
            fake.history=changed;fake.decision.accept(new Model.ConsoleEntry(null,null,null,"Done",null,List.of()));
            if(!buttons(c,"hoghm.console.yes").isEmpty() || count(c,"Done: stop game-news-20260105-100000 (Saved.)")!=1 || count(c,"Done")!=0)throw new AssertionError("Decision must appear once through history");
            String[] led=new String[1];c.whenShown(run->led[0]=run);
            fake.history=Parser.consoleHistory("[{\"id\":\"p\",\"question\":\"make it\",\"text\":\"Two steps.\",\"commands\":[{\"number\":1,\"line\":\"plan x\",\"state\":\"DONE\",\"said\":\"It is ready.\",\"ref\":\"p.1\",\"run\":\"R1\"}]}]");c.refresh();
            JButton look=buttons(c,"hoghm.console.plan").getFirst();look.doClick();
            if(!"R1".equals(led[0]) || count(c,"It is ready.")!=1)throw new AssertionError("A plan leads to its workflow");
            fake.history=changed;c.refresh();
            fake.failHistory=true;c.refresh();c.refresh();if(count(c,"History failed")!=1)throw new AssertionError("Only one history notice");
            fake.failHistory=false;c.refresh();if(count(c,"History failed")!=0)throw new AssertionError("Success clears notice");
            System.out.println("PASS console layout, history, confirmation, keyboard and draft");
        }catch(Exception e){throw new RuntimeException(e);}});
        SwingUtilities.invokeAndWait(()->{
            Fake same=new Fake(List.of());HoghmConsole c=new HoghmConsole(same);send(c,"same words");send(c,"same words");
            same.history=List.of(new Model.ConsoleEntry("a",null,"same words",null,null,List.of()),new Model.ConsoleEntry("b",null,"same words",null,null,List.of()));c.refresh();
            if(count(c,"same words")!=2 || count(c,"Hoghm is thinking…")!=2)throw new AssertionError("Two identical pending questions must appear twice");
            same.answers.get(0).accept(new Model.ConsoleEntry("a",null,null,"first",null,List.of()));
            same.history=List.of(new Model.ConsoleEntry("a",null,"same words","first",null,List.of()),new Model.ConsoleEntry("b",null,"same words",null,null,List.of()));c.refresh();
            if(count(c,"same words")!=2 || count(c,"first")!=1)throw new AssertionError("History must match the answer by id");
            System.out.println("PASS identical pending questions and id matching");
        });
        SwingUtilities.invokeAndWait(()->{
            Fake errors=new Fake(List.of());HoghmConsole c=new HoghmConsole(errors);
            send(c,"failed while typing");c.field.setText("other draft");errors.failures.get(0).accept("cannot send");
            if(!c.field.getText().equals("other draft") || count(c,"failed while typing")!=1 || count(c,"cannot send")!=1 || count(c,"Hoghm is thinking…")!=0)throw new AssertionError("Failed question must survive with the draft");
            send(c,"retry words");errors.failures.get(1).accept("cannot retry");
            if(!c.field.getText().equals("retry words") || count(c,"retry words")!=0 || count(c,"cannot retry")!=1)throw new AssertionError("Empty field must recover failed words");
            send(c,"empty answer");c.field.setText("keep this");errors.answers.get(2).accept(new Model.ConsoleEntry("empty-id",null,null,"",null,List.of()));
            if(!c.field.getText().equals("keep this") || count(c,"empty answer")!=1 || count(c,"Hoghm gave no answer.")!=1 || count(c,"Hoghm is thinking…")!=0)throw new AssertionError("Empty answer must become a problem");
            errors.history=List.of(new Model.ConsoleEntry("empty-id",null,"empty answer","",null,List.of()));c.refresh();
            if(count(c,"Hoghm gave no answer.")!=1)throw new AssertionError("Empty history must not erase the problem");
        });
        SwingUtilities.invokeAndWait(()->{
            Fake greeted=new Fake(List.of(new Model.ConsoleEntry("old",null,"old question","old answer",null,List.of())));HoghmConsole c=new HoghmConsole(greeted);
            JButton offer=new JButton("Try the demo");c.hello("Hello. I am **Hoghm**.",List.of(offer));size(c,600);
            List<String> said=words(c);int question=said.indexOf("old question"),hello=said.indexOf("Hello. I am **Hoghm**.");
            if(hello<0 || hello<question || !offer.isShowing() && offer.getParent()==null)throw new AssertionError("First words must stand after the old talk, with their offers: "+said);
            send(c,"what can you do?");send(c,"and then?");
            if(!greeted.hellos.equals(List.of("Hello. I am **Hoghm**.","")))throw new AssertionError("Only the first question after the first words carries them: "+greeted.hellos);
            Fake older=new Fake(List.of());HoghmConsole o=new HoghmConsole(older);o.hello(null,List.of());size(o,600);send(o,"hi");
            if(!older.hellos.equals(List.of("")) || words(o).stream().anyMatch(x->x.startsWith("Hello")))throw new AssertionError("A Hoghm before 0.6.0 has no first words");
            System.out.println("PASS first words above the talk, sent once with the next question");
        });
        List<Model.ConsoleEntry> longHistory=new ArrayList<>();
        for(int i=0;i<40;i++)longHistory.add(new Model.ConsoleEntry("scroll-"+i,null,"question "+i,"answer "+i,null,List.of()));
        Fake scrolling=new Fake(List.copyOf(longHistory));HoghmConsole[] scroller=new HoghmConsole[1];
        SwingUtilities.invokeAndWait(()->{scroller[0]=new HoghmConsole(scrolling);size(scroller[0],320);});
        SwingUtilities.invokeAndWait(()->{
            HoghmConsole c=scroller[0];size(c,320);JScrollBar bar=talkScroll(c).getVerticalScrollBar();
            if(bar.getMaximum()<=bar.getVisibleAmount())throw new AssertionError("Scroll test needs a long history");
            bar.setValue(0);List<Model.ConsoleEntry> next=new ArrayList<>(scrolling.history);next.add(new Model.ConsoleEntry("extra-1",null,"new question","new answer",null,List.of()));scrolling.history=List.copyOf(next);c.refresh();size(c,320);
        });
        SwingUtilities.invokeAndWait(()->{
            HoghmConsole c=scroller[0];JScrollBar bar=talkScroll(c).getVerticalScrollBar();if(bar.getValue()!=0)throw new AssertionError("Reading at the top must retain its position");
            bar.setValue(bar.getMaximum());List<Model.ConsoleEntry> next=new ArrayList<>(scrolling.history);next.add(new Model.ConsoleEntry("extra-2",null,"another question","another answer",null,List.of()));scrolling.history=List.copyOf(next);c.refresh();size(c,320);
        });
        SwingUtilities.invokeAndWait(()->{
            HoghmConsole c=scroller[0];JScrollBar bar=talkScroll(c).getVerticalScrollBar();if(bar.getValue()+bar.getVisibleAmount()<bar.getMaximum()-1)throw new AssertionError("Reading at the end must follow new history");
            size(c,220);
        });
        SwingUtilities.invokeAndWait(()->{
            HoghmConsole c=scroller[0];size(c,220);JScrollBar bar=talkScroll(c).getVerticalScrollBar();if(bar.getValue()+bar.getVisibleAmount()<bar.getMaximum()-1)throw new AssertionError("Resize must follow the end");
            bar.setValue(0);size(c,500);
        });
        SwingUtilities.invokeAndWait(()->{
            HoghmConsole c=scroller[0];size(c,500);JScrollBar bar=talkScroll(c).getVerticalScrollBar();if(bar.getValue()!=0)throw new AssertionError("Resize must preserve position away from end");
            bar.setValue(bar.getMaximum());
        });
        // the panel changes its size, and the user scrolls up before anything else is handled
        for(int round=0;round<2;round++){int narrow=round==0?220:500,wide=round==0?500:220;
            SwingUtilities.invokeAndWait(()->{HoghmConsole c=scroller[0];size(c,narrow);JScrollBar bar=talkScroll(c).getVerticalScrollBar();bar.setValue(bar.getMaximum());});settle();
            SwingUtilities.invokeAndWait(()->{HoghmConsole c=scroller[0];size(c,wide);talkScroll(c).getVerticalScrollBar().setValue(0);});settle();
            SwingUtilities.invokeAndWait(()->{if(talkScroll(scroller[0]).getVerticalScrollBar().getValue()!=0)throw new AssertionError("Scrolling up right after a resize must not be undone");});}
        SwingUtilities.invokeAndWait(()->{HoghmConsole c=scroller[0];size(c,500);JScrollBar bar=talkScroll(c).getVerticalScrollBar();bar.setValue(bar.getMaximum());});settle();
        SwingUtilities.invokeAndWait(()->{HoghmConsole c=scroller[0];size(c,220);size(c,500);});settle();
        SwingUtilities.invokeAndWait(()->{
            HoghmConsole c=scroller[0];size(c,500);JScrollBar bar=talkScroll(c).getVerticalScrollBar();
            if(bar.getValue()+bar.getVisibleAmount()<bar.getMaximum()-1)throw new AssertionError("Two consecutive resizes must follow the end");
            bar.setValue(0);
        });
        settle();
        SwingUtilities.invokeAndWait(()->{HoghmConsole c=scroller[0];size(c,220);size(c,500);});settle();
        SwingUtilities.invokeAndWait(()->{
            HoghmConsole c=scroller[0];size(c,500);JScrollBar bar=talkScroll(c).getVerticalScrollBar();
            if(bar.getValue()+bar.getVisibleAmount()>=bar.getMaximum()-12)throw new AssertionError("Two consecutive resizes must not follow after scrolling up");
            System.out.println("PASS failed questions, empty answer and scroll position across resize");
        });
    }
}
