package dev.hoghm.idea;

import java.awt.Component;
import java.awt.Dimension;
import java.util.ArrayList;
import java.util.List;
import javax.swing.JButton;
import javax.swing.JPanel;

/** The possible answers. With room they stand below each other, and beside each one what it does; else only the buttons, side by side. */
final class Answers extends JPanel implements ForWidth {
    private record Row(JButton button,HoghmLabelArea then) {}
    private static final int GAP=10, STEP=3, LEAST=170;
    private final List<Row> rows=new ArrayList<>();
    private boolean tight;

    Answers() {
        super(null);
        setOpaque(false);
    }

    void clear() {
        rows.clear();
        removeAll();
    }

    void add(JButton button,String then) {
        Row row=new Row(button,HoghmLabelArea.colored(then==null?"":then,"grey"));
        rows.add(row);
        add(row.button());
        add(row.then());
    }

    /** True: there is room only for the buttons, so what they do must be said somewhere else. */
    void tight(boolean value) { tight=value; }

    @Override public int heightFor(int width) { return heightFor(width,tight); }

    int heightFor(int width,boolean tight) {
        if(tight) return Flow.arrange(buttons(),6,0,0,width,false);
        return below(width,false);
    }

    private Component[] buttons() { return rows.stream().map(Row::button).toArray(Component[]::new); }

    private int below(int width,boolean place) {
        int wide=rows.stream().filter(r->r.button().isVisible()).mapToInt(r->r.button().getPreferredSize().width).max().orElse(0), y=0;
        wide=Math.min(wide,width);
        boolean beside=width-wide-GAP>=LEAST;
        for(Row r:rows) {
            if(!r.button().isVisible()) continue;
            if(y>0) y+=STEP;
            int high=r.button().getPreferredSize().height, room=beside?width-wide-GAP:width-4;
            int text=r.then().getText().isBlank()?0:r.then().heightFor(room);
            if(place) {
                r.button().setBounds(0,y,wide,high);
                r.then().setBounds(beside?wide+GAP:4,beside?y+Math.max(0,(high-text)/2):y+high,room,text);
            }
            y+=beside?Math.max(high,text):high+text;
        }
        return y;
    }

    @Override public void doLayout() {
        for(Row r:rows) r.then().setVisible(!tight && r.button().isVisible() && !r.then().getText().isBlank());
        if(tight) Flow.arrange(buttons(),6,0,0,getWidth(),true);
        else below(getWidth(),true);
    }
    @Override public Dimension getPreferredSize() { return new Dimension(400,heightFor(getWidth()>0?getWidth():400)); }
}
