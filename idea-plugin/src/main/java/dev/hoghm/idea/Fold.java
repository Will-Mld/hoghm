package dev.hoghm.idea;

import com.intellij.icons.AllIcons;
import java.awt.Component;
import java.awt.Cursor;
import java.awt.Dimension;
import java.awt.Font;
import java.util.function.Supplier;
import javax.swing.BorderFactory;
import javax.swing.JButton;
import javax.swing.JComponent;
import javax.swing.SwingConstants;

/** A line that can be opened: below it stands what most people need not read. It is made only when it is opened for the first time. */
final class Fold extends Column {
    final JButton head=new JButton() {
        @Override public Dimension getMinimumSize() { return new Dimension(0,0); }
    };
    static final String OPEN="hoghm.open";  // on the head: whether it is open, for programs that look at the panel
    private final Supplier<JComponent> make;
    private JComponent inside;

    Fold(String title,String name,JComponent side,Supplier<JComponent> make) {
        super(3);
        this.make=make;
        Ui.plain(head);
        head.setText(title);
        head.setName(name);
        head.setIcon(AllIcons.General.ArrowRight);
        head.setHorizontalAlignment(SwingConstants.LEFT);
        head.setBorder(BorderFactory.createEmptyBorder(1,0,1,0));
        head.setContentAreaFilled(false);
        head.setCursor(Cursor.getPredefinedCursor(Cursor.HAND_CURSOR));
        head.addActionListener(e->open(!open()));
        add(side==null?head:new Line(8,120,head,side));
    }

    Fold bold() {
        head.setFont(head.getFont().deriveFont(Font.BOLD));
        return this;
    }

    boolean open() { return inside!=null && inside.isVisible(); }

    void open(boolean value) {
        if(value && inside==null) {
            Column indented=new Column(0,0,0,4);
            indented.setBorder(BorderFactory.createEmptyBorder(0,20,4,0));
            indented.add(make.get());
            add(inside=indented);
        }
        if(inside!=null) inside.setVisible(value);
        head.setIcon(value?AllIcons.General.ArrowDown:AllIcons.General.ArrowRight);
        head.putClientProperty(OPEN,value);
        for(Component c=this;c!=null;c=c.getParent()) c.invalidate();
        revalidate();
        repaint();
    }
}
