package dev.hoghm.idea;

import com.google.gson.*;
import com.intellij.ui.components.ActionLink;
import dev.hoghm.idea.core.Model;
import java.awt.*;
import java.awt.event.*;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.*;
import java.util.List;
import javax.imageio.ImageIO;
import javax.swing.*;
import javax.swing.table.TableModel;
import javax.swing.text.JTextComponent;

/** The parts of a panel or a dialog as a person sees them, and what a person can do with them: press, type, choose. Swing thread only. Nothing here reads files or runs code. */
final class OutsideParts {
    private OutsideParts() {}
    /** ref: the name, or name#2 for the second part with the same name; a part without a name has ?kind#N. menu: it is in a popup menu. */
    record Part(String ref,Component c,String kind,boolean menu) {}

    // ---- what is there
    /** All parts below root, in the order of the tree, then those of the popup menus. showing: the root can be seen (false in a test without a screen: then it counts as seen). */
    static List<Part> walk(Component root,List<JPopupMenu> popups) {
        List<Part> out=new ArrayList<>();
        Map<String,Integer> seen=new HashMap<>();
        add(out,seen,root,root,false);
        for(JPopupMenu m:popups) add(out,seen,m,m,true);
        return out;
    }

    private static void add(List<Part> out,Map<String,Integer> seen,Component c,Component root,boolean menu) {
        String kind=kind(c);
        if(kind!=null) {
            String base=c.getName()!=null?c.getName():"?"+kind;
            int n=seen.merge(base,1,Integer::sum);
            out.add(new Part(n==1 && c.getName()!=null?base:base+"#"+n,c,kind,menu));
        }
        if(c instanceof JList || c instanceof JTable || c instanceof JComboBox || c instanceof JScrollBar || c instanceof CellRendererPane || c instanceof JPopupMenu && c!=root) return;
        if(c instanceof Container p) for(Component child:p.getComponents()) add(out,seen,child,root,menu);
    }

    /** null: not a part of its own (a plain container without a name). */
    static String kind(Component c) {
        if(c instanceof JMenuItem) return "menu-item";
        if(c instanceof HoghmTab) return "tab";
        if(c instanceof ActionLink) return "link";
        if(c instanceof JCheckBox || c instanceof JRadioButton) return "check";
        if(c instanceof AbstractButton) return "button";
        if(c instanceof JList || c instanceof JComboBox) return "list";
        if(c instanceof JTable) return "table";
        if(c instanceof JTextComponent t) return t.isEditable()?"field":"text";
        if(c instanceof HoghmPicture) return "picture";
        if(c instanceof JLabel l) return l.getText()==null || l.getText().isBlank()?null:"label";
        return c.getName()!=null?"other":null;
    }

    /** A person can see it, or bring it into sight with a scroll bar. */
    static boolean shown(Component c,Component root,boolean showing) {
        if(!showing || c.getWidth()<=0 || c.getHeight()<=0) return false;
        Rectangle r=new Rectangle(0,0,c.getWidth(),c.getHeight());
        for(Component x=c;x!=null;x=x.getParent()) {
            if(!x.isVisible()) return false;
            if(x==root) return true;
            Container p=x.getParent();
            if(p==null) return false;
            if(p instanceof JViewport) r=new Rectangle(0,0,p.getWidth(),p.getHeight());
            else {
                r.translate(x.getX(),x.getY());
                r=r.intersection(new Rectangle(0,0,p.getWidth(),p.getHeight()));
            }
            if(r.isEmpty()) return false;
        }
        return false;
    }

    static JsonArray json(List<Part> parts,Component root,boolean showing) {
        JsonArray out=new JsonArray();
        for(Part p:parts) out.add(json(p,root,showing));
        return out;
    }

    static JsonObject json(Part p,Component root,boolean showing) {
        Component c=p.c();
        JsonObject o=new JsonObject();
        o.addProperty("ref",p.ref());
        o.addProperty("name",c.getName());
        o.addProperty("kind",p.kind());
        o.addProperty("text",text(c));
        o.addProperty("tip",c instanceof JComponent j?j.getToolTipText():null);
        o.addProperty("enabled",c.isEnabled());
        boolean seen=p.menu()?c.isVisible() && c.getParent()!=null && c.getParent().isShowing():shown(c,root,showing);
        o.addProperty("shown",seen);
        if(c instanceof AbstractButton b) o.addProperty("selected",b.isSelected());
        if(c instanceof JComponent j && j.getClientProperty(Fold.OPEN) instanceof Boolean open) o.addProperty("open",open);
        if(p.menu()) o.addProperty("menu",true);
        Rectangle r=place(c,root);
        o.addProperty("x",r.x); o.addProperty("y",r.y); o.addProperty("w",r.width); o.addProperty("h",r.height);
        List<String> rows=rows(c);
        if(rows!=null) {
            JsonArray a=new JsonArray();
            rows.forEach(a::add);
            o.add("rows",a);
            int chosen=chosen(c);
            if(chosen>=0) o.addProperty("chosen",chosen);
            if(c instanceof HoghmPicture picture) {
                JsonArray steps=new JsonArray();
                for(Model.Step s:picture.steps()) steps.add(s.step());
                o.add("steps",steps);
            }
        }
        return o;
    }

    /** Where it is, from the top left corner of the root. */
    static Rectangle place(Component c,Component root) {
        if(c.isShowing() && root.isShowing()) {
            Point a=c.getLocationOnScreen(), b=root.getLocationOnScreen();
            return new Rectangle(a.x-b.x,a.y-b.y,c.getWidth(),c.getHeight());
        }
        return c.getParent()==null?new Rectangle(0,0,c.getWidth(),c.getHeight()):SwingUtilities.convertRectangle(c.getParent(),c.getBounds(),root);
    }

    /** The words a person reads on it; for a container all the words inside it. */
    static String text(Component c) {
        if(c instanceof MarkdownPane m) return m.source();
        if(c instanceof JTextComponent t) return t.getText();
        if(c instanceof AbstractButton b) return b.getText();
        if(c instanceof JLabel l) return l.getText();
        if(c instanceof JComboBox<?> box) return Objects.toString(box.getSelectedItem(),null);
        if(c instanceof JList || c instanceof JTable || c instanceof HoghmPicture) return null;
        if(c instanceof Container p) {
            StringBuilder b=new StringBuilder();
            words(p,b);
            String s=b.toString().strip();
            return s.length()>4000?s.substring(0,4000)+"…":s;
        }
        return null;
    }

    private static void words(Container p,StringBuilder b) {
        for(Component c:p.getComponents()) {
            if(!c.isVisible() || b.length()>4000) continue;
            if(c instanceof JTextComponent || c instanceof AbstractButton || c instanceof JLabel) {
                String own=text(c);
                if(own!=null && !own.isBlank()) b.append(own.strip()).append('\n');
            }
            else if(c instanceof Container inner && !(c instanceof JList || c instanceof JTable || c instanceof JComboBox)) words(inner,b);
        }
    }

    /** The rows of a list, a table, a combo box, or the steps of the picture: what a person reads in them. null: it has none. */
    static List<String> rows(Component c) {
        List<String> out=new ArrayList<>();
        if(c instanceof JList<?> list) {
            ListModel<?> m=list.getModel();
            for(int i=0;i<m.getSize();i++) out.add(cell(list,i));
        }
        else if(c instanceof JTable t) {
            TableModel m=t.getModel();
            for(int r=0;r<m.getRowCount();r++) {
                List<String> cells=new ArrayList<>();
                for(int k=0;k<m.getColumnCount();k++) {
                    Object v=m.getValueAt(r,k);
                    cells.add(v instanceof Boolean x?(x?"[x]":"[ ]"):Objects.toString(v,""));
                }
                out.add(String.join(" | ",cells));
            }
        }
        else if(c instanceof JComboBox<?> box) for(int i=0;i<box.getItemCount();i++) out.add(Objects.toString(box.getItemAt(i),""));
        else if(c instanceof HoghmPicture p) for(Model.Step s:p.steps()) out.add(Objects.toString(s.title(),s.step()));
        else return null;
        return out;
    }

    @SuppressWarnings({"unchecked","rawtypes"})
    private static String cell(JList list,int i) {
        Object value=list.getModel().getElementAt(i);
        Component r=list.getCellRenderer().getListCellRendererComponent(list,value,i,false,false);
        String s=r instanceof Container p?String.join(" · ",texts(p,new ArrayList<>())):Objects.toString(value,"");
        return s.isEmpty()?Objects.toString(value,""):s;
    }

    private static List<String> texts(Container p,List<String> out) {
        String own=p instanceof JLabel l?l.getText():p instanceof JTextComponent t?t.getText():null;
        if(own!=null && !own.isBlank()) out.add(own.strip());
        for(Component c:p.getComponents()) if(c instanceof Container x && c.isVisible()) texts(x,out);
        return out;
    }

    static int chosen(Component c) {
        if(c instanceof JList<?> l) return l.getSelectedIndex();
        if(c instanceof JTable t) return t.getSelectedRow();
        if(c instanceof JComboBox<?> b) return b.getSelectedIndex();
        return -1;
    }

    /** The row whose text is equal; else the step with this name; else the only one that contains it. */
    static int row(Component c,String wanted) throws OutsideServer.Refused {
        List<String> rows=rows(c);
        if(rows==null) throw new OutsideServer.Refused(400,"It has no rows.");
        for(int i=0;i<rows.size();i++) if(rows.get(i).equals(wanted)) return i;
        if(c instanceof HoghmPicture p) for(int i=0;i<p.steps().size();i++) if(Objects.equals(p.steps().get(i).step(),wanted)) return i;
        int found=-1;
        for(int i=0;i<rows.size();i++) if(rows.get(i).contains(wanted)) {
            if(found>=0) throw new OutsideServer.Refused(409,"More than one row contains “"+wanted+"”.");
            found=i;
        }
        if(found<0) throw new OutsideServer.Refused(404,"No row “"+wanted+"”.");
        return found;
    }

    static Part find(List<Part> parts,String ref) throws OutsideServer.Refused {
        if(ref==null || ref.isBlank()) throw new OutsideServer.Refused(400,"Which part? Give its name.");
        for(Part p:parts) if(p.ref().equals(ref)) return p;
        throw new OutsideServer.Refused(404,"No part “"+ref+"”.");
    }

    /** The part is there for a person: shown and on. */
    private static void usable(Part p,Component root,boolean showing) throws OutsideServer.Refused {
        boolean seen=p.menu()?p.c().isVisible() && p.c().getParent()!=null && p.c().getParent().isShowing():shown(p.c(),root,showing);
        if(!seen) throw new OutsideServer.Refused(409,"“"+p.ref()+"” is not shown.");
        if(!p.c().isEnabled()) throw new OutsideServer.Refused(409,"“"+p.ref()+"” is not enabled.");
    }

    // ---- what a person does; each returns what is done a moment later, so that the answer never waits for a window that it opens
    /** row: a row of a list or table, or a step of the picture. clicks: 0 = as usual (picture 1, else 2). column: a cell of a table (a tick there is switched). */
    static Runnable press(Part p,Component root,boolean showing,String row,int clicks,boolean right,Integer column) throws OutsideServer.Refused {
        usable(p,root,showing);
        Component c=p.c();
        if(row!=null) {
            int i=row(c,row);
            if(c instanceof JTable t) {
                int m=t.convertRowIndexToModel(i), k=column==null?-1:t.convertColumnIndexToModel(column);
                if(column!=null && (column<0 || column>=t.getColumnCount())) throw new OutsideServer.Refused(404,"The table has no column "+column+".");
                if(column!=null && !(t.getModel().isCellEditable(m,k) && t.getModel().getValueAt(m,k) instanceof Boolean))  // a person's click would change nothing
                    throw new OutsideServer.Refused(409,"The tick in row “"+row+"” can't be changed now.");
                return ()->{
                    t.setRowSelectionInterval(i,i);
                    if(k>=0 && t.getModel().getValueAt(m,k) instanceof Boolean b) t.getModel().setValueAt(!b,m,k);
                };
            }
            if(c instanceof JList<?> l) return ()->{
                l.ensureIndexIsVisible(i);
                Rectangle cell=l.getCellBounds(i,i);
                if(cell!=null) click(l,new Point(cell.x+Math.min(20,cell.width/2),cell.y+cell.height/2),right,right?1:clicks==0?2:clicks);
            };
            if(c instanceof HoghmPicture picture) {
                Rectangle box=picture.boxOf(picture.steps().get(i).step());
                if(box==null) throw new OutsideServer.Refused(409,"That step is not in the picture.");
                return ()->{
                    picture.scrollRectToVisible(box);
                    click(picture,new Point(box.x+box.width/2,box.y+box.height/2),right,right?1:clicks==0?1:clicks);
                };
            }
            throw new OutsideServer.Refused(400,"It has no rows.");
        }
        if(right) return ()->click(c,new Point(c.getWidth()/2,c.getHeight()/2),true,1);
        if(c instanceof JMenuItem item) return ()->{
            MenuSelectionManager.defaultManager().clearSelectedPath();  // as the menu does it after a click
            item.doClick(0);
        };
        if(c instanceof AbstractButton b) return ()->{
            if(!p.menu()) MenuSelectionManager.defaultManager().clearSelectedPath();  // a click beside a menu closes it
            if(b instanceof JComponent j) j.scrollRectToVisible(new Rectangle(0,0,b.getWidth(),b.getHeight()));
            b.doClick();
        };
        if(c.getMouseListeners().length>0) return ()->click(c,new Point(c.getWidth()/2,c.getHeight()/2),false,1);
        throw new OutsideServer.Refused(409,"“"+p.ref()+"” can't be pressed.");
    }

    static Runnable type(Part p,Component root,boolean showing,String text,boolean enter) throws OutsideServer.Refused {
        usable(p,root,showing);
        if(!(p.c() instanceof JTextComponent t) || !t.isEditable()) throw new OutsideServer.Refused(409,"“"+p.ref()+"” is not a field to write in.");
        return ()->{
            t.setText(Objects.toString(text,""));
            if(!enter) return;
            KeyStroke key=KeyStroke.getKeyStroke(KeyEvent.VK_ENTER,0);
            Object what=t.getInputMap(JComponent.WHEN_FOCUSED).get(key);
            Action action=what==null?null:t.getActionMap().get(what);
            if(action!=null && action.isEnabled()) action.actionPerformed(new ActionEvent(t,ActionEvent.ACTION_PERFORMED,"\n"));  // the same as the key
        };
    }

    static Runnable choose(Part p,Component root,boolean showing,String item) throws OutsideServer.Refused {
        usable(p,root,showing);
        Component c=p.c();
        if(c instanceof HoghmPicture) throw new OutsideServer.Refused(400,"A step of the picture is pressed, not chosen.");
        int i=row(c,item);
        if(c instanceof JList<?> l) return ()->{ l.setSelectedIndex(i); l.ensureIndexIsVisible(i); };
        if(c instanceof JComboBox<?> b) return ()->b.setSelectedIndex(i);
        if(c instanceof JTable t) return ()->{ t.setRowSelectionInterval(i,i); t.scrollRectToVisible(t.getCellRect(i,0,true)); };
        throw new OutsideServer.Refused(400,"It has no rows.");
    }

    /** The events of a mouse, sent to the part itself: no other window gets them. */
    private static void click(Component c,Point at,boolean right,int clicks) {
        long now=System.currentTimeMillis();
        int button=right?MouseEvent.BUTTON3:MouseEvent.BUTTON1, mask=right?InputEvent.BUTTON3_DOWN_MASK:InputEvent.BUTTON1_DOWN_MASK;
        for(int n=1;n<=clicks;n++) {
            c.dispatchEvent(new MouseEvent(c,MouseEvent.MOUSE_PRESSED,now,mask,at.x,at.y,n,false,button));
            c.dispatchEvent(new MouseEvent(c,MouseEvent.MOUSE_RELEASED,now,0,at.x,at.y,n,right,button));
            c.dispatchEvent(new MouseEvent(c,MouseEvent.MOUSE_CLICKED,now,0,at.x,at.y,n,false,button));
        }
    }

    // ---- popup menus
    /** The menus that are open now. under: only those that were opened from a part of it; null = all. */
    static List<JPopupMenu> popups(Component under) {
        Set<JPopupMenu> found=new LinkedHashSet<>();
        for(MenuElement e:MenuSelectionManager.defaultManager().getSelectedPath()) if(e instanceof JPopupMenu m) found.add(m);
        for(Window w:Window.getWindows()) {
            if(!w.isShowing()) continue;
            if(w instanceof RootPaneContainer rp) for(Component c:rp.getLayeredPane().getComponentsInLayer(JLayeredPane.POPUP_LAYER)) menus(c,found,3);
            if(w instanceof JWindow j) menus(j.getContentPane(),found,4);
        }
        List<JPopupMenu> out=new ArrayList<>();
        for(JPopupMenu m:found) if(m.isShowing() && (under==null || m.getInvoker()!=null && (m.getInvoker()==under || SwingUtilities.isDescendingFrom(m.getInvoker(),under)))) out.add(m);
        return out;
    }

    private static void menus(Component c,Set<JPopupMenu> found,int depth) {
        if(c instanceof JPopupMenu m) { found.add(m); return; }
        if(depth>0 && c instanceof Container p) for(Component x:p.getComponents()) menus(x,found,depth-1);
    }

    // ---- pictures, painted from the parts themselves: never from the screen
    static byte[] png(Component c) throws IOException {
        int w=Math.max(1,Math.min(4000,c.getWidth())), h=Math.max(1,Math.min(4000,c.getHeight()));
        BufferedImage img=new BufferedImage(w,h,BufferedImage.TYPE_INT_RGB);
        Graphics2D g=img.createGraphics();
        try {
            g.setColor(Objects.requireNonNullElse(UIManager.getColor("Panel.background"),Color.WHITE));
            g.fillRect(0,0,w,h);
            c.printAll(g);
        } finally { g.dispose(); }
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        ImageIO.write(img,"png",out);
        return out.toByteArray();
    }
}
