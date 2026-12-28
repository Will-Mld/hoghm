package parcels;

import java.util.List;
import parcels.billing.Invoice;
import parcels.core.Parcel;

public final class InvoiceTest {
    static void testText() { Check.same("2 parcels, 10.83 euros", Invoice.text(List.of(new Parcel("A1", 800, "Bonn"), new Parcel("A2", 1500, "Ulm")))); }
}
