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

package org.apache.ignite.ticketsale;

import java.util.Map;
import java.util.TreeMap;
import javax.cache.Cache;
import org.apache.ignite.Ignite;
import org.apache.ignite.IgniteCache;
import org.apache.ignite.cache.query.ScanQuery;
import org.apache.ignite.configuration.CacheConfiguration;

/** Sells the tickets of events. Many shops use it at the same time; the data is in the Ignite servers. The rules are in CONTRACT.md. */
public class TicketSale {
    /** Event: free seats. */
    private final IgniteCache<String, Integer> free;

    /** Order number: order. */
    private final IgniteCache<String, Order> orders;

    /** @param ignite A node of the cluster, server or client. */
    public TicketSale(Ignite ignite) {
        free = ignite.getOrCreateCache(new CacheConfiguration<String, Integer>("ticket-free"));
        orders = ignite.getOrCreateCache(new CacheConfiguration<String, Order>("ticket-orders"));
    }

    /** Opens the sale of a new event. */
    public void open(String event, int seats) {
        free.put(event, seats);
    }

    /**
     * Buys tickets.
     *
     * @param orderId Number of the order, chosen by the shop.
     * @return True if this order has its tickets, false if there are not enough.
     */
    public boolean buy(String event, String orderId, int count) {
        if (orders.containsKey(orderId))
            return true;

        Integer now = free.get(event);

        if (now == null || now < count)
            return false;

        free.put(event, now - count);
        orders.put(orderId, new Order(event, count));

        return true;
    }

    /** @return Free seats of the event. */
    public int free(String event) {
        Integer now = free.get(event);

        return now == null ? 0 : now;
    }

    /** @return All orders of the event: order number, number of tickets. */
    public Map<String, Integer> orders(String event) {
        Map<String, Integer> res = new TreeMap<>();

        for (Cache.Entry<String, Order> e : orders.query(new ScanQuery<String, Order>())) {
            if (e.getValue().event.equals(event))
                res.put(e.getKey(), e.getValue().count);
        }

        return res;
    }

    /** One order. */
    public static class Order {
        /** Event. */
        public final String event;

        /** Number of tickets. */
        public final int count;

        /** */
        public Order(String event, int count) {
            this.event = event;
            this.count = count;
        }
    }
}
