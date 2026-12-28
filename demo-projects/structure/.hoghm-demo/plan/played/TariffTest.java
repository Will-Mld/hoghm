package parcels;

import parcels.core.Parcel;
import parcels.core.Tariff;

public final class TariffTest {
    static void testOneKilogram() { Check.same(494, Tariff.price(new Parcel("A1", 800, "Bonn"))); }
}
