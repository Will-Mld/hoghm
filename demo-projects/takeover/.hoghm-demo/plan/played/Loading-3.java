package parcels.depot;

import java.util.List;
import parcels.core.Parcel;

/** Loading the trucks. */
public final class Loading {
    private Loading() { }

    public static int kilograms(List<Parcel> parcels) {
        int sum = 0;
        for (Parcel p : parcels) sum += p.kilograms();
        return sum;
    }

    /** How many people carry a parcel. From 30 kg on two, also when the price is still the normal one. */
    public static int people(Parcel p) {
        return p.grams() >= 30_000 ? 2 : 1;
    }

    public static boolean fits(List<Parcel> parcels, int truckKilograms) {
        return kilograms(parcels) <= truckKilograms;
    }
}
