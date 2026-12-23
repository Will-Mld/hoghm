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
import org.apache.ignite.Ignite;
import org.apache.ignite.Ignition;
import org.junit.AfterClass;
import org.junit.BeforeClass;
import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** One server, one buyer after the other. */
public class TicketSaleTest {
    /** */
    private static Ignite ignite;

    /** */
    private static TicketSale sale;

    /** */
    @BeforeClass
    public static void start() {
        ignite = Ignition.start(SaleServer.config("unit", 48700, System.getProperty("java.io.tmpdir") + "/ticket-unit-" + ProcessHandle.current().pid(), false));
        sale = new TicketSale(ignite);
    }

    /** */
    @AfterClass
    public static void stop() {
        ignite.close();
    }

    /** */
    @Test
    public void testBuy() {
        sale.open("a", 5);

        assertTrue(sale.buy("a", "a1", 2));
        assertEquals(3, sale.free("a"));
        assertEquals(Map.of("a1", 2), sale.orders("a"));
    }

    /** */
    @Test
    public void testSoldOut() {
        sale.open("b", 3);

        assertTrue(sale.buy("b", "b1", 2));
        assertFalse(sale.buy("b", "b2", 2));
        assertTrue(sale.buy("b", "b3", 1));
        assertFalse(sale.buy("b", "b4", 1));
        assertEquals(0, sale.free("b"));
    }

    /** */
    @Test
    public void testSameOrderTwice() {
        sale.open("c", 5);

        assertTrue(sale.buy("c", "c1", 2));
        assertTrue(sale.buy("c", "c1", 2));
        assertEquals(3, sale.free("c"));
    }

    /** */
    @Test
    public void testUnknownEvent() {
        assertFalse(sale.buy("nobody knows it", "d1", 1));
        assertEquals(0, sale.free("nobody knows it"));
    }
}
