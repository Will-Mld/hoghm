package parcels.core;

/** What it costs to send a parcel. */
public final class Tariff {
    private Tariff() { }

    /** The price in whole euros. */
    public static long price(Parcel p) {
        return 4 + p.kilograms();
    }
}
