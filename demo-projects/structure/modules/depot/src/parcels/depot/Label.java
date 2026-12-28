package parcels.depot;

import parcels.core.Parcel;

/** The label on a parcel. */
public final class Label {
    private Label() { }

    public static String line(Parcel p) {
        return p.number() + " " + p.town().toUpperCase();
    }
}
