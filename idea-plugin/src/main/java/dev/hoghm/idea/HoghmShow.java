package dev.hoghm.idea;

import com.intellij.diff.*;
import com.intellij.diff.contents.DiffContent;
import com.intellij.diff.requests.SimpleDiffRequest;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.fileEditor.OpenFileDescriptor;
import com.intellij.openapi.fileTypes.FileType;
import com.intellij.openapi.fileTypes.FileTypeManager;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.vfs.LocalFileSystem;
import com.intellij.openapi.vfs.VirtualFile;
import com.intellij.ui.components.JBRadioButton;
import dev.hoghm.idea.core.Show;
import java.io.IOException;
import java.nio.file.*;
import java.util.List;
import java.util.Objects;
import java.util.function.Consumer;
import javax.swing.*;

/** Draws what a step shows. Every place opens in the editor, every change as a comparison of IDEA; only files of the project and of the run can be opened. */
final class HoghmShow {
    private final Project project;
    private final HoghmService service;
    private final Path run, folder;
    private final String step;
    private final Show show;

    HoghmShow(Project project,HoghmService service,String run,String step,Show show) {
        this.project=project;
        this.service=service;
        this.run=Path.of(run).normalize();
        this.step=step;
        this.show=show;
        folder=Path.of(Objects.toString(project.getBasePath(),".")).normalize();
    }

    /** decide: gets the words of a choice; null when there is nothing to decide now. */
    void fill(Column body,Consumer<String> decide) {
        HoghmLabelArea head=HoghmLabelArea.large(show.title());
        head.setName("hoghm.turn.text");
        body.add(head);
        List<String> look=new HoghmDemoHere(folder,service).look(step,decide!=null);
        if(decide==null && show.waits()) look=List.of();  // it is still going on
        if(!look.isEmpty()) {
            StringBuilder list=new StringBuilder("What to look at in this demo:");
            for(int i=0;i<look.size();i++) list.append('\n').append(i+1).append(". ").append(look.get(i));
            HoghmLabelArea hint=new HoghmLabelArea(list.toString());
            hint.setName("hoghm.show.look");
            body.add(hint);
        }
        Column all=new Column(4);
        all.setName("hoghm.show");
        int number=0;
        for(Show.Block b:show.blocks()) {
            JComponent part;
            if(b.row()!=null) part=row(b.row(),++number,decide!=null);
            else if(!b.choices().isEmpty()) {
                if(decide==null) continue;
                part=choices(b.choices(),decide);
            }
            else part=switch(b.kind()) {
                case "mono" -> HoghmLabelArea.mono(b.text());
                case "hint" -> HoghmLabelArea.colored(b.text(),"grey");
                default -> new HoghmLabelArea(b.text());
            };
            if(b.in()>0) {
                Column moved=new Column(0,0,0,0);
                moved.setBorder(BorderFactory.createEmptyBorder(0,Math.min(4,b.in())*20,0,0));
                moved.add(part);
                part=moved;
            }
            all.add(part);
        }
        body.add(all);
    }

    private JComponent row(Show.Row r,int number,boolean asks) {
        Flow line=new Flow(8);
        line.setName("hoghm.show.row."+number);
        if(!r.mood().isEmpty()) line.add(new JLabel(Ui.dot(r.mood())));
        if(r.file().isEmpty()) line.add(Ui.label(r.text()));
        else {
            line.add(Ui.link(r.text(),"hoghm.show.place."+number,()->open(r.file(),r.line())));
            line.add(Ui.hint(HoghmTurn.fileName(r.file())+":"+r.line()));
        }
        if(!r.note().isEmpty()) {
            JComponent note=r.note().length()>60?HoghmLabelArea.colored(r.note(),"grey"):Ui.label(r.note());
            note.setForeground("bad".equals(r.mood())?Ui.mood("bad"):Ui.grey());
            note.setName("hoghm.show.note."+number);
            line.add(note);
        }
        boolean one=r.compare().size()==1;
        for(Show.Compare c:r.compare()) line.add(Ui.link(one?"Show the change":HoghmTurn.fileName(c.file()),"hoghm.show.compare."+number,()->compare(c)));
        if(asks && r.say()!=null) line.add(Ui.link(r.say().label(),"hoghm.show.say."+number,()->say(r.say())));
        if(asks && !r.stop().isEmpty() && project.getService(Stopper.class)!=null) {
            var stop=Ui.link("Stop there in the debugger","hoghm.show.stop."+number,()->later(inside(folder,r.file()),f->project.getService(Stopper.class).stop(run,step,r.stop(),f,r.line())));
            stop.setToolTipText("Runs the tests in IDEA's debugger. It stops at this line, and you see the values");
            line.add(stop);
        }
        return line;
    }

    private static JComponent choices(List<String> choices,Consumer<String> decide) {
        ButtonGroup group=new ButtonGroup();
        Column all=new Column(4);
        int number=0;
        for(String way:choices) {
            JBRadioButton circle=new JBRadioButton();
            group.add(circle);
            circle.addActionListener(e->decide.accept(way));
            circle.getAccessibleContext().setAccessibleName(way);
            all.add(new Option(circle,"hoghm.show.choice."+(++number),new HoghmLabelArea(way),null));
        }
        return all;
    }

    private void say(Show.Say say) {
        String words=HoghmDialogs.words(project,say.ask(),"It Can Stay");
        if(words!=null && !words.isBlank()) service.command(c->c.placeFine(run,step,say.id()),words,error->{if(error!=null) service.showError(error);});
    }

    // ---- IDEA's own editor and comparison
    /** The file, or null when it would lie outside the folder. */
    private static Path inside(Path folder,String file) {
        try {
            Path p=folder.resolve(file).normalize();
            return p.startsWith(folder)?p:null;
        } catch(InvalidPathException e) { return null; }
    }

    private void open(String file,int line) {
        later(inside(folder,file),f->new OpenFileDescriptor(project,f,Math.max(0,line-1),0).navigate(true));
    }

    /** With the file itself on the right, one can edit it there. */
    private void compare(Show.Compare c) {
        String name=HoghmTurn.fileName(c.file()), left=read(inside(run,c.left()));
        DiffContentFactory contents=DiffContentFactory.getInstance();
        if(!c.right().isEmpty()) {
            FileType type=FileTypeManager.getInstance().getFileTypeByFileName(name);
            draw(name+", "+c.rightName(),contents.create(project,left,type),contents.create(project,read(inside(run,c.right())),type),c);
        }
        else later(inside(folder,c.file()),f->draw(name,contents.create(project,left,f.getFileType()),contents.create(project,f),c));
    }

    private void draw(String title,DiffContent left,DiffContent right,Show.Compare c) {
        DiffManager.getInstance().showDiff(project,new SimpleDiffRequest(title,left,right,c.leftName(),c.rightName()));
    }

    private static String read(Path file) {
        try { return file!=null && Files.isRegularFile(file)?Files.readString(file).replace("\r\n","\n"):""; }
        catch(IOException e) { return ""; }
    }

    private void later(Path path,Consumer<VirtualFile> then) {
        ApplicationManager.getApplication().executeOnPooledThread(()->{
            VirtualFile f=path!=null && Files.isRegularFile(path)?LocalFileSystem.getInstance().refreshAndFindFileByNioFile(path):null;
            if(f==null) service.showError("This file is not there: "+Objects.toString(path,"it lies outside the project"));
            else ApplicationManager.getApplication().invokeLater(()->{if(!project.isDisposed()) then.accept(f);},com.intellij.openapi.application.ModalityState.nonModal());  // the action may save files: IDEA allows that only here
        });
    }
}
