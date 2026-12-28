package dev.hoghm.idea;

import com.intellij.diff.*;
import com.intellij.diff.contents.DiffContent;
import com.intellij.diff.requests.SimpleDiffRequest;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.fileEditor.OpenFileDescriptor;
import com.intellij.openapi.fileTypes.FileTypeManager;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.vfs.LocalFileSystem;
import com.intellij.openapi.vfs.VirtualFile;
import com.intellij.ui.components.JBRadioButton;
import dev.hoghm.idea.core.Concern;
import java.io.IOException;
import java.nio.file.*;
import java.util.List;
import java.util.function.Consumer;
import javax.swing.*;

/** The places that a change concerns, what has been tried, and what one can decide. Every place opens in the editor, every change as a comparison of IDEA. */
final class HoghmConcerned {
    private final Project project;
    private final HoghmService service;
    private final Path run;
    private final Concern concern;

    HoghmConcerned(Project project,HoghmService service,String run,Concern concern) {
        this.project=project;
        this.service=service;
        this.run=Path.of(run);
        this.concern=concern;
    }

    /** decide: gets the words of the way that the user chooses; null when there is nothing to decide now. */
    void fill(Column body,Consumer<String> decide) {
        boolean stuck=concern.stuck() && decide!=null;
        Concern.Question q=concern.question();
        HoghmLabelArea head=HoghmLabelArea.large(stuck && q!=null?q.text():concern.headline());
        head.setName("hoghm.turn.text");
        body.add(head);
        if(stuck && q!=null) {
            HoghmLabelArea why=HoghmLabelArea.colored(q.why(),"grey");
            why.setName("hoghm.turn.why");
            body.add(why);
            ways(body,q.ways(),decide);
        }
        if(!concern.tries().isEmpty()) tries(body);
        body.add(target());
        Column list=new Column(3);
        list.setName("hoghm.concerned");
        int number=0;
        for(Concern.Place p:concern.places()) list.add(row(p,++number,decide!=null));
        if(number==0) list.add(Ui.hint("Nothing outside the tests uses it."));
        body.add(list);
        if(!concern.ide().isEmpty()) body.add(Ui.hint("Found with the index of "+concern.ide()));
    }

    private JComponent target() {
        Flow line=new Flow(8,Ui.hint(concern.changed()?"Changed:":"The change:"),Ui.link(Concern.brief(concern.name()),"hoghm.concerned.target",()->open(concern.file(),concern.line())));
        if(concern.changedFiles().contains(concern.file())) line.add(Ui.link("Show the change","hoghm.concerned.target.change",()->change(concern.file())));
        return line;
    }

    private JComponent row(Concern.Place p,int number,boolean asks) {
        boolean open="open".equals(p.state()) && concern.changed();
        String file=concern.changedFile(p);
        Flow line=new Flow(8,new JLabel(Ui.dot(open?"bad":"changed".equals(p.state()) || "fine".equals(p.state())?"good":"rests")),
            Ui.link(Concern.brief(p.name()),"hoghm.concerned.place."+number,()->open(p.file(),p.line())),Ui.hint(HoghmTurn.fileName(p.file())+":"+p.line()));
        line.setName("hoghm.concerned.row."+number);
        JLabel state=Ui.label(open?"nobody has looked at it":switch(p.state()) {
            case "changed" -> p.why();
            case "fine" -> "fine: "+p.why();
            default -> "";
        });
        state.setForeground(open?Ui.mood("bad"):Ui.grey());
        state.setName("hoghm.concerned.state."+number);
        if(!state.getText().isEmpty()) line.add(state);
        if("changed".equals(p.state()) && file!=null) line.add(Ui.link("Show the change","hoghm.concerned.change."+number,()->change(file)));
        if(open && asks) line.add(Ui.link("It is fine…","hoghm.concerned.fine."+number,()->fine(p)));
        return line;
    }

    private void tries(Column body) {
        Column all=new Column(3);
        all.setName("hoghm.concerned.tries");
        for(Concern.Try t:concern.tries()) {
            Flow line=new Flow(8,new JLabel(Ui.dot("bad")),Ui.label("Try "+t.number()));
            for(String file:t.files()) line.add(Ui.link(HoghmTurn.fileName(file),"hoghm.concerned.try."+t.number(),()->tried(t.number(),file)));
            all.add(line);
            HoghmLabelArea failed=HoghmLabelArea.mono(String.join("\n",t.failed()));
            failed.setName("hoghm.concerned.failed."+t.number());
            all.add(failed);
        }
        body.add(all);
    }

    private static void ways(Column body,List<String> ways,Consumer<String> decide) {
        ButtonGroup group=new ButtonGroup();
        Column all=new Column(4);
        int number=0;
        for(String way:ways) {
            JBRadioButton circle=new JBRadioButton();
            group.add(circle);
            circle.addActionListener(e->decide.accept(way));
            circle.getAccessibleContext().setAccessibleName(way);
            all.add(new Option(circle,"hoghm.concerned.way."+(++number),new HoghmLabelArea(way),null));
        }
        body.add(all);
    }

    private void fine(Concern.Place p) {
        String words=HoghmDialogs.words(project,"Why can "+Concern.brief(p.name())+" stay as it is?","It Is Fine");
        if(words!=null && !words.isBlank()) service.command(c->c.concernedFine(run,p.name()),words,error->{if(error!=null) service.showError(error);});
    }

    // ---- IDEA's own editor and comparison
    private Path now(String file) { return Path.of(concern.project()).resolve(file); }
    private Path kept(String which,String file) { return run.resolve("concerned").resolve(which).resolve(file); }

    void open(String file,int line) {
        later(now(file),f->new OpenFileDescriptor(project,f,Math.max(0,line-1),0).navigate(true));
    }

    /** Before the change on the left; on the right the file itself, which can be edited there. */
    void change(String file) {
        String before=read(kept("before",file));
        later(now(file),f->{
            DiffContentFactory contents=DiffContentFactory.getInstance();
            show(HoghmTurn.fileName(file),contents.create(project,before,f.getFileType()),contents.create(project,f),"Before","Now");
        });
    }

    void tried(int number,String file) {
        var type=FileTypeManager.getInstance().getFileTypeByFileName(HoghmTurn.fileName(file));
        DiffContentFactory contents=DiffContentFactory.getInstance();
        show(HoghmTurn.fileName(file)+", try "+number,contents.create(project,read(kept("before",file)),type),contents.create(project,read(kept("try-"+number,file)),type),"Before","Try "+number);
    }

    private void show(String title,DiffContent left,DiffContent right,String leftName,String rightName) {
        DiffManager.getInstance().showDiff(project,new SimpleDiffRequest(title,left,right,leftName,rightName));
    }

    private static String read(Path file) {
        try { return Files.isRegularFile(file)?Files.readString(file).replace("\r\n","\n"):""; }
        catch(IOException e) { return ""; }
    }

    private void later(Path path,Consumer<VirtualFile> then) {
        ApplicationManager.getApplication().executeOnPooledThread(()->{
            VirtualFile f=Files.isRegularFile(path)?LocalFileSystem.getInstance().refreshAndFindFileByNioFile(path):null;
            if(f==null) service.showError("File not found: "+path);
            else ApplicationManager.getApplication().invokeLater(()->{if(!project.isDisposed()) then.accept(f);});
        });
    }
}
