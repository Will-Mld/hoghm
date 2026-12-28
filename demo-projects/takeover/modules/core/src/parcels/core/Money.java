package parcels.core;

/** Money is counted in cents. */
public final class Money {
    private Money() { }

    public static String text(long cents) {
        return (cents < 0 ? "-" : "") + Math.abs(cents) / 100 + "." + String.format("%02d", Math.abs(cents) % 100) + " euros";
    }
}
