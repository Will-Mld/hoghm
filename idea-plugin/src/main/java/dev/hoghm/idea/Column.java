package dev.hoghm.idea;

import javax.swing.*;
import java.awt.*;

/** Parts one below the other, each as wide as the column and as high as it has to be at this width. Fits into a scroll pane. */
class Column extends JPanel implements ForWidth, Scrollable {
    private final int gap;

    Column(int gap,int top,int side,int bottom) {
        super(null);
        this.gap=gap;
        setOpaque(false);
        setBorder(BorderFactory.createEmptyBorder(top,side,bottom,side));
    }

    Column(int gap) { this(gap,0,0,0); }

    @Override public int heightFor(int width) { return arrange(width,false); }

    private int arrange(int width,boolean place) {
        Insets in=getInsets();
        int inner=Math.max(1,width-in.left-in.right), y=in.top;
        boolean first=true;
        for(Component c:getComponents()) {
            if(!c.isVisible()) continue;
            if(!first) y+=gap;
            first=false;
            int height=Ui.height(c,inner);
            if(place) c.setBounds(in.left,y,inner,height);
            y+=height;
        }
        return y+in.bottom;
    }

    private int width() {
        if(getParent() instanceof JViewport v && v.getExtentSize().width>0) return v.getExtentSize().width;
        return getWidth()>0?getWidth():600;
    }

    @Override public Dimension getPreferredSize() {
        int width=width();
        return new Dimension(width,arrange(width,false));
    }
    @Override public Dimension getMinimumSize() { return new Dimension(0,0); }
    @Override public void doLayout() { arrange(getWidth(),true); }
    @Override public Dimension getPreferredScrollableViewportSize() { return getPreferredSize(); }
    @Override public int getScrollableUnitIncrement(Rectangle r,int orientation,int direction) { return 24; }
    @Override public int getScrollableBlockIncrement(Rectangle r,int orientation,int direction) { return Math.max(24,r.height-24); }
    @Override public boolean getScrollableTracksViewportWidth() { return true; }
    @Override public boolean getScrollableTracksViewportHeight() { return false; }
}
