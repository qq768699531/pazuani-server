"""统一服务监听地址。"""

import ipaddress
from pathlib import Path
from urllib.parse import urlsplit


SERVER_URL = urlsplit("http://127.0.0.1:53184")
if SERVER_URL.hostname is None or SERVER_URL.port is None:
    raise ValueError("服务器 URL 必须包含主机和端口")
SERVER_HOST = SERVER_URL.hostname
SERVER_PORT = SERVER_URL.port

PRIVATE_NETWORKS = tuple(ipaddress.ip_network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def lan_address(value):
    try:
        address = ipaddress.IPv4Address(value)
    except ipaddress.AddressValueError:
        raise ValueError("admin LAN host must be a private IPv4 address") from None
    if not any(address in network for network in PRIVATE_NETWORKS):
        raise ValueError("admin LAN host must be a private IPv4 address")
    return str(address)


def configured_lan_host(runtime):
    config = Path(runtime) / "admin-lan-host.txt"
    return lan_address(config.read_text(encoding="utf-8").strip()) if config.exists() else None


def admin_urls(runtime, port=SERVER_PORT):
    lan_host = configured_lan_host(runtime)
    hosts = (SERVER_HOST, lan_host) if lan_host else (SERVER_HOST,)
    return tuple(f"http://{host}:{port}/admin/" for host in hosts)
