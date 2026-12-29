import com.sun.jdi.*;
import com.sun.jdi.connect.*;
import com.sun.jdi.event.*;
import com.sun.jdi.request.*;
import java.util.*;

/** Watches the Java programs that connect to it: how often the named methods return, what they return, and in which test. Arguments: a.b.Class.method ... It changes nothing in them. */
public class HoghmWatch {
    static final int MOST_VALUES = 5, MOST_TIMES = 500;
    static int failures;
    static final Map<String, List<String>> VALUES = new TreeMap<>();
    static final Map<String, Integer> TIMES = new TreeMap<>();
    static final Map<String, String> FROM = new TreeMap<>();

    public static void main(String[] names) throws Exception {
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {  // without us the Java programs run on; with half of us they would wait forever
            System.out.println("trouble " + e);
            Runtime.getRuntime().halt(2);
        });
        ListeningConnector door = Bootstrap.virtualMachineManager().listeningConnectors().stream().filter(c -> c.name().equals("com.sun.jdi.SocketListen")).findFirst().orElseThrow();
        Map<String, Connector.Argument> with = door.defaultArguments();
        with.get("localAddress").setValue("127.0.0.1");
        String address = door.startListening(with);
        System.out.println("LISTENING " + address.substring(address.lastIndexOf(':') + 1));
        Set<String> wanted = new HashSet<>(List.of(names));
        List<Thread> all = Collections.synchronizedList(new ArrayList<>());
        Thread guest = new Thread(() -> {
            while (true) try {
                VirtualMachine vm = door.accept(with);
                Thread t = new Thread(() -> look(vm, wanted));
                t.setDaemon(true);
                all.add(t);
                t.start();
            } catch (java.io.IOException | IllegalConnectorArgumentsException e) { System.out.println("trouble " + e); if (++failures > 20) return; }  // one bad guest doesn't close the door
        });
        guest.setDaemon(true);
        guest.start();
        System.in.read();  // the first letter means: the tests are over
        for (Thread t : List.copyOf(all)) t.join(5000);
        System.out.println("programs " + all.size());
        StringBuilder out = new StringBuilder("{");
        synchronized (VALUES) {
            for (String n : TIMES.keySet()) out.append(out.length() > 1 ? ", " : "").append(text(n)).append(": {\"times\": ").append(TIMES.get(n)).append(", \"returned\": [")
                .append(String.join(", ", VALUES.getOrDefault(n, List.of()).stream().map(HoghmWatch::text).toList())).append("]").append(FROM.containsKey(n) ? ", \"from\": " + text(FROM.get(n)) : "").append("}");
        }
        System.out.println(out.append("}"));
        System.out.flush();
        System.exit(0);
    }

    static void look(VirtualMachine vm, Set<String> wanted) {
        try {
            Set<String> classes = new HashSet<>();
            for (String n : wanted) {
                String c = n.substring(0, n.lastIndexOf('.'));
                classes.add(c);
                for (int dot = c.lastIndexOf('.'); dot > 0; dot = c.lastIndexOf('.', dot - 1)) classes.add(c.substring(0, dot) + "$" + c.substring(dot + 1).replace('.', '$'));  // a class inside another one
            }
            for (String c : classes) {  // the watching slows a program down, so it begins only when one of the classes is there; a compiler never loads them
                ClassPrepareRequest r = vm.eventRequestManager().createClassPrepareRequest();
                r.addClassFilter(c);
                r.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
                r.enable();
            }
            vm.resume();
            while (true) {
                EventSet set = vm.eventQueue().remove();
                for (Event e : set) {
                    if (e instanceof MethodExitEvent x) returned(x, wanted);
                    if (e instanceof ClassPrepareEvent p) {
                        MethodExitRequest r = vm.eventRequestManager().createMethodExitRequest();
                        r.addClassFilter(p.referenceType());
                        r.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
                        r.enable();
                    }
                }
                set.resume();
            }
        } catch (VMDisconnectedException | InterruptedException e) { /* this program has ended */ }
    }

    static void returned(MethodExitEvent x, Set<String> wanted) {
        String name = (x.method().declaringType().name() + "." + x.method().name()).replace('$', '.');
        if (!wanted.contains(name)) return;
        synchronized (VALUES) {
            if (TIMES.merge(name, 1, Integer::sum) >= MOST_TIMES) x.request().disable();
            List<String> values = VALUES.computeIfAbsent(name, k -> new ArrayList<>());
            String v = value(x.returnValue());
            if (values.size() < MOST_VALUES && !values.contains(v)) values.add(v);
            if (!FROM.containsKey(name)) try {
                for (StackFrame f : x.thread().frames()) {
                    String c = f.location().declaringType().name();
                    if (c.endsWith("Test") || c.endsWith("Tests") || c.endsWith("IT")) { FROM.put(name, c.substring(c.lastIndexOf('.') + 1) + "." + f.location().method().name()); break; }
                }
            } catch (IncompatibleThreadStateException e) { /* then without the test */ }
        }
    }

    static String value(Value v) {
        String s = v == null ? "null" : v instanceof StringReference r ? "\"" + r.value() + "\"" : v instanceof ObjectReference o ? "a " + o.type().name().replaceAll(".*\\.", "") : v.toString();
        return s.length() > 160 ? s.substring(0, 159) + "…" : s;
    }

    static String text(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char c : s.toCharArray()) b.append(c == '"' || c == '\\' ? "\\" + c : c < 32 || c > 126 ? String.format("\\u%04x", (int) c) : String.valueOf(c));
        return b.append('"').toString();
    }
}
