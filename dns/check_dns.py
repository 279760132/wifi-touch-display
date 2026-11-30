#!/usr/bin/env python3
"""Compare DNS responses for explicitly named public test domains."""
import argparse
import concurrent.futures
import ipaddress
import re
import socket
import subprocess


def classify(addresses):
    addresses = [ipaddress.ip_address(a) for a in addresses]
    if not addresses:
        return "NO_ADDRESS"
    if all(a.is_unspecified for a in addresses):
        return "BLOCK_ADDRESS"
    if any(a.is_unspecified for a in addresses):
        return "MIXED"
    return "ADDRESS"


def query(server, domain, type_):
    if server == "system":
        family = socket.AF_INET if type_ == "A" else socket.AF_INET6
        try:
            answers = socket.getaddrinfo(domain, None, family, socket.SOCK_STREAM)
            return classify({a[4][0] for a in answers})
        except socket.gaierror as exc:
            return "NO_ADDRESS" if exc.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", None)) else "SYSTEM_DNS_ERROR"

    args = ["dig", "+time=2", "+tries=2", "+noall", "+comments", "+answer", "@" + server, domain, type_]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=8)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return "DIG_MISSING_OR_TIMEOUT"
    status = re.search(r"status: ([A-Z]+)", proc.stdout)
    if proc.returncode or not status:
        return "DNS_ERROR_OR_TIMEOUT"
    if status[1] != "NOERROR":
        return status[1]
    addresses = []
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[2:4] == ["IN", type_]:
            addresses.append(parts[4])
    return classify(addresses)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", action="append", required=True, help="Resolver IP or 'system'; repeat to compare routes.")
    parser.add_argument("--domain", action="append", help="Explicit test domain; repeat to compare outcomes.")
    parser.add_argument("--type", choices=["A", "AAAA"], default="A")
    args = parser.parse_args()
    domains = args.domain or ["www.qq.com", "cpro.baidu.com", "api.bilibili.com"]
    for server in args.server:
        if server != "system":
            ipaddress.ip_address(server.split("%", 1)[0])
    for domain in domains:
        if len(domain) > 254 or not re.fullmatch(r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}\.?", domain):
            parser.error("Expected a fully qualified DNS name.")
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [(domain, server, pool.submit(query, server, domain, args.type)) for domain in domains for server in args.server]
        for domain, server, future in jobs:
            print(f"{domain}\t{args.type}\t{server}\t{future.result()}")


if __name__ == "__main__":
    main()
