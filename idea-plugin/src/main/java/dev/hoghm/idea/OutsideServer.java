package dev.hoghm.idea;

import com.google.gson.*;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.*;

/** The outside door of the panel (OUTSIDE.md): HTTP on 127.0.0.1 only, a new token at each start, no Origin, the right Host. What a call does is the business of Ide. */
final class OutsideServer {
    /** One call: what a person could do in the panel. Returns a JsonElement, or byte[] for a PNG. */
    interface Ide { Object call(String method,String route,Map<String,String> query,JsonObject body) throws Refused; }
    static final class Refused extends Exception {
        final int code;
        Refused(int code,String why) { super(why); this.code=code; }
    }
    private static final int MOST=1<<20;
    private final HttpServer server;
    private final String token;
    private final Path file;
    private final ExecutorService threads=Executors.newFixedThreadPool(2,r->{Thread t=new Thread(r,"hoghm-outside");t.setDaemon(true);return t;});

    /** Starts at once; folder gets ide-PID.json. */
    OutsideServer(Ide ide,Path folder,String version) throws IOException {
        byte[] secret=new byte[32];
        new SecureRandom().nextBytes(secret);
        token=HexFormat.of().formatHex(secret);
        server=HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(),0),0);
        server.setExecutor(threads);
        server.createContext("/",x->answer(x,ide));
        server.start();
        long pid=ProcessHandle.current().pid();
        JsonObject o=new JsonObject();
        o.addProperty("port",port());
        o.addProperty("token",token);
        o.addProperty("pid",pid);
        o.addProperty("version",version);
        o.addProperty("started",Instant.now().toString());
        Files.createDirectories(folder);
        file=folder.resolve("ide-"+pid+".json");
        Path part=folder.resolve("ide-"+pid+".json.tmp");
        Files.writeString(part,o.toString(),StandardCharsets.UTF_8);
        try { Files.move(part,file,StandardCopyOption.REPLACE_EXISTING,StandardCopyOption.ATOMIC_MOVE); }
        catch(IOException e) { Files.deleteIfExists(part); stop(); throw e; }
    }

    int port() { return server.getAddress().getPort(); }
    Path file() { return file; }

    void stop() {
        server.stop(0);
        threads.shutdownNow();
        try { if(file!=null) Files.deleteIfExists(file); } catch(IOException ignored) { /* a file that Windows keeps open goes with the next start */ }
    }

    /** The checks come first; no web page and nobody without the token gets anything. */
    private void answer(HttpExchange x,Ide ide) throws IOException {
        try(x) {
            String host=Objects.toString(x.getRequestHeaders().getFirst("Host"),"").toLowerCase(Locale.ROOT);
            if(x.getRequestHeaders().containsKey("Origin") || !(host.equals("127.0.0.1:"+port()) || host.equals("localhost:"+port()))) { send(x,403,error("Only programs on this PC, not web pages.")); return; }
            String auth=Objects.toString(x.getRequestHeaders().getFirst("Authorization"),"");
            if(!auth.startsWith("Bearer ") || !MessageDigest.isEqual(auth.substring(7).trim().getBytes(StandardCharsets.UTF_8),token.getBytes(StandardCharsets.UTF_8))) { send(x,401,error("The token is missing or wrong.")); return; }
            String path=x.getRequestURI().getPath();
            if(!path.startsWith("/v1/")) { send(x,404,error("No such call: "+path)); return; }
            JsonObject body=new JsonObject();
            if("POST".equals(x.getRequestMethod())) {
                byte[] in=x.getRequestBody().readNBytes(MOST+1);
                if(in.length>MOST) { send(x,413,error("Too much.")); return; }
                String text=new String(in,StandardCharsets.UTF_8).strip();
                if(!text.isEmpty()) {
                    try { body=JsonParser.parseString(text).getAsJsonObject(); }
                    catch(RuntimeException e) { send(x,400,error("The body is not a JSON object.")); return; }
                }
            }
            else if(!"GET".equals(x.getRequestMethod())) { send(x,405,error("GET or POST.")); return; }
            Object out;
            try { out=ide.call(x.getRequestMethod(),path.substring(4),query(x.getRequestURI().getRawQuery()),body); }
            catch(Refused r) { send(x,r.code,error(r.getMessage())); return; }
            catch(RuntimeException e) { send(x,500,error(Objects.toString(e.getMessage(),e.toString()))); return; }
            if(out instanceof byte[] png) send(x,200,"image/png",png);
            else send(x,200,(JsonElement)out);
        }
    }

    static Map<String,String> query(String raw) {
        Map<String,String> out=new LinkedHashMap<>();
        if(raw==null || raw.isEmpty()) return out;
        for(String pair:raw.split("&")) {
            int at=pair.indexOf('=');
            String key=URLDecoder.decode(at<0?pair:pair.substring(0,at),StandardCharsets.UTF_8), value=at<0?"":URLDecoder.decode(pair.substring(at+1),StandardCharsets.UTF_8);
            out.put(key,value);
        }
        return out;
    }

    static JsonObject error(String why) {
        JsonObject o=new JsonObject();
        o.addProperty("error",why);
        return o;
    }

    private static void send(HttpExchange x,int code,JsonElement json) throws IOException { send(x,code,"application/json; charset=utf-8",json.toString().getBytes(StandardCharsets.UTF_8)); }

    private static void send(HttpExchange x,int code,String type,byte[] data) throws IOException {
        x.getResponseHeaders().set("Content-Type",type);
        x.getResponseHeaders().set("Cache-Control","no-store");
        x.sendResponseHeaders(code,data.length==0?-1:data.length);
        if(data.length>0) try(OutputStream o=x.getResponseBody()) { o.write(data); }
    }
}
