package dev.hoghm.idea;

import com.intellij.ui.JBColor;
import dev.hoghm.idea.core.*;
import java.awt.*;
import java.awt.event.MouseAdapter;
import java.awt.event.MouseEvent;
import java.util.*;
import java.util.List;
import java.util.function.Consumer;
import javax.swing.*;

/** All workflows that work or wait, at a glance: one card each, with its picture. When none does, the newest ones. A click opens one. */
final class HoghmDashboard extends JPanel {
    private static final int CARD=360, HIGH=180, GAP=10;
    private final Cards cards=new Cards();
    private final JScrollPane scroll=Ui.scroll(cards);
    private final JLabel summary=Ui.hint("");
    private final Map<String,Card> shown=new LinkedHashMap<>();
    private final Consumer<String> open;

    HoghmDashboard(Consumer<String> open) {
        super(new BorderLayout(0,4));
        this.open=open;
        setName("hoghm.dashboard");
        setOpaque(false);
        summary.setName("hoghm.dashboard.summary");
        summary.setBorder(BorderFactory.createEmptyBorder(6,GAP,0,GAP));
        scroll.setName("hoghm.dashboard.scroll");
        scroll.setHorizontalScrollBarPolicy(ScrollPaneConstants.HORIZONTAL_SCROLLBAR_NEVER);
        add(summary,BorderLayout.NORTH);
        add(scroll,BorderLayout.CENTER);
    }

    void update(List<Model.Run> runs,Map<String,Model.View> views) {
        List<Model.Run> all=runs.stream().map(r->Presentation.current(r,views.get(r.runDir()))).toList();
        List<Model.Run> active=all.stream().filter(Dashboard::visible).toList();
        List<Model.Run> shownRuns=active.isEmpty()?all.stream().filter(r->!r.hidden()).limit(3).toList():active;
        Set<String> present=new HashSet<>();
        for(Model.Run r:shownRuns) present.add(r.runDir());
        for(String key:List.copyOf(shown.keySet())) if(!present.contains(key)) cards.remove(shown.remove(key));
        for(Model.Run run:shownRuns) shown.computeIfAbsent(run.runDir(),key->{
            Card card=new Card(key);
            cards.add(card);
            return card;
        }).update(run,views.get(run.runDir()));
        long waiting=active.stream().filter(r->Dashboard.waits(r,views.get(r.runDir()))).count();
        summary.setText(active.isEmpty()?"Nothing works now, and nothing waits for you."+(shownRuns.isEmpty()?"":" The newest ones are below; the list has all of them.")
            :active.size()+(active.size()==1?" workflow":" workflows")+(waiting==0?"":" · "+waiting+" wait"+(waiting==1?"s":"")+" for you")+" · a click opens one");
        cards.revalidate();
        cards.repaint();
    }

    /** As many cards side by side as there is room for. */
    private final class Cards extends JPanel implements Scrollable {
        Cards() {
            super(null);
            setOpaque(false);
        }
        private int columns(int width) { return Math.max(1,(width-GAP)/(CARD+GAP)); }
        private int high() { return Math.max(110,Math.min(HIGH,scroll.getViewport().getHeight()-2*GAP)); }
        @Override public void doLayout() {
            int columns=columns(getWidth()), wide=(getWidth()-GAP*(columns+1))/columns, i=0;
            for(Component c:getComponents()) {
                c.setBounds(GAP+(i%columns)*(wide+GAP),GAP+(i/columns)*(high()+GAP),wide,high());
                i++;
            }
        }
        @Override public Dimension getPreferredSize() {
            int width=Math.max(1,scroll.getViewport().getWidth()), rows=(getComponentCount()+columns(width)-1)/columns(width);
            return new Dimension(width,GAP+rows*(high()+GAP));
        }
        @Override public Dimension getPreferredScrollableViewportSize() { return getPreferredSize(); }
        @Override public int getScrollableUnitIncrement(Rectangle r,int o,int d) { return 32; }
        @Override public int getScrollableBlockIncrement(Rectangle r,int o,int d) { return Math.max(32,r.height-32); }
        @Override public boolean getScrollableTracksViewportWidth() { return true; }
        @Override public boolean getScrollableTracksViewportHeight() { return false; }
    }

    private final class Card extends JPanel {
        private final JLabel title=Ui.title(""), activity=Ui.hint("");
        private final HoghmPicture picture=new HoghmPicture();
        private String mood="rests";

        Card(String path) {
            super(new BorderLayout(0,4));
            setName("hoghm.dashboard.card");
            setOpaque(false);
            setBorder(BorderFactory.createEmptyBorder(8,10,8,10));
            title.setName("hoghm.dashboard.title");
            activity.setName("hoghm.dashboard.activity");
            JButton button=Ui.button("Open","hoghm.dashboard.open","Shows this workflow with its questions and messages");
            button.addActionListener(e->open.accept(path));
            add(new Line(6,80,title,button),BorderLayout.NORTH);
            picture.setCompact(true);
            picture.setOpaque(false);
            JScrollPane graph=Ui.scroll(picture);
            graph.setOpaque(false);
            graph.getViewport().setOpaque(false);
            add(graph,BorderLayout.CENTER);
            add(activity,BorderLayout.SOUTH);
            MouseAdapter click=new MouseAdapter() {
                @Override public void mouseClicked(MouseEvent e) { open.accept(path); }
            };
            addMouseListener(click);
            picture.addMouseListener(click);
            setCursor(Cursor.getPredefinedCursor(Cursor.HAND_CURSOR));
        }

        void update(Model.Run run,Model.View view) {
            title.setText(Objects.toString(run.title(),run.run()));
            title.setIcon(Ui.dot(mood=RunState.mood(run,view)));
            String line=Dashboard.activity(run,view);
            activity.setText(line);
            activity.setToolTipText(line);
            picture.setView(view);
            repaint();
        }

        @Override protected void paintComponent(Graphics g) {
            Graphics2D a=(Graphics2D)g.create();
            a.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
            a.setColor(Ui.tint(""));
            a.fillRoundRect(0,0,getWidth()-1,getHeight()-1,12,12);
            a.setColor("waits".equals(mood) || "bad".equals(mood)?Ui.mood(mood):new JBColor(0xDFE1E5,0x43454A));
            a.drawRoundRect(0,0,getWidth()-1,getHeight()-1,12,12);
            a.dispose();
        }
    }
}
