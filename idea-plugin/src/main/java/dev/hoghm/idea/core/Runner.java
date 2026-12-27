package dev.hoghm.idea.core;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

/** All output is drained; callers invoke start/await away from the UI thread. */
public final class Runner {
    private Runner() {}
    /** Changes IDEA's environment into the one that the programs get. */
    public static volatile Consumer<java.util.Map<String,String>> environment=env->{};
    /** On Linux and macOS an IDE that was not started in a terminal doesn't know the user's PATH: shell is what a terminal would have.
        And an IDE on a server brings its own libraries and fonts. Another program, such as Python, can break with them. */
    public static void asInTerminal(java.util.Map<String,String> env,java.util.Map<String,String> shell,String ide) {
        env.putAll(shell);
        for(String name:List.of("LD_LIBRARY_PATH","DYLD_LIBRARY_PATH")) {
            String all=env.get(name); if(all==null) continue;
            String rest=java.util.Arrays.stream(all.split(":")).filter(x->!x.isEmpty() && !Path.of(x).startsWith(ide)).collect(java.util.stream.Collectors.joining(":"));
            if(rest.isEmpty()) env.remove(name); else env.put(name,rest);
        }
        env.remove("FONTCONFIG_FILE");
    }
    private static final int MAX_OUTPUT=8*1024*1024;
    public record Result(int exitCode, boolean timedOut, String stdout, String stderr, List<String> tail) {
        /** What went wrong in words that are never empty; null when all is well. */
        public String problem() {
            if(timedOut) return "The command timed out.";
            if(exitCode==0) return null;
            String words=stderr.isBlank()?stdout:stderr;
            return words.isBlank() ? "The command ended with code "+exitCode+" and said nothing. Perhaps the PC is short of memory. Please try again." : words;
        }
    }
    public static final class Handle implements AutoCloseable {
        private final Process process;
        private final Collector out,err;
        private final Thread outThread,errThread,inputThread;
        private Handle(Process p,String words,Consumer<String> listener) {
            process=p; out=new Collector(p.getInputStream(),listener); err=new Collector(p.getErrorStream(),null);
            outThread=thread("hoghm-stdout",out); errThread=thread("hoghm-stderr",err);
            inputThread=thread("hoghm-stdin",()->{
                try (OutputStream s=p.getOutputStream()) { if(words!=null) s.write(words.getBytes(StandardCharsets.UTF_8)); }
                catch(IOException ignored) { /* child can exit before reading */ }
            });
        }
        public boolean alive() { return process.isAlive(); }
        public long pid() { return process.pid(); }
        public Result await(Duration limit) throws InterruptedException {
            boolean ended=limit==null ? waitWithoutLimit() : process.waitFor(limit.toMillis(),TimeUnit.MILLISECONDS);
            if (!ended) { process.destroy(); if(!process.waitFor(2,TimeUnit.SECONDS)) { process.destroyForcibly(); process.waitFor(); } }
            outThread.join(3000); errThread.join(3000); inputThread.join(3000);
            return new Result(process.exitValue(),!ended,out.content(),err.content(),out.tailWith(err));
        }
        private boolean waitWithoutLimit() throws InterruptedException { process.waitFor(); return true; }
        @Override public void close() { if(process.isAlive()) process.destroyForcibly(); }
    }
    public static Handle start(List<String> command,Path directory,String words,Consumer<String> listener) throws IOException {
        if (System.getProperty("os.name", "").startsWith("Windows"))
            for (String arg:command) if (arg.indexOf('"')>=0) throw new IllegalArgumentException("Quotes in command arguments are unsupported; send text on stdin");
        ProcessBuilder b=new ProcessBuilder(command); b.directory(directory.toFile()); environment.accept(b.environment());
        b.environment().put("PYTHONUTF8","1"); b.environment().put("PYTHONIOENCODING","utf-8");
        return new Handle(b.start(),words,listener);
    }
    public static Result shortCommand(List<String> command,Path directory,String words,Duration limit)
            throws IOException,InterruptedException {
        try(Handle h=start(command,directory,words,null)) { return h.await(limit); }
    }
    private static Thread thread(String name,Runnable r) {
        Thread t=new Thread(r,name); t.setDaemon(true); t.start(); return t;
    }
    private static final class Collector implements Runnable {
        private final InputStream in; private final Consumer<String> listener;
        private final StringBuilder full=new StringBuilder(); private final ArrayDeque<String> tail=new ArrayDeque<>();
        private Collector(InputStream in,Consumer<String> listener) { this.in=in; this.listener=listener; }
        @Override public void run() {
            try (BufferedReader r=new BufferedReader(new InputStreamReader(in,StandardCharsets.UTF_8))) {
                String line; while((line=r.readLine())!=null) {
                    synchronized(this) {
                        if(full.length()<MAX_OUTPUT) full.append(line,0,Math.min(line.length(),MAX_OUTPUT-full.length())).append('\n');
                        tail.addLast(line.length()>8192 ? line.substring(0,8192)+"…" : line);
                        while(tail.size()>200) tail.removeFirst();
                    }
                    if(listener!=null) try { listener.accept(line); } catch(RuntimeException ignored) { /* keep draining */ }
                }
            } catch(IOException ignored) { /* process closed stream */ }
        }
        private synchronized String content() { return full.toString(); }
        private List<String> tailWith(Collector other) {
            List<String> lines=new ArrayList<>(); synchronized(this) { lines.addAll(tail); }
            synchronized(other) { lines.addAll(other.tail); }
            return List.copyOf(lines.subList(Math.max(0,lines.size()-200),lines.size()));
        }
    }
}


