#!/usr/bin/env python3
"""Gateway registry CLI for managing RouteX adaptive routing targets."""

import argparse
import ipaddress
import json
import os
import sys

DEFAULT_RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gateway_rules.json")


def load_rules(rules_path: str) -> dict:
    """Load gateway rules from JSON file, returning an empty dict if missing."""
    if not os.path.exists(rules_path):
        return {}
    with open(rules_path, "r", encoding="utf-8") as fh:
        content = fh.read().strip()
        if not content:
            return {}
        return json.loads(content)


def save_rules(rules_path: str, rules: dict) -> None:
    """Persist gateway rules to JSON file."""
    os.makedirs(os.path.dirname(rules_path), exist_ok=True)
    with open(rules_path, "w", encoding="utf-8") as fh:
        json.dump(rules, fh, indent=4)
        fh.write("\n")


def validate_ip(ip_str: str) -> str:
    """Validate that the supplied string is a valid IPv4 address."""
    try:
        addr = ipaddress.IPv4Address(ip_str)
        return str(addr)
    except ipaddress.AddressValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid IPv4 address: '{ip_str}'") from exc


def register_gateway(rules_path: str, ip_addr: str, policy: str = "adaptive") -> None:
    """Register or update a gateway IP in gateway_rules.json."""
    rules = load_rules(rules_path)
    rules[ip_addr] = {
        "policy": policy,
        "status": "ACTIVE",
    }
    save_rules(rules_path, rules)
    print(f"[Gateway API] Registered gateway {ip_addr} (policy={policy}, status=ACTIVE)")


def remove_gateway(rules_path: str, ip_addr: str) -> None:
    """Remove a gateway IP from gateway_rules.json."""
    rules = load_rules(rules_path)
    if ip_addr not in rules:
        print(f"[Gateway API] Gateway {ip_addr} not found in registry.")
        return
    del rules[ip_addr]
    save_rules(rules_path, rules)
    print(f"[Gateway API] Removed gateway {ip_addr}")


def list_gateways(rules_path: str) -> None:
    """Print all registered gateway IPs and their policies."""
    rules = load_rules(rules_path)
    if not rules:
        print("[Gateway API] No gateways currently registered.")
        return
    print("[Gateway API] Registered Gateways:")
    for ip_addr, meta in rules.items():
        policy = meta.get("policy", "adaptive")
        status = meta.get("status", "ACTIVE")
        print(f"  - {ip_addr:<15} | policy={policy} | status={status}")


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="RouteX Gateway Registry CLI — manage adaptive routing target IPs."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--register",
        type=validate_ip,
        metavar="IP",
        help="Register a gateway IPv4 address (e.g., 10.0.0.2).",
    )
    group.add_argument(
        "--remove",
        type=validate_ip,
        metavar="IP",
        help="Remove a gateway IPv4 address from the registry.",
    )
    group.add_argument(
        "--list",
        action="store_true",
        help="List all registered gateway IPv4 addresses.",
    )
    parser.add_argument(
        "--policy",
        default="adaptive",
        help="Routing policy for --register (default: adaptive).",
    )
    parser.add_argument(
        "--rules-file",
        default=DEFAULT_RULES_PATH,
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv=None) -> int:
    """Entry point for gateway_api CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.register:
        register_gateway(args.rules_file, args.register, policy=args.policy)
    elif args.remove:
        remove_gateway(args.rules_file, args.remove)
    elif args.list:
        list_gateways(args.rules_file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
