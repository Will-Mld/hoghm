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

    public static boolean fits(List<Parcel> parcels, int truckKilograms) {
        return kilograms(parcels) <= truckKilograms;
    }
}
