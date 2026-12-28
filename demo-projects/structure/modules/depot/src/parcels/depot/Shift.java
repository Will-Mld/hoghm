package parcels.depot;

/** The two shifts of the depot. */
public final class Shift {
    private Shift() { }

    public static String at(int hour) {
        return hour < 14 ? "early" : "late";
    }
}
