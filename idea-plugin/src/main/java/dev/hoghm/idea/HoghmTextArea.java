package dev.hoghm.idea;

import com.intellij.util.ui.JBFont;
import javax.swing.JTextArea;
import javax.swing.UIManager;
import javax.swing.BorderFactory;
import java.awt.Color;
import java.awt.Graphics;
import java.awt.Graphics2D;
import java.awt.Insets;
import java.awt.RenderingHints;

/** Keeps the current IDEA label font when Swing installs a new theme. */
class HoghmTextArea extends JTextArea {
    private boolean input;
    private String placeholder="";

    HoghmTextArea() { super(); }
    HoghmTextArea(int rows,int columns) { super(rows,columns); }
    HoghmTextArea(String text,int rows,int columns) { super(text,rows,columns); }

    void inputStyle() {
        input=true;
        applyInputStyle();
    }

    /** What can be written here; it is shown as long as nothing is written. */
    void placeholder(String text) {
        placeholder=text;
        setToolTipText(text);
        getAccessibleContext().setAccessibleDescription(text);
        repaint();
    }

    String placeholder() { return placeholder; }

    private void applyInputStyle() {
        Color background=UIManager.getColor("TextField.background"), border=UIManager.getColor("Component.borderColor");
        if(background!=null) setBackground(background);
        if(border==null) border=UIManager.getColor("TextField.foreground");
        if(border!=null) setBorder(BorderFactory.createCompoundBorder(BorderFactory.createLineBorder(border),BorderFactory.createEmptyBorder(3,6,3,6)));
        setOpaque(true);
    }

    @Override public void updateUI() {
        super.updateUI();
        setFont(JBFont.label());
        if(input) applyInputStyle();
    }

    @Override protected void paintComponent(Graphics g) {
        super.paintComponent(g);
        if(placeholder==null || placeholder.isEmpty() || getDocument().getLength()>0) return;
        Graphics2D a=(Graphics2D)g.create();
        a.setRenderingHints(new RenderingHints(RenderingHints.KEY_TEXT_ANTIALIASING,RenderingHints.VALUE_TEXT_ANTIALIAS_ON));
        a.setColor(Ui.grey());
        a.setFont(getFont());
        Insets in=getInsets();
        a.clipRect(in.left,in.top,getWidth()-in.left-in.right,getHeight()-in.top-in.bottom);
        a.drawString(placeholder,in.left,in.top+a.getFontMetrics().getAscent());
        a.dispose();
    }
}
