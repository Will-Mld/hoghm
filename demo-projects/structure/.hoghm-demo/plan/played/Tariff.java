package parcels.core;

/** What it costs to send a parcel. */
public final class Tariff {
    private Tariff() { }

    /** The price in cents. */
    public static long price(Parcel p) {
        return 399 + 95 * p.kilograms();
    }
}
