package dev.hoghm.idea;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.application.ModalityState;
import com.intellij.openapi.fileEditor.FileDocumentManager;
import com.intellij.openapi.progress.ProcessCanceledException;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.vfs.*;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executor;

/** A step of a run asks what IDEA knows: RUN/ide/ask-ID.json. The answer goes beside it, as answer-ID.json. */
final class IndexAnswers {
    private final Project project;
    private final Set<Path> known=ConcurrentHashMap.newKeySet();

    IndexAnswers(Project project) { this.project=project; }

    void look(Path run,Executor worker) {
        Path folder=run.resolve("ide");
        if(!Files.isDirectory(folder)) return;
        try(DirectoryStream<Path> asks=Files.newDirectoryStream(folder,"ask-*.json")) {
            for(Path ask:asks) {
                Path answer=ask.resolveSibling(ask.getFileName().toString().replaceFirst("ask-","answer-"));
                if(!Files.exists(answer) && known.add(ask)) worker.execute(()->answer(ask,answer));
            }
        } catch(IOException | DirectoryIteratorException ignored) { /* the next look sees it */ }
    }

    private void answer(Path ask,Path answer) {
        JsonObject said;
        try {
            JsonObject question=JsonParser.parseString(Files.readString(ask)).getAsJsonObject();
            said="concerned".equals(question.get("ask").getAsString())?concerned(question):CodeIndex.no("This Hoghm plugin doesn't know the question.");
        } catch(ProcessCanceledException | IOException e) {
            known.remove(ask);  // once more at the next look
            return;
        } catch(RuntimeException e) { said=CodeIndex.no(Objects.toString(e.getMessage(),e.toString())); }
        try {
            Path half=answer.resolveSibling(answer.getFileName()+".tmp");
            Files.writeString(half,said.toString());
            Files.move(half,answer,StandardCopyOption.ATOMIC_MOVE);
        } catch(IOException e) { known.remove(ask); }
    }

    private static List<String> strings(JsonObject o,String key) {
        List<String> out=new ArrayList<>();
        for(var e:o.getAsJsonArray(key)) out.add(e.getAsString());
        return out;
    }

    private JsonObject concerned(JsonObject question) {
        CodeIndex index=project.getService(CodeIndex.class);
        if(index==null) return CodeIndex.no("The Java plugin is switched off, or this IDE has none.");
        Path folder=Path.of(Objects.toString(project.getBasePath(),"."));
        ApplicationManager.getApplication().invokeAndWait(()->FileDocumentManager.getInstance().saveAllDocuments(),ModalityState.nonModal());  // what the user has just typed counts too
        VirtualFile root=LocalFileSystem.getInstance().refreshAndFindFileByNioFile(folder);
        if(root==null) return CodeIndex.no("IDEA doesn't see the folder of this project.");
        VfsUtil.markDirtyAndRefresh(false,true,true,root);  // agents write files behind IDEA's back
        return index.concerned(Path.of(question.get("before").getAsString()),strings(question,"files"),strings(question,"names"),root.toNioPath());
    }
}
