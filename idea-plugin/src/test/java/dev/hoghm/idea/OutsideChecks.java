package dev.hoghm.idea;

import com.google.gson.*;
import java.awt.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;
import javax.swing.*;
import javax.swing.table.DefaultTableModel;

/** The outside door without IDEA: who is refused, and what the parts of a panel look like to a program. Headless. */
public final class OutsideChecks {
    private static int passed;

    public static void main(String[] args) throws Exception {
        door();
        SwingUtilities.invokeAndWait(()->{ try { parts(); } catch(Exception e) { throw new RuntimeException(e); } });
        System.out.println("PASS outside door: "+passed+" checks");
    }

    private static void check(String what,boolean ok,Object more) {
        if(!ok) throw new AssertionError(what+": "+more);
        passed++;
    }

    // ---- the server: token, Host, Origin
    private static void door() throws Exception {
        Path folder=Files.createTempDirectory("hoghm-outside-");
        List<String> calls=new ArrayList<>();
        OutsideServer server=new OutsideServer((method,route,q,body)->{
            calls.add(method+" "+route+" "+q+" "+body);
            if(route.equals("press")) throw new OutsideServer.Refused(404,"No part “nowhere”.");
            JsonObject o=new JsonObject();
            o.addProperty("ok",true);
            return o;
        },folder,"9.9.9");
        try {
            Path file=folder.resolve("ide-"+ProcessHandle.current().pid()+".json");
            JsonObject key=JsonParser.parseString(Files.readString(file)).getAsJsonObject();
            String token=key.get("token").getAsString();
            int port=server.port();
            check("the key file names the port, the pid, the version and the time",key.get("port").getAsInt()==port && key.get("pid").getAsLong()==ProcessHandle.current().pid() && key.get("version").getAsString().equals("9.9.9") && key.has("started"),key);
            check("the token is 32 random bytes in hex",token.matches("[0-9a-f]{64}"),token.length());
            check("no file is left half written",Files.list(folder).count()==1,folder);
            String host="127.0.0.1:"+port;
            check("without a token: 401",code(port,"GET /v1/hello",host,null,null)==401,"");
            check("with a wrong token: 401",code(port,"GET /v1/hello",host,"Bearer "+"0".repeat(64),null)==401,"");
            check("with another Host: 403",code(port,"GET /v1/hello","evil.example:"+port,"Bearer "+token,null)==403,"");
            check("with another port in the Host: 403",code(port,"GET /v1/hello","127.0.0.1:1","Bearer "+token,null)==403,"");
            check("from a web page (Origin): 403",code(port,"GET /v1/hello\r\nOrigin: http://127.0.0.1:"+port,host,"Bearer "+token,null)==403,"");
            check("nothing refused reached the IDE",calls.isEmpty(),calls);
            check("with the token and the right Host: 200",code(port,"GET /v1/hello",host,"Bearer "+token,null)==200 && code(port,"GET /v1/panel?project=my%20game","localhost:"+port,"Bearer "+token,null)==200,calls);
            check("the query is read",calls.get(1).contains("{project=my game}"),calls);
            check("an unknown name: 404 with the reason",code(port,"POST /v1/press",host,"Bearer "+token,"{\"name\": \"nowhere\"}")==404 && last.contains("nowhere"),last);
            check("a body that is not JSON: 400",code(port,"POST /v1/type",host,"Bearer "+token,"[1,")==400,last);
            check("only /v1/",code(port,"GET /hello",host,"Bearer "+token,null)==404,last);
        } finally { server.stop(); }
        check("the key file goes when the door closes",!Files.exists(folder.resolve("ide-"+ProcessHandle.current().pid()+".json")),folder);
        Files.deleteIfExists(folder);
    }

    private static String last="";

    /** A request by hand: Java's own clients don't let a program set the Host. */
    private static int code(int port,String line,String host,String auth,String body) throws IOException {
        try(Socket s=new Socket(InetAddress.getLoopbackAddress(),port)) {
            s.setSoTimeout(10000);
            byte[] data=body==null?new byte[0]:body.getBytes(StandardCharsets.UTF_8);
            String head=line.replaceFirst("^(\\S+ \\S+)","$1 HTTP/1.1")+"\r\nHost: "+host+"\r\n"+(auth==null?"":"Authorization: "+auth+"\r\n")+"Content-Length: "+data.length+"\r\nConnection: close\r\n\r\n";
            OutputStream o=s.getOutputStream();
            o.write(head.getBytes(StandardCharsets.UTF_8));
            o.write(data);
            o.flush();
            String all=new String(s.getInputStream().readAllBytes(),StandardCharsets.UTF_8);
            last=all;
            return Integer.parseInt(all.split(" ",3)[1]);
        }
    }

    // ---- the parts of a panel
    private static void parts() throws Exception {
        AtomicInteger pressed=new AtomicInteger();
        JPanel root=new JPanel(null);
        root.setName("hoghm.panel");
        root.setSize(600,400);
        JButton go=Ui.button("Go on","hoghm.run.continue","Goes on");
        go.addActionListener(e->pressed.incrementAndGet());
        JButton off=Ui.button("Pause","hoghm.run.pause","Pauses");
        off.setEnabled(false);
        JButton hidden=Ui.button("Stop","hoghm.run.stop","Stops");
        hidden.setVisible(false);
        JButton flat=Ui.button("Hide","hoghm.run.hidebutton","Hides");  // laid out to nothing: a person can't see it
        JButton nameless=new JButton("Who am I");
        HoghmTab tab=new HoghmTab("Library","hoghm.tab.library","Demos");
        HoghmTextArea field=new HoghmTextArea(2,20);
        field.setName("hoghm.answer");
        JLabel label=new JLabel("Your turn");
        DefaultListModel<String> rows=new DefaultListModel<>();
        for(String x:List.of("Demos","checkers","puzzle","Examples","review-and-repair")) rows.addElement(x);
        JList<String> list=new JList<>(rows);
        list.setName("hoghm.library.list");
        DefaultTableModel model=new DefaultTableModel(new Object[][]{{false,"First run"},{false,"Second run"}},new Object[]{"","Title"}) {
            @Override public Class<?> getColumnClass(int c) { return c==0?Boolean.class:String.class; }
            @Override public boolean isCellEditable(int r,int c) { return c==0; }
        };
        JTable table=new JTable(model);
        table.setName("hoghm.clean.table");
        JButton twice=Ui.button("Open","hoghm.dashboard.open","Opens");
        JButton again=Ui.button("Open","hoghm.dashboard.open","Opens");
        JPanel inside=new JPanel(null);
        inside.setPreferredSize(new Dimension(500,900));
        JButton below=Ui.button("Send","hoghm.send","Sends");
        below.setBounds(10,800,80,24);  // below the end of the scroll pane: a person scrolls to it
        inside.add(below);
        JScrollPane scroll=new JScrollPane(inside);
        Object[][] places={{go,10,10},{off,100,10},{hidden,190,10},{nameless,280,10},{tab,370,10},{field,10,50},{label,10,100},{twice,10,330},{again,100,330}};
        for(Object[] p:places) { Component c=(Component)p[0]; c.setBounds((int)p[1],(int)p[2],80,30); root.add(c); }
        field.setSize(200,40);
        flat.setBounds(0,0,0,0);
        root.add(flat);
        list.setBounds(250,50,150,120); root.add(list);
        table.setBounds(250,180,300,60); root.add(table);
        scroll.setBounds(420,10,170,160); root.add(scroll);
        layout(root);

        List<OutsideParts.Part> all=OutsideParts.walk(root,List.of());
        JsonArray json=OutsideParts.json(all,root,true);
        Map<String,JsonObject> by=new HashMap<>();
        for(JsonElement e:json) by.put(e.getAsJsonObject().get("ref").getAsString(),e.getAsJsonObject());
        JsonObject g=by.get("hoghm.run.continue");
        check("a button: name, kind, text, tip, on, shown, place",g!=null && g.get("kind").getAsString().equals("button") && g.get("text").getAsString().equals("Go on") && g.get("tip").getAsString().equals("Goes on") && g.get("enabled").getAsBoolean() && g.get("shown").getAsBoolean() && g.get("x").getAsInt()==10 && g.get("w").getAsInt()==80,g);
        check("a button that is off",!by.get("hoghm.run.pause").get("enabled").getAsBoolean() && by.get("hoghm.run.pause").get("shown").getAsBoolean(),by.get("hoghm.run.pause"));
        check("a button that is hidden, or has no room, is not shown",!by.get("hoghm.run.stop").get("shown").getAsBoolean() && !by.get("hoghm.run.hidebutton").get("shown").getAsBoolean(),by.get("hoghm.run.hidebutton"));
        JsonObject n=by.values().stream().filter(x->x.get("name").isJsonNull() && x.get("kind").getAsString().equals("button")).findFirst().orElse(null);
        check("a button without a name has name null",n!=null && n.get("text").getAsString().equals("Who am I") && n.get("ref").getAsString().startsWith("?button#"),n);
        check("a tab, a field, a label",by.get("hoghm.tab.library").get("kind").getAsString().equals("tab") && by.get("hoghm.answer").get("kind").getAsString().equals("field") && by.values().stream().anyMatch(x->x.get("kind").getAsString().equals("label") && x.get("text").getAsString().equals("Your turn")),json);
        check("a list: its rows and the chosen one",by.get("hoghm.library.list").getAsJsonArray("rows").size()==5 && by.get("hoghm.library.list").getAsJsonArray("rows").get(1).getAsString().equals("checkers") && !by.get("hoghm.library.list").has("chosen"),by.get("hoghm.library.list"));
        check("a table: its rows, with the ticks",by.get("hoghm.clean.table").getAsJsonArray("rows").get(0).getAsString().equals("[ ] | First run"),by.get("hoghm.clean.table"));
        check("two parts with one name: the second is name#2",by.containsKey("hoghm.dashboard.open") && by.containsKey("hoghm.dashboard.open#2") && by.get("hoghm.dashboard.open#2").get("name").getAsString().equals("hoghm.dashboard.open"),by.keySet());
        check("a button in a scroll pane that a person can scroll to is shown",by.get("hoghm.send").get("shown").getAsBoolean(),by.get("hoghm.send"));
        check("nothing counts as shown when the panel can't be seen",OutsideParts.json(all,root,false).asList().stream().noneMatch(x->x.getAsJsonObject().get("shown").getAsBoolean()),"");

        refused("an unknown name: 404",404,()->OutsideParts.find(all,"hoghm.nowhere"));
        refused("not on: 409",409,()->OutsideParts.press(OutsideParts.find(all,"hoghm.run.pause"),root,true,null,0,false,null));
        refused("not shown: 409",409,()->OutsideParts.press(OutsideParts.find(all,"hoghm.run.stop"),root,true,null,0,false,null));
        refused("no room: 409",409,()->OutsideParts.press(OutsideParts.find(all,"hoghm.run.hidebutton"),root,true,null,0,false,null));
        refused("a panel that can't be seen: 409",409,()->OutsideParts.press(OutsideParts.find(all,"hoghm.run.continue"),root,false,null,0,false,null));
        Runnable press=OutsideParts.press(OutsideParts.find(all,"hoghm.run.continue"),root,true,null,0,false,null);
        check("a press waits until it is done a moment later",pressed.get()==0,pressed);
        press.run();
        check("and then it is pressed once",pressed.get()==1,pressed);
        OutsideParts.type(OutsideParts.find(all,"hoghm.answer"),root,true,"Այո, \"yes\"",false).run();
        check("type writes into the field",field.getText().equals("Այո, \"yes\""),field.getText());
        refused("type into a button: 409",409,()->OutsideParts.type(OutsideParts.find(all,"hoghm.run.continue"),root,true,"x",false));
        OutsideParts.choose(OutsideParts.find(all,"hoghm.library.list"),root,true,"puzzle").run();
        check("choose: the row with these words",list.getSelectedIndex()==2,list.getSelectedIndex());
        OutsideParts.choose(OutsideParts.find(all,"hoghm.library.list"),root,true,"repair").run();
        check("choose: else the only row that contains them",list.getSelectedIndex()==4,list.getSelectedIndex());
        refused("choose: two rows contain them: 409",409,()->OutsideParts.choose(OutsideParts.find(all,"hoghm.library.list"),root,true,"e"));
        refused("choose: no row: 404",404,()->OutsideParts.choose(OutsideParts.find(all,"hoghm.library.list"),root,true,"island"));
        OutsideParts.press(OutsideParts.find(all,"hoghm.clean.table"),root,true,"Second run",0,false,0).run();
        check("a click on the tick of a table row switches it",Boolean.TRUE.equals(model.getValueAt(1,0)) && table.getSelectedRow()==1,model.getDataVector());
        refused("a tick that can't be changed: 409, not a click that does nothing",409,()->OutsideParts.press(OutsideParts.find(all,"hoghm.clean.table"),root,true,"Second run",0,false,1));
        List<OutsideParts.Part> again2=OutsideParts.walk(root,List.of());
        check("the list says which row is chosen",OutsideParts.json(again2,root,true).asList().stream().anyMatch(x->x.getAsJsonObject().get("ref").getAsString().equals("hoghm.library.list") && x.getAsJsonObject().get("chosen").getAsInt()==4),"");
        JPopupMenu menu=new JPopupMenu();
        AtomicInteger hid=new AtomicInteger();
        menu.add(Ui.item("Hide","hoghm.run.hide",hid::incrementAndGet));
        List<OutsideParts.Part> withMenu=OutsideParts.walk(root,List.of(menu));
        OutsideParts.Part item=OutsideParts.find(withMenu,"hoghm.run.hide");
        check("the items of an open menu are parts too, marked as such",item.menu() && item.kind().equals("menu-item"),item);
        byte[] png=OutsideParts.png(root);
        check("a picture is painted from the panel itself, as PNG",png.length>100 && png[1]=='P' && png[2]=='N' && png[3]=='G',png.length);
    }

    interface Call { Object run() throws Exception; }

    private static void refused(String what,int code,Call call) throws Exception {
        try {
            call.run();
            check(what,false,"not refused");
        } catch(OutsideServer.Refused r) { check(what,r.code==code,r.code+" "+r.getMessage()); }
    }

    private static void layout(Container c) {
        c.doLayout();
        for(Component x:c.getComponents()) if(x instanceof Container child) layout(child);
    }
}
