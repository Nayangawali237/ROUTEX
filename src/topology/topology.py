#!/usr/bin/env python3
"""Mininet Diamond Topology for RouteX AI-Driven SDN Routing."""

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController


def build_diamond_topology():
    """Create and run the 4-switch, 2-host Diamond Topology."""
    net = Mininet(
        controller=RemoteController,
        switch=OVSSwitch,
        link=TCLink,
        autoStaticArp=True,
    )

    info("*** Adding RemoteController (127.0.0.1:6653)\n")
    c0 = net.addController(
        "c0",
        controller=RemoteController,
        ip="127.0.0.1",
        port=6653,
    )

    info("*** Adding OpenFlow 1.3 Switches (STP enabled)\n")
    s1 = net.addSwitch("s1", dpid="0000000000000001", protocols="OpenFlow13", stp=True, failMode="secure")
    s2 = net.addSwitch("s2", dpid="0000000000000002", protocols="OpenFlow13", stp=True, failMode="secure")
    s3 = net.addSwitch("s3", dpid="0000000000000003", protocols="OpenFlow13", stp=True, failMode="secure")
    s4 = net.addSwitch("s4", dpid="0000000000000004", protocols="OpenFlow13", stp=True, failMode="secure")

    info("*** Adding Hosts\n")
    h1 = net.addHost("h1", ip="10.0.0.1/24", mac="00:00:00:00:00:01")
    h2 = net.addHost("h2", ip="10.0.0.2/24", mac="00:00:00:00:00:02")

    info("*** Creating Diamond Topology Links\n")
    # Host access links
    net.addLink(h1, s1, port1=0, port2=1)
    net.addLink(s4, h2, port1=3, port2=0)

    # Path A: s1 -> s2 -> s4 (2ms per hop, 4ms one-way)
    net.addLink(s1, s2, port1=2, port2=1, delay="2ms")
    net.addLink(s2, s4, port1=2, port2=1, delay="2ms")

    # Path B: s1 -> s3 -> s4 (5ms per hop, 10ms one-way)
    net.addLink(s1, s3, port1=3, port2=1, delay="5ms")
    net.addLink(s3, s4, port1=2, port2=2, delay="5ms")

    info("*** Starting Network\n")
    net.build()
    c0.start()
    for sw in (s1, s2, s3, s4):
        sw.start([c0])

    info("*** Network Ready (allow ~20-30s for STP convergence before testing)\n")
    CLI(net)

    info("*** Stopping Network\n")
    net.stop()


if __name__ == "__main__":
    setLogLevel("info")
    build_diamond_topology()
