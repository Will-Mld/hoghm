package dev.hoghm.idea;

import com.intellij.ide.BrowserUtil;
import com.intellij.ui.JBColor;
import com.intellij.util.ui.JBFont;
import dev.hoghm.idea.core.Markdown;
import javax.swing.*;
import javax.swing.event.HyperlinkEvent;
import javax.swing.text.DefaultCaret;
import javax.swing.text.html.HTMLEditorKit;
import javax.swing.text.html.StyleSheet;
import java.awt.*;

/** A text in Markdown, shown with its headings, lists and tables, in the font and the colours of the IDE. Links open in the browser. */
final class MarkdownPane extends JEditorPane {
    private final boolean talk;
    private String source="";

    /** talk: somebody has written this to somebody, so every line stays a line. */
    MarkdownPane(String text,boolean talk) {
        this.talk=talk;
        setEditable(false);
        addHyperlinkListener(e->{if(e.getEventType()==HyperlinkEvent.EventType.ACTIVATED && e.getURL()!=null) BrowserUtil.browse(e.getURL());});
        show(text);
    }

    /** The text as it was written; getText() would give the HTML. */
    String source() { return source; }

    void show(String text) {
        source=text;
        dress();
    }

    @Override public void updateUI() {
        super.updateUI();
        if(source!=null) dress();  // the colours of the new theme; null while the constructor of JEditorPane runs
    }

    private void dress() {
        setOpaque(false);
        setBackground(UIManager.getColor("Panel.background"));  // a scroll pane around it paints this colour
        setBorder(BorderFactory.createEmptyBorder());
        if(getCaret() instanceof DefaultCaret caret) caret.setUpdatePolicy(DefaultCaret.NEVER_UPDATE);  // a new text must not scroll itself into view
        StyleSheet mine=new StyleSheet();
        HTMLEditorKit kit=new HTMLEditorKit() {
            @Override public StyleSheet getStyleSheet() { return mine==null?super.getStyleSheet():mine; }
        };
        mine.addStyleSheet(new HTMLEditorKit().getStyleSheet());
        Font font=JBFont.label();
        int size=font.getSize();
        String soft=hex(Ui.tint("")), line=hex(JBColor.border());
        for(String rule:new String[]{
            "body{margin:0;font-family:'"+font.getFamily()+"';font-size:"+size+";color:"+hex(UIManager.getColor("Label.foreground"))+"}",
            "p{margin:0 0 6 0}", "h1{font-size:"+(size+4)+";margin:8 0 4 0}", "h2{font-size:"+(size+3)+";margin:8 0 4 0}", "h3{font-size:"+(size+1)+";margin:6 0 3 0}",
            "h4{font-size:"+size+";margin:6 0 3 0}", "ul{margin:0 0 6 18}", "ol{margin:0 0 6 22}", "li{margin:0 0 2 0}",
            "code{font-family:Monospaced;font-size:"+size+";background-color:"+soft+"}", "pre{font-family:Monospaced;font-size:"+(size-1)+";background-color:"+soft+";margin:2 0 6 0;padding:4 6 4 6}",
            "blockquote{margin:0 0 6 8;padding:0 0 0 8;color:"+hex(Ui.grey())+"}", "table{margin:2 0 6 0;border-spacing:0}",
            "th{padding:2 10 2 0;border-width:0 0 1 0;border-style:solid;border-color:"+line+";text-align:left}", "td{padding:2 10 2 0;vertical-align:top}",
            "a{color:"+hex(JBColor.namedColor("Link.activeForeground",new JBColor(0x315FBD,0x6B9BFA)))+"}"}) mine.addRule(rule);
        setEditorKit(kit);
        setText("<html><body>"+Markdown.html(source,talk)+"</body></html>");
    }

    private static String hex(Color c) { return "#%06x".formatted((c==null?Color.GRAY:c).getRGB() & 0xFFFFFF); }
}
