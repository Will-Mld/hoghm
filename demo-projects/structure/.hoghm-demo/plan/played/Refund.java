package parcels.billing;

import parcels.core.Money;
import parcels.core.Parcel;
import parcels.core.Tariff;

/** Money back for a parcel that came late. */
public final class Refund {
    private Refund() { }

    /** percent: how much of the price the customer gets back. */
    public static long amount(Parcel p, int percent) {
        return Tariff.price(p) * percent / 100;
    }

    public static String letter(Parcel p, int percent) {
        return "Parcel " + p.number() + " came late. You get back " + Money.text(amount(p, percent)) + ".";
    }
}
