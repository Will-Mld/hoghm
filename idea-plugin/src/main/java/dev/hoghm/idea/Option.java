package dev.hoghm.idea;

import java.awt.Dimension;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;
import javax.swing.JComponent;
import javax.swing.JPanel;
import javax.swing.JToggleButton;

/** A box to tick or a circle to choose, beside it a text that wraps, and below it in grey what follows from it. A click on the text counts too. */
final class Option extends JPanel implements ForWidth {
    private static final int GAP=6;
    final JToggleButton box;
    private final JComponent text;
    private final HoghmLabelArea then;

    Option(JToggleButton box,String name,JComponent text,String then) {
        super(null);
        this.box=box;
        this.text=text;
        this.then=HoghmLabelArea.colored(then==null?"":then,"grey");
        setOpaque(false);
        box.setName(name);
        box.setOpaque(false);
        add(box);
        add(text);
        add(this.then);
        this.then.setVisible(then!=null);
        MouseAdapter click=new MouseAdapter() {
            @Override public void mouseClicked(MouseEvent e) { if(box.isEnabled()) box.doClick(); }
        };
        text.addMouseListener(click);
        this.then.addMouseListener(click);
    }

    @Override public int heightFor(int width) { return arrange(width,false); }

    private int arrange(int width,boolean place) {
        Dimension size=box.getPreferredSize();
        int left=size.width+GAP, room=Math.max(1,width-left);
        int line=text.getFontMetrics(text.getFont()).getHeight(), top=Math.max(0,(size.height-line)/2);
        int high=Ui.height(text,room), below=then.isVisible()?Ui.height(then,room):0;
        if(place) {
            box.setBounds(0,0,size.width,size.height);
            text.setBounds(left,top,room,high);
            then.setBounds(left,top+high,room,below);
        }
        return Math.max(size.height,top+high+below);
    }

    @Override public void doLayout() { arrange(getWidth(),true); }
    @Override public Dimension getPreferredSize() { return new Dimension(200,heightFor(getWidth()>0?getWidth():400)); }
}
