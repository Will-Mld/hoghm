package dev.hoghm.idea;

import com.intellij.icons.AllIcons;
import com.intellij.ui.AnimatedIcon;
import com.intellij.ui.components.JBLabel;
import javax.swing.*;
import java.awt.*;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;

/** A line below the names of the pages: what is being done now, or what went wrong, with at most two things that can be done about it. */
final class HoghmNotice extends JPanel implements ForWidth {
    enum Kind { WORKS, GOOD, PROBLEM }
    record Choice(String text,String name,Runnable action) {}

    private static final int SIDE=10, TOP=5, ICON=20, GAP=10;
    private final String name;
    private final JBLabel icon=new JBLabel();
    private final HoghmLabelArea text=new HoghmLabelArea();
    private final Flow choices=new Flow(GAP);
    private final JButton close=new JButton(AllIcons.Actions.Close);
    private Kind kind=Kind.GOOD;
    private Runnable closed=()->{};

    HoghmNotice(String name) {
        super(null);
        this.name=name;
        setName(name);
        setOpaque(false);
        text.setName(name+".text");
        close.setName(name+".close");
        close.setToolTipText("Close this line");
        close.setBorder(BorderFactory.createEmptyBorder());
        close.setContentAreaFilled(false);
        close.addActionListener(e->{
            put(null);
            closed.run();
        });
        add(icon);
        add(text);
        add(choices);
        add(close);
        setVisible(false);
    }

    /** What else has to happen when the user closes the line. */
    void whenClosed(Runnable action) { closed=action; }

    void put(String words) { put(Kind.GOOD,words); }

    void put(Kind what,String words,Choice... what2do) {
        kind=what;
        icon.setIcon(switch(what) {
            case WORKS -> new AnimatedIcon.Default();
            case GOOD -> Ui.dot("good");
            case PROBLEM -> Ui.dot("bad");
        });
        text.setText(Objects.toString(words,"").strip());
        choices.removeAll();
        for(Choice c:what2do) choices.add(Ui.link(c.text(),c.name(),c.action()));
        choices.setVisible(what2do.length>0);
        close.setVisible(what!=Kind.WORKS);
        setVisible(words!=null && !words.isBlank());
        revalidate();
        repaint();
        if(getParent()!=null) getParent().revalidate();
    }

    String words() { return isVisible()?text.getText():""; }
    Kind kind() { return kind; }
    List<AbstractButton> choiceButtons() { return Arrays.stream(choices.getComponents()).filter(c->c instanceof AbstractButton).map(c->(AbstractButton)c).toList(); }
    boolean works() { return isVisible() && kind==Kind.WORKS; }

    /** Beside the text when there is room, else below it. */
    private boolean beside(int width) {
        int line=text.getFontMetrics(text.getFont()).stringWidth(text.getText());
        return choices.isVisible() && width-2*SIDE-2*ICON-GAP-choices.natural()>=Math.min(280,line);
    }

    private int textWidth(int width) { return Math.max(40,width-2*SIDE-2*ICON-(beside(width)?choices.natural()+GAP:0)); }

    @Override public int heightFor(int width) {
        int lines=Ui.height(text,textWidth(width));
        int below=choices.isVisible() && !beside(width)?choices.heightFor(width-2*SIDE-ICON)+4:0;
        return 2*TOP+Math.max(lines,16)+below;
    }

    @Override public void doLayout() {
        int width=getWidth(), room=textWidth(width), lines=Ui.height(text,room);
        icon.setBounds(SIDE,TOP,16,16);
        text.setBounds(SIDE+ICON,TOP,room,lines);
        close.setBounds(width-SIDE-16,TOP,16,16);
        if(!choices.isVisible()) return;
        int wide=beside(width)?choices.natural():width-2*SIDE-ICON, high=choices.heightFor(wide);
        if(beside(width)) choices.setBounds(SIDE+ICON+room+GAP,TOP,wide,high);
        else choices.setBounds(SIDE+ICON,TOP+Math.max(lines,16)+4,wide,high);
    }

    @Override public Dimension getPreferredSize() {
        int width=getWidth()>0?getWidth():600;
        return new Dimension(width,heightFor(width));
    }

    @Override protected void paintComponent(Graphics g) {
        g.setColor(Ui.tint(kind==Kind.PROBLEM?"bad":kind==Kind.WORKS?"you":""));
        g.fillRect(0,0,getWidth(),getHeight());
    }
}
