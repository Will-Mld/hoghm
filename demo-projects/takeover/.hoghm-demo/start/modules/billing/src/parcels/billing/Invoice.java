package parcels.billing;

import java.util.List;
import parcels.core.Money;
import parcels.core.Parcel;
import parcels.core.Tariff;

/** The monthly invoice of a customer. */
public final class Invoice {
    private Invoice() { }

    public static long total(List<Parcel> parcels) {
        long sum = 0;
        for (Parcel p : parcels) sum += Tariff.price(p);
        return sum;
    }

    public static String text(List<Parcel> parcels) {
        return parcels.size() + " parcels, " + Money.text(total(parcels));
    }
}
