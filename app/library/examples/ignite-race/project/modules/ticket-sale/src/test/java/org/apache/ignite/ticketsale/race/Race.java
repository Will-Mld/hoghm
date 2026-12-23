/*
 * Licensed to the Apache Software Foundation (ASF) under one or more
 * contributor license agreements.  See the NOTICE file distributed with
 * this work for additional information regarding copyright ownership.
 * The ASF licenses this file to You under the Apache License, Version 2.0
 * (the "License"); you may not use this file except in compliance with
 * the License.  You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

package org.apache.ignite.ticketsale.race;

import java.io.PrintWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.CountDownLatch;
import java.util.stream.Stream;
import org.apache.ignite.Ignite;
import org.apache.ignite.Ignition;
import org.apache.ignite.cluster.ClusterNode;
import org.apache.ignite.ticketsale.SaleServer;
import org.apache.ignite.ticketsale.TicketSale;

/**
 * The race: several shops (a program each) with several threads buy the same events at the same time.
 * {@code open PORT FOLDER EVENT=SEATS...}, {@code shop PORT FOLDER NAME THREADS ORDERS EVENT...}, {@code judge PORT FOLDER EVENT=SEATS...},
 * {@code show PORT FOLDER}, {@code sell PORT FOLDER EVENT SEATS ORDER=COUNT...}, {@code orders PORT FOLDER EVENT}.
 */
public class Race {
    /** How long a shop asks again for one order. */
    private static final long PATIENCE = 60_000;

    /** */
    public static void main(String[] a) throws Exception {
        Path dir = Path.of(a[2]);
        String name = "client-" + a[0] + "-" + ProcessHandle.current().pid();

        try (Ignite ignite = Ignition.start(SaleServer.config(name, Integer.parseInt(a[1]), dir.resolve(name).toString(), false).setClientMode(true))) {
            if ("show".equals(a[0])) {
                Collection<ClusterNode> nodes = ignite.cluster().forServers().nodes();

                for (ClusterNode n : nodes)
                    System.out.println("SERVER " + n.consistentId() + " " + n.attribute(SaleServer.BUILD));

                return;
            }

            TicketSale sale = new TicketSale(ignite);

            if ("open".equals(a[0])) {
                for (int i = 3; i < a.length; i++)
                    sale.open(a[i].split("=")[0], Integer.parseInt(a[i].split("=")[1]));
            }
            else if ("shop".equals(a[0]))
                shop(sale, dir, a);
            else if ("sell".equals(a[0])) {
                sale.open(a[3], Integer.parseInt(a[4]));

                for (int i = 5; i < a.length; i++)
                    sale.buy(a[3], a[i].split("=")[0], Integer.parseInt(a[i].split("=")[1]));
            }
            else if ("orders".equals(a[0]))
                sale.orders(a[3]).forEach((id, n) -> System.out.println("ORDER " + id + " " + n));
            else
                System.exit(judge(sale, dir, a) ? 0 : 1);
        }
    }

    /** Sells until all its orders have an answer. Every third order is sent by two threads at the same time, like a double click. */
    private static void shop(TicketSale sale, Path dir, String[] a) throws Exception {
        String shop = a[3];
        int threads = Integer.parseInt(a[4]), each = Integer.parseInt(a[5]);
        CountDownLatch go = new CountDownLatch(1);
        List<Thread> all = new ArrayList<>();

        try (PrintWriter out = new PrintWriter(Files.newBufferedWriter(dir.resolve(shop + ".answers")), true)) {
            for (int t = 0; t < threads; t++) {
                int me = t;
                Thread th = new Thread(() -> {
                    Random rnd = new Random(31L * shop.hashCode() + me / 2);

                    try {
                        go.await();

                        for (int i = 0; i < each; i++) {
                            String event = a[6 + rnd.nextInt(a.length - 6)];
                            int count = 1 + rnd.nextInt(3);
                            boolean twice = i % 3 == 0; // the neighbour has the same random numbers
                            String id = shop + "-" + (twice ? "both" + me / 2 : "t" + me) + "-" + i;

                            out.println(id + "," + event + "," + count + "," + ask(sale, event, id, count));
                        }
                    }
                    catch (InterruptedException ignored) {
                        // Nobody interrupts.
                    }
                });

                all.add(th);
                th.start();
            }

            Files.writeString(dir.resolve(shop + ".ready"), "");

            while (!Files.exists(dir.resolve("go")))
                Thread.sleep(5);

            go.countDown();

            for (Thread th : all)
                th.join();
        }

        Files.writeString(dir.resolve(shop + ".done"), "");
    }

    /** Rule 4: no answer, then the same order again. */
    private static String ask(TicketSale sale, String event, String id, int count) throws InterruptedException {
        long until = System.currentTimeMillis() + PATIENCE;
        String why;

        do {
            try {
                return sale.buy(event, id, count) ? "yes" : "no";
            }
            catch (RuntimeException e) {
                why = e.toString().replace(',', ';').replace('\n', ' ');
                Thread.sleep(50);
            }
        }
        while (System.currentTimeMillis() < until);

        return "none " + why;
    }

    /** Compares what the shops were told with what is in the cluster. */
    private static boolean judge(TicketSale sale, Path dir, String[] a) throws Exception {
        Map<String, String[]> told = new LinkedHashMap<>();
        Map<String, List<String>> wrong = new LinkedHashMap<>();
        int yes = 0, no = 0;

        try (Stream<Path> files = Files.list(dir)) {
            for (Path f : (Iterable<Path>)files.filter(x -> x.toString().endsWith(".answers")).sorted()::iterator) {
                for (String line : Files.readAllLines(f)) {
                    String[] w = line.split(",");
                    String[] before = told.put(w[0], w);

                    if (before != null && !before[3].equals(w[3]))
                        note(wrong, "rule 4: one order number, two different answers", w[0] + ": " + before[3] + " and " + w[3]);

                    if (w[3].startsWith("none"))
                        note(wrong, "rule 4: no answer within " + PATIENCE / 1000 + " s", w[0] + ": " + w[3]);
                    else if ("yes".equals(w[3]))
                        yes++;
                    else
                        no++;
                }
            }
        }

        System.out.println("answers: " + yes + " yes, " + no + " no, for " + told.size() + " different orders");

        Map<String, Integer> here = new HashMap<>();

        for (int i = 3; i < a.length; i++) {
            String event = a[i].split("=")[0];
            int seats = Integer.parseInt(a[i].split("=")[1]), free = sale.free(event), sold = 0;
            Map<String, Integer> orders = sale.orders(event);

            for (int c : orders.values())
                sold += c;

            System.out.println("event " + event + ": " + seats + " seats, " + sold + " sold, " + free + " free");
            here.putAll(orders);

            if (sold > seats)
                note(wrong, "rule 1: more sold than seats", event + ": " + (sold - seats) + " too many");

            if (sold + free != seats)
                note(wrong, "rule 2: sold + free is not the number of seats", event + ": " + sold + " + " + free + ", not " + seats);

            for (String[] w : told.values()) {
                if (w[1].equals(event) && "no".equals(w[3]) && Integer.parseInt(w[2]) <= free)
                    note(wrong, "rule 7: refused although enough seats are free", w[0] + ": " + w[2] + " wanted, " + free + " free");
            }
        }

        for (String[] w : told.values()) {
            Integer c = here.get(w[0]);

            if ("yes".equals(w[3]) && (c == null || c != Integer.parseInt(w[2])))
                note(wrong, "rule 3: the shop was told yes, the order is not there", w[0] + " (" + w[2] + " tickets)");

            if ("no".equals(w[3]) && c != null)
                note(wrong, "rule 3: the shop was told no, the order is there", w[0]);
        }

        for (Map.Entry<String, List<String>> e : wrong.entrySet())
            System.out.println("WRONG " + e.getKey() + " - " + e.getValue().size() + " times, for example " + String.join(" | ", e.getValue().subList(0, Math.min(3, e.getValue().size()))));

        System.out.println(wrong.isEmpty() ? "all rules hold" : wrong.size() + " rules broken");

        return wrong.isEmpty();
    }

    /** */
    private static void note(Map<String, List<String>> wrong, String rule, String example) {
        wrong.computeIfAbsent(rule, k -> new ArrayList<>()).add(example);
    }
}
