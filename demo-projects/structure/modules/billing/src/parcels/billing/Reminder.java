package parcels.billing;

/** A friendly letter when an invoice is late. */
public final class Reminder {
    private Reminder() { }

    public static String text(int days) {
        return days < 14 ? "" : "Your invoice is " + days + " days late.";
    }
}
