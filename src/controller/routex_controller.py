"""RouteX AI-Driven Adaptive SDN Controller (OpenFlow 1.3 + Q-Learning)."""

import json
import os
import random
import time

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.lib.packet import ethernet, icmp, ipv4, packet
from ryu.ofproto import ofproto_v1_3


GATEWAY_RULES_PATH = os.path.normpath(
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..",
        "gateway",
        "gateway_rules.json",
    )
)


class RouteXController(app_manager.RyuApp):
    """Adaptive Q-Learning SDN controller running alongside simple_switch_stp_13."""

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    # Algorithm & telemetry parameters
    LATENCY_THRESHOLD = float(os.environ.get("ROUTEX_LATENCY_THRESHOLD", "50.0"))
    ALPHA = 0.1
    EPSILON = 0.1
    Q_REWARD_LOW = 10.0
    Q_PENALTY_HIGH = -5.0

    # Optional override for deterministic high-latency testing (e.g. ROUTEX_SIMULATED_LATENCY=60)
    SIMULATED_LATENCY_OVERRIDE = (
        float(os.environ["ROUTEX_SIMULATED_LATENCY"])
        if "ROUTEX_SIMULATED_LATENCY" in os.environ
        else None
    )

    # Diamond topology path definitions & exact per-switch output port mappings
    PATH_A = [1, 2, 4]
    PATH_B = [1, 3, 4]

    FORWARD_PORT_MAP = {
        "path_A": {1: 2, 2: 2, 4: 3},
        "path_B": {1: 3, 3: 2, 4: 3},
    }
    REVERSE_PORT_MAP = {
        "path_A": {4: 1, 2: 1, 1: 1},
        "path_B": {4: 2, 3: 1, 1: 1},
    }

    def __init__(self, *args, **kwargs):
        super(RouteXController, self).__init__(*args, **kwargs)
        self.datapaths = {}
        self.gateway_registry = self._load_gateway_registry()
        self.q_table = {}
        self.icmp_timestamps = {}
        self.last_rtt_ms = {}
        self.active_paths = {}

        self.logger.info(">>> [RouteX] AI Controller Initialized")
        self.logger.info(
            "[Gateway Registry] Loaded %d active gateway(s): %s",
            len(self.gateway_registry),
            list(self.gateway_registry.keys()),
        )

    def _load_gateway_registry(self) -> dict:
        """Load active gateway rules from src/gateway/gateway_rules.json."""
        if not os.path.exists(GATEWAY_RULES_PATH):
            self.logger.warning(
                "[Gateway Registry] Rules file not found at %s; using empty registry.",
                GATEWAY_RULES_PATH,
            )
            return {}
        try:
            with open(GATEWAY_RULES_PATH, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            return {
                ip: meta
                for ip, meta in raw.items()
                if meta.get("status", "ACTIVE").upper() == "ACTIVE"
            }
        except Exception as exc:
            self.logger.error("[Gateway Registry] Failed to load rules: %s", exc)
            return {}

    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def _state_change_handler(self, ev):
        """Track connected OpenFlow 1.3 switches by DPID for multi-hop flow installation."""
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            if datapath.id not in self.datapaths:
                self.datapaths[datapath.id] = datapath
                self.logger.info("[Topology] Switch s%s connected (dpid=%016x)", datapath.id, datapath.id)
        elif ev.state == DEAD_DISPATCHER:
            if datapath.id in self.datapaths:
                del self.datapaths[datapath.id]
                self.logger.info("[Topology] Switch s%s disconnected", datapath.id)

    def run_dijkstra_bootstrap(self, src: str, dst: str) -> list:
        """Feature: Cold Start Fix via Dijkstra Baseline (Path A: s1 -> s2 -> s4)."""
        self.logger.info("[AI-Bootstrap] Running initial pathing from %s to %s", src, dst)
        return list(self.PATH_A)

    def _ensure_q_entry(self, src: str, dst: str) -> tuple:
        """Initialize Q-table entry for (src, dst) if not present."""
        flow_key = (src, dst)
        if flow_key not in self.q_table:
            self.q_table[flow_key] = {"path_A": 0.0, "path_B": 0.0}
        return flow_key

    def ai_adaptive_engine(self, src: str, dst: str, live_latency: float, current_path: str = "path_A") -> str:
        """Update Q-table online from observed latency and choose next path via epsilon-greedy."""
        flow_key = self._ensure_q_entry(src, dst)

        # Reward signal based on latency threshold
        reward = self.Q_REWARD_LOW if live_latency <= self.LATENCY_THRESHOLD else self.Q_PENALTY_HIGH

        old_q = self.q_table[flow_key][current_path]
        new_q = old_q + self.ALPHA * (reward - old_q)
        self.q_table[flow_key][current_path] = round(new_q, 4)

        self.logger.info(
            "[Q-Table Update] flow=%s->%s | path=%s | latency=%.2fms | reward=%.1f | Q: %.4f -> %.4f | table=%s",
            src,
            dst,
            current_path,
            live_latency,
            reward,
            old_q,
            new_q,
            self.q_table[flow_key],
        )

        # Epsilon-greedy exploration vs exploitation
        if random.random() < self.EPSILON:
            chosen = random.choice(["path_A", "path_B"])
            self.logger.info("[AI Engine] Epsilon-greedy exploration selected %s", chosen)
            return chosen

        if live_latency > self.LATENCY_THRESHOLD:
            self.logger.info("[AI Engine] High latency detected (>50ms). Rerouting via Path B...")
            return "path_B"

        q_a = self.q_table[flow_key]["path_A"]
        q_b = self.q_table[flow_key]["path_B"]
        return "path_B" if q_b > q_a else "path_A"

    def get_optimal_route(self, src: str, dst: str, live_latency: float) -> list:
        """Feature: Dynamic Adaptive Routing based on Q-Table and live latency."""
        flow_key = self._ensure_q_entry(src, dst)
        current_path = self.active_paths.get(flow_key, "path_A")

        selected_name = self.ai_adaptive_engine(src, dst, live_latency, current_path=current_path)
        self.active_paths[flow_key] = selected_name

        if selected_name == "path_B":
            return list(self.PATH_B)
        return self.run_dijkstra_bootstrap(src, dst)

    def _record_icmp_rtt(self, ip_pkt, icmp_pkt) -> float:
        """Track real RTT from ICMP Echo Request/Reply timestamps."""
        now = time.monotonic()
        echo = getattr(icmp_pkt, "data", None)
        pkt_id = getattr(echo, "id", 0)
        pkt_seq = getattr(echo, "seq", 0)

        if icmp_pkt.type == icmp.ICMP_ECHO_REQUEST:
            key = (ip_pkt.src, ip_pkt.dst, pkt_id, pkt_seq)
            self.icmp_timestamps[key] = now
            return self.last_rtt_ms.get((ip_pkt.src, ip_pkt.dst), 0.0)

        if icmp_pkt.type == icmp.ICMP_ECHO_REPLY:
            req_key = (ip_pkt.dst, ip_pkt.src, pkt_id, pkt_seq)
            req_ts = self.icmp_timestamps.pop(req_key, None)
            if req_ts is not None:
                rtt_ms = (now - req_ts) * 1000.0
                self.last_rtt_ms[(ip_pkt.dst, ip_pkt.src)] = rtt_ms
                return rtt_ms
        return 0.0

    def add_flow(self, datapath, priority: int, match, actions, idle_timeout: int = 30) -> None:
        """Install an OpenFlow 1.3 flow entry on the target switch."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        inst = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)]
        mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            idle_timeout=idle_timeout,
            match=match,
            instructions=inst,
        )
        datapath.send_msg(mod)

    def install_multihop_path(self, src_ip: str, dst_ip: str, path_dpids: list) -> None:
        """Push priority=100 OpenFlow 1.3 OFPFlowMod rules across all switches in path."""
        path_name = "path_B" if path_dpids == self.PATH_B else "path_A"
        fwd_ports = self.FORWARD_PORT_MAP[path_name]
        rev_ports = self.REVERSE_PORT_MAP[path_name]

        for dpid in path_dpids:
            dp = self.datapaths.get(dpid)
            if dp is None:
                self.logger.warning("[Flow Install] Switch s%s not connected; skipping.", dpid)
                continue
            parser = dp.ofproto_parser

            # Forward flow: src_ip -> dst_ip
            fwd_out = fwd_ports[dpid]
            fwd_match = parser.OFPMatch(eth_type=0x0800, ipv4_src=src_ip, ipv4_dst=dst_ip)
            self.add_flow(dp, priority=100, match=fwd_match, actions=[parser.OFPActionOutput(fwd_out)])

            # Reverse flow: dst_ip -> src_ip
            rev_out = rev_ports[dpid]
            rev_match = parser.OFPMatch(eth_type=0x0800, ipv4_src=dst_ip, ipv4_dst=src_ip)
            self.add_flow(dp, priority=100, match=rev_match, actions=[parser.OFPActionOutput(rev_out)])

        self.logger.info(
            "[Flow Install] Pushed priority=100 OFPFlowMod rules for %s (%s) on switches %s",
            path_name,
            f"{src_ip}<->{dst_ip}",
            path_dpids,
        )

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        """Inspect incoming IPv4 packets for registered gateway IPs and adaptively route."""
        msg = ev.msg
        datapath = msg.datapath
        pkt = packet.Packet(msg.data)

        eth_pkt = pkt.get_protocol(ethernet.ethernet)
        ip_pkt = pkt.get_protocol(ipv4.ipv4)
        if not eth_pkt or not ip_pkt:
            return

        icmp_pkt = pkt.get_protocol(icmp.icmp)
        if icmp_pkt:
            observed_rtt = self._record_icmp_rtt(ip_pkt, icmp_pkt)
        else:
            observed_rtt = self.last_rtt_ms.get((ip_pkt.src, ip_pkt.dst), 0.0)

        src_ip = ip_pkt.src
        dst_ip = ip_pkt.dst

        if dst_ip not in self.gateway_registry:
            return

        # Only trigger AI decision once per packet at the ingress gateway switch (s1)
        if datapath.id != 1:
            return

        self.logger.info("[Gateway Hit] Registered address seen: %s", dst_ip)

        live_latency = (
            self.SIMULATED_LATENCY_OVERRIDE
            if self.SIMULATED_LATENCY_OVERRIDE is not None
            else observed_rtt
        )

        selected_path = self.get_optimal_route(src_ip, dst_ip, live_latency)
        self.logger.info("[Phase 3] AI-selected path: %s", selected_path)

        self.install_multihop_path(src_ip, dst_ip, selected_path)
