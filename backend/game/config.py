"""One HTTP address and separate access policies for game and administration."""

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
        if self.address[1] == 80:
            return host.removesuffix(":80")
        return host

    def accepts(self, client, authority):
        return (any(ipaddress.IPv4Address(client) in network for network in self.networks)
                and any(urlsplit(origin).netloc == self.authority(authority) for origin in self.origins))


@dataclass(frozen=True)
class Settings:
    game: Endpoint
    admin: Endpoint

    @classmethod
    def parse(cls, data):
        required = {"bind", "hosts", "game_networks", "admin_networks"}
        if not isinstance(data, dict) or set(data) - {"port"} != required:
            raise ValueError("listeners.json requires bind, hosts, game_networks and admin_networks")
        bind, port = data["bind"], data.get("port", 80)
        if not isinstance(bind, str) or type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid HTTP bind or port")
        address = str(ipaddress.IPv4Address(bind)), port
        for field in ("hosts", "game_networks", "admin_networks"):
            values = data[field]
            if not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values):
                raise ValueError(f"{field} must be a non-empty list of strings")
        suffix = "" if port == 80 else f":{port}"
        if not all(re.fullmatch(r"[a-zA-Z0-9.-]+", host) and len(host) <= 253
                   and all(label and len(label) <= 63 and not label.startswith("-")
                           and not label.endswith("-") for label in host.split("."))
                   for host in data["hosts"]):
            raise ValueError("hosts must contain bare hostnames or IPv4 addresses")
        origins = tuple(f"http://{host.lower()}{suffix}" for host in data["hosts"])

        def policy(field):
            return Endpoint(address, origins, tuple(ipaddress.IPv4Network(net) for net in data[field]))

        return cls(policy("game_networks"), policy("admin_networks"))

    @classmethod
    def load(cls, runtime):
        return cls.parse(json.loads((Path(runtime) / "private/listeners.json").read_text(encoding="utf-8-sig")))


def configure(runtime):
    from database.mysql_store import mysql_options
    from getpass import getpass

    data = dict(bind=input("HTTP bind IPv4: ").strip(),
                port=int(input("HTTP port [80]: ").strip() or "80"),
                hosts=input("HTTP hostnames or IPs (space separated): ").split(),
                game_networks=input("Game source CIDRs (space separated): ").split(),
                admin_networks=input("Admin source CIDRs (space separated): ").split())
    Settings.parse(data)
    mysql = dict(host=input("MySQL host: ").strip(), user=input("MySQL user: ").strip())
    password = getpass("MySQL password: ")
    private = runtime / "private"
    mysql_options(private, mysql, password)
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
