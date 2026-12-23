package dev.hoghm.idea;

import com.intellij.ui.JBColor;
import javax.swing.*;
import java.awt.*;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;

/** One of the three names at the top of the panel, with a line below the open one and a small number when something waits there. */
final class HoghmTab extends JToggleButton {
    private static final int HEIGHT=28, PILL=16;
    private int number, side=10;
    private boolean over;

    HoghmTab(String text,String name,String tip) {
        Ui.plain(this);
        setText(text);
        setName(name);
        setToolTipText(tip);
        setBorder(BorderFactory.createEmptyBorder());
        setContentAreaFilled(false);
        setFocusPainted(false);
        setOpaque(false);
        addMouseListener(new MouseAdapter() {
            @Override public void mouseEntered(MouseEvent e) { over=true; repaint(); }
            @Override public void mouseExited(MouseEvent e) { over=false; repaint(); }
        });
    }

    void number(int value) {
        if(number==value) return;
        number=value;
        getAccessibleContext().setAccessibleName(value==0?getText():getText()+", "+value+" waiting for you");
        revalidate();
        repaint();
    }

    int number() { return number; }

    /** Less room at the sides, for a narrow panel. */
    void tight(boolean value) { side=value?4:10; }

    private int pill(FontMetrics m) { return number==0?0:Math.max(PILL,m.stringWidth(Integer.toString(number))+10); }

    @Override public Dimension getPreferredSize() {
        int pill=pill(getFontMetrics(Ui.small()));
        return new Dimension(getFontMetrics(getFont()).stringWidth(getText())+2*side+(pill==0?0:pill+5),HEIGHT);
    }

    @Override protected void paintComponent(Graphics g) {
        Graphics2D a=(Graphics2D)g.create();
        a.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
        a.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING,RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
        int width=getWidth(), height=getHeight();
        if(over && !isSelected()) {
            a.setColor(Ui.tint(""));
            a.fillRoundRect(2,3,width-4,height-7,8,8);
        }
        FontMetrics m=a.getFontMetrics(getFont());
        int base=(height-m.getHeight())/2+m.getAscent(), textWidth=m.stringWidth(getText());
        a.setFont(getFont());
        a.setColor(isSelected()?JBColor.foreground():Ui.grey());
        a.drawString(getText(),side,base);
        if(number>0) number(a,side+textWidth+5,(height-PILL)/2);
        if(isSelected() || isFocusOwner()) {
            a.setColor(isSelected()?JBColor.namedColor("TabbedPane.underlineColor",new JBColor(0x3574F0,0x548AF7)):Ui.grey());
            a.fillRoundRect(Math.max(0,side-4),height-3,width-2*Math.max(0,side-4),3,3,3);
        }
        a.dispose();
    }

    private void number(Graphics2D a,int x,int y) {
        a.setFont(Ui.small());
        FontMetrics m=a.getFontMetrics();
        String text=Integer.toString(number);
        int wide=pill(m);
        a.setColor(Ui.mood("waits"));
        a.fillRoundRect(x,y,wide,PILL,PILL,PILL);
        a.setColor(JBColor.background());
        a.drawString(text,x+(wide-m.stringWidth(text))/2,y+(PILL-m.getHeight())/2+m.getAscent());
    }
}
