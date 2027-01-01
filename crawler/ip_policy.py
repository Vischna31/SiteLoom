"""Проверка, что IP глобально маршрутизируемый и не служебный."""

from __future__ import annotations

import ipaddress
import socket

BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("100.100.100.200/32"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
    ipaddress.ip_network("::ffff:0:0/96"),
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("2001:db8::/32"),
    ipaddress.ip_network("2002::/16"),
    ipaddress.ip_network("fd00:ec2::254/128"),
]


class IpPolicyError(ValueError):
    pass


def is_blocked_ip(ip: ipaddress._BaseAddress) -> bool:
    if getattr(ip, "ipv4_mapped", None):
        return True
    if ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_private:
        return True
    if not ip.is_global:
        return True
    for net in BLOCKED_NETWORKS:
        if ip.version == net.version and ip in net:
            return True
    return False


def resolve_public_ips(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise IpPolicyError("dns") from exc
    ips: list[ipaddress._BaseAddress] = []
    seen = set()
    for info in infos:
        raw = info[4][0]
        ip = ipaddress.ip_address(raw)
        if str(ip) in seen:
            continue
        seen.add(str(ip))
        ips.append(ip)
    if not ips:
        raise IpPolicyError("dns")
    blocked = [ip for ip in ips if is_blocked_ip(ip)]
    if blocked or len(blocked) == len(ips):
        raise IpPolicyError("blocked_ip")
    if any(is_blocked_ip(ip) for ip in ips):
        raise IpPolicyError("blocked_ip")
    return [str(ip) for ip in ips]
