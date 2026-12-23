package dev.hoghm.idea;

import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.DialogWrapper;
import com.intellij.openapi.ui.Messages;
import dev.hoghm.idea.core.*;
import java.awt.*;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.util.*;
import java.util.List;
import java.util.function.Consumer;
import javax.swing.*;
import javax.swing.table.AbstractTableModel;

/** Hides, shows again or deletes old workflows, and deletes the files that older versions of Hoghm have left. Nothing happens before a button is pressed. */
final class HoghmClean extends DialogWrapper {
    private static final String[] COLUMNS={"","Title","State","Date","Hidden"};
    private final Project project;
    private final HoghmService service;
    private final Set<String> checked=new HashSet<>();
    private final List<JButton> actions=new ArrayList<>();
    private final JTextField days=new JTextField("7",4);
    private final JLabel message=Ui.label(" ");
    private final Column old=new Column(4);
    private final Consumer<HoghmService.Snapshot> listener=x->updateRows();
    private List<Model.Run> rows=List.of();
    private boolean sending;

    private final AbstractTableModel model=new AbstractTableModel() {
        @Override public int getRowCount() { return rows.size(); }
        @Override public int getColumnCount() { return COLUMNS.length; }
        @Override public String getColumnName(int c) { return COLUMNS[c]; }
        @Override public Class<?> getColumnClass(int c) { return c==0?Boolean.class:String.class; }
        @Override public boolean isCellEditable(int r,int c) { return c==0 && PanelRules.tickable(rows.get(r)); }
        @Override public Object getValueAt(int r,int c) {
            Model.Run x=rows.get(r);
            return switch(c) {
                case 0 -> checked.contains(x.runDir());
                case 1 -> Objects.toString(x.title(),x.run());
                case 2 -> Objects.toString(x.statusWord(),x.status());
                case 3 -> Presentation.time(x.created(),ZoneId.systemDefault());
                default -> x.hidden()?"hidden":"";
            };
        }
        @Override public void setValueAt(Object value,int r,int c) {
            String path=rows.get(r).runDir();
            if(Boolean.TRUE.equals(value)) checked.add(path);
            else checked.remove(path);
            fireTableRowsUpdated(r,r);
        }
    };

    HoghmClean(Project project,HoghmService service) {
        super(project,false);
        this.project=project;
        this.service=service;
        setTitle("Clean Up");
        setCancelButtonText("Close");
        init();
        getButton(getCancelAction()).setName("hoghm.clean.close");
        updateRows();
        service.addListener(listener);
        lookForOldFiles();
    }

    @Override protected JComponent createCenterPanel() {
        JPanel panel=new JPanel(new BorderLayout(4,6));
        panel.add(table(),BorderLayout.CENTER);
        JButton older=Ui.button("Tick finished ones older than","hoghm.clean.old","Ticks the workflows that are over and older than so many days");
        older.addActionListener(e->tickOlder());
        days.setName("hoghm.clean.days");
        JPanel top=new JPanel(new FlowLayout(FlowLayout.LEFT));
        top.add(older);
        top.add(days);
        top.add(Ui.label("days"));
        old.setName("hoghm.clean.oldfiles");
        old.setVisible(false);
        Column north=new Column(4);
        north.add(old);
        north.add(top);
        panel.add(north,BorderLayout.NORTH);
        JPanel buttons=new JPanel(new FlowLayout(FlowLayout.LEFT));
        action(buttons,"Hide","hide","hoghm.clean.hide","Takes them out of the list; nothing is deleted");
        action(buttons,"Show again","unhide","hoghm.clean.show","Puts hidden ones back into the list");
        action(buttons,"Delete for good…","delete","hoghm.clean.delete","Deletes their folders. The chats in Air and the files of your project stay");
        message.setName("hoghm.clean.message");
        JPanel bottom=new JPanel(new BorderLayout());
        bottom.add(buttons,BorderLayout.NORTH);
        bottom.add(message,BorderLayout.SOUTH);
        panel.add(bottom,BorderLayout.SOUTH);
        panel.setPreferredSize(new Dimension(750,440));
        return panel;
    }

    private JComponent table() {
        JTable table=new JTable(model);
        table.setName("hoghm.clean.table");
        table.setAutoResizeMode(JTable.AUTO_RESIZE_SUBSEQUENT_COLUMNS);
        var columns=table.getColumnModel();
        columns.getColumn(0).setMinWidth(30);
        columns.getColumn(0).setMaxWidth(30);
        columns.getColumn(1).setPreferredWidth(350);
        for(int c=2;c<5;c++) {
            columns.getColumn(c).setPreferredWidth(c==4?60:120);
            columns.getColumn(c).setMaxWidth(c==4?80:160);
        }
        table.setDefaultRenderer(String.class,(t,value,selected,focus,row,col)->{
            JLabel l=Ui.label(Objects.toString(value,""));
            l.setOpaque(true);
            l.setBackground(selected?t.getSelectionBackground():t.getBackground());
            l.setForeground(selected?t.getSelectionForeground():t.getForeground());
            return l;
        });
        return new JScrollPane(table);
    }

    private void action(JPanel row,String text,String action,String name,String tip) {
        JButton b=Ui.button(text,name,tip);
        b.addActionListener(e->apply(action));
        actions.add(b);
        row.add(b);
    }

    private void tickOlder() {
        try {
            int n=Integer.parseInt(days.getText().strip());
            if(n<0) throw new NumberFormatException();
            for(Model.Run r:rows) if(PanelRules.older(r,n,Instant.now())) checked.add(r.runDir());
            model.fireTableDataChanged();
        } catch(NumberFormatException ex) { message.setText("Write a number of days, 0 or more."); }
    }

    @Override protected Action[] createActions() { return new Action[]{getCancelAction()}; }

    @Override protected void dispose() {
        service.removeListener(listener);
        super.dispose();
    }

    private record RowState(String path,String title,String status,String word,String controller,String created,boolean hidden) {}

    private static List<RowState> states(List<Model.Run> values) {
        return values.stream().map(r->new RowState(r.runDir(),Objects.toString(r.title(),r.run()),r.status(),r.statusWord(),r.controller(),r.created(),r.hidden())).toList();
    }

    private void updateRows() {
        List<Model.Run> next=service.snapshot().runs();
        boolean changed=!states(rows).equals(states(next));
        rows=next;
        if(!changed) return;
        checked.removeIf(p->rows.stream().noneMatch(r->Objects.equals(r.runDir(),p) && PanelRules.tickable(r)));
        model.fireTableDataChanged();
    }

    /**
     * The ticks are taken at the press. Until 0.5.1 they were cleared when Hoghm had answered, so a tick that was made meanwhile was lost,
     * and the next press did nothing. A run whose folder could not be deleted stays ticked.
     */
    private void apply(String action) {
        if(sending) return;
        List<String> paths=rows.stream().filter(r->checked.contains(r.runDir()) && PanelRules.tickable(r)).map(Model.Run::runDir).toList();
        if(paths.isEmpty()) {
            message.setText("Tick one or more workflows first.");
            return;
        }
        if("delete".equals(action) && !confirmDelete(project,paths.size())) return;
        paths.forEach(checked::remove);
        model.fireTableDataChanged();
        busy(true);
        message.setText("delete".equals(action)?"Deleting…":"One moment…");
        service.cleanup(action,paths,(said,done)->{
            if(isDisposed()) return;
            busy(false);
            if(!done) paths.stream().filter(p->rows.stream().anyMatch(r->Objects.equals(r.runDir(),p))).forEach(checked::add);
            updateRows();
            model.fireTableDataChanged();
            message.setText(done && said.isBlank()?"Done.":said.strip().replace('\n',' '));
        });
    }

    private void busy(boolean value) {
        sending=value;
        for(JButton b:actions) b.setEnabled(!value);
    }

    // ---- the files of older versions
    private void lookForOldFiles() {
        service.diagnose(lines->{
            if(isDisposed()) return;
            old.removeAll();
            for(Model.DoctorLine line:lines) if("old-files".equals(line.fix())) {
                JButton delete=Ui.button("Delete them…","hoghm.clean.oldfiles.delete","Deletes only these files of older versions");
                delete.addActionListener(e->deleteOldFiles(line));
                old.add(Ui.title("Files of an older Hoghm"));
                old.add(new Line(10,200,new HoghmLabelArea(Objects.toString(line.text(),"")),delete));
            }
            old.setVisible(old.getComponentCount()>0);
            old.revalidate();
        });
    }

    private void deleteOldFiles(Model.DoctorLine line) {
        if(Messages.showYesNoDialog(project,Objects.toString(line.text(),"")+"\n\nDelete these files now? Only they go.","Delete Old Files",null)!=Messages.YES) return;
        message.setText("Deleting the old files…");
        service.request(c->c.fix(Path.of(project.getBasePath()),"old-files"),Duration.ofSeconds(90),r->{
            message.setText(r.stdout().isBlank()?"Done.":r.stdout().strip().replace('\n',' '));
            lookForOldFiles();
        },why->message.setText(why));
    }

    static boolean confirmDelete(Project project,int n) {
        String text="Delete "+n+(n==1?" run":" runs")+" for good? Their folders with plans, results and logs go. The chats in Air and the files of your project stay.";
        return Messages.showDialog(project,text,"Delete runs",new String[]{"Delete for good","Cancel"},1,null)==0;
    }
}
