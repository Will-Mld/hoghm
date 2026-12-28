FAKE: sleep 3
FAKE: copy "{played}/Money.java" "{project}/modules/core/src/parcels/core/Money.java"
FAKE: copy "{played}/Tariff.java" "{project}/modules/core/src/parcels/core/Tariff.java"
FAKE: copy "{played}/QuotePage.java" "{project}/modules/web/src/parcels/web/QuotePage.java"
FAKE: copy "{played}/Invoice.java" "{project}/modules/billing/src/parcels/billing/Invoice.java"
FAKE: copy "{played}/TariffTest.java" "{project}/tests/parcels/TariffTest.java"
FAKE: copy "{played}/QuotePageTest.java" "{project}/tests/parcels/QuotePageTest.java"
FAKE: copy "{played}/InvoiceTest.java" "{project}/tests/parcels/InvoiceTest.java"
FAKE: copy "{played}/Refund.java" "{project}/modules/billing/src/parcels/billing/Refund.java"
FAKE: copy "{played}/RefundTest.java" "{project}/tests/parcels/RefundTest.java"
FAKE: lines "{out}/change.md" The letter for a refund still wrote the number as euros: 589 in place of 5.89. It is right now, and a new test looks at the amount in the letter.
