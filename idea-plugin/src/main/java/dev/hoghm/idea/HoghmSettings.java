package dev.hoghm.idea;

import com.intellij.openapi.application.ApplicationManager;
import com.intellij.openapi.application.PathManager;
import com.intellij.openapi.components.*;
import dev.hoghm.idea.core.*;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;

@State(name="HoghmSettings", storages=@Storage(value="hoghm.xml", roamingType=RoamingType.DISABLED))
public final class HoghmSettings implements PersistentStateComponent<HoghmSettings.Data> {
    public static final class Data { public String python="",folder="",home="",recentPlans=""; public boolean outside; }
    private Data data=new Data();
    private static final Map<Path,Model.Home> installed=new HashMap<>();
    public static HoghmSettings get() {return ApplicationManager.getApplication().getService(HoghmSettings.class);}
    @Override public Data getState(){return data;}
    @Override public void loadState(Data state){data=state;}
    public static final boolean WINDOWS=com.intellij.openapi.util.SystemInfo.isWindows;
    static { if(!WINDOWS) Runner.environment=env->Runner.asInTerminal(env,com.intellij.util.EnvironmentUtil.getEnvironmentMap(),PathManager.getHomePath()); }
    private static Path systemPython;
    private static long searched;
    /** Linux and macOS: the Python of this computer. After a search without success it waits some seconds, because the panel asks again and again. */
    private static String systemPython() throws InterruptedException {
        if(systemPython!=null && Files.isExecutable(systemPython)) return systemPython.toString();
        if(searched==0 || System.nanoTime()-searched>10_000_000_000L) {
            systemPython=SystemPython.find(SystemPython.places(com.intellij.util.EnvironmentUtil.getValue("PATH"),System.getProperty("user.home"),com.intellij.openapi.util.SystemInfo.isMac));
            searched=System.nanoTime();
        }
        if(systemPython==null) throw new IllegalStateException(SystemPython.MISSING);
        return systemPython.toString();
    }
    private static Path pluginFolder() {
        Path jar=PathManager.getJarForClass(HoghmSettings.class);  // PLUGIN/lib/hoghm-idea.jar; asking IDEA's plugin manager would be internal API
        if(jar==null || jar.getParent()==null || jar.getParent().getParent()==null)throw new IllegalStateException("Hoghm plugin folder was not found.");return jar.getParent().getParent();
    }
    public static Path home(Data d) {return d.home==null || d.home.isBlank()?Path.of(System.getProperty("user.home"),".hoghm"):Path.of(d.home.trim());}
    /** Off the UI thread. Installation is serialized and cached per home. */
    public static synchronized Commands commands(Data d) {
        try {
            if(d.folder!=null && !d.folder.isBlank()) {
                String python=d.python;
                if(python==null || python.isBlank()) {Path bundled=pluginFolder().resolve("python").resolve("python.exe");python=!WINDOWS?systemPython():Files.isRegularFile(bundled)?bundled.toString():"python";}
                return new Commands(python,Path.of(d.folder),d.home);
            }
            Path home=home(d).toAbsolutePath().normalize();Model.Home state=installed.get(home);
            if(state==null || !Files.isRegularFile(Path.of(state.app(),"hoghm.py")) || !WINDOWS && !Files.isExecutable(Path.of(state.python()))) {  // somebody may have emptied the home meanwhile
                Path plugin=pluginFolder(),app=plugin.resolve("app"),pythonFolder=WINDOWS?plugin.resolve("python"):null;
                if(!Files.isRegularFile(app.resolve("hoghm.py")) || WINDOWS && !Files.isRegularFile(pythonFolder.resolve("python.exe")))throw new IllegalStateException("The bundled Hoghm app or Python is missing.");
                String python=WINDOWS?pythonFolder.resolve("python.exe").toString():d.python==null || d.python.isBlank()?systemPython():d.python;
                Commands installer=new Commands(python,app);
                Runner.Result result=Runner.shortCommand(installer.homeInstall(home,pythonFolder),app,null,Duration.ofSeconds(120));
                String failure=result.problem();if(failure!=null)throw new IllegalStateException(failure);
                state=Parser.home(result.stdout());if(state.app()==null || state.python()==null)throw new IllegalStateException("Home install did not return app and Python paths.");installed.put(home,state);
            }
            String python=d.python==null || d.python.isBlank()?state.python():d.python;
            return new Commands(python,Path.of(state.app()));
        } catch(InterruptedException ex){Thread.currentThread().interrupt();throw new IllegalStateException("Hoghm home installation was interrupted.",ex);}
          catch(Exception ex){throw new IllegalStateException("Cannot prepare Hoghm: "+Objects.toString(ex.getMessage(),ex.toString()),ex);}
    }
    public static synchronized String note(Data d){if(d.folder!=null && !d.folder.isBlank())return null;Model.Home value=installed.get(home(d).toAbsolutePath().normalize());return value==null?null:value.note();}
}
