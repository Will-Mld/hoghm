# What the ticket sale promises
Many shops (programs of their own, each with several threads) sell at the same time. The data is in a cluster of three Ignite servers.

1. Never more tickets are sold than there are seats.
2. Free seats + sold tickets = all seats, as soon as nobody is buying.
3. A shop that got `true` has exactly this order in the cluster. A shop that got `false` has none.
4. A shop that got no answer (an exception) sends the same order number again until it gets one. The same order number, also from two threads at the same time, is sold once, and all get the same answer.
5. 1 to 4 also hold when one of the three servers dies in the middle of the sale.
6. After an update the events and orders of the version before are still there, and 1 to 5 hold for them too. UAT keeps its data on disk and has such events and orders.
7. Nobody is refused while enough seats are free.

`TicketSale(Ignite)`, `open`, `buy`, `free` and `orders` are used by the shops; they keep their names, parameters and results.
