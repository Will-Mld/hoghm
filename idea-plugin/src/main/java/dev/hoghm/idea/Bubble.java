package dev.hoghm.idea;

import javax.swing.*;
import java.awt.*;

/** A soft box with round corners. side: 1 = what the user said, moved to the right; -1 = what was said to the user; 0 = as wide as possible. */
final class Bubble extends Column {
    private static final int ROUND=12;
    private final String mood;
    private final int side;

    Bubble(String mood,int side) {
        super(6,8,10,8);
        this.mood=mood;
        this.side=side;
    }

    /** Part of the width stays free, so one sees at once who is speaking. */
    private int free(int width) { return side==0 || width<420?0:Math.min(160,width/6); }

    @Override public Insets getInsets() {
        Insets in=super.getInsets();
        int free=free(getWidth());
        return new Insets(in.top,in.left+(side>0?free:0),in.bottom,in.right+(side<0?free:0));
    }

    @Override public int heightFor(int width) {
        return super.heightFor(width-free(width)+free(getWidth()));  // the insets still know the old width
    }

    @Override protected void paintComponent(Graphics g) {
        Graphics2D a=(Graphics2D)g.create();
        a.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
        a.setColor(Ui.tint(mood));
        int free=free(getWidth());
        a.fillRoundRect(side>0?free:0,0,getWidth()-free,getHeight(),ROUND,ROUND);
        a.dispose();
    }
}
