package dev.hoghm.idea;

import javax.swing.*;
import java.awt.*;
import java.util.ArrayList;
import java.util.List;

/** Parts from left to right. What has no room goes into the next row instead of being cut off. */
final class Flow extends JPanel implements ForWidth {
    private final int gap;

    Flow(int gap,Component... parts) {
        super(null);
        this.gap=gap;
        setOpaque(false);
        for(Component c:parts) add(c);
    }

    /** The width that one row needs. */
    int natural() {
        int sum=0;
        for(Component c:getComponents()) if(c.isVisible()) sum+=c.getPreferredSize().width+(sum>0?gap:0);
        return sum+getInsets().left+getInsets().right;
    }

    @Override public int heightFor(int width) { return arrange(width,false); }

    private int arrange(int width,boolean place) {
        Insets in=getInsets();
        return in.top+arrange(getComponents(),gap,in.left,in.top,width-in.left-in.right,place)+in.bottom;
    }

    /** Puts the visible ones of these parts into rows, and returns the height of all rows. place: false only measures. */
    static int arrange(Component[] parts,int gap,int left,int top,int width,boolean place) {
        int room=Math.max(1,width), used=0, y=top;
        List<Component> row=new ArrayList<>();
        for(Component c:parts) {
            if(!c.isVisible()) continue;
            int wide=Math.min(room,c.getPreferredSize().width);
            if(!row.isEmpty() && used+gap+wide>room) {
                y+=row(row,gap,left,y,room,place)+gap/2+2;
                row.clear();
                used=0;
            }
            used+=wide+(row.isEmpty()?0:gap);
            row.add(c);
        }
        if(!row.isEmpty()) y+=row(row,gap,left,y,room,place);
        return y-top;
    }

    private static int row(List<Component> row,int gap,int left,int y,int room,boolean place) {
        int high=row.stream().mapToInt(c->c.getPreferredSize().height).max().orElse(0), x=left;
        if(!place) return high;
        for(Component c:row) {
            Dimension size=c.getPreferredSize();
            int wide=Math.min(room,size.width);
            c.setBounds(x,y+(high-size.height)/2,wide,size.height);
            x+=wide+gap;
        }
        return high;
    }

    @Override public void doLayout() { arrange(getWidth(),true); }
    @Override public Dimension getPreferredSize() {
        int width=getWidth()>0?getWidth():natural();
        return new Dimension(natural(),heightFor(width));
    }
    @Override public Dimension getMinimumSize() { return new Dimension(0,0); }
}
