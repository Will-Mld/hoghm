package parcels.core;

/** What it costs to send a parcel. */
public final class Tariff {
    private Tariff() { }

    /** The price in cents. A heavy parcel costs 5 euros more. */
    public static long price(Parcel p) {
        return 399 + 95 * p.kilograms() + (heavy(p) ? 500 : 0);
    }

    public static boolean heavy(Parcel p) {
        return p.grams() >= 30_000;
    }
}
