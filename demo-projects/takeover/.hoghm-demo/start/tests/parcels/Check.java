package parcels;

/** A very small test helper, so that the demo needs no download. */
public final class Check {
    private Check() { }

    public static void same(Object wanted, Object got) {
        if (!String.valueOf(wanted).equals(String.valueOf(got))) throw new AssertionError("wanted: " + wanted + "   got: " + got);
    }

    /** Runs every static method whose name starts with "test". */
    public static void main(String[] classes) throws Exception {
        int ok = 0, bad = 0;
        for (String name : classes) {
            var methods = Class.forName(name).getDeclaredMethods();
            java.util.Arrays.sort(methods, java.util.Comparator.comparing(java.lang.reflect.Method::getName));
            for (var m : methods) {
                if (!m.getName().startsWith("test")) continue;
                try {
                    m.invoke(null);
                    ok++;
                    System.out.println("ok      " + name + "." + m.getName());
                } catch (java.lang.reflect.InvocationTargetException e) {
                    bad++;
                    System.out.println("FAILED  " + name + "." + m.getName() + "   " + e.getCause().getMessage());
                }
            }
        }
        System.out.println(ok + " passed, " + bad + " failed");
        System.exit(bad == 0 && ok > 0 ? 0 : 1);
    }
}
