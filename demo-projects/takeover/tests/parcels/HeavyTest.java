package parcels;

import parcels.core.Parcel;
import parcels.core.Tariff;
import parcels.depot.Loading;

public final class HeavyTest {
    private static Parcel of(int grams) { return new Parcel("H1", grams, "Bonn"); }

    /** From the contract with the customers: up to 30 kg the normal price. */
    static void testContractExactlyThirty() { Check.same(399 + 95 * 30, Tariff.price(of(30_000))); }
    static void testContractAboveThirty() { Check.same(399 + 95 * 31 + 500, Tariff.price(of(30_001))); }
    /** From the safety rules of the depot: from 30 kg on two people. */
    static void testDepotExactlyThirty() { Check.same(2, Loading.people(of(30_000))); }
    static void testDepotLight() { Check.same(1, Loading.people(of(29_999))); }
}
