package parcels.depot;

import parcels.core.Parcel;

/** Which truck takes a parcel. */
public final class Route {
    private Route() { }

    public static int truck(Parcel p) {
        return p.town().charAt(0) < 'N' ? 1 : 2;
    }
}
