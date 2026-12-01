#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo ">>> [RouteX] Cleaning up stale Mininet/OVS state..."
sudo mn -c

echo ">>> [RouteX] Registering default gateway 10.0.0.2..."
python3 src/gateway/gateway_api.py --register 10.0.0.2

echo ">>> [RouteX] Starting Ryu controller (logging to controller.log)..."
ryu-manager ryu.app.simple_switch_stp_13 src.controller.routex_controller > controller.log 2>&1 &
RYU_PID=$!

cleanup() {
    echo ">>> [RouteX] Stopping Ryu controller (PID $RYU_PID)..."
    kill "$RYU_PID" 2>/dev/null || true
}
trap cleanup EXIT

sleep 2

echo ">>> [RouteX] Launching Mininet Diamond Topology..."
sudo python3 src/topology/topology.py
