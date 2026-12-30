"""Shared HTTP listener for direct HTTP or a trusted reverse proxy."""

# 直连只信任 TCP 对端。通过反向代理时由受信代理覆盖转发头，Host 仍须与公开入口一致。

from dataclasses import dataclass
import ipaddress
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Endpoint:
    address: tuple
    origins: tuple
    networks: tuple

    def authority(self, host):
        host = host.lower()
        default = ":443" if self.origins[0].startswith("https://") else ":80"
        return host.removesuffix(default)

    def accepts(self, client, authority):
        return (any(ipaddress.IPv4Address(client) in network for network in self.networks)
                and any(urlsplit(origin).netloc == self.authority(authority) for origin in self.origins))


@dataclass(frozen=True)
class Settings:
    game: Endpoint
    trusted_proxies: tuple

    @classmethod
    def parse(cls, data):
        required = {"bind", "public_origin", "trusted_proxies", "networks"}
        if not isinstance(data, dict) or set(data) - {"port"} != required:
            raise ValueError("listeners.json requires bind, public_origin, trusted_proxies, and networks")
        bind, port = data["bind"], data.get("port", 80)
        if not isinstance(bind, str) or type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid HTTP bind or port")
        address = str(ipaddress.IPv4Address(bind)), port
        for field in ("trusted_proxies", "networks"):
            values = data[field]
            if not isinstance(values, list) or not all(isinstance(v, str) and v for v in values):
                raise ValueError(f"{field} must be a list of strings")
        if not data["networks"]:
            raise ValueError("networks cannot be empty")
        proxies = tuple(str(ipaddress.IPv4Address(ip)) for ip in data["trusted_proxies"])
        origin = data["public_origin"]
        if not isinstance(origin, str) or not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", origin):
            raise ValueError("public_origin requires an HTTP(S) origin without a path")
        url = urlsplit(origin)
        if not proxies and url.scheme != "http":
            raise ValueError("Direct connections require an HTTP origin")
        if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                   for label in url.hostname.split(".")) or url.port == 0:
            raise ValueError("invalid public origin")
        default = 443 if url.scheme == "https" else 80
        suffix = "" if url.port in (None, default) else f":{url.port}"
        origins = (f"{url.scheme}://{url.hostname}{suffix}",)

        networks = tuple(ipaddress.IPv4Network(net) for net in data["networks"])
        return cls(Endpoint(address, origins, networks), proxies)

    @classmethod
    def load(cls, runtime):
        return cls.parse(json.loads((Path(runtime) / "private/listeners.json").read_text(encoding="utf-8-sig")))


def configure(runtime):
    from database.mysql_store import mysql_options
    from getpass import getpass

    data = dict(bind=input("HTTP bind IPv4: ").strip(),
                port=int(input("HTTP port [80]: ").strip() or "80"),
                public_origin=input("Public HTTP(S) origin: ").strip(),
                trusted_proxies=input("Trusted proxy IPv4 addresses (blank for direct HTTP): ").split(),
                networks=input("Game and admin source CIDRs (space separated): ").split())
    Settings.parse(data)
    mysql = dict(host="127.0.0.1", user=input("MySQL user: ").strip())
    password = getpass("MySQL password: ")
    private = runtime / "private"
    mysql_options(mysql, password)
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=private) as tmp:
        entries = {"listeners.json": json.dumps(data, indent=2), "mysql.json": json.dumps(mysql, indent=2),
                   "mysql-password.txt": password}
        for name, value in entries.items():
            path = Path(tmp) / name
            path.write_text(value, encoding="utf-8")
            os.chmod(path, 0o600)
        for name in entries:
            (Path(tmp) / name).replace(private / name)
