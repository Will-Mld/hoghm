package dev.hoghm.idea;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.vfs.*;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.stream.Stream;

/** A project that is a demo itself: its folder .hoghm-demo has demo.json {about, plan, fresh: [folders]} and, in start, these folders as they are before the demo. */
final class HoghmDemoHere {
    private final Path project, home;
    private final HoghmService service;
    private final JsonObject demo;

    HoghmDemoHere(Path project,HoghmService service) {
        this.project=project;
        this.service=service;
        home=project.resolve(".hoghm-demo");
        JsonObject found=null;
        try { if(Files.isRegularFile(home.resolve("demo.json"))) found=JsonParser.parseString(Files.readString(home.resolve("demo.json"))).getAsJsonObject(); }
        catch(IOException | RuntimeException ignored) { /* then it is an ordinary project */ }
        demo=found;
    }

    boolean there() { return demo!=null; }
    /** What to look at when this step shows something; when: "waits" or "done". */
    List<String> look(String step,boolean waits) {
        List<String> out=new ArrayList<>();
        if(demo!=null && demo.get("look") instanceof JsonObject o && o.get(step+(waits?" waits":" done")) instanceof JsonArray a) for(JsonElement e:a) out.add(e.getAsString());
        return out;
    }
    String about() { return demo.get("about").getAsString(); }

    /** Puts the demo's own folders back to the beginning, and starts its plan with test agents. */
    void play() {
        ApplicationManager.getApplication().executeOnPooledThread(()->{
            try {
                for(JsonElement e:demo.getAsJsonArray("fresh")) {
                    String name=e.getAsString();
                    Path from=home.resolve("start").resolve(name), to=project.resolve(name);
                    if(!name.matches("[A-Za-z0-9_-]+") || !Files.isDirectory(from)) throw new IOException("The demo is not complete: "+name);
                    fresh(from,to);
                }
                VirtualFile root=LocalFileSystem.getInstance().refreshAndFindFileByNioFile(project);
                if(root!=null) VfsUtil.markDirtyAndRefresh(true,true,true,root);
                service.startPlan(home.resolve("plan").resolve(demo.get("plan").getAsString()),project,true);
            } catch(IOException | RuntimeException e) { service.showError("The demo can't start: "+Objects.toString(e.getMessage(),e.toString())); }
        });
    }

    private static void fresh(Path from,Path to) throws IOException {
        Set<Path> wanted=new HashSet<>();
        try(Stream<Path> all=Files.walk(from)) {
            for(Path p:all.toList()) {
                Path t=to.resolve(from.relativize(p).toString());
                wanted.add(t);
                if(Files.isDirectory(p)) Files.createDirectories(t);
                else if(!Files.exists(t) || Files.mismatch(p,t)>=0) Files.copy(p,t,StandardCopyOption.REPLACE_EXISTING);
            }
        }
        try(Stream<Path> all=Files.walk(to)) {
            for(Path p:all.sorted(Comparator.reverseOrder()).toList()) if(!wanted.contains(p)) Files.deleteIfExists(p);
        }
    }
}
