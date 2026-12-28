package parcels.core;

/** One parcel: its number, its weight in grams and where it goes. */
public record Parcel(String number, int grams, String town) {
    /** Every kilogram that has begun counts. */
    public int kilograms() {
        return (grams + 999) / 1000;
    }
}
