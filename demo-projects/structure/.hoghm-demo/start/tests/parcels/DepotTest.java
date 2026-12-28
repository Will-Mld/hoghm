package parcels;

import java.util.List;
import parcels.core.Parcel;
import parcels.depot.Loading;
import parcels.web.TrackPage;

public final class DepotTest {
    static void testLoading() { Check.same(3, Loading.kilograms(List.of(new Parcel("A1", 800, "Bonn"), new Parcel("A2", 1500, "Ulm")))); }
    static void testTrackPage() { Check.same("A2 ULM: on its way with truck 2.", TrackPage.text(new Parcel("A2", 1500, "Ulm"))); }
}
