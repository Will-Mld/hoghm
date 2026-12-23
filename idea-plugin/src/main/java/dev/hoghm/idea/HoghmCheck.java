package dev.hoghm.idea;

import com.intellij.openapi.ide.CopyPasteManager;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.DialogWrapper;
import com.intellij.openapi.ui.Messages;
import dev.hoghm.idea.core.Model;
import javax.swing.*;
import java.awt.*;
import java.awt.datatransfer.StringSelection;
import java.nio.file.Path;
import java.time.Duration;
import java.util.*;
import java.util.List;

final class HoghmCheck extends DialogWrapper {
    private final Project project;private final HoghmService service;private final JPanel list=new JPanel();
    private final JTextArea notice=new HoghmTextArea();private List<Model.DoctorLine> lines=List.of();private boolean checking;
    HoghmCheck(Project project,HoghmService service){super(project,false);this.project=project;this.service=service;setTitle("Check Hoghm");setCancelButtonText("Close");init();getButton(getCancelAction()).setName("hoghm.check.close");refresh(null);}
    @Override protected Action[] createActions(){return new Action[]{getCancelAction()};}
    @Override protected JComponent createCenterPanel(){JPanel p=new JPanel(new BorderLayout());list.setName("hoghm.check.list");list.setLayout(new BoxLayout(list,BoxLayout.Y_AXIS));p.add(new JScrollPane(list),BorderLayout.CENTER);
        notice.setName("hoghm.check.notice");notice.setEditable(false);notice.setOpaque(false);notice.setLineWrap(true);notice.setWrapStyleWord(true);notice.setVisible(false);p.add(notice,BorderLayout.NORTH);
        JButton copy=new JButton("Copy");copy.setName("hoghm.check.copy");copy.addActionListener(e->CopyPasteManager.getInstance().setContents(new StringSelection(text())));p.add(copy,BorderLayout.SOUTH);p.setPreferredSize(new Dimension(700,420));return p;}
    private String text(){StringBuilder b=new StringBuilder();if(notice.isVisible())b.append(notice.getText()).append('\n');for(Model.DoctorLine line:lines)b.append(line.name()).append(" — ").append(line.ok()==null?"note":line.ok()?"ok":"problem").append(": ").append(Objects.toString(line.text(),"")).append('\n');return b.toString();}
    private void busy(){checking=true;for(Component row:list.getComponents())if(row instanceof Container c)for(Component child:c.getComponents())if(child instanceof JButton b)b.setEnabled(false);list.removeAll();JLabel waiting=new JLabel("Checking…");waiting.setName("hoghm.check.waiting");list.add(waiting);list.revalidate();list.repaint();}
    private void refresh(String failure){busy();service.diagnose(result->{if(isDisposed())return;checking=false;lines=result;notice.setText(Objects.toString(failure,""));notice.setVisible(failure!=null && !failure.isBlank());list.removeAll();int n=0;
        for(Model.DoctorLine line:lines){JPanel row=new JPanel(new BorderLayout(4,2)){@Override public Dimension getMaximumSize(){return new Dimension(Integer.MAX_VALUE,getPreferredSize().height);}};JTextArea text=new HoghmTextArea();text.setText(Objects.toString(line.name(),"")+" — "+(line.ok()==null?"note":line.ok()?"ok":"problem")+": "+Objects.toString(line.text(),""));text.setEditable(false);text.setOpaque(false);text.setLineWrap(true);text.setWrapStyleWord(true);text.setSize(line.fix()==null?660:580,Short.MAX_VALUE);row.add(text,BorderLayout.CENTER);  // with a width it knows how many lines it needs
            
            if(line.fix()!=null){JButton repair=new JButton("Repair");repair.setName("hoghm.check.repair."+(++n));row.add(repair,BorderLayout.EAST);repair.addActionListener(e->{if(checking || Messages.showYesNoDialog(project,"Check: "+Objects.toString(line.text(),"")+"\n\nRepair this now?","Repair",null)!=Messages.YES)return;busy();service.request(c->c.fix(Path.of(project.getBasePath()),line.fix()),Duration.ofSeconds(90),r->refresh(null),this::refresh);});}
            row.setAlignmentX(Component.LEFT_ALIGNMENT);list.add(row);
        }list.revalidate();list.repaint();});}
}
