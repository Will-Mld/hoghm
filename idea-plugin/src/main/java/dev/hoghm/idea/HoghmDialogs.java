package dev.hoghm.idea;

import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.application.ModalityState;
import com.intellij.openapi.fileChooser.FileChooserDescriptorFactory;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.DialogWrapper;
import com.intellij.openapi.ui.Messages;
import com.intellij.openapi.ui.TextFieldWithBrowseButton;
import com.intellij.ui.components.JBLabel;
import com.intellij.ui.components.JBScrollPane;
import dev.hoghm.idea.core.*;
import javax.swing.*;
import javax.swing.event.*;
import java.awt.*;
import java.nio.file.Path;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.atomic.AtomicLong;

final class HoghmDialogs {
    private HoghmDialogs() {}
    static String byHand(Project project,Model.Step step) {
        java.util.List<String> paths=TurnRules.resultPaths(step);
        String prompt="Describe what you did."+(paths.isEmpty()?"":" Result files that must exist:\n"+String.join("\n",paths));
        return Messages.showMultilineInputDialog(project,prompt,"I did it by hand","",null,null);
    }
    static String words(Project project,String question,String title) { return Messages.showInputDialog(project,question,title,null); }
    static void start(Project project,HoghmService service) {new Start(project,service).show();}
    static final class Start extends DialogWrapper {
        private final Project project;
        private final HoghmService service;
        private final TextFieldWithBrowseButton plan=new TextFieldWithBrowseButton(), folder=new TextFieldWithBrowseButton();
        private final JCheckBox test=new JCheckBox("Test agents only (no model is used)",true);
        private final JTextArea result=new HoghmTextArea(2,50);
        private final HoghmPicture preview=new HoghmPicture();
        private final AtomicLong generation=new AtomicLong();
        private final javax.swing.Timer timer;
        private boolean ready;
        Start(Project project,HoghmService service) {
            super(project,false);this.project=project;this.service=service;
            setTitle("Start Hoghm");setOKButtonText("Start");
            plan.getTextField().setName("hoghm.plan");folder.getTextField().setName("hoghm.folder");test.setName("hoghm.test");result.setName("hoghm.check");
            plan.addBrowseFolderListener(project,FileChooserDescriptorFactory.singleFile());
            folder.addBrowseFolderListener(project,FileChooserDescriptorFactory.singleDir());
            folder.setText(Objects.toString(project.getBasePath(),""));
            timer=new javax.swing.Timer(500,e->check());timer.setRepeats(false);
            DocumentListener changed=new DocumentListener(){private void go(){ready=false;generation.incrementAndGet();getOKAction().setEnabled(false);timer.restart();}public void insertUpdate(DocumentEvent e){go();}public void removeUpdate(DocumentEvent e){go();}public void changedUpdate(DocumentEvent e){go();}};
            plan.getTextField().getDocument().addDocumentListener(changed);folder.getTextField().getDocument().addDocumentListener(changed);
            init();getOKAction().setEnabled(false);
        }
        @Override protected JComponent createCenterPanel() {
            JPanel main=new JPanel(new BorderLayout(5,5)),form=new JPanel(new GridLayout(0,1,4,3));
            var data=HoghmSettings.get().getState();
            if(data.recentPlans!=null && !data.recentPlans.isBlank()) {JComboBox<String> recent=new JComboBox<>(data.recentPlans.split("\n"));recent.putClientProperty("html.disable",Boolean.TRUE);recent.setRenderer((list,value,index,selected,focus)->{JBLabel l=new JBLabel();l.putClientProperty("html.disable",Boolean.TRUE);l.setText(Objects.toString(value,""));l.setOpaque(true);l.setBackground(selected?list.getSelectionBackground():list.getBackground());l.setForeground(selected?list.getSelectionForeground():list.getForeground());return l;});recent.addActionListener(e->plan.setText(Objects.toString(recent.getSelectedItem(),"")));form.add(new JBLabel("Recent plans"));form.add(recent);}
            form.add(new JBLabel("Plan (*.scenario.json)"));form.add(plan);form.add(new JBLabel("Project folder"));form.add(folder);form.add(test);form.add(new JBLabel("Real agents use your own accounts."));
            result.setEditable(false);result.setLineWrap(true);result.setWrapStyleWord(true);JBScrollPane resultPane=new JBScrollPane(result);resultPane.setBorder(BorderFactory.createEmptyBorder());resultPane.setPreferredSize(new Dimension(650,90));
            JBScrollPane picture=new JBScrollPane(preview);picture.setBorder(BorderFactory.createEmptyBorder());picture.setPreferredSize(new Dimension(650,160));JPanel lower=new JPanel(new BorderLayout(5,5));lower.add(resultPane,BorderLayout.NORTH);lower.add(picture,BorderLayout.CENTER);
            main.add(form,BorderLayout.NORTH);main.add(lower,BorderLayout.CENTER);return main;
        }
        private void check() {
            String file=plan.getText().trim(), target=folder.getText().trim();long id=generation.incrementAndGet();ready=false;getOKAction().setEnabled(false);
            if(!file.endsWith(".scenario.json")){result.setText(file.isBlank()?"Choose a plan.":"Choose a .scenario.json plan.");preview.setView(null);return;}
            result.setText("Checking…");
            ApplicationManager.getApplication().executeOnPooledThread(()->{Model.Check parsed=null;String failure=null;
                try {var data=HoghmSettings.get().getState();Commands c=HoghmSettings.commands(data);
                    Runner.Result r=Runner.shortCommand(c.check(Path.of(file),Path.of(target)),c.workingDirectory(),null,Duration.ofSeconds(15));
                    if(r.exitCode()!=0)failure=r.stderr();else parsed=Parser.check(r.stdout());
                } catch(Exception ex){failure=Objects.toString(ex.getMessage(),ex.toString());}
                Model.Check value=parsed;String err=failure;
                ApplicationManager.getApplication().invokeLater(()->{if(isDisposed()||generation.get()!=id)return;
                    if(err!=null){result.setText(err);preview.setView(null);} else {result.setText((value.valid()?"The plan is fine.":String.join("\n",value.errors()))+(value.warnings().isEmpty()?"":"\n"+String.join("\n",value.warnings())));preview.setView(value.view());ready=value.valid();getOKAction().setEnabled(ready);}
                },ModalityState.any());
            });
        }
        @Override protected void doOKAction() {
            if(!ready)return;timer.stop();String file=plan.getText().trim();var data=HoghmSettings.get().getState();java.util.List<String> recent=new ArrayList<>();recent.add(file);
            for(String x:Objects.toString(data.recentPlans,"").split("\n"))if(!x.isBlank()&&!x.equals(file)&&recent.size()<10)recent.add(x);data.recentPlans=String.join("\n",recent);
            service.startPlan(Path.of(file),Path.of(folder.getText().trim()),test.isSelected());super.doOKAction();
        }
        @Override public void dispose(){timer.stop();generation.incrementAndGet();super.dispose();}
    }
}




