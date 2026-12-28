FAKE: sleep 4
FAKE: copy "{played}/Money.java" "{project}/modules/core/src/parcels/core/Money.java"
FAKE: copy "{played}/Tariff.java" "{project}/modules/core/src/parcels/core/Tariff.java"
FAKE: copy "{played}/QuotePage.java" "{project}/modules/web/src/parcels/web/QuotePage.java"
FAKE: copy "{played}/Invoice.java" "{project}/modules/billing/src/parcels/billing/Invoice.java"
FAKE: copy "{played}/TariffTest.java" "{project}/tests/parcels/TariffTest.java"
FAKE: copy "{played}/QuotePageTest.java" "{project}/tests/parcels/QuotePageTest.java"
FAKE: copy "{played}/InvoiceTest.java" "{project}/tests/parcels/InvoiceTest.java"
FAKE: lines "{out}/change.md" The price is in cents now. The page with the price and the invoice show it as 5.89 euros. Their tests are changed too.
