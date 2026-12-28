package parcels.web;

import parcels.core.Parcel;
import parcels.depot.Label;
import parcels.depot.Route;

/** The page that says where a parcel is. */
public final class TrackPage {
    private TrackPage() { }

    public static String text(Parcel p) {
        return Label.line(p) + ": on its way with truck " + Route.truck(p) + ".";
    }
}
