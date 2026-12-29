package dev.hoghm.idea;

import com.intellij.ide.impl.ProjectUtil;
import com.intellij.notification.*;
import com.intellij.openapi.application.*;
import com.intellij.openapi.application.ex.ApplicationManagerEx;
import com.intellij.openapi.fileEditor.FileEditorManager;
import com.intellij.openapi.project.*;
import com.intellij.openapi.ui.Messages;
import com.intellij.openapi.ui.TestDialogManager;
import com.intellij.openapi.ui.TestInputDialog;
import com.intellij.openapi.util.Disposer;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import dev.hoghm.idea.core.*;
import org.jetbrains.annotations.NotNull;

import javax.imageio.ImageIO;
import javax.swing.*;
import javax.swing.text.JTextComponent;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.StandardCopyOption;
import java.util.*;
import java.util.List;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import java.util.function.BooleanSupplier;
import java.util.stream.Stream;

/** Checks of the Hoghm plugin inside a throwaway, headless IDEA (run.sh). Only in the test copy, never in the shipped ZIP. No model is used. */
public final class HoghmSelfTest implements ApplicationStarter {
    static final List<Notification> NOTICES = new CopyOnWriteArrayList<>();
    static final Set<Notification> SEEN = Collections.synchronizedSet(Collections.newSetFromMap(new IdentityHashMap<>()));
    public static final class NoticeSpy implements Notifications {
        public NoticeSpy() {}
        public NoticeSpy(Project project) {}
        @Override public void notify(@NotNull Notification n) { if (n.getGroupId().toLowerCase().contains("hoghm") && SEEN.add(n)) NOTICES.add(n); }
    }

    private final AtomicLong slowest = new AtomicLong();
    private int pass, fail;
    private Path results, env;
    private JComponent panel;
    private Project project;  // of the panel

    @Override public int getRequiredModality() { return NOT_IN_EDT; }

    @Override public void main(@NotNull List<String> args) {
        int code = 2;
        try {
            results = Path.of(args.get(args.indexOf("hoghmSelfTest") + 1));
            env = Path.of(System.getProperty("user.home")).getParent();
            Thread ping = new Thread(this::watchUi); ping.setDaemon(true); ping.start();
            String plan = System.getProperty("hoghm.test.plan");
            if (System.getProperty("hoghm.test.demos") != null) demos(Path.of(System.getProperty("hoghm.test.demos")));
            else if (plan == null) all(); else real(Path.of(System.getProperty("hoghm.test.project")), Path.of(plan), System.getProperty("hoghm.test.words"));
            code = fail == 0 ? 0 : 1;
        } catch (Throwable t) {
            StringWriter w = new StringWriter(); t.printStackTrace(new PrintWriter(w));
            check("the test ran to its end", false, w.toString());
        } finally {
            line(pass + " passed, " + fail + " failed");
            int exit = code;
            try { edt(() -> { for (Project p : ProjectManager.getInstance().getOpenProjects()) ProjectManager.getInstance().closeAndDispose(p); return null; }); } catch (Throwable ignored) {}
            ApplicationManager.getApplication().invokeLater(() -> ApplicationManagerEx.getApplicationEx().exit(true, true, exit), ModalityState.any());
        }
    }

    private void all() throws Exception {
        check("headless, and all IDE folders are in the test folder", GraphicsEnvironment.isHeadless() && PathManager.getConfigDir().startsWith(env) && PathManager.getSystemDir().startsWith(env), null);
        theme("ExperimentalLight", false);
        Path dir = Files.createDirectories(env.resolve("projects").resolve("my game Հայ"));
        Files.writeString(dir.resolve("readme.txt"), "test");
        Project project = open(dir);
        slowest.set(0);
        check("a project whose folder has a space and Armenian letters opens", project != null, null);
        HoghmService service = project.getService(HoghmService.class);
        newPanel(project);
        waitFor(10, () -> named("hoghm.tab.workflows") != null);
        firstWords(project, dir);

        edt(() -> { service.startPlan(env.resolve("projects").resolve("none.scenario.json"), dir, true); return null; });
        check("a plan that can't start says why", waitFor(20, () -> text("hoghm.status.text").contains("can't be read")), text("hoghm.status.text"));
        shot("1-reason", new int[][]{{1400, 340}, {300, 600}});
        check("the reason can be seen in a narrow panel", shown("hoghm.status") && inside("hoghm.status.text"), place(named("hoghm.status")).toString());
        edt(() -> { service.refresh(); return null; });
        Thread.sleep(3000);
        check("and the reason stays", text("hoghm.status.text").contains("can't be read"), text("hoghm.status.text"));

        dialogs(project, dir);
        Path second = demo(project, dir);

        // ---- stop, go on, close the project in the middle
        waitFor(60, () -> text("hoghm.turn.text").contains("with a board"));
        click("hoghm.run.stop");
        check("Stop for now ends its agents", waitFor(30, () -> "STOPPED".equals(status(second)) && on("hoghm.run.continue")), status(second));
        check("a stopped run: only Go on", !shown("hoghm.run.pause") && !shown("hoghm.run.stop") && !shown("hoghm.run.results"), visibleButtons().toString());
        shot("5-stopped");
        click("hoghm.run.continue");
        check("Go on goes on with it", waitFor(40, () -> "RUNNING".equals(status(second)) || "WAITING_FOR_MAIN".equals(status(second))), status(second));
        check("the question is asked again", waitFor(60, () -> text("hoghm.turn.text").contains("with a board")), text("hoghm.turn.text"));
        long t0 = System.nanoTime();
        edt(() -> { ProjectManager.getInstance().closeAndDispose(project); return null; });
        long ms = (System.nanoTime() - t0) / 1_000_000;
        check("closing the project doesn't wait for the run (" + ms + " ms)", ms < 4000, null);
        check("closing the project stops its run", waitFor(30, () -> "STOPPED".equals(status(second))), status(second));

        Project again = open(dir);
        newPanel(again);
        click("hoghm.tab.workflows");
        check("after opening it again both runs are there", waitFor(40, () -> rows() == 2), "rows " + rows());
        check("nothing is chosen: all runs at a glance", waitFor(10, () -> shown("hoghm.dashboard.summary")), null);
        edt(() -> { again.getService(HoghmService.class).select(second.toString()); return null; });
        check("and the stopped one can go on", waitFor(20, () -> on("hoghm.run.continue")), null);
        shot("6-reopened");
        ownPlan(again, dir);
        airRun(again, dir);
        twoStepsOneFile(again, dir);
        console(again, dir);
        care(again, dir);
        rounds(again, dir);
        newer(again, dir);
        line("INFO the UI thread was never blocked longer than " + slowest.get() + " ms");
        line("INFO notifications: " + titles());
    }

    /** 0.6.0: three pages and a menu; the panel opens with Hoghm's first words, and then with the page the user had. */
    private void firstWords(Project project, Path dir) throws Exception {
        check("three pages and a menu", Stream.of("hoghm.tab.hoghm", "hoghm.tab.workflows", "hoghm.tab.library", "hoghm.gear").allMatch(this::shown), null);
        check("a new user: it opens with Hoghm's first words", waitFor(30, () -> shown("hoghm.hello") && words((Container) named("hoghm.hello")).contains("Hello, I am Hoghm")) && Front.HOGHM.equals(page()), page() + " " + talk());
        check("its offers are buttons, the field is ready", waitFor(10, () -> on("hoghm.offer.demo")) && on("hoghm.console.input"), words((Container) named("hoghm.offers")));
        check("an offer says what it does", ask(() -> !Objects.toString(((JComponent) named("hoghm.offer.demo")).getToolTipText(), "").isBlank()), null);
        shot("1-hello", new int[][]{{1400, 340}, {300, 700}, {800, 250}});
        size(300, 700);
        check("narrow (300): the names of the pages and the menu are not cut off", Stream.of("hoghm.tab.hoghm", "hoghm.tab.workflows", "hoghm.tab.library", "hoghm.gear").allMatch(this::inside), null);
        List<String> menu = ask(() -> items(((HoghmPanel) panel).gearMenu()));
        check("the menu: check, planning in Air, plan file, workspace file, clean up, refresh, settings", menu.containsAll(List.of("hoghm.check", "hoghm.air", "hoghm.start", "hoghm.open", "hoghm.clean", "hoghm.refresh", "hoghm.settings")), menu.toString());
        check("each entry of the menu says what it does", ask(() -> untipped(((HoghmPanel) panel).gearMenu())).isEmpty(), ask(() -> untipped(((HoghmPanel) panel).gearMenu())).toString());
        press("hoghm.offer.demo");
        check("the offer of the demo leads to the demo in the Library", waitFor(20, () -> Front.LIBRARY.equals(page()) && shown("hoghm.library.play")), page() + " " + text("hoghm.library.details"));
        newPanel(project);
        check("after that the panel remembers its page, and Hoghm doesn't open with its first words any more", waitFor(20, () -> named("hoghm.hello") != null) && !later(3000, () -> !Front.LIBRARY.equals(page())), page());
        click("hoghm.tab.workflows");
        check("no workflows yet: it says what a workflow is, and how to begin", waitFor(10, () -> shown("hoghm.workflows.empty") && shown("hoghm.empty.demo")), null);
        shot("1-empty", new int[][]{{1400, 340}, {300, 600}});
    }

    /** One whole demo; a second one, started while the first waits, is shown at once. Returns the second. */
    private Path demo(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        int notices = NOTICES.size();
        edt(() -> { service.startDemo("puzzle", true); return null; });
        check("the demo appears in the list, chosen, on the page Workflows", waitFor(40, () -> rows() == 1 && Front.WORKFLOWS.equals(page()) && shown("hoghm.run.title")), "rows " + rows() + " " + page());
        Path run = onlyRun(dir);
        passReview(run);
        check("the agent's question appears", waitFor(60, () -> text("hoghm.turn.text").contains("with a board")), text("hoghm.turn.text"));
        check("it says who asks", text("hoghm.turn.who").contains("asks"), text("hoghm.turn.who"));
        check("one notification for the question", waitFor(5, () -> NOTICES.stream().skip(notices).filter(x -> x.getContent().contains("with a board") || x.getTitle().contains("with a board")).count() == 1), titles());
        check("a run that waits: Pause or Stop for now, nothing else", stateButtons().stream().allMatch(b -> List.of("hoghm.run.pause", "hoghm.run.stop").contains(b)) && shown("hoghm.run.stop"), stateButtons().toString());
        check("no two buttons with the same words", sameWords().isEmpty(), sameWords().toString());
        check("every button says what it does", untipped(panel).isEmpty(), untipped(panel).toString());
        shot("2-question", new int[][]{{1400, 340}, {300, 700}, {1400, 250}, {800, 600}});

        // ---- a second run while the first one waits
        List<Path> old = runs(dir);
        edt(() -> { service.startDemo("puzzle", true); return null; });
        check("a run that is started while another waits is shown at once", waitFor(40, () -> rows() == 2 && newRun(dir, old) != null && PanelRules.same(service.snapshot().selected(), newRun(dir, old).toString())), service.snapshot().selected());
        Path second = newRun(dir, old);
        passReview(second);
        edt(() -> { service.select(run.toString()); return null; });
        check("the first one still waits with its question", waitFor(20, () -> text("hoghm.turn.text").contains("with a board")), text("hoghm.turn.text"));
        check("a plan that was started here doesn't come back to the front when it begins", !later(6000 * PATIENCE, () -> !PanelRules.same(service.snapshot().selected(), run.toString())) && on("hoghm.answer"), service.snapshot().selected());
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("Yes, ha"); return null; });
        Component field = named("hoghm.answer");
        edt(() -> { service.refresh(); return null; });
        Thread.sleep(3000);
        check("the text field is not replaced while the view is updated", named("hoghm.answer") == field, null);
        check("a half-written answer stays while the view is updated", text("hoghm.answer").equals("Yes, ha"), text("hoghm.answer"));
        check("while the user writes, a new question elsewhere doesn't take the place", PanelRules.same(service.snapshot().selected(), run.toString()), service.snapshot().selected());
        String yes = "Yes: Այո \"50\" & 1\nsecond line";
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText(yes); return null; });
        click("hoghm.send");
        check("the answer reaches the agent word for word", waitFor(20, () -> view(run) != null && view(run).messages().stream().anyMatch(m -> yes.equals(m.text()))), null);
        check("the gate appears after that", waitFor(40, () -> PanelRules.same(service.snapshot().selected(), run.toString()) && shown("hoghm.gate.continue")), text("hoghm.turn.text"));
        Thread.sleep(1000);
        check("the gate: Yes, go on / Do it again / End for good", text2("hoghm.gate.continue").equals("Yes, go on") && text2("hoghm.gate.again").equals("Do it again") && text2("hoghm.gate.stop").equals("End for good"), visibleButtons().toString());
        shot("3-gate", new int[][]{{1400, 340}, {300, 700}, {1400, 250}});
        check("the gate starts with an empty answer", text("hoghm.answer").isBlank(), text("hoghm.answer"));
        check("the answer field of the gate is inside the panel, also in a low one", inside("hoghm.answer") && inside("hoghm.gate.continue"), place(named("hoghm.answer")).toString());
        Component link = named("hoghm.background.open");
        String linked = link instanceof AbstractButton x ? text2("hoghm.background.open") : "";
        check("the gate links to the file that is decided on", linked.endsWith(".md"), linked);
        if (link instanceof AbstractButton x) edt(() -> { x.doClick(); return null; });
        check("the link opens that file in the editor", waitFor(10, () -> ask(() -> Arrays.stream(FileEditorManager.getInstance(project).getOpenFiles()).anyMatch(f -> f.getName().equals(linked)))), linked);
        click("hoghm.gate.again");
        Thread.sleep(2500);
        check("Do it again without a reason is not sent", "WAITING_FOR_MAIN".equals(status(run)), status(run) + " / " + text("hoghm.error"));
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("All of them"); return null; });
        click("hoghm.gate.continue");
        check("the run ends as done", waitFor(60, () -> "DONE".equals(status(run))), status(run));
        Thread.sleep(2000);
        check("a notification for the end", waitFor(10, () -> NOTICES.stream().anyMatch(n -> n.getContent().contains("is over"))), titles());
        check("nothing is left to answer", !shown("hoghm.gate.continue") && !shown("hoghm.send"), null);
        check("a run that is over: Open the results, Save as a file, Hide", shown("hoghm.run.results") && shown("hoghm.run.save") && shown("hoghm.run.hidebutton") && !shown("hoghm.run.continue") && !shown("hoghm.run.pause") && !shown("hoghm.run.stop"), stateButtons().toString());
        shot("4-done", new int[][]{{1400, 340}, {300, 700}});
        List<String> results = ask(() -> items(workflows().resultsMenu()));
        check("Open the results: its files", !results.isEmpty(), results.toString());
        String result = ask(() -> ((AbstractButton) item(workflows().resultsMenu(), "hoghm.result")).getText().replaceFirst("^[^:]*: ", ""));
        edt(() -> { ((AbstractButton) item(workflows().resultsMenu(), "hoghm.result")).doClick(); return null; });
        check("and a result opens in the editor", waitFor(10, () -> ask(() -> Arrays.stream(FileEditorManager.getInstance(project).getOpenFiles()).anyMatch(f -> f.getName().equals(result)))), result);
        edt(() -> { service.select(second.toString()); return null; });
        return second;
    }

    /** A question that comes back: Again, then the answer to round 2; and Stop run with a Yes. */
    private void rounds(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        newPanel(project);
        for (String last : List.of("hoghm.gate.continue", "hoghm.gate.stop")) {
            List<Path> old = runs(dir);
            edt(() -> { service.startDemo("puzzle", true); return null; });
            for (int i = 0; i < 160 && runs(dir).size() == old.size(); i++) Thread.sleep(250);
            Path run = runs(dir).stream().filter(p -> !old.contains(p)).findFirst().orElseThrow();
            passReview(run);
            waitFor(60, () -> text("hoghm.turn.text").contains("with a board") && shown("hoghm.send"));
            String asks = view(run).forMain().stream().filter(i -> i.question() != null).map(Model.Item::step).findFirst().orElse("?");
            edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("yes"); return null; });
            click("hoghm.send");
            waitFor(60, () -> shown("hoghm.gate.continue"));
            edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("Shorter, please"); return null; });
            click("hoghm.gate.again");
            check("after Again the step is done once more, and its question comes back as round 2 (the agent knows the answer, so it doesn't ask again)",
                waitFor(90, () -> step(run, asks) != null && step(run, asks).attempt() == 2 && view(run) != null && view(run).forMain().stream().anyMatch(i -> i.gate() != null && i.round() == 2) && shown("hoghm.gate.continue")),
                status(run) + " / " + text("hoghm.turn.text") + " / " + text("hoghm.error"));
            Thread.sleep(1500);
            check("round 2 starts with an empty answer", text("hoghm.answer").isBlank(), text("hoghm.answer"));
            edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("Good now"); return null; });
            List<String> asked = new CopyOnWriteArrayList<>();
            edt(() -> { TestDialogManager.setTestDialog(m -> { asked.add(m); return Messages.YES; }); return null; });
            click(last);
            boolean stop = last.endsWith("stop");
            check(stop ? "Stop run at round 2, after one Yes, ends the run" : "the answer to round 2 is taken, and the run ends as done",
                waitFor(60, () -> (stop ? "ENDED_BY_MAIN" : "DONE").equals(status(run))) && asked.size() == (stop ? 1 : 0), status(run) + " / " + asked + " / " + text("hoghm.error"));
            edt(() -> { TestDialogManager.setTestDialog(m -> Messages.NO); return null; });
        }
    }

    /** The Start dialog and the settings page: nothing is shown, but their parts are created, filled and painted. */
    private void dialogs(Project project, Path dir) throws Exception {
        Path plan = env.resolve("projects").resolve("plan").resolve("test.scenario.json");
        HoghmDialogs.Start d = edt(() -> new HoghmDialogs.Start(project, project.getService(HoghmService.class)));
        JComponent c = edt(d::createCenterPanel);  // a headless IDEA has no window content
        check("Start dialog: test agents are chosen at first, the project folder is filled in", ask(() -> ((JCheckBox) find(c, "hoghm.test")).isSelected() && Path.of(((JTextComponent) find(c, "hoghm.folder")).getText()).equals(dir)), null);
        check("Start dialog: no plan, no Start", ask(() -> !d.isOKActionEnabled()), null);
        edt(() -> { ((JTextComponent) find(c, "hoghm.plan")).setText(plan.toString()); return null; });
        check("Start dialog: a good plan turns Start on", waitFor(15, () -> ask(d::isOKActionEnabled)), ask(() -> ((JTextComponent) find(c, "hoghm.check")).getText()));
        paint(c, 700, 560, "0-start");
        Path bad = plan.resolveSibling("bad.scenario.json");
        Files.writeString(bad, Files.readString(plan).replace("\"to\": \"fix\"", "\"to\": \"nowhere\""));
        edt(() -> { ((JTextComponent) find(c, "hoghm.plan")).setText(bad.toString()); return null; });
        check("Start dialog: a wrong plan turns it off and says why", waitFor(15, () -> ask(() -> !d.isOKActionEnabled() && ((JTextComponent) find(c, "hoghm.check")).getText().contains("nowhere"))), ask(() -> ((JTextComponent) find(c, "hoghm.check")).getText()));
        paint(c, 700, 560, "0-start-bad");
        edt(() -> { d.close(1); return null; });
        HoghmConfigurable s = new HoghmConfigurable(project);
        JComponent page = edt(s::createComponent);
        check("settings: nothing is changed at first", ask(() -> !s.isModified()), null);
        JButton b = (JButton) byText(page, "Check");
        JTextComponent said = (JTextComponent) find(page, "hoghm.settings.result");
        JTextComponent homeField = (JTextComponent) find(page, "hoghm.settings.home");
        JList<?> also = (JList<?>) find(page, "hoghm.settings.also");
        Path home = Path.of(System.getProperty("user.home"), ".hoghm");
        edt(() -> { b.doClick(); return null; });
        check("settings: Check names the home in the user's folder and the version", waitFor(90, () -> ask(() -> said.getText().startsWith("Home: " + home + "\nVersion: "))), ask(said::getText));
        boolean own = "bundled".equals(System.getProperty("hoghm.test.flow"));
        if (own) check("settings: all fields are blank, and Hoghm from the ZIP lies in the home", ask(() -> homeField.getText().isEmpty() && said.getText().contains("Program: " + home.resolve("app"))), ask(said::getText));
        boolean windows = System.getProperty("os.name", "").startsWith("Windows");
        if (own && windows) check("the small Python from the ZIP is there, nothing half copied", Files.isRegularFile(only(home.resolve("python"), "python-").resolve("python.exe")) && only(home.resolve("app"), ".") == null && only(home.resolve("python"), ".") == null, null);
        if (own && !windows) check("Hoghm works with the Python of this computer, and nothing is half copied", !Files.exists(home.resolve("python")) && Files.readString(home.resolve("home.json")).contains("/python3") && only(home.resolve("app"), ".") == null, Files.readString(home.resolve("home.json")));
        check("nothing is written to the place of older versions", !Files.exists(Path.of(Objects.toString(System.getenv("LOCALAPPDATA"), ""), "Hoghm")), null);
        // a team's home: its Library counts too
        Path team = env.resolve("projects").resolve("team home Ա"), gone = team.resolveSibling("gone");
        Files.createDirectories(team.resolve("library/agents")); Files.createDirectories(gone);
        Files.writeString(team.resolve("library/agents/team-tester.json"), "{\"about\": \"The team's tester\", \"agent\": {\"agent\": \"codex\"}}");
        Files.writeString(team.resolve("library/agents/reviewer.json"), "{\"about\": \"Judges\", \"agent\": {\"agent\": \"codex\"}}");
        Files.writeString(team.resolve("library/agents/decisions.json"), "{\"about\": \"Keeps what was decided\", \"onCall\": true, \"keeps\": \"decisions\", \"agent\": {\"agent\": \"codex\"}}");
        Files.createDirectories(team.resolve("library/rules")); Files.writeString(team.resolve("library/rules/files.md"), "# Good files");
        Files.createDirectories(team.resolve("library/examples/two-steps")); Files.writeString(team.resolve("library/examples/two-steps/short.json"), "{\"title\": \"Two steps\", \"steps\": []}");
        var load = HoghmConfigurable.class.getDeclaredMethod("load", String.class, Path.class); load.setAccessible(true);
        edt(() -> load.invoke(s, "add", team));
        check("settings: a further home is in the list", waitFor(40, () -> ask(() -> also.getModel().getSize() == 1 && also.getModel().getElementAt(0).toString().equals(team.toString()))), ask(said::getText));
        edt(() -> load.invoke(s, "add", gone));
        waitFor(40, () -> ask(() -> also.getModel().getSize() == 2));
        Files.delete(gone);
        edt(() -> { b.doClick(); return null; });
        check("settings: a home that is not there now is marked", waitFor(40, () -> ask(() -> also.getModel().getSize() == 2 && also.getModel().getElementAt(1).toString().endsWith("(not there now)"))), ask(said::getText));
        paint(page, 700, 420, "0-settings-low");
        paint(page, 700, ask(() -> page.getPreferredSize().height), "0-settings");  // IDEA gives the page a scroll bar, so it has at least this height
        check("settings: the list of further homes can be seen, and the result isn't cut off", ask(() -> ((JComponent) find(page, "hoghm.settings.also.scroll")).getHeight() >= 55 && said.getHeight() >= 3 * said.getFontMetrics(said.getFont()).getHeight()), ask(() -> find(page, "hoghm.settings.also.scroll").getBounds() + " " + said.getBounds()));
        edt(() -> { also.setSelectedIndex(1); ((JButton) find(page, "hoghm.settings.also.drop")).doClick(); return null; });
        check("settings: Remove takes it out of the list", waitFor(40, () -> ask(() -> also.getModel().getSize() == 1)), ask(said::getText));
        check("settings: all that needs no Apply", ask(() -> !s.isModified()), null);
        if (own) {  // another home: typed, checked, not applied
            Path other = env.resolve("projects").resolve("other home");
            edt(() -> { homeField.setText(other.toString()); b.doClick(); return null; });
            check("settings: another home gets its own Hoghm", waitFor(90, () -> ask(() -> said.getText().startsWith("Home: " + other + "\n") && said.getText().contains("Program: " + other.resolve("app")))), ask(said::getText));
            check("settings: and has its own list of further homes", ask(() -> also.getModel().getSize() == 0), null);
            check("settings: the new home counts only after Apply", ask(s::isModified) && "".equals(Objects.toString(HoghmSettings.get().getState().home, "")), null);
            edt(() -> { s.reset(); return null; });
            waitFor(40, () -> ask(() -> said.getText().startsWith("Home: " + home + "\n")));
        }
    }
    private void paint(JComponent c, int w, int h, String name) throws Exception {
        edt(() -> {
            c.setSize(w, h); for (int i = 0; i < 4; i++) layout(c);
            BufferedImage img = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB); Graphics2D g = img.createGraphics();
            g.setColor(UIManager.getColor("Panel.background")); g.fillRect(0, 0, w, h); c.printAll(g); g.dispose();
            ImageIO.write(img, "png", results.resolve(name + ".png").toFile()); return null;
        });
    }

    /** A failed step, a suggestion, a gate with a choice, and texts that look like HTML (make_plan.py). */
    private void ownPlan(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        int before = NOTICES.size();
        edt(() -> { service.startPlan(env.resolve("projects").resolve("plan").resolve("test.scenario.json"), dir, false); return null; });
        check("an own plan starts", waitFor(40, () -> rows() == 3), "rows " + rows());
        waitFor(10, () -> { try { return runs(dir).stream().anyMatch(p -> p.getFileName().toString().startsWith("t-")); } catch (IOException e) { return false; } }); // it is in the list a moment before its view.json is there
        passReview(runs(dir).stream().filter(p -> p.getFileName().toString().startsWith("t-")).findFirst().orElseThrow());
        check("the question of the first agent is shown", waitFor(40, () -> text("hoghm.turn.text").contains("Which color?")), text("hoghm.turn.text"));
        check("with its reason", text("hoghm.turn.why").contains("names no color"), text("hoghm.turn.why"));
        Path run = runs(dir).stream().filter(p -> p.getFileName().toString().startsWith("t-")).findFirst().orElseThrow();
        Component field = named("hoghm.answer");
        edt(() -> { ((JTextComponent) field).setText("blu"); return null; });
        check("meanwhile the other step fails", waitFor(30, () -> view(run) != null && view(run).forMain().stream().anyMatch(i -> i.failed() != null)), status(run));
        Thread.sleep(2000);
        check("a new item doesn't disturb typing: same field, same text", named("hoghm.answer") == field && text("hoghm.answer").equals("blu"), text("hoghm.answer"));
        check("a link leads to the other item", shown("hoghm.turn.more"), null);
        shot("7-typing");
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("blue"); return null; });
        click("hoghm.send");
        check("the failed step is shown with Try again", waitFor(40, () -> shown("hoghm.retry")), text("hoghm.turn.text"));
        Thread.sleep(1500);
        shot("7-failed");
        check("notifications for the question and the failed step, not for the suggestion", asked(before) == 2, titles());
        check("no text is read as HTML", html(panel).isEmpty(), html(panel).toString());
        check("no notification text is read as HTML", NOTICES.stream().noneMatch(n -> n.getContent().contains("<h1>") || n.getTitle().contains("<h1>")), titles());
        check("the failed step can also be done again with words", shown("hoghm.failed.again") && shown("hoghm.answer"), null);
        click("hoghm.failed.again");
        Thread.sleep(1500);
        check("Again without words is not sent", step(run, "bad").attempt() == 1, "attempt " + step(run, "bad").attempt() + " / " + text("hoghm.error"));
        String hint = "Do it \"right\": Այո";
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText(hint); return null; });
        click("hoghm.failed.again");
        check("Again starts a new attempt", waitFor(40, () -> step(run, "bad").attempt() == 2), status(run));
        check("and the agent gets the words", waitFor(10, () -> has(run.resolve("logs").resolve("bad-2.prompt.md"), hint)), null);
        check("it fails once more, with Run again", waitFor(40, () -> "FAILED".equals(step(run, "bad").state()) && on("hoghm.retry")), status(run));
        Thread.sleep(1500);
        check("the old words are not shown for the new failure", text("hoghm.answer").isBlank(), text("hoghm.answer"));
        Files.writeString(dir.resolve("fixed"), "x");
        click("hoghm.retry");
        check("after Try again the gate opens", waitFor(40, () -> shown("hoghm.gate.continue")), text("hoghm.turn.text"));
        click("hoghm.gate.continue");
        Thread.sleep(2000);
        check("a gate without its choice is not answered", "WAITING_FOR_MAIN".equals(status(run)), status(run));
        press("hoghm.choice.2");
        shot("8-choice");
        List<String> asked = new CopyOnWriteArrayList<>();
        edt(() -> { TestDialogManager.setTestDialog(m -> { asked.add(m); return Messages.NO; }); return null; });
        click("hoghm.gate.stop");
        Thread.sleep(2000);
        check("Stop run asks first, and No changes nothing", asked.size() == 1 && "WAITING_FOR_MAIN".equals(status(run)), asked + " " + status(run));
        click("hoghm.gate.continue");
        check("the choice with quotes is accepted and the run goes on", waitFor(60, () -> view(run) != null && !view(run).steps().stream().filter(x -> x.step().equals("fix")).findFirst().orElseThrow().state().equals("WAITING")), status(run) + " / " + text("hoghm.error"));
        waitFor(30, () -> view(run).forMain().stream().allMatch(i -> i.proposal() != null));
        Thread.sleep(1500);
        shot("9-end");
        theme("ExperimentalDark", true);
        edt(() -> { SwingUtilities.updateComponentTreeUI(panel); return null; });
        shot("9-end-dark", new int[][]{{1400, 340}, {300, 700}});
        theme("ExperimentalLight", false);
        edt(() -> { SwingUtilities.updateComponentTreeUI(panel); return null; });
        check("a finished run needs nobody", waitFor(10, () -> "DONE".equals(status(run)) && view(run).forMain().isEmpty() && !ask(() -> ((HoghmTurn) named("hoghm.turn")).hasItem())), status(run) + " " + text("hoghm.turn.who"));
    }

    /** A run whose agents are chats in Air. Air itself and the chats are played by air_stage.py. */
    private void airRun(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        int before = NOTICES.size();
        edt(() -> { ((AbstractButton) item(((HoghmPanel) panel).gearMenu(), "hoghm.air")).doClick(); return null; });
        waitFor(40, () -> NOTICES.size() > before || on("hoghm.notice.plan"));
        if (on("hoghm.notice.plan")) {  // Air has no agent for it here
            check("Plan in Air, without the agent in Air: it offers to add it, or to plan here", on("hoghm.notice.add") && text("hoghm.notice.text").contains("Codex + messages"), text("hoghm.notice.text"));
            press("hoghm.notice.plan");
            check("Plan it here: the talk with Hoghm, and what to write", Front.HOGHM.equals(page()) && on("hoghm.console.input") && text("hoghm.notice.text").contains("Write below"), text("hoghm.notice.text"));
            click("hoghm.tab.workflows");
            check("on another page this hint is gone", !text("hoghm.notice.text").contains("Write below"), text("hoghm.notice.text"));
            service.planInAir();
        }
        check("Plan in Air: says what to do", waitFor(20, () -> NOTICES.size() == before + 1 && NOTICES.get(before).getContent().contains("Codex + messages")), titles());
        check("Plan in Air: the text to paste is on the clipboard", clip().contains("guide --project") && clip().contains("my game Հայ"), clip());
        Path stage = env.resolve("stage");
        Process air = new ProcessBuilder(System.getProperty("hoghm.test.python", "python"), "-X", "utf8", "-B", Path.of(System.getProperty("hoghm.test.stage", "."), "idea-plugin-tests", "air_stage.py").toString(), stage.toString(), dir.toString())
            .redirectErrorStream(true).redirectOutput(results.resolve("air-stage.txt").toFile()).start();
        try {
            check("a run that a chat in Air has started appears in the list", waitFor(60, () -> rows() == 4), "rows " + rows());
            Path run = Path.of(Files.readString(stage.resolve("run.txt")).strip());
            edt(() -> { service.select(run.toString()); return null; });
            check("the plan waits for an OK under Your turn", waitFor(30, () -> shown("hoghm.turn.plan.ok") && shown("hoghm.turn.plan.no") && text("hoghm.turn.who").contains("Look at the plan")), text("hoghm.turn.who"));
            check("the text has the colors of the current theme", ask(() -> Stream.of("Label.foreground", "TextArea.foreground").anyMatch(k -> named("hoghm.turn.text").getForeground().getRGB() == UIManager.getColor(k).getRGB())), ask(() -> named("hoghm.turn.text").getForeground() + " / " + UIManager.getColor("Label.foreground")));
            check("one notification for it", waitFor(10, () -> NOTICES.size() == before + 2), titles());
            check("nothing has started yet", view(run).steps().stream().allMatch(x -> "WAITING".equals(x.state())), null);
            shot("a1-plan");
            // ---- the low panel
            shot("a1-plan-low", new int[][]{{1600, 170}, {1600, 230}});
            JComponent picture = (JComponent) named("hoghm.picture"); Container view = picture.getParent();
            Rectangle pic = place(view), turn = place(named("hoghm.turn")), talk = place(named("hoghm.messages").getParent());
            boolean said = !ask(() -> workflows().messagesText()).isEmpty();
            check("low panel: what waits, the picture and the messages are side by side", turn.x + turn.width <= pic.x + 2 && (!said || pic.x + pic.width <= talk.x + 2) && pic.y < turn.y + turn.height, pic + " " + turn + " " + talk);
            check("low panel: the whole height of the picture is visible", picture.getPreferredSize().height <= view.getHeight(), picture.getPreferredSize() + " in " + view.getSize());
            check("low panel: the buttons are inside the panel", inside("hoghm.turn.plan.ok") && inside("hoghm.turn.plan.no"), place(named("hoghm.turn.plan.ok")).toString());
            shot("a1-plan-back");
            click("hoghm.turn.plan.ok");
            check("Start starts it, and the first step has its chat", waitFor(40, () -> step(run, "look").air() != null), status(run));
            waitFor(10, () -> on("hoghm.mainchat"));
            click("hoghm.mainchat");
            Path calls = stage.resolve("play").resolve("calls.log");
            line("INFO this IDEA has Air's own action for opening a chat: " + (com.intellij.openapi.actionSystem.ActionManager.getInstance().getAction("AgentThreads.OpenThreadByRef") != null));
            check("Air doesn't know the chat: Open Main chat asks through Hoghm", waitFor(15, () -> has(calls, "\"open\", \"local:main\"")), text("hoghm.status.text"));
            openStep("look");  // the menu itself needs a window
            check("Open in Air asks Air to show the step's chat", waitFor(15, () -> has(calls, "\"open\", \"" + step(run, "look").air().session())), text("hoghm.status.text"));
            Files.writeString(stage.resolve("go-look"), "");
            check("the gate appears when the chat is done", waitFor(40, () -> shown("hoghm.gate.continue")), text("hoghm.turn.text"));
            check("it says what Yes, go on starts", words((Container) named("hoghm.turn")).contains("Yes, go on: 'Fix it' starts."), words((Container) named("hoghm.turn")));
            Thread.sleep(1200);
            shot("a2-gate"); shot("a2-gate-low", new int[][]{{1600, 170}});
            check("low panel: the gate's answer field and buttons are inside the panel", inside("hoghm.answer") && inside("hoghm.gate.continue") && inside("hoghm.gate.stop"), place(named("hoghm.answer")) + " " + place(named("hoghm.gate.stop")));
            edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("All"); return null; });
            click("hoghm.gate.continue");
            check("the next chat starts", waitFor(40, () -> step(run, "fix").air() != null), status(run));
            click("hoghm.run.stop");
            check("Stop ends it", waitFor(30, () -> "STOPPED".equals(status(run)) && on("hoghm.run.continue")), status(run));
            int n = NOTICES.size();
            click("hoghm.run.continue");
            check("Continue gives the line for the Main chat", waitFor(10, () -> NOTICES.size() == n + 1) && clip().contains("air-resume") && clip().contains(run.getFileName().toString()), clip() + " " + titles());
            boolean opens = com.intellij.openapi.actionSystem.ActionManager.getInstance().getAction("AgentThreads.OpenThreadByRef") != null;  // Air comes with IDEA since 2026.3; in 2026.2 the user installs it
            check("Open Main chat is on without a controller", on("hoghm.mainchat"), null);
            click("hoghm.mainchat");
            check("a chat that this Air doesn't know: it says so, in plain words", waitFor(15, () -> text("hoghm.status.text").startsWith(opens ? "Air doesn't have the chat 'Main' in its list." : "This IDEA can't open the chat from here. In Air it is the chat in which you started")), text("hoghm.status.text"));
            openStep("look");
            check("the same for a step, with the title of the chat", waitFor(15, () -> text("hoghm.status.text").startsWith(opens ? "Air doesn't have the chat 'Look at the game' in its list." : "This IDEA can't open the chat from here. In Air's list it is 'Look at the game'.")), text("hoghm.status.text"));
            airsAction();
            click("hoghm.mainchat");
            check("with Air's action: the Main chat of a stopped run opens", waitFor(10, () -> OPENED.size() == 1), text("hoghm.status.text"));
            check("Air gets the agent, the project and the session", OPENED.get(0).equals(List.of("acp.dynamic.x-messages", dir.toString(), "local:main")), OPENED.toString());
            openStep("look");
            check("the same for a step of a stopped run", waitFor(10, () -> OPENED.size() == 2) && OPENED.get(1).get(2).equals(step(run, "look").air().session()), OPENED.toString());
            check("the old message is gone after that", text("hoghm.status.text").isBlank(), text("hoghm.status.text"));
            twice("look");
            check("a double click on a box opens its chat, once", waitFor(10, () -> OPENED.size() == 3) && !later(1500, () -> OPENED.size() > 3), OPENED.toString());
            twice("choose");
            check("a double click on a box without a chat does nothing", !later(1200, () -> OPENED.size() > 3), OPENED.toString());
            check("the tooltip says it", tip("look").contains("double click: its chat in Air") && !tip("choose").contains("double click"), tip("look"));
            airOn = false;
            openStep("look");
            check("Air doesn't know the chat any more: the sentence says so, with the title", waitFor(15, () -> text("hoghm.status.text").startsWith("Air doesn't have the chat 'Look at the game' in its list")) && OPENED.size() == 3, text("hoghm.status.text"));
            airOn = true;
            Thread.sleep(1500);
            shot("a3-stopped");
        } finally {
            Files.writeString(stage.resolve("quit"), "");
            check("the stand-in for Air ends", air.waitFor(40, TimeUnit.SECONDS), null);
            if (air.isAlive()) air.destroyForcibly();
        }
    }
    /** 19 Dec: two steps change the same file and one change gets lost. The question comes from the controller, not from a step (race.scenario.json of make_plan.py). */
    private void twoStepsOneFile(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        int before = rows(), notices = NOTICES.size();
        Path notes = dir.resolve("notes.txt");
        edt(() -> { service.startPlan(env.resolve("projects").resolve("plan").resolve("race.scenario.json"), dir, false); return null; });
        check("same file: the plan starts", waitFor(40, () -> rows() == before + 1), "rows " + rows());
        passReview(newestNamed(dir, "race-"));
        check("same file: the question is shown", waitFor(60, () -> text("hoghm.turn.text").contains("one change got lost")), text("hoghm.turn.text"));
        Path run = newestNamed(dir, "race-");
        check("same file: it names the file, the step and the missing line", text("hoghm.turn.text").contains("notes.txt") && text("hoghm.turn.text").contains("(a)") && text("hoghm.turn.text").contains("A-edit"), text("hoghm.turn.text"));
        check("same file: the title says what happened", text("hoghm.turn.who").toLowerCase().contains("a change got lost"), text("hoghm.turn.who"));
        check("same file: two answers as buttons, no Send", text2("hoghm.choice.send.1").equals("Keep the file as it is") && text2("hoghm.choice.send.2").equals("Do 'Title a' again") && named("hoghm.choice.send.3") == null && !shown("hoghm.send"), null);
        check("same file: no code words in the text", !text("hoghm.turn.text").contains("CONTINUE"), text("hoghm.turn.text"));
        check("same file: one notification", waitFor(10, () -> asked(notices) == 1), titles());
        check("same file: nothing new has started", "WAITING".equals(step(run, "last").state()), step(run, "last").state());
        Thread.sleep(800);
        shot("s1-same-file");
        check("same file: the answer field and both buttons are inside the panel", inside("hoghm.answer") && inside("hoghm.choice.send.1") && inside("hoghm.choice.send.2"), place((Component) named("hoghm.answer")) + " " + place((Component) named("hoghm.choice.send.2")));
        size(1400, 340);
        check("same file: the whole question can be read without scrolling (1400x340)", inside("hoghm.turn.text"), place((Component) named("hoghm.turn.text")).toString());
        String report = view(run).forMain().get(0).files().get(0).path();
        Component link = byText(panel, Path.of(report).getFileName().toString());
        check("same file: there is a link to the report", link instanceof AbstractButton, report);
        if (link instanceof AbstractButton x) edt(() -> { x.doClick(); return null; });
        check("same file: the link opens it", waitFor(10, () -> ask(() -> Arrays.stream(FileEditorManager.getInstance(project).getOpenFiles()).anyMatch(f -> f.getPath().endsWith(Path.of(report).getFileName().toString())))), null);
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("both must be in"); return null; });
        click("hoghm.choice.send.2");
        check("same file: the run goes on and ends", waitFor(60, () -> "DONE".equals(status(run))), status(run));
        String now = Files.readString(notes);
        check("same file: both changes are in the file", now.contains("A-edit") && now.contains("B-edit"), now);
        check("same file: the typed words were sent with it", Files.readString(run.resolve("events.jsonl")).contains("\"words\": \"both must be in\""), null);
        check("same file: step a worked twice, the others once", step(run, "a").attempt() == 2 && step(run, "b").attempt() == 1 && step(run, "last").attempt() == 1, null);
        check("the tooltip of a step tells about its session", waitFor(10, () -> tip("a").contains("session")), tip("a")); // the file is there a moment before the panel shows it
    }

    /** The talk with Hoghm, End step, I did it by hand. The Hoghm agent is played: a card in the project replaces it, and it answers what the question tells it to. */
    private void console(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        check("the page Hoghm is there, and not open now", on("hoghm.tab.hoghm") && !Front.HOGHM.equals(page()), page());
        Path card = dir.resolve(".hoghm/library/agents/hoghm.json");
        Files.createDirectories(card.getParent());
        Files.writeString(card, "{\"about\": \"Played for the test\", \"onCall\": true, \"agent\": {\"agent\": \"fake-keep\"}}");
        click("hoghm.tab.hoghm");
        check("the page Hoghm opens", shown("hoghm.console.input") && !shown("hoghm.turn"), null);
        check("the talk begins with Hoghm's first words", waitFor(20, () -> talk().contains("Hello, I am Hoghm")), talk());
        shot("c1-empty", new int[][]{{1400, 340}, {300, 700}});
        say("status");
        check("the question is there at once, the field is empty", talkLines().contains("status") && text("hoghm.console.input").isEmpty(), talk());
        check("status is answered without a model", waitFor(40, () -> talk().contains("race-")), talk());
        say("Who are you? <b>bold</b>\nFAKE: answer I am the played agent, Այո.|Second <i>line</i>.");
        check("it says that it is thinking", talk().contains("Hoghm is thinking…"), talk());
        check("the answer is shown with all its lines", waitFor(60, () -> talk().contains("I am the played agent, Այո.\nSecond <i>line</i>.")), talk());
        check("thinking is over", waitFor(10, () -> !talk().contains("Hoghm is thinking…")), talk());
        check("no text is read as HTML", html(panel).isEmpty(), html(panel).toString());
        shot("c2-answer", new int[][]{{1400, 340}, {300, 700}, {800, 250}});

        int before = rows();
        edt(() -> { service.startPlan(env.resolve("projects").resolve("plan").resolve("slow.scenario.json"), dir, false); return null; });
        check("a run with a step that never ends starts", waitFor(40, () -> rows() == before + 1), "rows " + rows());
        Path run = newestNamed(dir, "slow-");
        passReview(run);
        check("its first step works", waitFor(40, () -> step(run, "a") != null && "RUNNING".equals(step(run, "a").state())), status(run));
        String name = run.getFileName().toString();
        say("Please pause it.\nFAKE: answer I pause it.|DO: pause " + name);
        check("an order that can be taken back is carried out at once", waitFor(60, () -> talk().contains("Done: pause " + name)), talk());
        check("and the run is paused", waitFor(20, () -> "PAUSED".equals(status(run))), status(run));
        click("hoghm.tab.workflows");
        edt(() -> { service.select(run.toString()); return null; });
        check("a paused run: Go on or Stop for now, nothing else", waitFor(20, () -> stateButtons().equals(List.of("hoghm.run.continue", "hoghm.run.stop"))), stateButtons().toString());
        click("hoghm.tab.hoghm");
        say("Go on.\nFAKE: answer It goes on.|DO: unpause " + name);
        check("and goes on again", waitFor(60, () -> "RUNNING".equals(status(run))), status(run));
        say("End the slow step.\nFAKE: answer I can end it.|DO: end " + name + " a: too slow");
        check("ending a step asks first", waitFor(60, () -> button("hoghm.console.yes") != null && button("hoghm.console.yes").isEnabled()), talk());
        click("hoghm.tab.hoghm");
        shot("c3-asks", new int[][]{{1400, 340}, {300, 700}, {800, 250}});
        check("the talk shows its end, with Yes and No", inside("hoghm.console.yes") && inside("hoghm.console.no"), place(named("hoghm.console.yes")).toString());
        check("nothing has happened yet", "RUNNING".equals(step(run, "a").state()), step(run, "a").state());
        press("hoghm.console.no");
        check("No is kept", waitFor(40, () -> talk().contains("(you said no)") && button("hoghm.console.yes") == null), talk());
        check("and the step works on", "RUNNING".equals(step(run, "a").state()), step(run, "a").state());

        // ---- the menu of a step in the picture
        click("hoghm.tab.workflows");
        check("Workflows closes the talk", Front.WORKFLOWS.equals(page()) && !shown("hoghm.console.input"), page());
        edt(() -> { service.select(run.toString()); return null; });
        check("the new run is chosen", waitFor(20, () -> ask(() -> pictureHas("a"))), null);
        Model.Step working = ask(() -> TurnRules.step(service.snapshot().views().get(service.snapshot().selected()), "a"));
        List<String> menu = ask(() -> items(workflows().stepMenu(working)));
        check("a working step: End this step and I did it by hand are in its menu", menu.containsAll(List.of("hoghm.step.end", "hoghm.step.byhand", "hoghm.step.write")), menu.toString());
        shot("c4-menu");
        List<String> asked = new CopyOnWriteArrayList<>();
        edt(() -> { TestDialogManager.setTestInputDialog(new TestInputDialog() { @Override public String show(String m) { asked.add(m); return null; } }); return null; });
        edt(() -> { ((AbstractButton) item(workflows().stepMenu(working), "hoghm.step.end")).doClick(); return null; });
        Thread.sleep(1500);
        check("End this step: Cancel changes nothing", asked.size() == 1 && "RUNNING".equals(step(run, "a").state()), asked + " " + step(run, "a").state());
        edt(() -> { TestDialogManager.setTestInputDialog(new TestInputDialog() { @Override public String show(String m) { asked.add(m); return "I do it \"myself\": Այո"; } }); return null; });
        edt(() -> { ((AbstractButton) item(workflows().stepMenu(working), "hoghm.step.end")).doClick(); return null; });
        check("End this step: the step counts as failed, with the words", waitFor(40, () -> "FAILED".equals(step(run, "a").state()) && Objects.toString(step(run, "a").error(), "").contains("I do it \"myself\": Այո")), step(run, "a").state() + " " + step(run, "a").error());
        check("the failed step is shown", waitFor(20, () -> shown("hoghm.retry")), text("hoghm.turn.who"));
        Model.Step failed = ask(() -> TurnRules.step(service.snapshot().views().get(service.snapshot().selected()), "a"));
        check("a failed step: I did it by hand is there once, beside Try again", waitFor(10, () -> on("hoghm.failed.byhand")) && !ask(() -> items(workflows().stepMenu(failed))).contains("hoghm.step.byhand") && !ask(() -> items(workflows().stepMenu(failed))).contains("hoghm.step.end"), ask(() -> items(workflows().stepMenu(failed))).toString());
        shot("c5-ended", new int[][]{{1400, 340}, {300, 700}, {1400, 250}});
        check("a failed step: the title of the step, not its short name", text("hoghm.turn.who").contains("Title a"), text("hoghm.turn.who"));
        check("a failed step: all its buttons and the field are inside the panel", inside("hoghm.retry") && inside("hoghm.failed.byhand") && inside("hoghm.answer"), null);
        click("hoghm.failed.byhand");
        check("by hand without the result file is refused with the reason", waitFor(40, () -> !(text("hoghm.status.text") + text("hoghm.error")).isBlank()), text("hoghm.status.text") + " / " + text("hoghm.error"));
        check("and the step is still failed", "FAILED".equals(step(run, "a").state()), step(run, "a").state());
        check("the question for the words names the file", asked.get(asked.size() - 1).contains(run.resolve("out").resolve("a.txt").toString()), asked.get(asked.size() - 1));
        Path out = run.resolve("out").resolve("a.txt"); Files.createDirectories(out.getParent()); Files.writeString(out, "made by the user");
        waitFor(20, () -> on("hoghm.failed.byhand"));
        click("hoghm.failed.byhand");
        check("by hand: the workflow goes on with it and ends", waitFor(60, () -> "DONE".equals(status(run))), status(run) + " / " + text("hoghm.status.text"));
        check("by hand: the state says so", step(run, "a").word().contains("by hand"), step(run, "a").word());
        shot("c6-by-hand");

        // ---- "Open this chat in Air"; the talk here is there when Air can't
        click("hoghm.tab.hoghm");
        List<List<String>> doors = new CopyOnWriteArrayList<>();
        Deque<String> answers = new java.util.concurrent.ConcurrentLinkedDeque<>();
        edt(() -> { AirChats.door = (p, agent, session) -> { doors.add(List.of(p.getBasePath(), agent, session)); String a = answers.poll(); return a == null || a.isEmpty() ? null : a; }; return null; });
        Path airList = Path.of(System.getProperty("user.home"), ".jetbrains", "acp.json");
        click("hoghm.ask");
        check("Open this chat in Air: it says at once that it looks for it", text("hoghm.notice.text").contains("Looking for"), text("hoghm.notice.text"));
        check("without the agent in Air: it says why, and offers to add it", waitFor(60, () -> shown("hoghm.notice.add")) && text("hoghm.notice.text").contains("not in Air's list") && shown("hoghm.console.input"), text("hoghm.notice.text"));
        check("nothing was opened, the list is untouched", doors.isEmpty() && !Files.exists(airList), doors.toString());
        shot("c8-not-in-air", new int[][]{{1400, 340}, {300, 700}});
        List<String> added = new CopyOnWriteArrayList<>();
        edt(() -> { TestDialogManager.setTestDialog(m -> { added.add(m); return Messages.NO; }); return null; });
        press("hoghm.notice.add");
        Thread.sleep(1500);
        check("Add it asks first, and No changes nothing", added.size() == 1 && added.get(0).contains("acp.json") && !Files.exists(airList), added.toString());
        Files.createDirectories(airList.getParent()); Files.writeString(airList, "{\"agent_servers\": {\"Mine\": {\"command\": \"x\"}}, \"other\": 1}");
        edt(() -> { TestDialogManager.setTestDialog(m -> { added.add(m); return Messages.YES; }); return null; });
        press("hoghm.notice.add");
        check("Add it puts Hoghm into Air's list, the rest of the list stays", waitFor(60, () -> has(airList, "hoghm-air.py")) && has(airList, "\"Mine\"") && has(airList, "\"other\""), text("hoghm.notice.text"));
        check("and says so", waitFor(20, () -> !text("hoghm.notice.text").contains("Adding")), text("hoghm.notice.text"));
        shot("c8-added");
        answers.addAll(List.of("The list is not loaded yet.", "The list is not loaded yet."));
        click("hoghm.ask");
        check("Air gets the project, the agent and the chat, again until it is there", waitFor(90, () -> doors.size() == 3) && !later(2000, () -> doors.size() > 3), doors + " " + text("hoghm.notice.text"));
        check("it is the agent Hoghm, always with the same chat", !doors.isEmpty() && doors.stream().distinct().count() == 1 && doors.get(0).get(1).equals("acp.dynamic." + HexFormat.of().formatHex("acp.hoghm".getBytes(StandardCharsets.UTF_8))) && !doors.get(0).get(2).isBlank(), doors.toString());
        check("then the panel has nothing to say", waitFor(5, () -> !shown("hoghm.notice") || text("hoghm.notice.text").isBlank()), text("hoghm.notice.text"));
        answers.add("Air has no such service");
        click("hoghm.ask");
        check("an Air that can't do it: the talk here, with Try again", waitFor(60, () -> shown("hoghm.notice.retry") && shown("hoghm.console.input")), text("hoghm.notice.text"));
        check("the sentence says that it is the same chat", text("hoghm.notice.text").contains("it is the same chat"), text("hoghm.notice.text"));
        shot("c8-no-service");
        press("hoghm.notice.retry");
        check("Try again opens it, and the sentence is gone", waitFor(60, () -> doors.size() == 5) && waitFor(5, () -> !shown("hoghm.notice") || !text("hoghm.notice.text").contains("same chat")), doors.toString());
        check("every button says what it does", untipped(panel).isEmpty(), untipped(panel).toString());
        check("no text is read as HTML here either", html(panel).isEmpty(), html(panel).toString());

        // ---- the talk is kept
        newPanel(project);
        click("hoghm.tab.hoghm");
        check("a new panel shows the earlier talk", waitFor(30, () -> talk().contains("I am the played agent, Այո.") && talk().contains("(you said no)") && talkLines().contains("status")), talk());
        shot("c7-history", new int[][]{{1400, 340}, {300, 700}});
    }

    // ---- the Library, the check, Clean up
    private void care(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        newPanel(project);
        waitFor(30, () -> rows() > 3);
        int before = rows();
        Path oldest = runs(dir).stream().min(Comparator.comparing(p -> p.toFile().lastModified())).orElseThrow();

        // ---- the Library
        click("hoghm.tab.library");
        JList<?> list = (JList<?>) named("hoghm.library.list");
        edt(() -> { layRows(list); return null; });
        check("Library: agents, examples, pages and rules are listed", waitFor(30, () -> ask(() -> list.getModel().getSize() > 14)) && ask(() -> entries(list).containsAll(List.of("Agents", "hoghm", "reviewer", "Examples", "Pages", "Rules", "Checks", "concerned-places", "Hoghm with your code"))), ask(() -> entries(list).toString()));
        choose(list, "reviewer");
        check("Library: a worker's card can't be asked", text("hoghm.library.details").contains("from " + env.resolve("projects").resolve("team home Ա")) && !shown("hoghm.library.ask") && on("hoghm.library.open"), text("hoghm.library.details"));
        shot("d1-library", new int[][]{{1400, 340}, {300, 700}});
        choose(list, "control");
        check("Library: Hoghm's own pages come with it", text("hoghm.library.details").contains("comes with Hoghm"), text("hoghm.library.details"));
        choose(list, "reviewer");
        click("hoghm.library.open");
        check("Library: Open shows the card in the editor", waitFor(10, () -> ask(() -> Arrays.stream(FileEditorManager.getInstance(project).getOpenFiles()).anyMatch(f -> f.getName().equals("reviewer.json")))), text("hoghm.status.text"));
        check("Library: a further home's agent is there", ask(() -> entries(list).contains("team-tester")), ask(() -> entries(list).toString()));
        choose(list, "team-tester");
        check("Library: and it says from where", text("hoghm.library.details").contains("from " + env.resolve("projects").resolve("team home Ա")), text("hoghm.library.details"));
        choose(list, "decisions");
        check("Library: a helper can be asked", on("hoghm.library.ask"), text("hoghm.library.details"));
        press("hoghm.library.ask");
        check("Library: Ask leads to the talk, with the helper's name", waitFor(10, () -> shown("hoghm.console.input") && text("hoghm.console.input").startsWith("@decisions ")), text("hoghm.console.input"));
        click("hoghm.tab.library");
        choose(list, "decisions");
        press("hoghm.library.ask");
        check("Library: the name is not written twice", text("hoghm.console.input").trim().equals("@decisions"), text("hoghm.console.input"));
        check("Library: no text is read as HTML", html(panel).isEmpty(), html(panel).toString());

        // ---- the check; here there is no window, so IDEA is told that a window with a question is open (else a result that waits for the window to close is not noticed)
        Path relay = (System.getenv("LOCALAPPDATA") != null ? Path.of(System.getenv("LOCALAPPDATA")) : Path.of(System.getProperty("user.home"), ".local", "share")).resolve("Hoghm");
        boolean mine = relay.toAbsolutePath().normalize().startsWith(env.toAbsolutePath().normalize());  // never the files of a real PC
        check("the files of Hoghm 0.3 are made in the test folder", mine, relay.toString());
        List<Path> leftovers = mine ? List.of(relay.resolve("app-0.3.0-0123abcd"), relay.resolve("python-3.14.0")) : List.of();
        for (Path d : leftovers) Files.writeString(Files.createDirectories(d).resolve("x.py"), "# Hoghm 0.3");
        Object window = new Object();
        edt(() -> { com.intellij.openapi.application.impl.LaterInvocator.enterModal(window); return null; });
        modality = ModalityState.any();
        try {
        HoghmCheck k = edt(() -> new HoghmCheck(project, service));
        JComponent lines = edt(k::createCenterPanel);
        edt(() -> { var m = HoghmCheck.class.getDeclaredMethod("refresh", String.class); m.setAccessible(true); m.invoke(k, (Object) null); return null; });
        check("Check: files, Python and the lines of Hoghm are there", waitFor(40, () -> ask(() -> words(lines)).contains("Runs")) && ask(() -> words(lines)).contains("Python starts") && ask(() -> words(lines)).contains("Agent programs"), ask(() -> words(lines)));
        paint(lines, 700, 420, "0-check");
        edt(() -> { ((AbstractButton) find(lines, "hoghm.check.copy")).doClick(); return null; });
        check("Check: Copy puts the lines on the clipboard", clip().contains("Python starts") && clip().contains("ok"), clip());
        edt(() -> { k.close(1); return null; });

        // ---- Clean up
        HoghmClean d = edt(() -> new HoghmClean(project, service));
        JComponent c = edt(d::createCenterPanel);
        edt(() -> { var m = HoghmClean.class.getDeclaredMethod("updateRows"); m.setAccessible(true); m.invoke(d); return null; });
        JTable table = (JTable) find(c, "hoghm.clean.table");
        check("Clean up: all runs are in the table", waitFor(10, () -> ask(table::getRowCount) == before), ask(table::getRowCount) + " of " + before);
        List<String> asked = new CopyOnWriteArrayList<>();
        var old = edt(() -> TestDialogManager.setTestDialog(m -> { asked.add(m); return Messages.YES; }));
        if (mine) {
        check("Clean up: it offers the files of Hoghm 0.3", waitFor(40, () -> ask(() -> find(c, "hoghm.clean.oldfiles").isVisible()) && ask(() -> words((Container) find(c, "hoghm.clean.oldfiles"))).contains("0.3")), ask(() -> words(c)));
        paint(c, 750, 460, "0-clean");
        edt(() -> { ((AbstractButton) find(c, "hoghm.clean.oldfiles.delete")).doClick(); return null; });
        check("Clean up: after a yes only those files are gone", waitFor(60, () -> leftovers.stream().noneMatch(Files::exists)) && asked.size() == 1 && Files.isDirectory(relay), asked.toString());
        check("Clean up: and then it doesn't offer them any more", waitFor(40, () -> ask(() -> !find(c, "hoghm.clean.oldfiles").isVisible())), ask(() -> words(c)));
        }
        edt(() -> { ((AbstractButton) find(c, "hoghm.clean.old")).doClick(); return null; });
        check("Clean up: nothing of today is older than 7 days", ask(() -> ticked(table)) == 0, "" + ask(() -> ticked(table)));
        edt(() -> { ((JTextComponent) find(c, "hoghm.clean.days")).setText("0"); ((AbstractButton) find(c, "hoghm.clean.old")).doClick(); return null; });
        int all = ask(() -> ticked(table));
        check("Clean up: 0 days ticks the finished ones", all > 2, "" + all);
        edt(() -> { for (int i = 0; i < table.getRowCount(); i++) table.getModel().setValueAt(i == table.getRowCount() - 1 || i == table.getRowCount() - 2, i, 0); return null; });
        edt(() -> { ((AbstractButton) find(c, "hoghm.clean.hide")).doClick(); return null; });
        check("Clean up: two runs are hidden, and the list is shorter", waitFor(30, () -> rows() == before - 2), rows() + " of " + before);
        check("Clean up: the table still shows them", ask(table::getRowCount) == before && Files.isDirectory(oldest), null);
        check("Clean up: nothing is ticked any more", waitFor(10, () -> ask(() -> ticked(table)) == 0), "" + ask(() -> ticked(table)));
        waitFor(30, () -> ask(() -> find(c, "hoghm.clean.show").isEnabled()));  // while a command works, its buttons are off; a click then does nothing
        edt(() -> { table.getModel().setValueAt(true, table.getRowCount() - 1, 0); ((AbstractButton) find(c, "hoghm.clean.show")).doClick(); return null; });
        check("Clean up: one is shown again", waitFor(30, () -> rows() == before - 1), rows() + " of " + before);
        edt(() -> TestDialogManager.setTestDialog(m -> { asked.add(m); return 1; }));
        waitFor(10, () -> ask(() -> find(c, "hoghm.clean.delete").isEnabled()));
        edt(() -> { table.getModel().setValueAt(true, table.getRowCount() - 1, 0); ((AbstractButton) find(c, "hoghm.clean.delete")).doClick(); return null; });  // at once: until 0.5.1 a tick made now could be lost
        check("Clean up: deleting asks first, and Cancel deletes nothing", asked.size() == 2 && asked.get(1).startsWith("Delete 1 run for good?") && !later(1500, () -> ask(table::getRowCount) < before), asked.toString());
        edt(() -> TestDialogManager.setTestDialog(m -> { asked.add(m); return 0; }));
        edt(() -> { ((AbstractButton) find(c, "hoghm.clean.delete")).doClick(); return null; });
        check("Clean up: after the yes the run is gone, also from the disk", waitFor(30, () -> ask(table::getRowCount) == before - 1 && rows() == before - 2), ask(table::getRowCount) + " / " + rows() + " / " + ask(() -> words(c)));
        // ---- again and again, each time at once after the last answer (copies of a finished run)
        Path done = runs(dir).stream().filter(p -> "DONE".equals(status(p))).findFirst().orElseThrow();
        long times = Long.getLong("hoghm.test.deletes", 20);  // as often as 0.6.0 had to stand it
        List<Path> copies = new ArrayList<>();
        for (int i = 0; i < times; i++) copies.add(copy(done, done.resolveSibling(done.getFileName() + "-copy-" + i)));
        edt(() -> { service.refresh(); return null; });
        int rowsNow = before - 2 + (int) times, tableNow = before - 1 + (int) times;
        check("Clean up: the copies are in the list", waitFor(30, () -> rows() == rowsNow && ask(table::getRowCount) == tableNow), rows() + " / " + ask(table::getRowCount));
        int good = 0;
        for (int i = 0; i < times; i++) {
            Path gone = copies.get(i); int expected = tableNow - i - 1;
            waitFor(20, () -> ask(() -> find(c, "hoghm.clean.delete").isEnabled()));
            edt(() -> { tick(d, table, gone); ((AbstractButton) find(c, "hoghm.clean.delete")).doClick(); return null; });
            if (waitFor(30, () -> ask(table::getRowCount) == expected && !Files.exists(gone))) good++;
            else line("INFO delete " + (i + 1) + ": " + ask(table::getRowCount) + " rows, folder " + (Files.exists(gone) ? "still there" : "gone") + " / " + ask(() -> words(c)));
        }
        check("Clean up: deleting works each time, at once after the last one (" + good + " of " + times + " on " + (System.getProperty("os.name").startsWith("Windows") ? "Windows" : "Linux") + ")", good == times, null);
        edt(() -> { TestDialogManager.setTestDialog(old); d.close(1); return null; });
        } finally { edt(() -> { com.intellij.openapi.application.impl.LaterInvocator.leaveModal(window); return null; }); modality = ModalityState.nonModal(); }
        size(1400, 340);
        check("the names of the pages and the menu are there", Stream.of("hoghm.tab.hoghm", "hoghm.tab.workflows", "hoghm.tab.library", "hoghm.gear").allMatch(this::inside), null);
        size(300, 600);
        check("narrow: also they are not cut off", Stream.of("hoghm.tab.hoghm", "hoghm.tab.workflows", "hoghm.tab.library", "hoghm.gear").allMatch(this::inside), null);
        click("hoghm.tab.workflows");
        edt(() -> { service.select(null); return null; });
        shot("d2-glance", new int[][]{{1400, 340}, {300, 700}, {1400, 250}});
    }
    /** Ticks the row of this run. */
    private static void tick(HoghmClean d, JTable table, Path run) throws Exception {
        var f = HoghmClean.class.getDeclaredField("rows"); f.setAccessible(true);
        List<?> rows = (List<?>) f.get(d);
        for (int i = 0; i < rows.size(); i++) if (PanelRules.same(((Model.Run) rows.get(i)).runDir(), run.toString())) table.getModel().setValueAt(true, i, 0);
    }
    private static Path copy(Path from, Path to) throws IOException {
        try (var s = Files.walk(from)) { for (Path p : s.toList()) { Path t = to.resolve(from.relativize(p).toString()); if (Files.isDirectory(p)) Files.createDirectories(t); else Files.copy(p, t); } }
        return to;
    }

    // ---- 0.6.0 with the stand-in for what this Hoghm can't do yet (played.py)
    private Path stand;
    private String realFolder, realPython;
    private final List<List<String>> doors = new CopyOnWriteArrayList<>();

    /** on: the panel calls the stand-in (played.py), which passes everything else to the real Hoghm. */
    private void standIn(boolean on) throws Exception {
        HoghmSettings.Data d = HoghmSettings.get().getState();
        if (!on) { d.folder = realFolder; d.python = realPython; return; }
        realFolder = d.folder; realPython = d.python;
        List<String> real = HoghmSettings.commands(d).runs(Path.of("x"));
        stand = Files.createDirectories(env.resolve("stand-in"));
        Files.copy(Path.of(System.getProperty("hoghm.test.stage", "."), "idea-plugin-tests", "played.py"), stand.resolve("hoghm.py"), StandardCopyOption.REPLACE_EXISTING);
        JsonObject o = new JsonObject();
        o.addProperty("hoghm", real.get(4));
        Files.writeString(stand.resolve("real.json"), o.toString());
        d.folder = stand.toString(); d.python = real.get(0);
        AirChats.door = (p, agent, session) -> { doors.add(List.of(agent, session)); return null; };
    }
    private List<JsonObject> calls() throws IOException {
        Path f = stand.resolve("calls.log");
        if (!Files.exists(f)) return List.of();
        String all = Files.readString(f);  // the last line may just be being written
        return all.substring(0, all.lastIndexOf('\n') + 1).lines().filter(x -> !x.isBlank()).map(x -> JsonParser.parseString(x).getAsJsonObject()).toList();  // two programs writing at once can leave an empty line
    }
    private boolean called(String... start) {
        try { return calls().stream().anyMatch(c -> { var a = c.getAsJsonArray("args"); for (int i = 0; i < start.length; i++) if (a.size() <= i || !a.get(i).getAsString().equals(start[i])) return false; return true; }); }
        catch (IOException e) { return false; }
    }
    private String words(String... start) throws IOException {
        for (JsonObject c : calls()) { var a = c.getAsJsonArray("args"); boolean same = true; for (int i = 0; i < start.length; i++) same &= a.size() > i && a.get(i).getAsString().equals(start[i]); if (same && c.get("words").isJsonPrimitive()) return c.get("words").getAsString(); }
        return "";
    }
    private static JsonObject sample(String name) throws IOException { return JsonParser.parseString(Files.readString(Path.of(System.getProperty("hoghm.test.stage", "."), "idea-plugin", "samples", name))).getAsJsonObject(); }
    /** A made-up run of the stand-in. */
    private Path played(String name, JsonObject view, JsonObject extra) throws IOException {
        Path run = Files.createDirectories(stand.resolve("runs").resolve(name));
        view.addProperty("run", name);
        Files.writeString(run.resolve("view.json"), view.toString());
        extra.addProperty("created", java.time.Instant.now().toString());
        Files.writeString(run.resolve("played.json"), extra.toString());
        return run;
    }
    private static JsonObject only(JsonObject view, int item) { JsonObject v = view.deepCopy(); JsonArray all = v.getAsJsonArray("forMain"), one = new JsonArray(); one.add(all.get(item)); v.add("forMain", one); return v; }

    private void newer(Project project, Path dir) throws Exception {
        HoghmService service = project.getService(HoghmService.class);
        standIn(true);
        try {
            newPanel(project);
            review(project, service);
            questions(project, service);
            sessions(project, service);
            workspaces(project, service, dir);
            air(project);
            older(project, service, dir);
        } finally { standIn(false); }
    }

    /** 0.6.0: every new plan waits for the user, who sees what will be done. */
    private void review(Project project, HoghmService service) throws Exception {
        JsonObject main = new JsonObject();
        main.addProperty("session", "local:main-1"); main.addProperty("agent", "acp.dynamic.x-messages"); main.addProperty("listed", true); main.addProperty("said", "I have made this plan with you.");
        JsonObject extra = new JsonObject(); extra.add("main", main);
        int before = rows();
        Path first = played("review-1", sample("view-review-talk.json"), extra);
        edt(() -> { service.refresh(); return null; });
        check("review: a new plan is chosen at once, on the page Workflows", waitFor(30, () -> rows() == before + 1 && PanelRules.same(service.snapshot().selected(), first.toString()) && Front.WORKFLOWS.equals(page())), service.snapshot().selected());
        check("review: Start, Change it with Main, Discard", waitFor(10, () -> on("hoghm.turn.plan.ok") && on("hoghm.turn.plan.change") && on("hoghm.turn.plan.no")), visibleButtons().toString());
        check("review: nothing else to press while it waits for its start", stateButtons().isEmpty() && !shown("hoghm.mainchat"), stateButtons().toString());
        String all = words((Container) named("hoghm.turn"));
        check("review: the talk with Main stands above, as a short conversation", count(panel, "hoghm.review.talk") == 2 && all.contains("I want a small game for my nephew"), all);
        check("review: each step, who does it, what repeats", Stream.of("1.  Build the game", "2.  Test it in the browser", "3.  You look at the game").allMatch(t -> byText(panel, t) != null) && all.contains("at most 3 times") && all.contains("writer · Codex"), all);
        check("review: what you decide, what it costs, what each button does", all.contains("What you decide on the way") && all.contains("with your account") && all.contains("The agents begin with “Build the game”."), all);
        check("review: the task of a step is shown after a click on it", !all.contains("arrow keys") && clickText("1.  Build the game") && waitFor(5, () -> words((Container) named("hoghm.turn")).contains("arrow keys")), null);
        check("review: the picture of the plan is there", shown("hoghm.picture") && pictureHas("build"), null);
        shot("r1-review", new int[][]{{1400, 340}, {300, 700}, {1400, 250}, {1000, 700}});
        // ---- Change it with Main: Main's chat opens; then a new plan stands in its place
        doors.clear();
        click("hoghm.turn.plan.change");
        check("Change it with Main: Air shows Main's chat", waitFor(20, () -> doors.contains(List.of("acp.dynamic.x-messages", "local:main-1"))), doors + " " + text("hoghm.notice.text"));
        check("and the panel says where to go on", waitFor(10, () -> text("hoghm.notice.text").contains("Main's chat is open in Air")), text("hoghm.notice.text"));
        JsonObject marked = JsonParser.parseString(Files.readString(first.resolve("played.json"))).getAsJsonObject(); marked.addProperty("hidden", true);
        Files.writeString(first.resolve("played.json"), marked.toString());
        JsonObject changed = sample("view-review-talk.json"), plan = changed.getAsJsonArray("forMain").get(0).getAsJsonObject();
        JsonArray what = new JsonArray(); what.add("At the end the game says that you have found everything."); plan.add("changed", what);
        JsonObject after = new JsonObject(); after.add("approve", only(sample("view-asks.json"), 0));
        JsonObject extra2 = new JsonObject(); extra2.add("after", after); extra2.add("main", main);
        Path second = played("review-2", changed, extra2);
        edt(() -> { service.refresh(); return null; });
        check("the new plan waits again, in the place of the old one", waitFor(30, () -> PanelRules.same(service.snapshot().selected(), second.toString()) && rows() == before + 1), rows() + " " + service.snapshot().selected());
        check("it says what is different", waitFor(10, () -> shown("hoghm.review.changed") && words((Container) named("hoghm.review.changed")).contains("you have found everything")), null);
        shot("r2-changed", new int[][]{{1400, 340}});
        click("hoghm.turn.plan.ok");
        check("Start: the plan is approved, nothing else", waitFor(20, () -> called("approve", second.toString())) && !called("decline"), calls().toString());
        Files.writeString(second.resolve("view.json"), only(sample("view-asks.json"), 0).toString());
    }

    /** 0.6.0: who asks and why, what it is about, what each answer does; findings are ticked. */
    private void questions(Project project, HoghmService service) throws Exception {
        Path run = stand.resolve("runs").resolve("review-2");
        edt(() -> { service.select(run.toString()); service.refresh(); return null; });
        check("gate: who asks, and in which step", waitFor(30, () -> text("hoghm.turn.who").contains("You look at the game") && text("hoghm.turn.who").contains("step 3 of 3")), text("hoghm.turn.who"));
        check("gate: the question is large", text("hoghm.turn.text").equals("Which findings must be repaired?") && ask(() -> named("hoghm.turn.text").getFont().getSize() > new JLabel().getFont().getSize()), text("hoghm.turn.text"));
        check("gate: the findings can be ticked", Stream.of("hoghm.finding.1", "hoghm.finding.2", "hoghm.finding.3").allMatch(this::on) && text("hoghm.findings.count").equals("0 of 3 ticked"), text("hoghm.findings.count"));
        press("hoghm.findings.all");
        check("gate: All ticks all of them", text("hoghm.findings.count").equals("3 of 3 ticked") && ask(() -> ((AbstractButton) named("hoghm.finding.2")).isSelected()), text("hoghm.findings.count"));
        press("hoghm.findings.none");
        check("gate: None ticks none", text("hoghm.findings.count").equals("0 of 3 ticked"), text("hoghm.findings.count"));
        String all = words((Container) named("hoghm.turn"));
        check("gate: what each answer does stands beside it", all.contains("The game is taken as it is") && all.contains("works again with the ticked findings"), all);
        check("gate: what it is about can be opened", shown("hoghm.background.1") && !all.contains("## FAIL"), null);
        press("hoghm.background.1");
        check("gate: and then it is shown as text with its marks", waitFor(5, () -> words((Container) named("hoghm.turn")).contains("## FAIL")), null);
        shot("q1-gate", new int[][]{{1400, 340}, {300, 700}, {1400, 250}, {1000, 700}});
        press("hoghm.finding.1"); press("hoghm.finding.3");
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("and a bigger island"); return null; });
        click("hoghm.gate.again");
        check("gate: the ticked findings and the own words are sent", waitFor(20, () -> called("answer", run.toString(), "look", "--round", "1", "--action", "REWORK")) && words("answer", run.toString(), "look").contains("\"which\":\"1, 3: and a bigger island\""), words("answer", run.toString(), "look"));
        // ---- a question of an agent, with its reason
        Files.writeString(run.resolve("view.json"), only(sample("view-asks.json"), 1).toString());
        check("question: who asks and in which step", waitFor(30, () -> text("hoghm.turn.who").equals("“Test it in the browser” asks · step 2 of 3")), text("hoghm.turn.who"));
        check("question: why it asks", text("hoghm.turn.why").contains("not which one"), text("hoghm.turn.why"));
        check("question: what it is about is open at once", waitFor(5, () -> words((Container) named("hoghm.turn")).contains("Open the game and play it to the end")), null);
        shot("q2-question", new int[][]{{1400, 340}, {300, 700}});
        edt(() -> { ((JTextComponent) named("hoghm.answer")).setText("Yes, on a phone too"); return null; });
        click("hoghm.send");
        check("question: the answer is sent", waitFor(20, () -> called("reply", run.toString(), "m-7")) && words("reply", run.toString(), "m-7").equals("Yes, on a phone too"), calls().toString());
        // ---- a failed step
        Files.writeString(run.resolve("view.json"), only(sample("view-asks.json"), 2).toString());
        check("failed step: Try again / Send back with words / I did it by hand / End for good", waitFor(30, () -> on("hoghm.retry") && on("hoghm.failed.again") && on("hoghm.failed.byhand") && on("hoghm.gate.stop")), visibleButtons().toString());
        check("failed step: no two buttons with the same words, each says what it does", sameWords().isEmpty() && untipped(panel).isEmpty(), sameWords() + " " + untipped(panel));
        shot("q3-failed", new int[][]{{1400, 340}, {300, 700}, {1400, 250}});
        List<String> asked = new CopyOnWriteArrayList<>();
        var before = edt(() -> TestDialogManager.setTestDialog(m -> { asked.add(m); return Messages.YES; }));
        click("hoghm.gate.stop");
        check("End for good asks first, then ends the run", waitFor(20, () -> called("answer", run.toString(), "build", "--action", "STOP")) && asked.size() == 1, asked + " " + calls());
        edt(() -> TestDialogManager.setTestDialog(before));
        Files.writeString(run.resolve("view.json"), sample("view-gate.json").toString());
        check("a gate of an older form looks as before: no reason, no background", waitFor(30, () -> on("hoghm.gate.continue") && !text("hoghm.turn.who").contains("step 3 of 3")) && !shown("hoghm.turn.why") && named("hoghm.background.1") == null, text("hoghm.turn.who"));
        theme("ExperimentalDark", true);
        edt(() -> { SwingUtilities.updateComponentTreeUI(panel); return null; });
        Files.writeString(run.resolve("view.json"), only(sample("view-asks.json"), 0).toString());
        waitFor(30, () -> text("hoghm.turn.text").equals("Which findings must be repaired?"));
        press("hoghm.background.1");
        shot("q1-gate-dark", new int[][]{{1400, 340}, {300, 700}});
        theme("ExperimentalLight", false);
        edt(() -> { SwingUtilities.updateComponentTreeUI(panel); return null; });
    }

    /** 0.6.0: from a step, and from Main, to its chat in Air and the path of its session. */
    private void sessions(Project project, HoghmService service) throws Exception {
        Path file = Files.createDirectories(env.resolve("sessions")).resolve("build.jsonl"), mainFile = file.resolveSibling("main.jsonl");
        Files.writeString(file, "{}\n"); Files.writeString(mainFile, "{}\n");
        JsonObject build = new JsonObject(), air = new JsonObject(), mine = new JsonObject(), mainAir = new JsonObject(), sessions = new JsonObject(), main = new JsonObject(), extra = new JsonObject();
        air.addProperty("session", "local:build-1"); air.addProperty("agent", "acp.dynamic.x-messages");
        build.addProperty("agent", "codex"); build.addProperty("id", "01a00000-0000-7000-8000-00000000000b"); build.addProperty("file", file.toString()); build.add("air", air);
        mainAir.addProperty("session", "local:main-2"); mainAir.addProperty("agent", "acp.dynamic.x-messages");
        mine.addProperty("agent", "codex"); mine.addProperty("id", "01a00000-0000-7000-8000-00000000000c"); mine.addProperty("file", mainFile.toString()); mine.add("air", mainAir);
        sessions.add("build", build); sessions.add("main", mine);
        main.addProperty("session", "local:main-2"); main.addProperty("agent", "acp.dynamic.x-messages"); main.addProperty("listed", true);
        extra.add("sessions", sessions); extra.add("main", main);
        JsonObject view = sample("view-asks.json");
        view.add("forMain", new JsonArray()); view.addProperty("status", "RUNNING"); view.addProperty("statusWord", "running");
        JsonArray steps = view.getAsJsonArray("steps");
        for (var s : steps) s.getAsJsonObject().addProperty("attempt", 1);
        steps.get(1).getAsJsonObject().addProperty("state", "RUNNING"); steps.get(1).getAsJsonObject().addProperty("word", "works");
        Path run = played("sessions-1", view, extra);
        edt(() -> { service.refresh(); return null; });
        check("sessions: the new run is chosen at once", waitFor(30, () -> PanelRules.same(service.snapshot().selected(), run.toString())), service.snapshot().selected());
        check("a run with a Main chat: Open Main chat beside it", waitFor(20, () -> on("hoghm.mainchat")), null);
        waitFor(20, () -> ask(() -> TurnRules.step(service.snapshot().views().get(service.snapshot().selected()), "build")) != null);
        Model.Step step = ask(() -> TurnRules.step(service.snapshot().views().get(service.snapshot().selected()), "build"));
        JPopupMenu menu = ask(() -> workflows().stepMenu(step));
        check("the menu of a step: its chat in Air and the path of its session", ask(() -> items(menu)).containsAll(List.of("hoghm.session.open", "hoghm.session.copy")), ask(() -> items(menu)).toString());
        check("Hoghm is asked in the background, and then they are on", waitFor(20, () -> ask(() -> item(menu, "hoghm.session.copy").isEnabled() && item(menu, "hoghm.session.open").isEnabled())), null);
        edt(() -> { ((AbstractButton) item(menu, "hoghm.session.copy")).doClick(); return null; });
        check("Copy the path of its session: it is on the clipboard", clip().equals(file.toString()), clip());
        doors.clear();
        edt(() -> { ((AbstractButton) item(menu, "hoghm.session.open")).doClick(); return null; });
        check("Open its chat in Air: Air shows that chat", waitFor(20, () -> doors.contains(List.of("acp.dynamic.x-messages", "local:build-1"))), doors.toString());
        Model.Step tested = ask(() -> TurnRules.step(service.snapshot().views().get(service.snapshot().selected()), "test"));
        JPopupMenu other = ask(() -> workflows().stepMenu(tested));
        check("a step without a session: a note says why", waitFor(20, () -> ask(() -> item(other, "hoghm.session.note").isVisible() && ((AbstractButton) item(other, "hoghm.session.note")).getText().contains("no session") && !item(other, "hoghm.session.copy").isEnabled())), ask(() -> ((AbstractButton) item(other, "hoghm.session.note")).getText()));
        JPopupMenu more = ask(() -> workflows().moreMenu());
        check("beside Main: the path of Main's session", waitFor(20, () -> ask(() -> item(more, "hoghm.session.copy") != null && item(more, "hoghm.session.copy").isEnabled() && ((AbstractButton) item(more, "hoghm.session.copy")).getText().equals("Copy the path of Main's session"))), ask(() -> items(more)).toString());
        edt(() -> { ((AbstractButton) item(more, "hoghm.session.copy")).doClick(); return null; });
        check("and it is copied", clip().equals(mainFile.toString()), clip());
        doors.clear();
        click("hoghm.mainchat");
        check("Open Main chat: Air shows it", waitFor(20, () -> doors.contains(List.of("acp.dynamic.x-messages", "local:main-2"))), doors.toString());
        shot("s2-sessions", new int[][]{{1400, 340}, {300, 700}});
        JsonObject gone = JsonParser.parseString(Files.readString(run.resolve("played.json"))).getAsJsonObject(); gone.addProperty("hidden", true);
        Files.writeString(run.resolve("played.json"), gone.toString());
    }

    /** 0.6.0: an example or a demo with one click: a copy in the project, a Main chat that knows it, Air shows the chat. A test PC has no Codex: main.json plays Main's chat. */
    private void workspaces(Project project, HoghmService service, Path dir) throws Exception {
        Path mainAnswer = stand.resolve("main.json");
        Files.writeString(mainAnswer, "{\"session\": \"local:main-1\", \"agent\": \"acp.dynamic.x-messages\", \"listed\": true, \"said\": \"Hello! I have read the task.\\nShall I start?\"}");
        click("hoghm.tab.library");
        JList<?> list = (JList<?>) named("hoghm.library.list");
        edt(() -> { layRows(list); return null; });
        check("Library: the three demos and the examples", waitFor(30, () -> ask(() -> entries(list)).containsAll(List.of("Demos", "checkers", "puzzle", "island", "Examples"))), ask(() -> entries(list)).toString());
        edt(() -> { ((HoghmPanel) panel).chooseDemo(); return null; });
        check("a demo: Play it (no account needed) and With real agents", waitFor(10, () -> on("hoghm.library.play") && on("hoghm.library.real")) && text2("hoghm.library.play").equals("Play it (no account needed)"), text("hoghm.library.details"));
        shot("w1-demo", new int[][]{{1400, 340}, {300, 700}});
        doors.clear();
        press("hoghm.library.real");
        check("With real agents: a line says what happens", waitFor(10, () -> text("hoghm.notice.text").contains("Main reads")), text("hoghm.notice.text"));
        check("the demo says that Air makes a group", text("hoghm.library.details").contains("Air asks whether it may make a group"), text("hoghm.library.details"));
        check("it is copied into the project", waitFor(30, () -> called("workspace", "open", "checkers")) && Files.isDirectory(dir.resolve(".hoghm").resolve("work").resolve("checkers")), calls().toString());
        check("then Main gets to know it, and Air shows its chat", waitFor(30, () -> called("main") && doors.contains(List.of("acp.dynamic.x-messages", "local:main-1"))), doors + " " + text("hoghm.notice.text"));
        check("and the panel says what to do there", waitFor(10, () -> text("hoghm.notice.text").contains("Main's chat is open in Air") && text("hoghm.notice.text").contains("Main says: Hello! I have read the task.")), text("hoghm.notice.text"));
        check("and that Air will ask for the group", text("hoghm.notice.text").contains("Allow for This Session"), text("hoghm.notice.text"));
        shot("w2-main-open", new int[][]{{1400, 340}, {300, 700}});
        // ---- the plan of this workspace gets its OK in Air, while another run is shown
        JsonObject card = new JsonObject(); card.addProperty("folder", dir.resolve(".hoghm").resolve("work").resolve("checkers").toString()); card.addProperty("title", "Three agents play checkers");
        JsonObject offered = sample("view-review-talk.json"); offered.add("workspace", card);
        JsonObject inAir = new JsonObject(); inAir.addProperty("controller", "hoghm-1"); inAir.addProperty("asks", true);
        Path group = played("group-1", offered, new JsonObject());
        waitFor(30, () -> PanelRules.same(service.snapshot().selected(), group.toString()));
        edt(() -> { service.select(null); return null; });
        check("the plan only waits: Main's line stays", !later(4000, () -> !text("hoghm.notice.text").contains("Main's chat is open in Air")), text("hoghm.notice.text"));
        JsonObject works = offered.deepCopy(); works.add("forMain", new JsonArray()); works.addProperty("status", "RUNNING"); works.addProperty("statusWord", "running"); works.add("air", inAir);
        works.getAsJsonArray("steps").forEach(s -> { if ("agent".equals(s.getAsJsonObject().get("kind").getAsString())) s.getAsJsonObject().addProperty("state", "RUNNING"); });
        Files.writeString(group.resolve("view.json"), works.toString());
        check("its OK came in Air: the panel shows it", waitFor(30, () -> PanelRules.same(service.snapshot().selected(), group.toString())), service.snapshot().selected());
        check("the line says now what Air asks", waitFor(10, () -> text("hoghm.notice.text").contains("works.") && text("hoghm.notice.text").contains("Allow for This Session") && !text("hoghm.notice.text").contains("Tell it there")), text("hoghm.notice.text"));
        JsonObject quiet = works.deepCopy(); quiet.getAsJsonObject("air").addProperty("asks", false);
        Files.writeString(group.resolve("view.json"), quiet.toString());
        check("Air has its answer: the line is gone", waitFor(10, () -> text("hoghm.notice.text").isBlank()), text("hoghm.notice.text"));
        JsonObject away = JsonParser.parseString(Files.readString(group.resolve("played.json"))).getAsJsonObject(); away.addProperty("hidden", true); Files.writeString(group.resolve("played.json"), away.toString());
        edt(() -> { service.select(null); service.refresh(); return null; });
        waitFor(20, () -> service.snapshot().runs().stream().allMatch(r -> !PanelRules.same(r.runDir(), group.toString()) || r.hidden()));
        int before = rows();
        List<Path> old = runs(dir);
        click("hoghm.tab.library");
        edt(() -> { ((HoghmPanel) panel).chooseDemo(); return null; });
        waitFor(10, () -> on("hoghm.library.play"));
        press("hoghm.library.play");
        check("Play it: the demo starts with test agents, and is shown at once", waitFor(40, () -> rows() == before + 1 && newRun(dir, old) != null && PanelRules.same(service.snapshot().selected(), newRun(dir, old).toString()) && Front.WORKFLOWS.equals(page())), calls().toString());
        check("it is the demo that was chosen", calls().stream().anyMatch(c -> c.toString().contains("\"--name\",\"checkers\"") && c.toString().contains("--test-agents")), calls().toString());
        Path demo = newRun(dir, old);
        check("the demo waits for its start, with its plan", waitFor(30, () -> on("hoghm.turn.plan.ok")) && text("hoghm.turn.who").contains("Look at the plan"), text("hoghm.turn.who"));
        shot("w3-demo-review", new int[][]{{1400, 340}, {300, 700}, {1400, 250}, {1000, 700}});
        passReview(demo);
        check("after Start its agents work, and Main is asked", waitFor(60, () -> text("hoghm.turn.text").contains("Who will win")), text("hoghm.turn.text"));
        check("the question says why it is asked", !text("hoghm.turn.why").isBlank(), text("hoghm.turn.who") + " / " + text("hoghm.turn.why"));
        shot("w4-demo-question", new int[][]{{1400, 340}, {300, 700}});
        click("hoghm.run.stop");
        waitFor(30, () -> "STOPPED".equals(status(demo)));
        // ---- an example, when Air can't have Main's chat
        Files.writeString(mainAnswer, "{\"session\": null, \"agent\": null, \"listed\": false, \"said\": null}");
        click("hoghm.tab.library");
        edt(() -> { ((HoghmPanel) panel).libraryOf("Examples"); return null; });
        waitFor(10, () -> ask(() -> entries((JList<?>) named("hoghm.library.list"))).contains("review-and-repair"));
        choose((JList<?>) named("hoghm.library.list"), "review-and-repair");  // not the made-up one of the team home, which has no plan that works
        check("an example: Use this example", waitFor(10, () -> on("hoghm.library.use")), text("hoghm.library.details"));
        List<Path> before2 = runs(dir);
        press("hoghm.library.use");
        check("without the agent for Main in Air: it says so, and offers to add it or to look at the plan here", waitFor(60, () -> text("hoghm.notice.text").contains("Codex + messages") && shown("hoghm.notice.add") && shown("hoghm.notice.here")), text("hoghm.notice.text"));
        shot("w5-no-air", new int[][]{{1400, 340}, {300, 700}});
        press("hoghm.notice.here");
        check("Look at the plan here: the plan is made in the panel and shown at once", waitFor(60, () -> newRun(dir, before2) != null && PanelRules.same(service.snapshot().selected(), newRun(dir, before2).toString())), service.snapshot().selected());
        Path space = newRun(dir, before2);
        check("it waits for the user's look; nothing works before Start", waitFor(30, () -> on("hoghm.turn.plan.ok")) && view(space).steps().stream().allMatch(x -> List.of("WAITING", "PLANNED").contains(x.state()) || !"agent".equals(x.kind())), status(space));
        check("its steps work in the copy of the example", space.startsWith(dir.resolve(".hoghm").resolve("work")), space.toString());
        shot("w6-example-review", new int[][]{{1400, 340}, {300, 700}, {1400, 250}});
        click("hoghm.turn.plan.no");  // its agents would be real ones
        check("Discard: the plan is put away, nothing has worked", waitFor(30, () -> view(space) != null && view(space).forMain().isEmpty() && !"WAITING_FOR_MAIN".equals(status(space))), status(space));
        Files.delete(mainAnswer);
        // ---- the hello is sent with the next question, saving a workflow as a file
        click("hoghm.tab.hoghm");
        check("the first words stand at the end of the talk again", waitFor(20, () -> shown("hoghm.hello")), talk());
        say("What is a workspace?\nFAKE: answer A folder with your wish and its plan.");
        check("the question carries what Hoghm has said above it", waitFor(30, () -> { try { return words("ask", "--stdin-json").contains("Hello, I am Hoghm"); } catch (IOException e) { return false; } }), calls().toString());
        // ---- 0.7.5: the plan is made in the talk
        waitFor(60, () -> talk().contains("A folder with your wish and its plan."));
        List<Path> before3 = runs(dir);
        say("One agent writes a poem, another one checks it.\nFAKE: answer Two steps.|PLAN:|{\"name\": \"poem\", \"title\": \"A poem and its check\", \"agents\": {\"w\": {\"agent\": \"codex\", \"model\": \"gpt-6.1-terra\", \"effort\": \"low\"}}, \"steps\": [{\"step\": \"write\", \"title\": \"Write it\", \"task\": \"Write a poem.\"}, {\"step\": \"check\", \"title\": \"Check it\", \"after\": [\"write\"], \"task\": \"Check it.\"}]}|END PLAN");
        check("the plan from the talk: a button that leads to it, no JSON", waitFor(90, () -> button("hoghm.console.plan") != null) && talk().contains("Two steps.") && !talk().contains("\nEND PLAN") && !talk().contains("Done: plan"), talk());
        shot("w8-plan-from-talk", new int[][]{{1400, 340}, {300, 700}});
        press("hoghm.console.plan");
        Path poem = newRun(dir, before3);
        check("Look at the plan: it is shown under Workflows and waits for Start", poem != null && waitFor(30, () -> Front.WORKFLOWS.equals(page()) && PanelRules.same(service.snapshot().selected(), poem.toString()) && on("hoghm.turn.plan.ok")), service.snapshot().selected());
        check("nothing has worked yet", view(poem).steps().stream().noneMatch(x -> List.of("RUNNING", "DONE").contains(x.state())), status(poem));
        service.begins(poem.toString());
        check("after Start the panel says at once that it is starting", waitFor(5, () -> text("hoghm.notice.text").contains("Starting the workflow")), text("hoghm.notice.text"));
        service.begun(poem.toString());
        check("and takes the line away again", waitFor(5, () -> !shown("hoghm.notice") || !text("hoghm.notice.text").contains("Starting")), text("hoghm.notice.text"));
        click("hoghm.turn.plan.no");  // its agents would be real ones
        waitFor(30, () -> view(poem).forMain().isEmpty());
        // one press on Start is enough, also when no program works on the workflow (23 Dec: the OK was saved, but nothing started)
        click("hoghm.tab.hoghm");
        List<Path> before4 = runs(dir);
        say("Only a command.\nFAKE: answer One step.|PLAN:|{\"name\": \"one-command\", \"title\": \"One command\", \"agents\": {}, \"steps\": [{\"step\": \"hello\", \"title\": \"Say hello\", \"run\": [\"{python}\", \"-c\", \"print(1)\"]}]}|END PLAN");
        waitFor(90, () -> newRun(dir, before4) != null && talk().contains("One command"));
        Path single = newRun(dir, before4);
        check("a plan with one command waits for Start, and no program works on it", single != null && waitFor(20, () -> view(single) != null && !view(single).forMain().isEmpty()) && waitFor(10, () -> !Files.exists(single.resolve("controller.json"))), talk());
        edt(() -> { service.refresh(); service.showRun(single.toString()); return null; });
        waitFor(20, () -> PanelRules.same(service.snapshot().selected(), single.toString()) && on("hoghm.turn.plan.ok"));
        long approved = count("approve");
        click("hoghm.turn.plan.ok");
        check("one press on Start: the button waits, the workflow runs to its end", waitFor(5, () -> !on("hoghm.turn.plan.ok")) && waitFor(90, () -> "DONE".equals(status(single))), status(single) + " " + text("hoghm.status.text") + " " + lastEvents(single) + " " + calls());
        check("and the OK was given once", count("approve") == approved + 1, calls().toString());
        Model.Run stopped = ask(() -> service.snapshot().runs().stream().filter(r -> PanelRules.same(r.runDir(), demo.toString())).findFirst().orElseThrow());
        Path out = env.resolve("saved.hoghm.json");
        edt(() -> { workflows().saveTo(stopped, out, List.of("secret-word"), List.of()); return null; });
        check("Save as a file: the workflow is in one file, with what must be hidden", waitFor(40, () -> Files.exists(out)) && called("workspace", "save", demo.toString()) && calls().stream().anyMatch(c -> c.toString().contains("\"--hide\",\"secret-word\"")), calls().toString() + " " + text("hoghm.notice.text"));
        String refused = "The package was not written. The check found 1 thing that may be private (it looks for patterns, not for meaning):\n  steps/a.md, line 3: password: se*****rd\nFor each one look at the text in its file and decide:\n  --hide TEXT   replaces TEXT everywhere in the package";
        check("only a refusal for private texts asks what to hide", HoghmPrivate.found(refused) && !HoghmPrivate.found("This workspace can't be saved as a file: too big."), null);
        HoghmPrivate why = edt(() -> new HoghmPrivate(project, refused));
        JComponent form = edt(why::createCenterPanel);
        check("it says what was found, without the words for the terminal", ask(() -> words(form)).contains("se*****rd") && !ask(() -> words(form)).contains("--hide"), ask(() -> words(form)));
        edt(() -> { ((JTextComponent) find(form, "hoghm.private.hide")).setText("secret-word\n  \nanother one"); return null; });
        check("when something private is found, the user says what is hidden, one text on each line", ask(why::hide).equals(List.of("secret-word", "another one")) && ask(why::allow).isEmpty(), ask(why::hide).toString());
        paint(form, 640, 420, "w7-private");
        edt(() -> { why.close(1); return null; });
    }

    /** With Hoghm 0.5.1 the panel hides what that one can't do. */
    private long count(String... start) throws IOException {
        return calls().stream().filter(c -> { var a = c.getAsJsonArray("args"); for (int i = 0; i < start.length; i++) if (a.size() <= i || !a.get(i).getAsString().equals(start[i])) return false; return true; }).count();
    }

    /** 0.7.4: a demo with real agents always goes through Main and Air, also when Hoghm was slow to say hello; an older messages program in Air is said before anything starts. */
    private void air(Project project) throws Exception {
        Path slow = stand.resolve("slow.json"), air = stand.resolve("air.json"), main = stand.resolve("main.json");
        Files.writeString(main, "{\"session\": \"local:main-1\", \"agent\": \"acp.dynamic.x-messages\", \"listed\": true, \"said\": \"Hello again.\"}");
        Files.writeString(air, "{\"session\": null, \"agent\": \"acp.dynamic.x-messages\", \"listed\": true, \"old\": true, \"said\": null}");
        Files.writeString(slow, "{\"helpers\": 30}");  // longer than the panel waits
        try {
            long demos = count("demo", "--home"), hellos = count("helpers", "hello"), opened = count("workspace", "open");
            newPanel(project);
            check("slow start: Hoghm is asked for its first words", waitFor(15, () -> { try { return count("helpers", "hello") > hellos; } catch (IOException e) { return false; } }), calls().toString());
            Files.delete(slow);
            click("hoghm.tab.hoghm");
            check("slow start: no answer in time, and the two ways to begin are there", waitFor(35, () -> on("hoghm.offer.demo") && named("hoghm.hello") == null), talk());
            click("hoghm.tab.library");
            edt(() -> { ((HoghmPanel) panel).chooseDemo(); return null; });
            waitFor(20, () -> on("hoghm.library.real"));
            press("hoghm.library.real");
            check("an older messages program: it is said before anything starts", waitFor(20, () -> on("hoghm.notice.renew") && on("hoghm.notice.goon")) && count("workspace", "open") == opened, text("hoghm.notice.text"));
            shot("w9-renew", new int[][]{{1400, 340}, {300, 700}});
            press("hoghm.notice.renew");
            check("Renew it: done, and IDEA must be restarted", waitFor(20, () -> text("hoghm.notice.text").contains("Restart IDEA once")) && called("fix", "air-chat"), text("hoghm.notice.text"));
            press("hoghm.library.real");
            waitFor(20, () -> on("hoghm.notice.goon"));
            press("hoghm.notice.goon");
            check("Go on without: Main's chat opens all the same", waitFor(40, () -> text("hoghm.notice.text").contains("Main's chat is open in Air")), text("hoghm.notice.text"));
            check("after a slow start the demo goes through Main, not past it", count("demo", "--home") == demos && count("workspace", "open") == opened + 1, calls().toString());
            click("hoghm.tab.hoghm");
            check("Hoghm is asked again, and then says hello", waitFor(40, () -> named("hoghm.hello") != null), talk());
        } finally { Files.deleteIfExists(slow); Files.deleteIfExists(air); Files.deleteIfExists(main); }
    }

    private void older(Project project, HoghmService service, Path dir) throws Exception {
        Files.writeString(stand.resolve("old"), "");
        try {
            newPanel(project);
            click("hoghm.tab.hoghm");
            check("0.5.1: no first words, but the two ways to begin", waitFor(20, () -> on("hoghm.offer.demo") && on("hoghm.offer.plan")) && named("hoghm.hello") == null, talk());
            check("0.5.1: the menu has no workspace file", !ask(() -> items(((HoghmPanel) panel).gearMenu())).contains("hoghm.open"), null);
            click("hoghm.tab.library");
            edt(() -> { ((HoghmPanel) panel).libraryOf("Examples"); return null; });
            waitFor(20, () -> ask(() -> entries((JList<?>) named("hoghm.library.list"))).contains("Examples"));
            check("0.5.1: an example can't be used as a workspace", !later(3000, () -> shown("hoghm.library.use")), text("hoghm.library.details"));
            edt(() -> { ((HoghmPanel) panel).chooseDemo(); return null; });
            check("0.5.1: the demo is there, as before", waitFor(10, () -> on("hoghm.library.play")), text("hoghm.library.details"));
            shot("o1-older", new int[][]{{1400, 340}});
            click("hoghm.tab.workflows");
            Path done = runs(dir).stream().filter(p -> "DONE".equals(status(p))).findFirst().orElseThrow();
            edt(() -> { service.select(done.toString()); return null; });
            waitFor(10, () -> shown("hoghm.run.title"));
            Model.Step first = ask(() -> service.snapshot().views().get(service.snapshot().selected()).steps().stream().filter(s -> "agent".equals(s.kind())).findFirst().orElseThrow());
            check("0.5.1: no session in the menu of a step", !ask(() -> items(workflows().stepMenu(first))).contains("hoghm.session.copy"), ask(() -> items(workflows().stepMenu(first))).toString());
            check("0.5.1: the panel says nothing went wrong", text("hoghm.status.text").isBlank() || !shown("hoghm.status"), text("hoghm.status.text"));
        } finally { Files.delete(stand.resolve("old")); }
    }

    static final List<List<String>> OPENED = new CopyOnWriteArrayList<>();
    static volatile boolean airOn = true;
    /** Stands in for the action that Air has for other plugins. */
    private static void airsAction() throws Exception {
        edt(() -> {
            var m = com.intellij.openapi.actionSystem.ActionManager.getInstance();
            if (m.getAction("AgentThreads.OpenThreadByRef") != null) m.unregisterAction("AgentThreads.OpenThreadByRef");
            m.registerAction("AgentThreads.OpenThreadByRef", new com.intellij.openapi.actionSystem.AnAction() {
                private List<String> read(com.intellij.openapi.actionSystem.AnActionEvent e) { return Stream.of("agentId", "projectDirectory", "localSessionId").map(x -> Objects.toString(e.getData(com.intellij.openapi.actionSystem.DataKey.<String>create("AgentThreads.openThreadByRef." + x)), "")).toList(); }
                @Override public com.intellij.openapi.actionSystem.ActionUpdateThread getActionUpdateThread() { return com.intellij.openapi.actionSystem.ActionUpdateThread.BGT; }
                @Override public void update(com.intellij.openapi.actionSystem.AnActionEvent e) { e.getPresentation().setEnabledAndVisible(airOn && e.getProject() != null && !read(e).contains("")); }
                @Override public void actionPerformed(com.intellij.openapi.actionSystem.AnActionEvent e) { OPENED.add(read(e)); }
            });
            return null;
        });
    }
    private void twice(String step) throws Exception {
        edt(() -> { for (int n = 1; n < 3; n++) for (int id : new int[]{java.awt.event.MouseEvent.MOUSE_PRESSED, java.awt.event.MouseEvent.MOUSE_RELEASED, java.awt.event.MouseEvent.MOUSE_CLICKED}) {
            java.awt.event.MouseEvent e = at(step, id);
            named("hoghm.picture").dispatchEvent(new java.awt.event.MouseEvent(e.getComponent(), id, e.getWhen(), e.getModifiersEx(), e.getX(), e.getY(), n, false, java.awt.event.MouseEvent.BUTTON1));
        } return null; });
    }
    /** Does it happen within this time? */
    private static boolean later(int ms, BooleanSupplier s) throws InterruptedException { for (long end = System.currentTimeMillis() + ms; System.currentTimeMillis() < end; Thread.sleep(50)) if (s.getAsBoolean()) return true; return false; }
    private static int ticked(JTable t) { int n = 0; for (int i = 0; i < t.getRowCount(); i++) if (Boolean.TRUE.equals(t.getModel().getValueAt(i, 0))) n++; return n; }
    private static List<String> entries(JList<?> l) { List<String> out = new ArrayList<>(); for (int i = 0; i < l.getModel().getSize(); i++) { Object x = l.getModel().getElementAt(i); out.add(x instanceof HoghmLibrary.Row r ? Objects.toString(r.name(), r.title()) : Objects.toString(x)); } return out; }
    private void choose(JList<?> l, String name) throws Exception { edt(() -> { l.setSelectedIndex(entries(l).indexOf(name)); return null; }); }
    /** All words in it: texts, Markdown as it was written, labels. */
    private static String words(Container c) {
        StringBuilder b = new StringBuilder();
        for (Component x : c.getComponents()) {
            if (x instanceof MarkdownPane m) b.append(m.source()).append('\n');
            else if (x instanceof JTextComponent t) b.append(t.getText()).append('\n');
            else if (x instanceof JLabel l) b.append(l.getText()).append('\n');
            else if (x instanceof AbstractButton a && !(x instanceof JToggleButton)) b.append(a.getText()).append('\n');
            if (x instanceof Container y && !(x instanceof JTextComponent)) b.append(words(y));
        }
        return b.toString();
    }
    private static Component starts(Container c, String text) { for (Component x : c.getComponents()) { if (x instanceof JLabel l && Objects.toString(l.getText(), "").startsWith(text)) return x; if (x instanceof Container y) { Component f = starts(y, text); if (f != null) return f; } } return null; }
    private static String labels(Container c) { return words(c); }
    private static Path only(Path dir, String start) throws IOException { try (var s = Files.list(dir)) { return s.filter(p -> p.getFileName().toString().startsWith(start)).findFirst().orElse(null); } }
    private void say(String words) throws Exception { edt(() -> { ((JTextComponent) named("hoghm.console.input")).setText(words); ((AbstractButton) named("hoghm.console.ask")).doClick(); return null; }); }
    private JButton button(String name) { return ask(() -> named(name) instanceof JButton b ? b : null); }
    private void press(String name) throws Exception { edt(() -> { ((AbstractButton) named(name)).doClick(); return null; }); }
    /** Everything that the talk shows, one text after the other. */
    private String talk() { return String.join("\n", talkLines()); }
    private List<String> talkLines() { return ask(() -> { List<String> out = new ArrayList<>(); texts((Container) console(panel), out); return out; }); }
    private static void texts(Container c, List<String> out) {
        for (Component x : c.getComponents()) {
            if (x instanceof MarkdownPane m) out.add(m.source());
            else if (x instanceof JTextArea a) { if (!"hoghm.console.input".equals(a.getName())) out.add(a.getText()); }
            else if (x instanceof JLabel l) out.add(l.getText());
            else if (x instanceof Container y) texts(y, out);
        }
    }
    private static Component console(Container c) { for (Component x : c.getComponents()) { if (x instanceof HoghmConsole) return x; if (x instanceof Container y) { Component f = console(y); if (f != null) return f; } } return null; }
    private Rectangle box(String step) { return ((HoghmPicture) named("hoghm.picture")).boxOf(step); }
    private boolean pictureHas(String step) { Rectangle r = box(step); return r != null && r.width > 0; }
    private java.awt.event.MouseEvent at(String step, int id) { Rectangle r = box(step); return new java.awt.event.MouseEvent(named("hoghm.picture"), id, System.currentTimeMillis(), 0, r.x + r.width / 2, r.y + r.height / 2, 1, false, java.awt.event.MouseEvent.BUTTON1); }
    /** A click on a step in the picture. */
    private void pick(String step) throws Exception { edt(() -> { for (int id : new int[]{java.awt.event.MouseEvent.MOUSE_PRESSED, java.awt.event.MouseEvent.MOUSE_RELEASED, java.awt.event.MouseEvent.MOUSE_CLICKED}) named("hoghm.picture").dispatchEvent(at(step, id)); return null; }); }
    private String tip(String step) { return ask(() -> Objects.toString(((JComponent) named("hoghm.picture")).getToolTipText(at(step, java.awt.event.MouseEvent.MOUSE_MOVED)), "")); }
    private static Path newestNamed(Path dir, String start) throws IOException { return runs(dir).stream().filter(p -> p.getFileName().toString().startsWith(start)).max(Comparator.comparing(p -> p.toFile().lastModified())).orElseThrow(); }
    private static Model.Step step(Path run, String name) { Model.View v = view(run); return v == null ? null : v.steps().stream().filter(x -> x.step().equals(name)).findFirst().orElse(null); }
    private static boolean has(Path f, String text) { try { return Files.readString(f).contains(text); } catch (IOException e) { return false; } }
    private static String clip() { return ask(() -> Objects.toString(com.intellij.openapi.ide.CopyPasteManager.getInstance().getContents(java.awt.datatransfer.DataFlavor.stringFlavor), "")); }
    private HoghmWorkflows workflows() { return (HoghmWorkflows) named("hoghm.workflows"); }
    private String page() { return ask(() -> ((HoghmPanel) panel).page()); }
    /** The names of the entries of a menu. */
    private static List<String> items(JPopupMenu menu) { List<String> out = new ArrayList<>(); for (Component x : menu.getComponents()) if (x instanceof JMenuItem i && i.getName() != null) out.add(i.getName()); return out; }
    private static JMenuItem item(JPopupMenu menu, String name) { for (Component x : menu.getComponents()) if (x instanceof JMenuItem i && name.equals(i.getName())) return i; return null; }
    private static List<String> untipped(JPopupMenu menu) { List<String> out = new ArrayList<>(); for (Component x : menu.getComponents()) if (x instanceof JMenuItem i && i.getName() != null && Objects.toString(i.getToolTipText(), "").isBlank()) out.add(i.getName()); return out; }
    /** Seen on the screen: it and all around it are visible and have a size. */
    private boolean onScreen(Component c) { for (Component x = c; x != null && x != panel; x = x.getParent()) if (!x.isVisible() || x.getWidth() <= 0 || x.getHeight() <= 0 || x instanceof HoghmDashboard) return false; return c != null; }
    private List<AbstractButton> buttons() { List<AbstractButton> out = new ArrayList<>(); collect(panel, out); return ask(() -> out.stream().filter(this::onScreen).toList()); }
    private static void collect(Container c, List<AbstractButton> out) { for (Component x : c.getComponents()) { if (x instanceof JScrollBar || x instanceof JComboBox) continue; if (x instanceof AbstractButton b) out.add(b); if (x instanceof Container y) collect(y, out); } }
    /** Buttons that are seen and say nothing about what they do. Links to files say it with their names. */
    private List<String> untipped(Container c) { return ask(() -> buttons().stream().filter(b -> b instanceof JButton && !(b instanceof com.intellij.ui.components.ActionLink) && Objects.toString(b.getToolTipText(), "").isBlank()).map(b -> b.getName() + " " + b.getText()).toList()); }
    /** Words that two buttons on the screen have for different things. */
    private Map<String, Set<String>> sameWords() {
        Map<String, Set<String>> out = new TreeMap<>();
        for (AbstractButton b : buttons()) if (!Objects.toString(ask(b::getText), "").isBlank()) out.computeIfAbsent(ask(b::getText), x -> new TreeSet<>()).add(Objects.toString(b.getName()));
        out.values().removeIf(x -> x.size() < 2);
        return out;
    }
    private List<String> visibleButtons() { return buttons().stream().map(b -> ask(b::getText)).filter(x -> x != null && !x.isBlank()).toList(); }
    private List<String> stateButtons() { return Stream.of("hoghm.run.continue", "hoghm.run.pause", "hoghm.run.stop", "hoghm.run.results", "hoghm.run.save", "hoghm.run.hidebutton").filter(this::shown).toList(); }
    private static int count(Component c, String name) { int n = name.equals(c.getName()) ? 1 : 0; if (c instanceof Container p) for (Component x : p.getComponents()) n += count(x, name); return n; }
    private boolean clickText(String text) throws Exception { Component c = byText(panel, text); if (!(c instanceof AbstractButton b)) return false; edt(() -> { b.doClick(); return null; }); return true; }
    /** The step's menu, and in it "Open its chat in Air". */
    private void openStep(String step) throws Exception {
        edt(() -> {
            HoghmService s = HoghmService.get(project);
            Model.Step x = TurnRules.step(s.snapshot().views().get(s.snapshot().selected()), step);
            ((AbstractButton) item(workflows().stepMenu(x), "hoghm.session.open")).doClick();
            return null;
        });
    }
    /** After 0.6.0 every new run waits for the user's look at the plan: this is the Start for the tests made before. */
    private void passReview(Path run) throws Exception {
        waitFor(40, () -> { Model.View v = view(run); return v != null && (!v.forMain().isEmpty() || v.steps().stream().anyMatch(x -> !List.of("WAITING", "PLANNED").contains(x.state()))); });
        Model.View v = view(run);
        if (v == null || v.forMain().stream().noneMatch(Model.Item::plan)) return;
        int seen = REVIEWS.size();
        waitFor(5, () -> {  // the notice about this plan comes a moment after its view
            for (Notification n : NOTICES) if (!REVIEWS.contains(n) && n.getContent().replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"").replace("&#39;", "'").replace("&amp;", "&").endsWith(Objects.toString(v.title(), "\0"))) REVIEWS.add(n);
            return REVIEWS.size() > seen;
        });
        HoghmService s = HoghmService.get(project);
        edt(() -> { s.select(run.toString()); return null; });
        waitFor(20, () -> on("hoghm.turn.plan.ok"));
        click("hoghm.turn.plan.ok");
        waitFor(30, () -> { Model.View w = view(run); return w != null && w.forMain().stream().noneMatch(Model.Item::plan); });
    }
    /** The run that is not in this older list. */
    private static Path newRun(Path dir, List<Path> old) { try { return runs(dir).stream().filter(p -> !old.contains(p)).findFirst().orElse(null); } catch (IOException e) { return null; } }
    private Rectangle place(Component c) { return ask(() -> c == null ? new Rectangle() : SwingUtilities.convertRectangle(c.getParent(), c.getBounds(), panel)); }
    private static String lastEvents(Path run) throws IOException { String all = Files.readString(run.resolve("events.jsonl")).replace('\n', ' '); return all.substring(Math.max(0, all.length() - 3000)); }

    private boolean inside(String name) { return ask(() -> { // not cut off by any parent
        Component c = named(name); Rectangle r = new Rectangle(c.getSize());
        for (Component x = c; x != panel; x = x.getParent()) { r.translate(x.getX(), x.getY()); Rectangle box = new Rectangle(x.getParent().getSize()); if (!box.contains(r)) return false; }
        return true; }); }

    /** IDEA's own look for the pictures; a headless IDEA has none. */
    private void theme(String id, boolean dark) {
        try {
            edt(() -> {
                UIManager.setLookAndFeel(new com.intellij.ide.ui.laf.darcula.DarculaLaf());
                new com.intellij.ide.ui.laf.UiThemeProviderListManager().findThemeById(id).installTheme(UIManager.getLookAndFeelDefaults());
                com.intellij.ui.JBColor.setDark(dark);
                return null;
            });
            line("INFO look: " + id);
        } catch (Throwable t) { line("INFO no IDEA look in this headless IDEA: " + t + " / " + t.getCause()); }
    }
    private static Component byText(Container c, String text) {
        for (Component x : c.getComponents()) {
            if (x instanceof AbstractButton b && text.equals(b.getText()) || x instanceof JLabel l && text.equals(l.getText())) return x;
            if (x instanceof Container y) { Component f = byText(y, text); if (f != null) return f; }
        }
        return null;
    }
    /** Components that show a text as HTML. */
    private List<String> html(Container c) {
        List<String> out = new ArrayList<>();
        for (Component x : c.getComponents()) {
            if (x instanceof JComponent j && j.getClientProperty(javax.swing.plaf.basic.BasicHTML.propertyKey) != null) out.add(x.getClass().getSimpleName() + " " + x.getName());
            if (x instanceof JList<?> l) out.addAll(rowHtml(l));
            if (x instanceof Container y) out.addAll(html(y));
        }
        return out;
    }
    private <T> List<String> rowHtml(JList<T> l) {
        List<String> out = new ArrayList<>();
        for (int i = 0; i < l.getModel().getSize(); i++) {
            Component r = l.getCellRenderer().getListCellRendererComponent(l, l.getModel().getElementAt(i), i, false, false);
            JPanel box = new JPanel(); box.add(r); out.addAll(html(box));
        }
        return out;
    }

    // ---- a real project and a real plan (run-project.sh): the panel starts it, answers its OK with the given words, and takes a picture of every change
    private void real(Path dir, Path plan, String words) throws Exception {
        theme("ExperimentalLight", false);
        Project project = open(dir);
        check("the project opens in IDEA", project != null, dir.toString());
        HoghmService service = project.getService(HoghmService.class);
        Set<Path> before = Files.isDirectory(dir.resolve(".hoghm")) ? new HashSet<>(runs(dir)) : Set.of();
        newPanel(project);
        waitFor(20, () -> named("hoghm.tab.workflows") != null);
        String old_ = System.getProperty("hoghm.test.run", "");
        Path run;
        if (!old_.isEmpty()) {  // a run that stands still goes on, with the button of the panel
            run = Path.of(old_);
            check("the run is in the list", waitFor(60, () -> service.snapshot().runs().stream().anyMatch(x -> old_.equals(x.runDir()))), old_);
            edt(() -> { service.select(old_); return null; });
            long lines = Files.size(run.resolve("events.jsonl"));
            check("the panel offers Continue", waitFor(30, () -> on("hoghm.run.continue")), text("hoghm.status.text"));
            click("hoghm.run.continue");
            check("the run goes on", waitFor(60, () -> { try { return Files.size(run.resolve("events.jsonl")) > lines; } catch (IOException e) { return false; } }), text("hoghm.status.text"));
            Thread.sleep(2000);
        } else {
            edt(() -> { service.startPlan(plan, dir, false); return null; });
            check("the panel starts the plan", waitFor(60, () -> { try { return Files.isDirectory(dir.resolve(".hoghm")) && runs(dir).stream().anyMatch(p -> !before.contains(p)); } catch (IOException e) { return false; } }), text("hoghm.status.text"));
            run = runs(dir).stream().filter(p -> !before.contains(p)).findFirst().orElseThrow();
        }
        line("INFO run " + run.getFileName());
        String mine = run.toString();
        waitFor(20, () -> service.snapshot().runs().stream().anyMatch(x -> mine.equals(x.runDir())));
        edt(() -> { service.select(mine); return null; });  // another run may wait for its user too
        click("hoghm.tab.workflows");
        passReview(run);
        String last = "";
        int nr = 0, answered = -1;
        boolean waits = false;
        long begin = System.currentTimeMillis(), until = begin + Long.getLong("hoghm.test.minutes", 60) * 60_000;
        Map<String, String> old = new HashMap<>();
        while (System.currentTimeMillis() < until) {
            Model.View v = view(run);
            if (v == null) { Thread.sleep(300); continue; }
            StringBuilder now = new StringBuilder();
            List<String> changed = new ArrayList<>();
            for (Model.Step x : v.steps()) {
                String state = x.state() + " " + Objects.toString(x.outcome(), "") + " " + x.attempt();
                now.append(x.step()).append(' ').append(state).append('\n');
                if (!state.equals(old.put(x.step(), state)) && !x.step().startsWith("hoghm-")) changed.add(x.step() + ": " + state.trim());
            }
            now.append(v.status()).append(v.forMain().size());
            if (!now.toString().equals(last)) {
                last = now.toString();
                line("INFO " + (System.currentTimeMillis() - begin) / 1000 + " s  " + v.status() + "  " + String.join(", ", changed));
                Thread.sleep(700);
                shot(String.format("run-%02d", ++nr), new int[][]{{1600, 420}});
            }
            if (List.of("DONE", "FAILED", "STOPPED").contains(v.status())) break;
            Model.Item item = v.forMain().stream().filter(i -> i.gate() != null && i.failed() == null).findFirst().orElse(null);
            if (item != null && (words == null || words.isEmpty())) {
                waitFor(5, () -> shown("hoghm.gate.continue"));
                shot(String.format("run-%02d-question", ++nr), new int[][]{{1600, 700}});
                line("INFO it waits for an answer"); waits = true; break;
            }
            if (item != null && item.round() != answered && shown("hoghm.gate.continue") && shown("hoghm.answer")) {
                answered = item.round();
                Thread.sleep(1500);
                edt(() -> { ((JTextComponent) named("hoghm.answer")).setText(words); return null; });
                shot(String.format("run-%02d-answer", ++nr), new int[][]{{1600, 420}});
                click("hoghm.gate.continue");
                line("INFO answered in the panel: " + words);
                Thread.sleep(1500);
            }
            if (v.forMain().stream().anyMatch(i -> i.failed() != null)) { line("INFO a step failed"); break; }
            Thread.sleep(300);
        }
        Model.View v = view(run);
        check(waits ? "the plan comes to its question" : "the plan comes to its end", v != null && (waits || "DONE".equals(v.status())), v == null ? "?" : v.status() + " " + text("hoghm.turn.text"));
        shot("end-details", new int[][]{{1600, 700}});
        edt(() -> { service.select(null); return null; }); Thread.sleep(1000); shot("end-glance", new int[][]{{1600, 420}});
        line("INFO slowest answer of the screen " + slowest.get() + " ms");
        edt(() -> { ProjectManager.getInstance().closeAndDispose(project); return null; });
    }

    // ---- the two demo projects: IDEA's index, its editor and its comparison (HOGHM_DEMOS=1)
    private void demos(Path folder) throws Exception {
        theme("ExperimentalLight", false);
        structure(folder.resolve("structure"));
        takeover(folder.resolve("takeover"));
    }
    private boolean opened(String file, int line) {
        return ask(() -> { var e = FileEditorManager.getInstance(project).getSelectedTextEditor(); return e != null && e.getVirtualFile() != null && e.getVirtualFile().getName().equals(file) && (line < 0 || e.getCaretModel().getLogicalPosition().line + 1 == line); });
    }
    /** What the panel hands to IDEA for a comparison. Without a window IDEA can't show one, so this stands in the place of its tab. */
    private final List<com.intellij.openapi.vfs.VirtualFile> comparisons = new CopyOnWriteArrayList<>();
    private void watchComparisons() throws Exception {
        Class<?> tabs = Class.forName("com.intellij.diff.editor.DiffEditorTabFilesManager");
        Object spy = java.lang.reflect.Proxy.newProxyInstance(tabs.getClassLoader(), new Class<?>[]{tabs}, (self, m, a) -> {
            if (m.getName().equals("showDiffFile")) { comparisons.add((com.intellij.openapi.vfs.VirtualFile) a[0]); return new com.intellij.openapi.fileEditor.FileEditor[0]; }
            return m.getReturnType() == boolean.class ? (Object) false : m.getName().equals("hashCode") ? (Object) 1 : null;
        });
        for (var m : project.getClass().getMethods()) if (m.getName().equals("replaceServiceInstance")) { m.invoke(project, tabs, spy, project); return; }
        throw new IllegalStateException("no replaceServiceInstance");
    }
    /** Both sides of the last comparison: [title, left, right]. */
    private List<String> sides() {
        return ask(() -> {
            if (comparisons.isEmpty()) return List.of("", "", "");
            var chain = ((com.intellij.diff.editor.ChainDiffVirtualFile) comparisons.get(comparisons.size() - 1)).getChain();
            var r = (com.intellij.diff.requests.SimpleDiffRequest) ((com.intellij.diff.chains.SimpleDiffRequestChain.DiffRequestProducerWrapper) chain.getRequests().get(0)).getRequest();
            List<String> out = new ArrayList<>(List.of(String.valueOf(r.getTitle())));
            for (var c : r.getContents()) out.add(((com.intellij.diff.contents.DocumentContent) c).getDocument().getText());
            return out;
        });
    }
    private String editors() { return ask(() -> { StringBuilder b = new StringBuilder(); for (var f : FileEditorManager.getInstance(project).getOpenFiles()) b.append(f.getClass().getSimpleName()).append(' ').append(f.getName()).append("; "); return b.toString(); }); }
    /** The row of a caller in the list, or 0. */
    private int row(String name) { for (int i = 1; i < 30; i++) if (shown("hoghm.show.place." + i) && text2("hoghm.show.place." + i).equals(name)) return i; return 0; }
    private int row2(String name) { for (int i = 1; i < 30; i++) { int n = i; if (Boolean.TRUE.equals(ask(() -> named("hoghm.show.row." + n) instanceof Container c && words(c).contains(name)))) return i; } return 0; }
    private Path playDemo(Path dir) throws Exception {
        if (project == null || project.isDisposed() || !Path.of(project.getBasePath()).equals(dir)) { newPanel(open(dir)); watchComparisons(); }
        check("a demo project offers itself", waitFor(40, () -> shown("hoghm.demo.here")), text("hoghm.notice.text"));
        Thread.sleep(3000);
        shot("d0-" + dir.getFileName());
        Set<Path> before = Files.isDirectory(dir.resolve(".hoghm")) ? new HashSet<>(runs(dir)) : Set.of();
        click("hoghm.demo.here");
        check("one press starts it", waitFor(60, () -> { try { return runs(dir).stream().anyMatch(x -> !before.contains(x)); } catch (IOException e) { return false; } }), text("hoghm.status.text"));
        click("hoghm.tab.workflows");
        must("its plan is shown before it begins", waitFor(40, () -> on("hoghm.turn.plan.ok")), text("hoghm.turn.text"));
        click("hoghm.turn.plan.ok");
        return runs(dir).stream().filter(x -> !before.contains(x)).findFirst().orElseThrow();
    }
    /** Without this the rest makes no sense. */
    private void must(String name, boolean ok, String detail) { check(name, ok, detail); if (!ok) throw new IllegalStateException(name); }
    private static final String OPEN = "Refund.amount uses Tariff.price, but was not changed. Does it still fit?";
    private void structure(Path dir) throws Exception {
        Path run = playDemo(dir);
        click("hoghm.tab.workflows");
        must("the list of IDEA is there while the agent works", waitFor(90, () -> row("Refund.amount") > 0), text("hoghm.turn.text") + " " + text("hoghm.status.text"));
        shot("d1-structure-works");
        must("a place that was left out stops the run", waitFor(120, () -> text("hoghm.turn.text").equals(OPEN) && on("hoghm.failed.again")), status(run) + ": " + text("hoghm.turn.text"));
        shot("d2-structure-open", new int[][]{{1400, 340}, {1000, 760}, {300, 900}});
        int refund = row("Refund.amount");
        int letter = row("Refund.letter"), invoice = row("Invoice.total");
        check("the open place stands before the others, its user is below it", refund > 0 && letter == refund + 1 && invoice > letter && text("hoghm.show.note." + refund).equals("not changed") && text("hoghm.show.note." + invoice).startsWith("changed too"), text("hoghm.show"));
        check("what the letter returned under the debugger", text("hoghm.show").contains("Refund.letter returned") && text("hoghm.show").contains("589 euros"), text("hoghm.show"));
        check("the demo says what to look at", text("hoghm.show.look").contains("Send back"), text("hoghm.show.look"));
        click("hoghm.show.place." + refund + "");
        Path file = Files.walk(dir.resolve("modules")).filter(x -> x.endsWith("Refund.java")).findFirst().orElseThrow();
        int line = 1; for (String l : Files.readAllLines(file)) { if (l.contains("Tariff.price(") ) break; line++; }
        int at = line;
        check("a click opens the editor at that line (" + at + ")", waitFor(20, () -> opened("Refund.java", at)), editors());
        click("hoghm.show.compare." + invoice);
        check("Show the change: IDEA's comparison, before on the left and now on the right", waitFor(20, () -> sides().get(0).equals("Invoice.java")) && !sides().get(1).equals(sides().get(2)) && sides().get(2).contains("Tariff.price"), sides().toString());

        // the debugger of IDEA stops in the letter
        click("hoghm.show.stop." + letter);
        var debugger = com.intellij.xdebugger.XDebuggerManager.getInstance(project);
        check("Stop there in the debugger: IDEA stands at the line of the letter", waitFor(120, () -> ask(() -> java.util.Arrays.stream(debugger.getDebugSessions()).anyMatch(s -> s.isPaused() && s.getCurrentPosition() != null && s.getCurrentPosition().getFile().getName().equals("Refund.java")))), text("hoghm.status.text") + " " + ask(() -> debugger.getDebugSessions().length));
        line("INFO stopped at line " + ask(() -> { for (var s : debugger.getDebugSessions()) if (s.getCurrentPosition() != null) return s.getCurrentPosition().getLine() + 1; return 0; }));
        edt(() -> { for (var s : debugger.getDebugSessions()) s.resume(); return null; });
        check("after Resume the tests end", waitFor(60, () -> ask(() -> debugger.getDebugSessions().length) == 0), null);

        // the user corrects it in the editor, without saving, and checks again
        String code = Files.readString(file);
        click("hoghm.show.place." + refund + "");
        waitFor(20, () -> opened("Refund.java", at));
        edt(() -> { var d = FileEditorManager.getInstance(project).getSelectedTextEditor().getDocument(); com.intellij.openapi.command.WriteCommandAction.runWriteCommandAction(project, () -> d.setText(d.getText().replace(" euros.", " cents."))); return null; });
        check("the text is not on the disk yet", Files.readString(file).equals(code), null);
        click("hoghm.retry");
        check("a correction in the editor counts, also unsaved: the run is done", waitFor(90, () -> "DONE".equals(status(run))), status(run) + ": " + text("hoghm.turn.text"));
        check("the list is still there, and all is green", waitFor(20, () -> text("hoghm.turn.text").startsWith("Every place that uses Tariff.price")) && !text("hoghm.show").contains("not changed"), text("hoghm.turn.text") + " " + text("hoghm.show"));
        shot("d3-structure-green", new int[][]{{1400, 340}, {1000, 760}, {300, 900}});

        Path second = playDemo(dir);
        check("play again begins with the first state", !Files.readString(file).contains(" cents."), null);
        waitFor(120, () -> !second.equals(run) && on("hoghm.failed.again") && text("hoghm.turn.text").equals(OPEN));
        click("hoghm.failed.again");
        check("Send back without own words: the agent gets the open place, and all is green", waitFor(120, () -> text("hoghm.turn.text").startsWith("Every place that uses Tariff.price")), status(second) + ": " + text("hoghm.turn.text"));
        check("the letter was corrected by the agent", !Files.readString(file).equals(code), null);
        edt(() -> { ProjectManager.getInstance().closeAndDispose(project); return null; });
    }
    private void takeover(Path dir) throws Exception {
        Path run = playDemo(dir);
        click("hoghm.tab.workflows");
        var early = new java.util.concurrent.atomic.AtomicBoolean();
        must("after two tries it is the user's turn", waitFor(180, () -> { String now = text("hoghm.turn.text"); if (now.startsWith("What counts") && !on("hoghm.failed.again") && "RUNNING".equals(status(run))) early.set(true); return now.equals("What counts for a parcel of exactly 30 kg?") && on("hoghm.failed.again"); }), status(run) + ": " + text("hoghm.turn.text"));
        shot("d4-takeover", new int[][]{{1400, 340}, {1000, 760}, {300, 900}});
        int first = row2("Try 1"), other = row2("Try 2");
        check("both tries are there with what failed", first > 0 && other > first && text("hoghm.show").split("FAILED ", -1).length == 3, text("hoghm.show"));
        check("the places are only listed, none is red", !text("hoghm.show").contains("not changed"), text("hoghm.show"));
        check("the question comes only when the user can answer it", !early.get(), null);
        click("hoghm.show.compare." + other);
        check("a try opens as IDEA's comparison", waitFor(20, () -> sides().get(0).contains("Try 2")) && !sides().get(1).equals(sides().get(2)), sides().toString());
        click("hoghm.show.choice.1");
        check("a way fills the field", waitFor(5, () -> !text("hoghm.answer").isBlank()), text("hoghm.answer"));
        click("hoghm.failed.again");
        check("with the decision the tests pass, and the run is done", waitFor(120, () -> !shown("hoghm.failed.again") && "DONE".equals(status(run))), status(run) + ": " + text("hoghm.turn.text"));
        check("the headline says so", waitFor(10, () -> text("hoghm.turn.text").equals("It works now, after 2 failed tries")), text("hoghm.turn.text"));
        shot("d5-takeover-done", new int[][]{{1400, 340}, {1000, 760}});
        edt(() -> { ProjectManager.getInstance().closeAndDispose(project); return null; });
    }

    // ---- helpers
    private Project open(Path dir) throws Exception {
        Project p = edt(() -> ProjectUtil.openOrImport(dir, null, true));
        if (p != null) waitFor(60, () -> !DumbService.isDumb(p));
        return p;
    }
    private void size(int w, int h) throws Exception { edt(() -> { panel.setSize(w, h); for (int i = 0; i < 4; i++) layout(panel); return null; }); edt(() -> null); }
    private void newPanel(Project p) throws Exception {
        edt(() -> {  // with a window Swing lays the panel out again after every change, before what was queued later; without one nobody does it
            RepaintManager.setCurrentManager(new RepaintManager() {
                private boolean queued;
                @Override public synchronized void addInvalidComponent(JComponent c) {
                    if (queued || panel == null || !SwingUtilities.isDescendingFrom(c, panel)) return;
                    queued = true;
                    SwingUtilities.invokeLater(() -> { queued = false; for (int i = 0; i < 3; i++) layout(panel); });
                }
            });
            return null;
        });
        project = p;
        panel = edt(() -> { HoghmPanel x = new HoghmPanel(p); x.setSize(1400, 340); return x; });
        edt(() -> { for (int i = 0; i < 4; i++) layout(panel); return null; });
        edt(() -> { if (named("hoghm.runs") instanceof JList<?> l) layRows(l); return null; });
    }
    private void shot(String name) throws Exception { shot(name, new int[][]{{1400, 340}, {300, 700}}); }
    private void shot(String name, int[][] sizes) throws Exception {
        for (int[] size : sizes) {
            size(size[0], size[1]);
            edt(() -> {
                BufferedImage img = new BufferedImage(size[0], size[1], BufferedImage.TYPE_INT_RGB);
                Graphics2D g = img.createGraphics(); g.setColor(panel.getBackground()); g.fillRect(0, 0, size[0], size[1]); panel.printAll(g); g.dispose();
                ImageIO.write(img, "png", results.resolve(name + "-" + size[0] + "x" + size[1] + ".png").toFile());
                return null;
            });
        }
    }
    /** Without a window Swing doesn't lay out the parts of a list row, so do it here. */
    private static <T> void layRows(JList<T> l) {
        ListCellRenderer<? super T> old = l.getCellRenderer();
        l.setCellRenderer((list, v, i, sel, focus) -> {
            Component c = old.getListCellRendererComponent(list, v, i, sel, focus);
            c.setSize(Math.max(1, l.getWidth()), l.getFixedCellHeight() > 0 ? l.getFixedCellHeight() : Math.max(20, c.getPreferredSize().height));
            if (c instanceof Container x) layout(x);
            return c;
        });
    }
    private static void layout(Container c) { c.doLayout(); for (Component x : c.getComponents()) if (x instanceof Container y) layout(y); }
    private Component named(String name) { return find(panel, name); }
    private static Component find(Container c, String name) {
        for (Component x : c.getComponents()) {
            if (x instanceof HoghmDashboard && !name.startsWith("hoghm.dashboard")) continue;  // its cards have pictures too
            if (name.equals(x.getName())) return x;
            if (x instanceof Container y) { Component f = find(y, name); if (f != null) return f; }
        }
        return null;
    }
    /** Visible as far as the panel itself decides it. */
    private boolean shown(String name) { return ask(() -> { Component c = named(name); for (Component x = c; x != null && x != panel; x = x.getParent()) if (!x.isVisible()) return false; return c != null; }); }
    private boolean on(String name) { return shown(name) && ask(() -> named(name).isEnabled()); }
    private String text(String name) { return ask(() -> { Component c = named(name); return c instanceof MarkdownPane m ? m.source() : c instanceof JTextComponent t ? t.getText() : c instanceof JLabel l ? l.getText() : c instanceof Container x ? words(x) : "(no " + name + ")"; }); }
    private String text2(String name) { return ask(() -> named(name) instanceof AbstractButton b ? b.getText() : "(no " + name + ")"); }
    private int rows() { return ask(() -> { Component c = named("hoghm.runs"); return c instanceof JList<?> l ? l.getModel().getSize() : c instanceof JTable t ? t.getRowCount() : -1; }); }
    private void click(String name) throws Exception { edt(() -> { ((AbstractButton) named(name)).doClick(); return null; }); }
    private static Model.View view(Path run) { try { return Parser.view(run.resolve("view.json")); } catch (Exception e) { return null; } }
    private static String status(Path run) { Model.View v = view(run); return v == null ? "?" : v.status(); }
    private static List<Path> runs(Path dir) throws IOException { try (var s = Files.walk(dir.resolve(".hoghm"), 6)) { return s.filter(p -> p.getFileName().toString().equals("view.json")).map(Path::getParent).toList(); } }
    private static Path onlyRun(Path dir) throws IOException { return runs(dir).get(0); }
    /** The list shows a run a moment before its view.json is there. */
    private static Path newest(Path dir, Path old) throws Exception {
        for (int i = 0; ; i++) {
            var found = runs(dir).stream().filter(p -> !p.equals(old)).findFirst();
            if (found.isPresent() || i == 40) return found.orElseThrow();
            Thread.sleep(250);
        }
    }
    static final Set<Notification> REVIEWS = Collections.synchronizedSet(Collections.newSetFromMap(new IdentityHashMap<>()));
    /** Notifications since FROM, without those of plans that waited for their start. */
    private static long asked(int from) { return NOTICES.stream().skip(from).filter(n -> !REVIEWS.contains(n)).count(); }
    private static String titles() { return NOTICES.stream().map(n -> "[" + n.getTitle() + ": " + n.getContent() + "]").toList().toString(); }
    private void watchUi() {
        while (true) {
            long t = System.nanoTime(); CountDownLatch l = new CountDownLatch(1);
            ApplicationManager.getApplication().invokeLater(l::countDown, ModalityState.any());
            try {
                if (!l.await(700, TimeUnit.MILLISECONDS) && panel != null) {
                    StringBuilder b = new StringBuilder();
                    Thread.getAllStackTraces().forEach((th, st) -> { if (th.getName().startsWith("AWT-EventQueue")) for (int i = 0; i < Math.min(st.length, 60); i++) b.append("\n    ").append(st[i]); });
                    if (b.length() > 0) try { Files.writeString(results.resolve("slow-ui.txt"), "UI thread busy > 700 ms:" + b + "\n\n", StandardOpenOption.CREATE, StandardOpenOption.APPEND); } catch (IOException ignored) {}
                }
                l.await(); Thread.sleep(100);
            } catch (InterruptedException e) { return; }
            if (panel != null) slowest.accumulateAndGet((System.nanoTime() - t) / 1_000_000 - 100, Math::max);
        }
    }
    private static <T> T ask(Callable<T> c) { try { return edt(c); } catch (Exception e) { throw new RuntimeException(e); } }
    static volatile ModalityState modality = ModalityState.nonModal();
    private static <T> T edt(Callable<T> c) throws Exception {
        AtomicReference<T> r = new AtomicReference<>(); AtomicReference<Throwable> e = new AtomicReference<>();
        ApplicationManager.getApplication().invokeAndWait(() -> { try { r.set(c.call()); } catch (Throwable t) { e.set(t); } }, modality);
        if (e.get() != null) throw new RuntimeException(e.get());
        return r.get();
    }
    /** HOGHM_PATIENCE: how many times longer a busy PC may take. What has to happen stays the same. */
    private static final int PATIENCE = Integer.getInteger("hoghm.test.patience", 1);
    private static boolean waitFor(int seconds, BooleanSupplier s) throws InterruptedException {
        for (long end = System.nanoTime() + seconds * PATIENCE * 1_000_000_000L; System.nanoTime() < end; Thread.sleep(200)) if (s.getAsBoolean()) return true;
        return s.getAsBoolean();
    }
    private void check(String name, boolean ok, String detail) { if (ok) pass++; else fail++; line((ok ? "PASS " : "FAIL ") + name + (ok || detail == null ? "" : "  -- " + detail.replace("\n", " / "))); }
    private synchronized void line(String s) {
        try { Files.writeString(results.resolve("result.txt"), s + "\n", StandardOpenOption.CREATE, StandardOpenOption.APPEND); } catch (IOException e) { System.err.println(s); }
    }
}
