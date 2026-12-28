package parcels.web;

import parcels.core.Money;
import parcels.core.Parcel;
import parcels.core.Tariff;

/** The page where a customer asks for a price. */
public final class QuotePage {
    private QuotePage() { }

    public static String text(Parcel p) {
        return "Sending it to " + p.town() + " costs " + Money.text(Tariff.price(p)) + ".";
    }
}
