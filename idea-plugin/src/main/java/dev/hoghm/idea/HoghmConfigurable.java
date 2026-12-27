package dev.hoghm.idea;

import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.application.ModalityState;
import com.intellij.openapi.fileChooser.FileChooser;
import com.intellij.openapi.fileChooser.FileChooserDescriptorFactory;
import com.intellij.openapi.options.Configurable;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.TextFieldWithBrowseButton;
import com.intellij.ui.components.JBLabel;
import dev.hoghm.idea.core.*;
import java.awt.*;
import java.nio.file.Path;
import java.time.Duration;
import java.util.*;
import java.util.List;
import java.util.concurrent.atomic.AtomicLong;
import javax.swing.*;

public final class HoghmConfigurable implements Configurable {
    private final Project project;
    private final JTextField python=new JTextField(35), folder=new JTextField(35);
    private final TextFieldWithBrowseButton home=new TextFieldWithBrowseButton();
    private final DefaultListModel<String> alsoModel=new DefaultListModel<>();private final JList<String> also=new JList<>(alsoModel);
    private List<String> alsoPaths=List.of();private final AtomicLong generation=new AtomicLong();
    private final HoghmLabelArea result=new HoghmLabelArea();
    private final JCheckBox outside=new JCheckBox("Let programs on this PC use this panel (for tests and videos)");
    public HoghmConfigurable(Project project) {this.project=project;}
    @Override public String getDisplayName(){return "Hoghm";}
    @Override public JComponent createComponent() {
        home.getTextField().setName("hoghm.settings.home");home.addBrowseFolderListener(project,FileChooserDescriptorFactory.singleDir());
        also.setName("hoghm.settings.also");also.setSelectionMode(ListSelectionModel.SINGLE_SELECTION);
        JPanel panel=new JPanel(new GridBagLayout());GridBagConstraints c=new GridBagConstraints();c.insets=new Insets(3,4,3,4);c.anchor=GridBagConstraints.WEST;c.fill=GridBagConstraints.HORIZONTAL;c.weightx=1;c.gridx=0;c.gridy=0;
        panel.add(plain("Hoghm home (blank = the folder .hoghm of your user)"),c);c.gridy++;panel.add(home,c);
        c.gridy++;panel.add(hint("Hoghm, its helpers and your own Library live here. All projects share it."),c);
        c.gridy++;panel.add(plain("Further homes"),c);c.gridy++;JScrollPane list=new JScrollPane(also);list.setName("hoghm.settings.also.scroll");list.setPreferredSize(new Dimension(400,75));list.setMinimumSize(new Dimension(0,60));c.fill=GridBagConstraints.BOTH;c.weighty=1;panel.add(list,c);
        c.weighty=0;c.fill=GridBagConstraints.HORIZONTAL;c.gridy++;JPanel actions=new JPanel(new FlowLayout(FlowLayout.LEFT,3,0));JButton add=new JButton("Add…"),drop=new JButton("Remove");add.setName("hoghm.settings.also.add");drop.setName("hoghm.settings.also.drop");actions.add(add);actions.add(drop);panel.add(actions,c);
        c.gridy++;panel.add(hint("Their Libraries are used too, for example a team's one on a shared drive."),c);
        c.gridy++;panel.add(plain("For work on Hoghm itself"),c);c.gridy++;panel.add(plain(HoghmSettings.WINDOWS?"Python program (blank = the one that comes with Hoghm)":"Python program, 3.10 or newer (blank = Hoghm finds it)"),c);c.gridy++;panel.add(python,c);
        c.gridy++;panel.add(plain("Program folder (blank = the one in the home)"),c);c.gridy++;panel.add(folder,c);
        c.gridy++;outside.setName("hoghm.settings.outside");outside.setToolTipText("A program on this PC can then see the panel and press its buttons, as you do. Web pages can't. Off when not needed");panel.add(outside,c);
        c.gridy++;panel.add(hint(OutsideService.forced()?"On: IDEA was started with -Dhoghm.outside=on.":"Such a program finds its key in the folder “outside” of the Hoghm home."),c);
        c.gridy++;JButton check=new JButton("Check");check.setName("hoghm.settings.check");c.fill=GridBagConstraints.NONE;panel.add(check,c);c.gridy++;c.fill=GridBagConstraints.HORIZONTAL;result.setName("hoghm.settings.result");panel.add(result,c);
        panel.addComponentListener(new java.awt.event.ComponentAdapter(){@Override public void componentResized(java.awt.event.ComponentEvent e){result.revalidate();panel.revalidate();}});
        check.addActionListener(e->load(null,null));add.addActionListener(e->{var f=FileChooser.chooseFile(FileChooserDescriptorFactory.singleDir(),project,null);if(f!=null)load("add",f.toNioPath());});
        drop.addActionListener(e->{int i=also.getSelectedIndex();if(i>=0 && i<alsoPaths.size())load("drop",Path.of(alsoPaths.get(i)));});
        reset();return panel;
    }
    private static JBLabel plain(String text){JBLabel l=new JBLabel();l.putClientProperty("html.disable",Boolean.TRUE);l.setText(text);return l;}
    private static JBLabel hint(String text){JBLabel l=plain(text);l.setForeground(UIManager.getColor("Label.disabledForeground"));l.setFont(l.getFont().deriveFont(Math.max(9f,l.getFont().getSize2D()-1)));return l;}
    private HoghmSettings.Data inputs(){HoghmSettings.Data d=new HoghmSettings.Data();d.home=home.getText().trim();d.python=python.getText().trim();d.folder=folder.getText().trim();return d;}
    private void load(String action,Path path) {
        HoghmSettings.Data data=inputs();long id=generation.incrementAndGet();result.setText("Checking…");
        ApplicationManager.getApplication().executeOnPooledThread(()->{Model.Home state=null;String error=null,note=null;
            try{Commands c=HoghmSettings.commands(data);var args=action==null?c.homeShow():"add".equals(action)?c.homeAdd(path):c.homeDrop(path);Runner.Result r=Runner.shortCommand(args,c.workingDirectory(),null,Duration.ofSeconds(15));if(r.problem()!=null)throw new IllegalStateException(r.problem());state=Parser.home(r.stdout());note=HoghmSettings.note(data);}
            catch(Exception ex){error=Objects.toString(ex.getMessage(),ex.toString());}
            Model.Home value=state;String problem=error,installNote=note;ApplicationManager.getApplication().invokeLater(()->{if(id!=generation.get())return;if(problem!=null){result.setText(problem);return;}
                alsoPaths=value.also();alsoModel.clear();for(String x:alsoPaths)alsoModel.addElement(x+(value.missing().contains(x)?" (not there now)":""));
                result.setText("Home: "+Objects.toString(value.home(),"")+"\nVersion: "+Objects.toString(value.version(),"")+"\nProgram: "+Objects.toString(value.app(),"")+(installNote==null?"":"\n"+installNote));
            },ModalityState.any());
        });
    }
    @Override public boolean isModified(){var d=HoghmSettings.get().getState();return !python.getText().equals(Objects.toString(d.python,"")) || !folder.getText().equals(Objects.toString(d.folder,"")) || !home.getText().equals(Objects.toString(d.home,"")) || outside.isSelected()!=(d.outside || OutsideService.forced());}
    @Override public void apply(){var d=HoghmSettings.get().getState();d.python=python.getText().trim();d.folder=folder.getText().trim();d.home=home.getText().trim();if(!OutsideService.forced())d.outside=outside.isSelected();OutsideService.get().apply();}
    @Override public void reset(){var d=HoghmSettings.get().getState();python.setText(Objects.toString(d.python,""));folder.setText(Objects.toString(d.folder,""));home.setText(Objects.toString(d.home,""));outside.setSelected(d.outside || OutsideService.forced());outside.setEnabled(!OutsideService.forced());load(null,null);}
    @Override public void disposeUIResources(){generation.incrementAndGet();}
}
