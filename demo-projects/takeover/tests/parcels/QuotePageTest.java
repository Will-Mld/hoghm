package parcels;

import parcels.core.Parcel;
import parcels.web.QuotePage;

public final class QuotePageTest {
    static void testText() { Check.same("Sending it to Bonn costs 5.89 euros.", QuotePage.text(new Parcel("A1", 1500, "Bonn"))); }
}
