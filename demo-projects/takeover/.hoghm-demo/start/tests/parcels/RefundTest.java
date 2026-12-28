package parcels;

import parcels.billing.Refund;
import parcels.core.Parcel;

public final class RefundTest {
    static void testLetterNamesTheParcel() { Check.same(true, Refund.letter(new Parcel("A7", 1500, "Bonn"), 100).startsWith("Parcel A7 came late.")); }
    static void testAmountInTheLetter() { Check.same("Parcel A7 came late. You get back 5.89 euros.", Refund.letter(new Parcel("A7", 1500, "Bonn"), 100)); }
}
