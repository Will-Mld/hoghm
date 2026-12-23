package dev.hoghm.hands;

import com.intellij.ide.AppLifecycleListener;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.command.WriteCommandAction;
import com.intellij.openapi.editor.Editor;
import com.intellij.openapi.editor.impl.EditorComponentImpl;

import javax.accessibility.AccessibleContext;
import javax.imageio.ImageIO;
import javax.swing.*;
import javax.swing.text.JTextComponent;
import java.awt.*;
import java.awt.event.InputEvent;
import java.awt.event.KeyEvent;
import java.awt.event.MouseEvent;
import java.awt.image.BufferedImage;
import java.io.File;
import java.nio.file.*;
import java.util.*;
import java.util.List;
import java.util.concurrent.*;

/** Only for the beginner's test: eyes and hands for the whole window of a throwaway IDEA (Air's chats too). It reads DIR/in.txt (first line: the command, the rest: its words)
 *  and writes DIR/out.txt. Events go to the windows of this IDEA, never to the real mouse or keyboard. DIR = -Dhoghm.hands. */
public final class Hands implements AppLifecycleListener {
    private final List<Object[]> items = new ArrayList<>();  // {component, x, y in its window, window}

    @Override public void appStarted() {
        String dir = System.getProperty("hoghm.hands");
        if (dir == null) return;
        Thread t = new Thread(() -> work(Path.of(dir)), "hoghm-hands");
        t.setDaemon(true); t.start();
    }

    private void work(Path dir) {
        Path in = dir.resolve("in.txt"), out = dir.resolve("out.txt");
        while (true) {
            try {
                Thread.sleep(150);
                if (!Files.exists(in)) continue;
                String s = Files.readString(in);
                Files.delete(in);
                int n = s.indexOf('\n');
                String cmd = n < 0 ? s.trim() : s.substring(0, n).trim(), words = n < 0 ? "" : s.substring(n + 1), said;
                try { said = swing(() -> act(cmd, words)); }
                catch (Throwable e) { Throwable c = e.getCause() == null ? e : e.getCause(); said = "It did not work: " + c; }
                Path tmp = dir.resolve("out.tmp");
                Files.writeString(tmp, said);
                Files.move(tmp, out, StandardCopyOption.REPLACE_EXISTING);
            } catch (InterruptedException e) { return; }
            catch (Exception e) { /* the next round */ }
        }
    }

    private static <T> T swing(Callable<T> c) throws Exception {
        FutureTask<T> f = new FutureTask<>(c);
        ApplicationManager.getApplication().invokeLater(f, com.intellij.openapi.application.ModalityState.any());
        return f.get(20, TimeUnit.SECONDS);
    }

    private String act(String cmd, String words) throws Exception {
        String[] a = cmd.split(" ");
        switch (a[0]) {
            case "screen": return screen();
            case "exit": ((com.intellij.openapi.application.ex.ApplicationEx) ApplicationManager.getApplication()).exit(true, true); return "bye";
            case "env": { StringBuilder s = new StringBuilder(); for (String k : List.of("LOCALAPPDATA", "APPDATA", "USERPROFILE", "PATH", "CODEX_HOME")) s.append(k).append("=").append(System.getenv(k)).append("\n"); return s.toString(); }
            case "shot": return shot(new File(words.trim()));
            case "click": return click(item(a[1]), a.length > 2 ? Integer.parseInt(a[2]) : 1);
            case "type": return type(item(a[1]), words);
            case "key": return key(item(a[1]), a[2]);
            default: return "Unknown: " + a[0];
        }
    }

    private Object[] item(String n) {
        int i = Integer.parseInt(n);
        if (i < 1 || i > items.size()) throw new IllegalArgumentException("There is no item " + n + ". Look at the screen again.");
        return items.get(i - 1);
    }

    private static List<Window> windows() {
        List<Window> out = new ArrayList<>();
        for (Window w : Window.getWindows()) if (w.isShowing() && w.getWidth() > 1 && w.getHeight() > 1) out.add(w);
        out.sort(Comparator.comparingInt(Hands::depth));
        return out;
    }
    private static int depth(Window w) { int n = 0; for (Window o = w.getOwner(); o != null; o = o.getOwner()) n++; return n; }

    private String screen() {
        items.clear();
        StringBuilder b = new StringBuilder();
        for (Window w : windows()) {
            String title = w instanceof Frame f ? f.getTitle() : w instanceof Dialog d ? "window " + d.getTitle() + (d.isModal() ? " (it must be answered first)" : "") : "popup";
            b.append("== ").append(title).append('\n');
            walk(w, w, b, new HashSet<>());
        }
        return b.toString().replaceAll(MAIL, "(the user's account)");
    }
    private static final String MAIL = "[\\w.+-]+@[\\w-]+\\.[\\w.-]+";
    /** The user's own address is not shown to the agent that is tested: gray boxes in the picture. */
    private static void hide(Container c, Window w, Graphics2D g) {
        for (Component x : c.getComponents()) {
            if (!x.isShowing()) continue;
            String s = x instanceof JLabel l ? l.getText() : x instanceof AbstractButton o ? o.getText() : x instanceof com.intellij.ui.SimpleColoredComponent o ? o.getCharSequence(false).toString() : x instanceof JTextComponent o && !(x instanceof EditorComponentImpl) ? o.getText() : null;
            if (s == null && x instanceof javax.accessibility.Accessible k && !(x instanceof Container o && o.getComponentCount() > 0) && k.getAccessibleContext() != null) s = k.getAccessibleContext().getAccessibleName();
            if (s != null && s.matches("(?s).*" + MAIL + ".*")) { Point p = SwingUtilities.convertPoint(x, 0, 0, w); g.setColor(Color.GRAY); g.fillRect(p.x, p.y, x.getWidth(), x.getHeight()); }
            if (x instanceof Container k) hide(k, w, g);
        }
    }

    private void walk(Container c, Window w, StringBuilder b, Set<String> seen) {
        for (Component x : c.getComponents()) {
            if (!x.isVisible() || !x.isShowing()) continue;
            Rectangle seenPart = x instanceof JComponent j ? j.getVisibleRect() : new Rectangle(x.getSize());
            if (seenPart.isEmpty()) continue;
            if (x instanceof JList || x instanceof JTree || x instanceof JTable) { rows((JComponent) x, w, b); continue; }
            String text = words(x), kind = kind(x);
            if (text != null && !text.isBlank() || kind.equals("field")) {
                Point p = SwingUtilities.convertPoint(x, seenPart.x + Math.min(seenPart.width / 2, 200), seenPart.y + Math.min(seenPart.height / 2, 200), w);
                String line = kind + (x.isEnabled() ? "" : " (off)") + ": " + (text == null ? "" : text.strip().replaceAll("\\s*\\n\\s*", " / "));
                if (seen.add(line + p.x / 8 + "," + p.y / 8)) {
                    items.add(new Object[]{x, p.x, p.y, w});
                    b.append('[').append(items.size()).append("] ").append(covered(x, w, p.x, p.y) ? "(covered by something else) " : "").append(line.length() > 2500 ? line.substring(0, 2500) + "…" : line).append("   @").append(p.x).append(',').append(p.y).append('\n');
                }
            }
            if (x instanceof Container k && !(x instanceof EditorComponentImpl)) walk(k, w, b, seen);
        }
    }

    /** Each row that can be seen is an item of its own. */
    private void rows(JComponent x, Window w, StringBuilder b) {
        int n = x instanceof JList<?> l ? l.getModel().getSize() : x instanceof JTree t ? t.getRowCount() : ((JTable) x).getRowCount();
        for (int i = 0; i < n; i++) {
            Rectangle r = x instanceof JList<?> l ? l.getCellBounds(i, i) : x instanceof JTree t ? t.getRowBounds(i) : ((JTable) x).getCellRect(i, 0, true);
            if (r == null) continue;
            if (x instanceof JTable t) r.width = t.getWidth();
            Rectangle v = r.intersection(x.getVisibleRect());
            if (v.isEmpty() || v.height < r.height / 2) continue;
            StringBuilder s = new StringBuilder();
            if (x instanceof JList<?> l) said(l, l.getCellRenderer(), i, s);
            else if (x instanceof JTree t) { Object o = t.getPathForRow(i).getLastPathComponent(); Component k = t.getCellRenderer().getTreeCellRendererComponent(t, o, t.isRowSelected(i), t.isExpanded(i), t.getModel().isLeaf(o), i, false); all(k, s); if (s.isEmpty()) s.append(o); }
            else for (int c = 0; c < ((JTable) x).getColumnCount(); c++) { JTable t = (JTable) x; all(t.prepareRenderer(t.getCellRenderer(i, c), i, c), s); }
            boolean on = x instanceof JList<?> l ? l.isSelectedIndex(i) : x instanceof JTree t ? t.isRowSelected(i) : ((JTable) x).isRowSelected(i);
            if (s.isEmpty()) continue;
            Point p = SwingUtilities.convertPoint(x, v.x + Math.min(v.width / 2, 60), v.y + v.height / 2, w);
            items.add(new Object[]{x, p.x, p.y, w});
            b.append('[').append(items.size()).append("] row").append(on ? " (chosen)" : "").append(": ").append(plain(s.toString()).replaceAll("\\s*\\n\\s*", " / ")).append("   @").append(p.x).append(',').append(p.y).append('\n');
        }
    }
    @SuppressWarnings({"unchecked", "rawtypes"})
    private static void said(JList l, ListCellRenderer r, int i, StringBuilder s) { Object o = l.getModel().getElementAt(i); Component k = r.getListCellRendererComponent(l, o, i, l.isSelectedIndex(i), false); all(k, s); if (s.isEmpty()) { AccessibleContext a = k.getAccessibleContext(); if (a != null && a.getAccessibleName() != null) s.append(a.getAccessibleName()); } }
    private static void all(Component k, StringBuilder s) {
        if (!k.isVisible()) return;
        String t = k instanceof JLabel l ? l.getText() : k instanceof AbstractButton o ? o.getText() : k instanceof JTextComponent o ? o.getText() : k instanceof com.intellij.ui.SimpleColoredComponent o ? o.getCharSequence(false).toString() : null;
        if (t != null && !t.isBlank()) s.append(s.isEmpty() ? "" : " · ").append(t.strip());
        if (k instanceof Container c) for (Component x : c.getComponents()) all(x, s);
    }

    private static String kind(Component x) {
        if (x instanceof EditorComponentImpl e) return e.getEditor().isViewer() ? "text" : "field";
        if (x instanceof JTextComponent t) return t.isEditable() ? "field" : "text";
        if (x instanceof AbstractButton) return "button";
        if (x instanceof JTree || x instanceof JList || x instanceof JTable) return "list";
        String n = x.getClass().getSimpleName();
        return n.contains("Button") ? "button" : n.contains("Link") ? "link" : "text";
    }

    private static String words(Component x) {
        if (x instanceof EditorComponentImpl e) return e.getEditor().getDocument().getText();
        if (x instanceof JTextComponent t) return plain(t.getText());
        if (x instanceof JLabel l && l.getText() != null && !l.getText().isBlank()) return plain(l.getText());
        if (x instanceof AbstractButton o && o.getText() != null && !o.getText().isBlank()) return plain(o.getText());
        if (x instanceof JList<?> l) { StringBuilder s = new StringBuilder(); AccessibleContext a = l.getAccessibleContext(); for (int i = 0; i < Math.min(60, l.getModel().getSize()); i++) { AccessibleContext k = a.getAccessibleChild(i).getAccessibleContext(); s.append(i > 0 ? " | " : "").append(k == null ? "?" : k.getAccessibleName()); } return s.toString(); }
        if (x instanceof JTree t) { StringBuilder s = new StringBuilder(); for (int i = 0; i < Math.min(60, t.getRowCount()); i++) s.append(i > 0 ? " | " : "").append(t.getPathForRow(i).getLastPathComponent()); return s.toString(); }
        String n = x.getClass().getSimpleName();
        if (x instanceof Container c && c.getComponentCount() > 0 && !n.contains("Button")) return null;
        AccessibleContext a = x instanceof javax.accessibility.Accessible k ? k.getAccessibleContext() : null;
        String s = a == null ? null : a.getAccessibleName();
        if (s == null || s.isBlank()) s = x instanceof JComponent j ? j.getToolTipText() : null;
        return s == null ? null : plain(s);
    }
    private static String plain(String s) { return s == null ? "" : s.startsWith("<html") || s.contains("<p") || s.contains("<body") ? s.replaceAll("(?s)<(style|head)[^>]*>.*?</\\1>", " ").replaceAll("<[^>]+>", " ").replace("&nbsp;", " ").replace("&quot;", "\"").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").replaceAll("\\s+", " ") : s; }

    /** Another part of the window gets the click there. */
    private static boolean covered(Component c, Window w, int x, int y) {
        Component top = SwingUtilities.getDeepestComponentAt(w, x, y);
        return top != null && top != c && !SwingUtilities.isDescendingFrom(top, c) && !SwingUtilities.isDescendingFrom(c, top);
    }

    private static String click(Object[] it, int times) {
        Window w = (Window) it[3]; Component c = (Component) it[0];
        if (!c.isShowing()) throw new IllegalStateException("It is not there any more. Look at the screen again.");
        int x = (Integer) it[1], y = (Integer) it[2];
        if (c instanceof JList<?> l && !(w instanceof Frame) && !(w instanceof Dialog)) {  // IDEA's menus: choose the row, then Enter on their own way
            int i = l.locationToIndex(SwingUtilities.convertPoint(w, x, y, l));
            l.setSelectedIndex(i);
            return key(it, "enter");
        }
        if (covered(c, w, x, y)) return "It did not work: something else lies over it there, for example a notification. Close that first.";
        long t = System.currentTimeMillis();
        var q = Toolkit.getDefaultToolkit().getSystemEventQueue();
        q.postEvent(new MouseEvent(w, MouseEvent.MOUSE_MOVED, t, 0, x, y, 0, false, MouseEvent.NOBUTTON));
        for (int i = 1; i <= times; i++) {
            q.postEvent(new MouseEvent(w, MouseEvent.MOUSE_PRESSED, t + i, InputEvent.BUTTON1_DOWN_MASK, x, y, i, false, MouseEvent.BUTTON1));
            q.postEvent(new MouseEvent(w, MouseEvent.MOUSE_RELEASED, t + i, 0, x, y, i, false, MouseEvent.BUTTON1));
            q.postEvent(new MouseEvent(w, MouseEvent.MOUSE_CLICKED, t + i, 0, x, y, i, false, MouseEvent.BUTTON1));
        }
        return "clicked";
    }

    private static String type(Object[] it, String words) {
        Component c = (Component) it[0];
        if (c instanceof EditorComponentImpl e) {
            Editor ed = e.getEditor();
            WriteCommandAction.runWriteCommandAction(ed.getProject(), () -> ed.getDocument().setText(words));
            ed.getCaretModel().moveToOffset(ed.getDocument().getTextLength());
        } else if (c instanceof JTextComponent t) t.setText(words);
        else throw new IllegalArgumentException("Nothing can be written there.");
        return "written";
    }

    private static String key(Object[] it, String name) {
        Component c = (Component) it[0];
        int code = switch (name.toLowerCase()) { case "enter" -> KeyEvent.VK_ENTER; case "escape" -> KeyEvent.VK_ESCAPE; case "down" -> KeyEvent.VK_DOWN; case "up" -> KeyEvent.VK_UP; default -> throw new IllegalArgumentException("Keys: enter, escape, up, down"); };
        long t = System.currentTimeMillis();
        var q = Toolkit.getDefaultToolkit().getSystemEventQueue();
        q.postEvent(new KeyEvent(c, KeyEvent.KEY_PRESSED, t, 0, code, code == KeyEvent.VK_ENTER ? '\n' : KeyEvent.CHAR_UNDEFINED));
        q.postEvent(new KeyEvent(c, KeyEvent.KEY_RELEASED, t + 1, 0, code, code == KeyEvent.VK_ENTER ? '\n' : KeyEvent.CHAR_UNDEFINED));
        return "pressed";
    }

    private static String shot(File f) throws Exception {
        List<Window> ws = windows();
        Rectangle all = null;
        for (Window w : ws) all = all == null ? w.getBounds() : all.union(w.getBounds());
        if (all == null) return "No window.";
        BufferedImage i = new BufferedImage(all.width, all.height, BufferedImage.TYPE_INT_RGB);
        for (Window w : ws) {
            Graphics2D g = i.createGraphics();
            g.translate(w.getX() - all.x, w.getY() - all.y);
            w.printAll(g); hide(w, w, g); g.dispose();
        }
        ImageIO.write(i, "png", f);
        return f.getPath();
    }
}
