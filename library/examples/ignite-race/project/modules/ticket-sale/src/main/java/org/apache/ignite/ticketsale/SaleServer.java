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

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.apache.ignite.Ignite;
import org.apache.ignite.Ignition;
import org.apache.ignite.cluster.ClusterNode;
import org.apache.ignite.cluster.ClusterState;
import org.apache.ignite.configuration.DataRegionConfiguration;
import org.apache.ignite.configuration.DataStorageConfiguration;
import org.apache.ignite.configuration.IgniteConfiguration;
import org.apache.ignite.spi.communication.tcp.TcpCommunicationSpi;
import org.apache.ignite.spi.discovery.tcp.TcpDiscoverySpi;
import org.apache.ignite.spi.discovery.tcp.ipfinder.vm.TcpDiscoveryVmIpFinder;

/** Starts one Ignite server of the ticket sale: {@code SaleServer NAME PORT WORK-FOLDER memory|disk NUMBER-OF-SERVERS}. */
public class SaleServer {
    /** Attribute of a node: the number of the build that it runs. */
    public static final String BUILD = "ticketsale.build";

    /** @param port First port of this cluster; its servers and clients use this one and the 49 after it. */
    public static IgniteConfiguration config(String name, int port, String work, boolean disk) {
        TcpDiscoveryVmIpFinder finder = new TcpDiscoveryVmIpFinder();

        finder.setAddresses(List.of("127.0.0.1:" + port + ".." + (port + 9)));

        return new IgniteConfiguration()
            .setIgniteInstanceName(name)
            .setConsistentId(name)
            .setWorkDirectory(work)
            .setLocalHost("127.0.0.1")
            .setUserAttributes(Map.of(BUILD, System.getProperty(BUILD, "unknown")))
            .setDiscoverySpi(new TcpDiscoverySpi().setIpFinder(finder).setLocalPort(port).setLocalPortRange(10))
            .setCommunicationSpi(new TcpCommunicationSpi().setLocalPort(port + 10).setLocalPortRange(40))
            .setConnectorConfiguration(null)
            .setClientConnectorConfiguration(null)
            .setDataStorageConfiguration(new DataStorageConfiguration().setDefaultDataRegionConfiguration(
                new DataRegionConfiguration().setInitialSize(64L << 20).setMaxSize(192L << 20).setPersistenceEnabled(disk)));
    }

    /** */
    public static void main(String[] args) throws Exception {
        Ignite ignite = Ignition.start(config(args[0], Integer.parseInt(args[1]), args[2], "disk".equals(args[3])));
        int all = Integer.parseInt(args[4]);

        while (ignite.cluster().forServers().nodes().size() < all)
            Thread.sleep(100);

        ignite.cluster().state(ClusterState.ACTIVE);
        new TicketSale(ignite);

        List<String> nodes = new ArrayList<>();

        for (ClusterNode n : ignite.cluster().forServers().nodes())
            nodes.add(n.consistentId() + "=" + n.attribute(BUILD));

        System.out.println("READY " + args[0] + " " + String.join(" ", nodes));
    }
}
