package dev.hoghm.idea;

import com.intellij.ui.JBColor;
import dev.hoghm.idea.core.*;
import javax.swing.*;
import java.awt.*;
import java.awt.event.*;
import java.awt.geom.*;
import java.util.*;
import java.util.List;
import java.util.function.Consumer;
import java.util.function.Function;

/** The workflow as a picture. Hoghm says where each box and line is; here they are only drawn. */
public final class HoghmPicture extends JPanel implements Scrollable {
    private static final int MARGIN=16;
    private static final long REST=10_000;  // after the user has scrolled, the picture stays there for so long
    private Model.View view;
    private long lastUserScroll;
    private String activeStep="";
    private boolean compact;
    private Function<Model.Step,JPopupMenu> menu=x->null;
    private Consumer<Model.Step> twice=x->{};

    public HoghmPicture() {
        setName("hoghm.picture");
        setOpaque(true);
        setBackground(JBColor.background());
        ToolTipManager.sharedInstance().registerComponent(this);
        addMouseMotionListener(new MouseMotionAdapter() {
            @Override public void mouseMoved(MouseEvent e) {
                setCursor(Cursor.getPredefinedCursor(hit(e.getPoint())==null?Cursor.DEFAULT_CURSOR:Cursor.HAND_CURSOR));
            }
        });
        addMouseListener(new Clicks());
    }

    /** One click opens the menu of a step, two clicks its chat. */
    private final class Clicks extends MouseAdapter {
        private javax.swing.Timer timer;

        @Override public void mouseReleased(MouseEvent e) {
            Model.Step step=hit(e.getPoint());
            if(step==null) return;
            if(timer!=null) timer.stop();
            if(SwingUtilities.isRightMouseButton(e)) open(step,e.getPoint());
            else if(SwingUtilities.isLeftMouseButton(e) && e.getClickCount()>=2) twice.accept(step);
            else if(SwingUtilities.isLeftMouseButton(e)) {
                timer=new javax.swing.Timer(doubleClick(),x->open(step,e.getPoint()));
                timer.setRepeats(false);
                timer.start();
            }
        }
    }

    private static int doubleClick() {
        return Toolkit.getDefaultToolkit().getDesktopProperty("awt.multiClickInterval") instanceof Integer i?Math.min(i,400):400;
    }

    private void open(Model.Step step,Point at) {
        if(!isShowing()) return;
        JPopupMenu m=menu.apply(step);
        if(m!=null && m.getComponentCount()>0) m.show(this,at.x,at.y);
    }

    public void handlers(Function<Model.Step,JPopupMenu> menu,Consumer<Model.Step> twice) {
        this.menu=menu;
        this.twice=twice;
    }

    public void setCompact(boolean value) {
        if(compact==value) return;
        compact=value;
        revalidate();
        repaint();
    }

    public void resetFollow() {
        activeStep="";
        lastUserScroll=0;
    }

    public int heightFor(int available,int scrollbarHeight) {
        if(view==null || available<=0) return 0;
        double factor=Geometry.scale(available,view.width());
        int content=(int)Math.ceil(view.height()*factor)+MARGIN;
        boolean horizontal=Math.ceil(view.width()*factor)+MARGIN>available;
        return content+(horizontal?scrollbarHeight:0);
    }

    public void observeScroll(JScrollPane pane) {
        pane.addMouseWheelListener(e->touched());
        MouseAdapter mouse=new MouseAdapter() {
            @Override public void mousePressed(MouseEvent e) { touched(); }
            @Override public void mouseReleased(MouseEvent e) { touched(); }
        };
        for(JScrollBar bar:List.of(pane.getHorizontalScrollBar(),pane.getVerticalScrollBar())) {
            bar.addMouseListener(mouse);
            bar.addAdjustmentListener(e->{if(e.getValueIsAdjusting()) touched();});
        }
        pane.getViewport().addComponentListener(new ComponentAdapter() {
            @Override public void componentResized(ComponentEvent e) {
                revalidate();
                follow();
            }
        });
    }

    private void touched() { lastUserScroll=System.currentTimeMillis(); }

    private void follow() {
        String step=activeStep;
        if(step.isEmpty() || System.currentTimeMillis()-lastUserScroll<REST) return;
        SwingUtilities.invokeLater(()->{
            Rectangle box=boxOf(step);
            if(box!=null) scrollRectToVisible(new Rectangle(box.x-MARGIN,box.y-MARGIN,box.width+2*MARGIN,box.height+2*MARGIN));
        });
    }

    public void setView(Model.View value) {
        if(view==value) return;
        view=value;
        revalidate();
        repaint();
        String now=value==null?"":first(value,"OPEN","ASKING","FAILED").or(()->first(value,"RUNNING")).map(Model.Step::step).orElse("");
        if(Objects.equals(activeStep,now)) return;
        activeStep=now;
        follow();
    }

    private static Optional<Model.Step> first(Model.View view,String... states) {
        return view.steps().stream().filter(s->List.of(states).contains(Objects.toString(s.state(),""))).findFirst();
    }

    private double scale() {
        if(view==null) return 1;
        if(compact && getParent() instanceof JViewport v)
            return Geometry.compactScale(Math.max(1,v.getExtentSize().width-MARGIN),Math.max(1,v.getExtentSize().height-MARGIN),view.width(),view.height());
        return Geometry.scale(getParent() instanceof JViewport v?v.getExtentSize().width:getWidth(),view.width());
    }

    /** What a program that uses the panel from outside sees as the rows of the picture. */
    List<Model.Step> steps() { return view==null?List.of():view.steps(); }

    public Rectangle boxOf(String name) {
        Model.Step step=TurnRules.step(view,name);
        return step==null?null:Geometry.box(step,scale()).getBounds();
    }

    private Model.Step hit(Point p) {
        if(view==null) return null;
        return view.steps().stream().filter(s->boxOf(s.step()).contains(p)).findFirst().orElse(null);
    }

    @Override public String getToolTipText(MouseEvent e) {
        Model.Step s=hit(e.getPoint());
        if(s==null) return null;
        Set<String> lines=new LinkedHashSet<>();
        say(lines,"",s.title());
        say(lines,"",join(Presentation.you(s.by()),Presentation.you(s.word())));
        say(lines,"",s.progress());
        say(lines,"",s.error());
        say(lines,"only if ",s.onlyIf());
        say(lines,"ended with ",s.outcome());
        if("again".equals(s.sessionNow())) lines.add("goes on in its session");
        if("copy".equals(s.sessionNow())) lines.add("goes on in a copy of its chat");
        if("new".equals(s.sessionNow())) lines.add("fresh session");
        say(lines,"skills: ",String.join(", ",s.skills()));
        say(lines,"instructions: ",String.join(", ",s.instructions()));
        say(lines,"tools: ",s.tools()==null?"":String.join(", ",s.tools()));
        if("loop".equals(s.kind()) && s.wentBack()!=null && s.atMost()!=null) lines.add("went back "+s.wentBack()+" of at most "+s.atMost()+" times");
        for(var label:view.labels()) if(Objects.equals(label.step(),s.step())) say(lines,"",label.text());
        if(s.air()!=null) lines.add("double click: its chat in Air");
        return "<html>"+String.join("<br>",lines)+"</html>";
    }

    private static void say(Set<String> lines,String before,String text) {
        if(text!=null && !text.isBlank()) lines.add(Markdown.escape(before+text));
    }

    private static String join(String a,String b) { return a==null || a.isBlank()?b:b==null || b.isBlank()?a:a+" · "+b; }

    @Override public Dimension getPreferredSize() {
        if(view==null) return new Dimension(0,0);
        return new Dimension((int)Math.ceil(view.width()*scale())+MARGIN,(int)Math.ceil(view.height()*scale())+MARGIN);
    }

    @Override protected void paintComponent(Graphics g) {
        super.paintComponent(g);
        if(view==null) return;
        Graphics2D a=(Graphics2D)g.create();
        a.setRenderingHint(RenderingHints.KEY_ANTIALIASING,RenderingHints.VALUE_ANTIALIAS_ON);
        a.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING,RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
        double scale=scale();
        if(view.lines()==null) view.edges().forEach(x->edge(a,x,scale));
        else view.lines().forEach(x->line(a,x,scale));
        if(!compact || scale>=0.7) labels(a,scale);
        for(Model.Step s:view.steps()) box(a,s,boxOf(s.step()));
        a.dispose();
    }

    private static Color lineColor() { return new JBColor(0x9AA0AE,0x7A7F8A); }

    /** For runs from before the time when Hoghm said where the lines are. */
    private void edge(Graphics2D a,Model.Edge edge,double scale) {
        Model.Step from=TurnRules.step(view,edge.from()), to=TurnRules.step(view,edge.to());
        if(from==null || to==null) return;
        a.setColor(lineColor());
        a.setStroke(new BasicStroke(1.5f));
        CubicCurve2D curve=Geometry.edge(from,to,scale);
        a.draw(curve);
        arrow(a,curve.getX2(),curve.getY2(),-8,-4,-8,4);
    }

    private static void line(Graphics2D a,Model.Line line,double scale) {
        if(line.points().size()<2) return;
        a.setColor(line.back()?Ui.mood("waits"):lineColor());
        a.setStroke(line.back()?new BasicStroke(1.5f,BasicStroke.CAP_BUTT,BasicStroke.JOIN_ROUND,10,new float[]{6,4},0):new BasicStroke(1.5f));
        a.draw(Geometry.line(line,scale));
        Model.Point tip=line.points().getLast();
        double side=4*scale, length=8*scale;
        if(line.back()) arrow(a,tip.x()*scale,tip.y()*scale,-side,length,side,length);
        else arrow(a,tip.x()*scale,tip.y()*scale,-length,-side,-length,side);
    }

    private static void arrow(Graphics2D a,double x,double y,double dx1,double dy1,double dx2,double dy2) {
        Path2D arrow=new Path2D.Double();
        arrow.moveTo(x,y);
        arrow.lineTo(x+dx1,y+dy1);
        arrow.lineTo(x+dx2,y+dy2);
        arrow.closePath();
        a.fill(arrow);
    }

    private void labels(Graphics2D a,double scale) {
        a.setColor(Ui.mood("waits"));
        a.setFont(getFont().deriveFont(Math.max(1f,10f*(float)scale)));
        FontMetrics m=a.getFontMetrics();
        for(var label:view.labels()) {
            if(label.text()==null) continue;
            float x=(float)(label.x()*scale)-(label.end()?m.stringWidth(label.text()):0);
            a.drawString(label.text(),x,(float)(label.y()*scale));
        }
    }

    private void box(Graphics2D a,Model.Step s,Rectangle r) {
        String state=s.bad()?"FAILED":Objects.toString(s.state(),"");
        boolean skipped=state.equals("SKIPPED"), works=Set.of("agent","deterministic-check").contains(Objects.toString(s.kind(),""));
        int round=works?8:18;
        a.setStroke(new BasicStroke(Set.of("RUNNING","OPEN","ASKING").contains(state)?2f:1f));
        a.setColor(fill(state));
        if(!skipped) a.fillRoundRect(r.x,r.y,r.width,r.height,round,round);
        a.setColor(border(state));
        a.drawRoundRect(r.x,r.y,r.width,r.height,round,round);
        Shape clip=a.getClip();
        a.clip(r);
        a.setFont(getFont().deriveFont(Math.min(12f,getFont().getSize2D())));
        a.setColor(skipped?Ui.grey():JBColor.foreground());
        a.drawString(ellipsize(Objects.toString(s.title(),""),a.getFontMetrics(),r.width-14),r.x+8,r.y+17);
        a.setFont(a.getFont().deriveFont(Math.min(11f,a.getFont().getSize2D())));
        a.setColor(Ui.grey());
        a.drawString(ellipsize(Objects.toString(join(Presentation.you(s.word()),Presentation.you(s.by())),""),a.getFontMetrics(),r.width-14),r.x+8,r.y+33);
        a.setClip(clip);
    }

    private static Color fill(String state) {
        return switch(state) {
            case "DONE" -> new JBColor(0xE9F7EC,0x2B3D30);
            case "FAILED" -> new JBColor(0xFFEBEC,0x4A2D2E);
            case "OPEN", "ASKING" -> new JBColor(0xFFF3DB,0x473A22);
            case "RUNNING" -> new JBColor(0xE7EFFF,0x283652);
            default -> new JBColor(0xF5F6F8,0x2F3136);
        };
    }

    private static Color border(String state) {
        return switch(state) {
            case "DONE" -> new JBColor(0x9BD1A6,0x4A7A55);
            case "FAILED" -> Ui.mood("bad");
            case "OPEN", "ASKING" -> Ui.mood("waits");
            case "RUNNING" -> Ui.mood("works");
            default -> new JBColor(0xC9CCD6,0x4E5157);
        };
    }

    static String ellipsize(String text,FontMetrics metrics,int width) {
        if(metrics.stringWidth(text)<=width) return text;
        while(!text.isEmpty() && metrics.stringWidth(text+"…")>width) text=text.substring(0,text.length()-1);
        return text.isEmpty()?"":text+"…";
    }

    @Override public Dimension getPreferredScrollableViewportSize() { return getPreferredSize(); }
    @Override public int getScrollableUnitIncrement(Rectangle r,int o,int d) { return 24; }
    @Override public int getScrollableBlockIncrement(Rectangle r,int o,int d) { return Math.max(24,r.width-24); }
    @Override public boolean getScrollableTracksViewportWidth() { return getParent() instanceof JViewport v && v.getWidth()>getPreferredSize().width; }
    @Override public boolean getScrollableTracksViewportHeight() { return getParent() instanceof JViewport v && v.getHeight()>getPreferredSize().height; }
}
