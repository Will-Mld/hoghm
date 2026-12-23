package dev.hoghm.idea.core;

import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The usual part of Markdown as simple HTML for Swing. All text is escaped, so nothing in it can become HTML, and nothing is loaded from anywhere. */
public final class Markdown {
    private static final int DEEPEST=8;
    private static final Pattern FENCE=Pattern.compile("^ {0,3}(```+|~~~+).*$");
    private static final Pattern HEADING=Pattern.compile("^ {0,3}(#{1,6})\\s+(.*?)\\s*#*\\s*$");
    private static final Pattern RULE=Pattern.compile("^ {0,3}([-*_])( *\\1){2,} *$");
    private static final Pattern QUOTE=Pattern.compile("^ {0,3}> ?(.*)$");
    private static final Pattern POINT=Pattern.compile("^( *)([-*+]|\\d{1,9}[.)])\\s+(.*)$");
    private static final Pattern TABLE=Pattern.compile("^ *\\|? *:?-+:? *(\\| *:?-+:? *)*\\|? *$");
    private static final Pattern MARK=Pattern.compile("`([^`]+)`|\\*\\*(\\S(?:.*?\\S)?)\\*\\*|(?<!\\w)__(\\S(?:.*?\\S)?)__(?!\\w)|(?<![\\w*])\\*(\\S(?:.*?\\S)?)\\*(?![\\w*])"
        +"|(?<!\\w)_(\\S(?:.*?\\S)?)_(?!\\w)|\\[([^\\]]+)\\]\\(([^)\\s]+)\\)");

    private Markdown() {}

    public static String html(String text) { return html(text,false); }

    /** eachLine: a new line in the text is one here too, as people expect it in a chat. */
    public static String html(String text,boolean eachLine) {
        List<String> lines=List.of(text.replace("\r","").replace("\t","    ").replace("\n",eachLine?"  \n":"\n").split("\n",-1));
        return blocks(lines,0);
    }

    public static String escape(String text) {
        return text.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace("\"","&quot;");
    }

    private static String blocks(List<String> lines,int depth) {
        if(depth>DEEPEST) return "<p>"+escape(String.join(" ",lines))+"</p>";
        StringBuilder out=new StringBuilder();
        int i=0;
        while(i<lines.size()) {
            String line=lines.get(i);
            Matcher heading=HEADING.matcher(line);
            if(line.isBlank()) i++;
            else if(FENCE.matcher(line).matches()) i=code(lines,i,out);
            else if(heading.matches()) {
                int size=Math.min(4,heading.group(1).length());
                out.append("<h").append(size).append('>').append(inline(heading.group(2))).append("</h").append(size).append('>');
                i++;
            }
            else if(RULE.matcher(line).matches()) { out.append("<hr>"); i++; }
            else if(QUOTE.matcher(line).matches()) i=quote(lines,i,out,depth);
            else if(isTable(lines,i)) i=table(lines,i,out);
            else if(POINT.matcher(line).matches()) i=list(lines,i,out,depth);
            else i=paragraph(lines,i,out);
        }
        return out.toString();
    }

    private static int code(List<String> lines,int at,StringBuilder out) {
        Matcher open=FENCE.matcher(lines.get(at));
        open.matches();
        String fence=open.group(1);
        List<String> inside=new ArrayList<>();
        int i=at+1;
        while(i<lines.size() && !lines.get(i).strip().startsWith(fence)) inside.add(lines.get(i++));
        out.append("<pre>").append(escape(String.join("\n",inside))).append("</pre>");
        return i+1;
    }

    private static int quote(List<String> lines,int at,StringBuilder out,int depth) {
        List<String> inside=new ArrayList<>();
        int i=at;
        for(;i<lines.size();i++) {
            Matcher m=QUOTE.matcher(lines.get(i));
            if(!m.matches()) break;
            inside.add(m.group(1));
        }
        out.append("<blockquote>").append(blocks(inside,depth+1)).append("</blockquote>");
        return i;
    }

    private static boolean isTable(List<String> lines,int at) {
        return lines.get(at).contains("|") && at+1<lines.size() && lines.get(at+1).contains("-") && lines.get(at+1).contains("|") && TABLE.matcher(lines.get(at+1)).matches();
    }

    private static int table(List<String> lines,int at,StringBuilder out) {
        out.append("<table>");
        row(lines.get(at),"th",out);
        int i=at+2;
        while(i<lines.size() && lines.get(i).contains("|")) row(lines.get(i++),"td",out);
        out.append("</table>");
        return i;
    }

    private static void row(String line,String tag,StringBuilder out) {
        String inside=line.strip();
        if(inside.startsWith("|")) inside=inside.substring(1);
        if(inside.endsWith("|")) inside=inside.substring(0,inside.length()-1);
        out.append("<tr>");
        for(String cell:inside.split("(?<!\\\\)\\|",-1)) out.append('<').append(tag).append('>').append(inline(cell.strip().replace("\\|","|"))).append("</").append(tag).append('>');
        out.append("</tr>");
    }

    private static boolean numbered(String mark) { return Character.isDigit(mark.charAt(0)); }

    /** What is further in than the mark of a point belongs to this point. */
    private static int list(List<String> lines,int at,StringBuilder out,int depth) {
        Matcher first=POINT.matcher(lines.get(at));
        first.matches();
        int indent=first.group(1).length();
        boolean ordered=numbered(first.group(2));
        String begin=ordered?first.group(2).replaceAll("\\D",""):"";
        out.append(ordered?"<ol start=\""+begin+"\">":"<ul>");
        int i=at;
        while(i<lines.size()) {
            Matcher m=POINT.matcher(lines.get(i));
            if(!m.matches() || m.group(1).length()>indent+1 || m.group(1).length()<indent || numbered(m.group(2))!=ordered) break;
            List<String> inside=new ArrayList<>();
            inside.add(box(m.group(3)));
            i++;
            while(i<lines.size()) {
                String line=lines.get(i);
                boolean further=!line.isBlank() && indentOf(line)>indent+1;
                boolean goesOn=line.isBlank() && i+1<lines.size() && !lines.get(i+1).isBlank() && indentOf(lines.get(i+1))>indent+1;
                boolean lazy=!line.isBlank() && !lines.get(i-1).isBlank() && !startsBlock(lines,i);
                if(!further && !goesOn && !lazy) break;
                inside.add(line.isBlank()?"":line.substring(Math.min(indentOf(line),indent+m.group(2).length()+1)));
                i++;
            }
            out.append("<li>").append(tight(blocks(inside,depth+1))).append("</li>");
            while(i+1<lines.size() && lines.get(i).isBlank() && POINT.matcher(lines.get(i+1)).matches()) i++;
        }
        out.append(ordered?"</ol>":"</ul>");
        return i;
    }

    /** One paragraph in a point needs no space around it. */
    private static String tight(String html) {
        return html.startsWith("<p>")?html.substring(3).replaceFirst("</p>",html.indexOf("</p>")+4==html.length()?"":"<br>"):html;
    }

    private static String box(String text) {
        if(text.startsWith("[ ] ")) return "\u2610 "+text.substring(4);
        return text.startsWith("[x] ") || text.startsWith("[X] ")?"\u2611 "+text.substring(4):text;
    }

    private static int indentOf(String line) { return line.length()-line.stripLeading().length(); }

    private static boolean startsBlock(List<String> lines,int at) {
        String line=lines.get(at);
        return FENCE.matcher(line).matches() || HEADING.matcher(line).matches() || RULE.matcher(line).matches() || QUOTE.matcher(line).matches() || POINT.matcher(line).matches() || isTable(lines,at);
    }

    private static int paragraph(List<String> lines,int at,StringBuilder out) {
        StringBuilder text=new StringBuilder("<p>");
        int i=at;
        while(i<lines.size() && !lines.get(i).isBlank() && (i==at || !startsBlock(lines,i))) {
            String line=lines.get(i);
            boolean newLine=line.endsWith("  ") || line.endsWith("\\");
            text.append(inline((line.endsWith("\\")?line.substring(0,line.length()-1):line).strip())).append(newLine?"<br>":"\n");
            i++;
        }
        out.append(text.toString().replaceFirst("(\n|<br>)$","")).append("</p>");
        return i;
    }

    private static String inline(String text) { return inline(text,0); }

    private static String inline(String text,int depth) {
        if(depth>DEEPEST) return escape(text);
        StringBuilder out=new StringBuilder();
        Matcher m=MARK.matcher(text);
        int last=0;
        while(m.find()) {
            out.append(escape(text.substring(last,m.start())));
            if(m.group(1)!=null) out.append("<code>").append(escape(m.group(1))).append("</code>");
            else if(m.group(2)!=null) out.append("<b>").append(inline(m.group(2),depth+1)).append("</b>");
            else if(m.group(3)!=null) out.append("<b>").append(inline(m.group(3),depth+1)).append("</b>");
            else if(m.group(4)!=null) out.append("<i>").append(inline(m.group(4),depth+1)).append("</i>");
            else if(m.group(5)!=null) out.append("<i>").append(inline(m.group(5),depth+1)).append("</i>");
            else out.append(link(m.group(6),m.group(7),depth));
            last=m.end();
        }
        return out.append(escape(text.substring(last))).toString();
    }

    /** Only real web addresses become links; the path of a file stays a word. */
    private static String link(String label,String target,int depth) {
        boolean web=target.startsWith("https://") || target.startsWith("http://");
        return web?"<a href=\""+escape(target)+"\">"+inline(label,depth+1)+"</a>":inline(label,depth+1);
    }
}
