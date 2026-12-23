package dev.hoghm.idea;

import com.intellij.openapi.project.Project;
import com.intellij.openapi.ui.DialogWrapper;
import java.awt.Dimension;
import java.util.Arrays;
import java.util.List;
import javax.swing.JComponent;
import javax.swing.JScrollPane;

/** Hoghm has found something private in a file that is to be saved: the user says what is hidden in it and what may stay. */
final class HoghmPrivate extends DialogWrapper {
    private final String said;
    private final HoghmTextArea hide=new HoghmTextArea(3,40), allow=new HoghmTextArea(3,40);

    HoghmPrivate(Project project,String said) {
        super(project,true);
        this.said=said.split("\\R\\s*For each one",2)[0];  // what follows that is said for the terminal
        setTitle("Before It Is Saved");
        setOKButtonText("Save");
        init();
    }

    @Override protected JComponent createCenterPanel() {
        Column all=new Column(6,4,4,4);
        all.add(new HoghmLabelArea(said.strip()));
        all.add(Ui.title("Hide these texts in the file, one on each line"));
        all.add(field(hide,"hoghm.private.hide"));
        all.add(Ui.title("These may stay as they are, one on each line"));
        all.add(field(allow,"hoghm.private.allow"));
        JScrollPane pane=Ui.scroll(all);
        pane.setPreferredSize(new Dimension(620,420));
        return pane;
    }

    private static JComponent field(HoghmTextArea a,String name) {
        a.inputStyle();
        a.setName(name);
        a.setLineWrap(true);
        JScrollPane pane=Ui.scroll(a);
        pane.setPreferredSize(new Dimension(560,70));
        return pane;
    }

    /** Hoghm's answer says that it has found something private. */
    static boolean found(String said) { return said!=null && said.contains("may be private"); }

    List<String> hide() { return lines(hide.getText()); }
    List<String> allow() { return lines(allow.getText()); }

    private static List<String> lines(String text) { return Arrays.stream(text.split("\\R")).map(String::strip).filter(x->!x.isEmpty()).toList(); }
}
