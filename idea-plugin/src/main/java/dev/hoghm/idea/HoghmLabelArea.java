package dev.hoghm.idea;

import com.intellij.util.ui.JBFont;
import java.awt.Color;
import java.awt.Dimension;
import java.awt.Font;
import javax.swing.UIManager;
import javax.swing.text.DefaultCaret;

/** Plain text that looks like a label, wraps, and can be selected and copied. */
class HoghmLabelArea extends HoghmTextArea implements ForWidth {
    private int bigger;
    private boolean bold, mono;
    private String mood;

    HoghmLabelArea() {
        setEditable(false);
        setLineWrap(true);
        setWrapStyleWord(true);
        dress();
    }

    HoghmLabelArea(String text) {
        this();
        setText(text);
    }

    static HoghmLabelArea large(String text) {
        HoghmLabelArea a=new HoghmLabelArea(text);
        a.bigger=2;
        a.bold=true;
        a.dress();
        return a;
    }

    /** mood: "grey", or one of Ui.mood. */
    static HoghmLabelArea colored(String text,String mood) {
        HoghmLabelArea a=new HoghmLabelArea(text);
        a.mood=mood;
        a.dress();
        return a;
    }

    /** For texts whose columns must stay below each other. */
    static HoghmLabelArea mono(String text) {
        HoghmLabelArea a=new HoghmLabelArea(text);
        a.mono=true;
        a.dress();
        return a;
    }

    @Override public void updateUI() {
        super.updateUI();
        dress();
    }

    private void dress() {
        Font font=mono?new Font(Font.MONOSPACED,Font.PLAIN,JBFont.label().getSize()):JBFont.label();
        if(bigger!=0 || bold) font=font.deriveFont(bold?Font.BOLD:Font.PLAIN,font.getSize2D()+bigger);
        setFont(font);
        Color foreground=mood==null?UIManager.getColor("Label.foreground"):"grey".equals(mood)?Ui.grey():Ui.mood(mood);
        if(foreground!=null) setForeground(foreground);
        Color background=UIManager.getColor("Label.background");
        if(background!=null) setBackground(background);
        setBorder(null);
        setOpaque(false);
        if(getCaret() instanceof DefaultCaret caret) caret.setUpdatePolicy(DefaultCaret.NEVER_UPDATE);  // a new text must not scroll itself into view
    }

    @Override public int heightFor(int width) {
        Dimension old=getSize();
        setSize(Math.max(1,width),Short.MAX_VALUE);
        int height=super.getPreferredSize().height;
        setSize(old);
        return height;
    }

    /** In a layout that doesn't ask for a width, the parent's counts. */
    @Override public Dimension getPreferredSize() {
        int width=getParent()==null?0:getParent().getWidth()-8;
        return width<=0?super.getPreferredSize():new Dimension(width,heightFor(width));
    }
}
