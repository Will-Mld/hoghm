package dev.hoghm.idea;

import javax.swing.*;
import java.awt.*;

/** A part that takes the free width, and one to its right. When the first would get less than it needs at least, the second goes below it. */
final class Line extends JPanel implements ForWidth {
    private final JComponent main, side;
    private final int gap, least;

    Line(int gap,int least,JComponent main,JComponent side) {
        super(null);
        this.gap=gap;
        this.least=least;
        this.main=main;
        this.side=side;
        setOpaque(false);
        add(main);
        add(side);
    }

    private int sideWidth() {
        if(!side.isVisible()) return 0;
        return side instanceof Flow f?f.natural():side.getPreferredSize().width;
    }

    private boolean below(int width) { return sideWidth()>0 && width-sideWidth()-gap<least; }

    @Override public int heightFor(int width) { return arrange(width,false); }

    private int arrange(int width,boolean place) {
        Insets in=getInsets();
        int room=Math.max(1,width-in.left-in.right), wide=sideWidth();
        boolean below=below(room);
        int mainWidth=below || wide==0?room:room-wide-gap, sideWidth=below?room:wide;
        int mainHeight=main.isVisible()?Ui.height(main,mainWidth):0, sideHeight=wide==0?0:Ui.height(side,sideWidth);
        int row=Math.max(mainHeight,sideHeight);
        if(place) {
            main.setBounds(in.left,in.top+(below || mainHeight>2*sideHeight?0:(row-mainHeight)/2),mainWidth,mainHeight);
            if(below) side.setBounds(in.left,in.top+mainHeight+4,sideWidth,sideHeight);
            else side.setBounds(in.left+room-wide,in.top+(mainHeight>2*sideHeight?0:(row-sideHeight)/2),wide,sideHeight);
        }
        return in.top+in.bottom+(below?mainHeight+4+sideHeight:row);
    }

    @Override public void doLayout() { arrange(getWidth(),true); }
    @Override public Dimension getPreferredSize() {
        int natural=main.getPreferredSize().width+gap+sideWidth();
        return new Dimension(natural,heightFor(getWidth()>0?getWidth():natural));
    }
    @Override public Dimension getMinimumSize() { return new Dimension(0,0); }
}
