package dev.hoghm.idea;

import dev.hoghm.idea.core.Model;
import dev.hoghm.idea.core.Parser;
import javax.imageio.ImageIO;
import javax.swing.SwingUtilities;
import javax.swing.JViewport;
import java.awt.event.MouseEvent;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.nio.file.Path;

/** Paints both formats without starting IDEA. */
public final class PictureChecks {
    private static void inside(Component c,Container in,String what) {
        if(c.getX()<0 || c.getY()<0 || c.getX()+c.getWidth()>in.getWidth() || c.getY()+c.getHeight()>in.getHeight()) throw new AssertionError(what+" cut off: "+c.getBounds()+" in "+in.getSize());
    }
    private static javax.swing.JButton button(String title,int width) {
        javax.swing.JButton b=new javax.swing.JButton(title);
        b.setPreferredSize(new Dimension(width,28));
        return b;
    }
    /** Every button must lie inside its row, however narrow it is: what has no room goes into the next row. */
    private static void flowRows() {
        for(int width:new int[]{600,365,220,160}) {
            Flow row=new Flow(6);
            for(String title:new String[]{"Accept as it is","Allow more rounds","End for good"}) row.add(button(title,130));
            row.setSize(width,row.heightFor(width));
            row.doLayout();
            for(Component b:row.getComponents()) inside(b,row,"Button at width "+width);
            int rows=(int)java.util.Arrays.stream(row.getComponents()).mapToInt(Component::getY).distinct().count(), expected=width>=402?1:width>=266?2:3;
            if(rows!=expected) throw new AssertionError(rows+" rows of buttons at width "+width+", expected "+expected);
        }
    }
    /** With room, what an answer does stands beside its button, else under it; with little height only the buttons are left. */
    private static void answers() {
        for(int width:new int[]{700,330,180}) for(boolean tight:new boolean[]{false,true}) {
            Answers a=new Answers();
            a.add(button("Yes, go on",110),"The run goes on with “Fix it”.");
            a.add(button("Do it again",110),"“Build the game” works again with your words.");
            a.add(button("End for good",110),"The run ends; the results stay.");
            a.tight(tight);
            a.setSize(width,a.heightFor(width));
            a.doLayout();
            Component[] parts=a.getComponents();
            for(Component c:parts) if(c.isVisible()) inside(c,a,"Answer at width "+width);
            for(int i=0;i<parts.length;i+=2) {
                Component b=parts[i], then=parts[i+1];
                if(tight==then.isVisible()) throw new AssertionError("What an answer does must be shown exactly when there is room, width "+width);
                if(tight) continue;
                boolean beside=then.getX()>=b.getX()+b.getWidth();
                if(beside!=(width>=330)) throw new AssertionError("At width "+width+" the effect stands "+(beside?"beside":"under")+" its button");
                if(!beside && then.getY()<b.getY()+b.getHeight()) throw new AssertionError("Effect over its button at width "+width);
            }
            if(tight && a.getHeight()>3*28+2*4+4) throw new AssertionError("Tight answers take too much height: "+a.getHeight());
        }
    }
    /** The buttons of a run stand beside its title; when the title would get too narrow, they go below. */
    private static void line() {
        for(int width:new int[]{900,300}) {
            javax.swing.JLabel title=new javax.swing.JLabel("A game: the island");
            Flow side=new Flow(6,button("Pause",80),button("Stop for now",110),button("Open Main chat",130));
            Line l=new Line(8,170,title,side);
            l.setSize(width,l.heightFor(width));
            l.doLayout();
            inside(title,l,"Title at "+width);
            inside(side,l,"Buttons at "+width);
            boolean below=side.getY()>=title.getY()+title.getHeight();
            if(below!=(width<500)) throw new AssertionError("At width "+width+" the buttons stand "+(below?"below":"beside")+" the title");
        }
    }
    public static void main(String[] args) throws Exception {
        Path root=Path.of(System.getProperty("hoghm.plugin"));
        Model.View loops=Parser.view(root.resolve("samples/view-loops.json"));
        Model.View old=Parser.view(root.resolve("samples/view-gate.json"));
        SwingUtilities.invokeAndWait(()->{
            try {
                BufferedImage image=paint(loops); ImageIO.write(image,"png",root.resolve("build/picture-loops.png").toFile());
                ImageIO.write(paint(old),"png",root.resolve("build/picture-old.png").toFile());
                Model.Line back=loops.lines().stream().filter(Model.Line::back).findFirst().orElseThrow();
                int y=(int)back.points().get(1).y(), left=(int)back.points().get(2).x()+20, right=(int)back.points().get(1).x()-20;
                int background=image.getRGB(left,y-8), changes=0; boolean previous=false;
                for(int x=left;x<right;x++) {boolean ink=image.getRGB(x,y)!=background; if(ink!=previous) changes++; previous=ink;}
                if(changes<10) throw new AssertionError("Expected dashed back line, transitions="+changes);
                flowRows();answers();line();
                HoghmPicture compact=new HoghmPicture(); compact.setFont(new Font(Font.SANS_SERIF,Font.PLAIN,12));
                compact.setCompact(true); compact.setView(loops);
                JViewport viewport=new JViewport(); viewport.setSize(600,100); viewport.setView(compact);
                for(String[] expected:new String[][]{{"hoghm-loop-tests","back until tests is PASS, at most 3 times"},{"hoghm-loop-check","back until check is PASS, at most 3 times"}}) {
                    Rectangle box=compact.boxOf(expected[0]);
                    String tooltip=compact.getToolTipText(new MouseEvent(compact,MouseEvent.MOUSE_MOVED,0,0,box.x+box.width/2,box.y+box.height/2,0,false));
                    if(tooltip==null || !tooltip.contains(expected[1])) throw new AssertionError("Missing loop label: "+tooltip);
                }
                for(String[] expected:new String[][]{{"praise","only if judge is clean","only if judge is mistakes"},{"choose","only if judge is mistakes","only if judge is clean"},{"hoghm-loop-tests","back until tests is PASS","back until check is PASS"},{"hoghm-loop-check","back until check is PASS","back until tests is PASS"}}) {
                    Rectangle box=compact.boxOf(expected[0]);
                    String tooltip=compact.getToolTipText(new MouseEvent(compact,MouseEvent.MOUSE_MOVED,0,0,box.x+box.width/2,box.y+box.height/2,0,false));
                    if(tooltip==null || !tooltip.contains(expected[1]) || tooltip.contains(expected[2])) throw new AssertionError("Wrong labels: "+tooltip);
                }
                String synthetic="""
                    {"width":400,"height":200,"steps":[{"step":"a","title":"A","x":10,"y":20,"w":100,"h":50,"onlyIf":"ready"},{"step":"b","title":"B","x":200,"y":20,"w":100,"h":50}],"labels":[{"step":"a","x":999,"y":999,"text":"far label"},{"step":"a","x":0,"y":0,"text":"only if ready"},{"step":"b","x":20,"y":15,"text":"other label"},{"x":20,"y":15,"text":"unowned label"}]}
                    """;
                HoghmPicture arbitrary=new HoghmPicture(); arbitrary.setSize(416,216); arbitrary.setView(Parser.view(synthetic));
                String a=tooltip(arbitrary,"a"), b=tooltip(arbitrary,"b");
                if(!a.contains("far label") || a.contains("other label") || b.contains("far label") || !b.contains("other label") || a.contains("unowned label") || b.contains("unowned label")) throw new AssertionError("Label ownership: "+a+" / "+b);
                if(a.indexOf("only if ready")!=a.lastIndexOf("only if ready")) throw new AssertionError("Duplicate tooltip line: "+a);
                Rectangle praise=compact.boxOf("praise");
                String tooltip=compact.getToolTipText(new MouseEvent(compact,MouseEvent.MOUSE_MOVED,0,0,praise.x+praise.width/2,praise.y+praise.height/2,0,false));
                if(tooltip.contains("back until")) throw new AssertionError("Unrelated loop label: "+tooltip);
                System.out.println("PASS loop and old pictures; dashed back line and compact tooltips");
            } catch(Exception e) {throw new RuntimeException(e);}
        });
    }
    private static String tooltip(HoghmPicture picture,String step) {
        Rectangle box=picture.boxOf(step);
        return picture.getToolTipText(new MouseEvent(picture,MouseEvent.MOUSE_MOVED,0,0,box.x+box.width/2,box.y+box.height/2,0,false));
    }
    private static BufferedImage paint(Model.View view) {
        HoghmPicture picture=new HoghmPicture(); picture.setFont(new Font(Font.SANS_SERIF,Font.PLAIN,12));
        picture.setSize((int)view.width()+16,(int)view.height()+16); picture.setView(view);
        BufferedImage image=new BufferedImage(picture.getWidth(),picture.getHeight(),BufferedImage.TYPE_INT_ARGB);
        Graphics2D g=image.createGraphics(); picture.paint(g); g.dispose(); return image;
    }
}
