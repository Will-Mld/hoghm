package dev.hoghm.idea;

import com.intellij.ui.JBColor;
import com.intellij.ui.components.ActionLink;
import com.intellij.ui.components.JBLabel;
import com.intellij.ui.components.JBScrollPane;
import javax.swing.*;
import javax.swing.text.JTextComponent;
import java.awt.*;
import java.awt.event.ActionListener;

/** The small parts that all pages of the panel are made of. No text that comes from outside is ever read as HTML. */
final class Ui {
    private Ui() {}

    static <T extends JComponent> T plain(T c) {
        c.putClientProperty("html.disable",Boolean.TRUE);
        return c;
    }

    static JBLabel label(String text) {
        JBLabel l=plain(new JBLabel());
        l.setText(text);
        return l;
    }

    static JBLabel title(String text) {
        JBLabel l=plain(new JBLabel() {
            @Override public void updateUI() {
                super.updateUI();
                setFont(UIManager.getFont("Label.font").deriveFont(Font.BOLD));
            }
        });
        l.setText(text);
        return l;
    }

    /** Small and grey: for what one can know, but need not read. */
    static JBLabel hint(String text) {
        JBLabel l=plain(new JBLabel() {
            @Override public void updateUI() {
                super.updateUI();
                setForeground(grey());
                setFont(small());
            }
        });
        l.setText(text);
        return l;
    }

    static Color grey() { return JBColor.namedColor("Label.infoForeground",new JBColor(0x6C707E,0x868A91)); }

    static Font small() {
        Font font=UIManager.getFont("Label.font");
        return font.deriveFont(Math.max(9f,font.getSize2D()-1));
    }

    static JButton button(String text,String name,String tip) { return dress(new JButton(),text,name,tip); }

    /** A button that is only an icon, as small as the icon; a light background when the mouse is over it. */
    static JButton icon(Icon icon,String name,String tip) {
        JButton b=new JButton(icon) {
            @Override public Dimension getPreferredSize() {
                Icon i=getIcon();
                int side=i==null?16:Math.max(i.getIconWidth(),i.getIconHeight());
                return new Dimension(side+8,side+8);
            }
            @Override public Dimension getMinimumSize() { return getPreferredSize(); }
            @Override protected void paintComponent(Graphics g) {
                if(getModel().isRollover()) {
                    Graphics2D a=(Graphics2D)g.create();
                    a.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
                    a.setColor(tint(""));
                    a.fillRoundRect(0,0,getWidth(),getHeight(),6,6);
                    a.dispose();
                }
                super.paintComponent(g);
            }
        };
        b.setName(name);
        b.setToolTipText(tip);
        b.getAccessibleContext().setAccessibleName(tip);
        b.setBorder(BorderFactory.createEmptyBorder(4,4,4,4));
        b.setContentAreaFilled(false);
        b.setRolloverEnabled(true);
        b.setCursor(Cursor.getPredefinedCursor(Cursor.HAND_CURSOR));
        return b;
    }

    /** The one button that most people will press here. */
    static JButton primary(String text,String name,String tip) {
        return dress(new JButton() {
            @Override public boolean isDefaultButton() { return true; }
        },text,name,tip);
    }

    private static JButton dress(JButton b,String text,String name,String tip) {
        plain(b);
        b.setText(text);
        b.setName(name);
        b.setToolTipText(tip);
        return b;
    }

    static ActionLink link(String text,String name,Runnable action) {
        ActionLink l=plain(new ActionLink("",(ActionListener)e->action.run()));
        l.setText(text);
        l.setName(name);
        return l;
    }

    static JMenuItem item(String text,String name,Runnable action) { return item(text,name,null,action); }

    static JMenuItem item(String text,String name,String tip,Runnable action) {
        JMenuItem i=plain(new JMenuItem());
        i.setText(text);
        i.setName(name);
        i.setToolTipText(tip);
        i.addActionListener(e->action.run());
        return i;
    }

    static JBScrollPane scroll(Component c) {
        JBScrollPane p=new JBScrollPane(c);
        p.setBorder(BorderFactory.createEmptyBorder());
        p.setMinimumSize(new Dimension(0,0));
        return p;
    }

    /** good, bad, untested, waits, works, rests: see RunState.mood. */
    static Color mood(String mood) {
        return switch(mood) {
            case "good" -> new JBColor(0x369650,0x5FAD65);
            case "bad" -> new JBColor(0xDB3B4B,0xDB5C5C);
            case "waits", "untested" -> new JBColor(0xC27D04,0xD6AE58);
            case "works" -> new JBColor(0x3574F0,0x548AF7);
            default -> new JBColor(0xA8ADBD,0x6F737A);
        };
    }

    static Color tint(String mood) {
        return switch(mood) {
            case "you" -> new JBColor(0xEDF3FF,0x25324D);
            case "waits" -> new JBColor(0xFFF6E5,0x3D3223);
            case "bad" -> new JBColor(0xFFF2F3,0x402929);
            default -> new JBColor(0xF2F3F5,0x32353B);
        };
    }

    static Icon dot(String mood) {
        return new Icon() {
            @Override public int getIconWidth() { return 12; }
            @Override public int getIconHeight() { return 12; }
            @Override public void paintIcon(Component c,Graphics g,int x,int y) {
                Graphics2D a=(Graphics2D)g.create();
                a.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
                a.setColor(mood(mood));
                a.fillOval(x+2,y+2,8,8);
                a.dispose();
            }
        };
    }

    /** How high a part is when it gets this width. */
    static int height(Component c,int width) {
        int w=Math.max(1,width);
        if(c instanceof ForWidth f) return f.heightFor(w);
        if(c instanceof JTextComponent) {
            Dimension old=c.getSize();
            c.setSize(w,Short.MAX_VALUE);
            int height=c.getPreferredSize().height;
            c.setSize(old);
            return height;
        }
        return c.getPreferredSize().height;
    }
}
