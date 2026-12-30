"""Build address-only Android 6.3.0 copies. Sign outputs with Android build-tools."""
import argparse
import copy
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile


OLD = b"https://www.pazuani.net"
LIVE = b"https://223.254.150.120"
META = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
SIGNATURE = re.compile(r"META-INF/(MANIFEST[.]MF|[^/]+[.](?:SF|RSA|DSA|EC))", re.I)
# File fingerprints distinguish the original from the existing isolated SDK test bridge.
INPUTS = {
    "233088a1236efa64a6caee9ca4ce24847c7e5172a64459b3aeb438c3c2a352a9": (454, 225),
    "23cbee18f65dfabb0df12dad2a4bc9f49976f23208da675c66e0a52f5b94e522": (77, 40),
}


def redirect(data):
    if len(OLD) != len(LIVE) or OLD + b"/" not in data:
        raise ValueError("unexpected game origin or length")
    result = data.replace(OLD + b"/", LIVE + b"/")
    if b"pazuani.net" in result.lower():
        raise ValueError("unaccounted for original host")
    return result


def literals(data):
    table, size, start, _ = struct.unpack_from("<4I", data, 8)
    for length, offset in struct.iter_unpack("<II", data[table:table + size]):
        yield data[start + offset:start + offset + length]


def build(source, output, tools):
    counts = INPUTS[hashlib.sha256(source.read_bytes()).hexdigest()]
    if output.exists():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(source) as src:
        archive = Path(tmp) / "unsigned.apk"
        with zipfile.ZipFile(archive, "w") as dest:
            for item in src.infolist():
                if SIGNATURE.fullmatch(item.filename):
                    continue
                data = src.read(item)
                if item.filename == META:
                    actual = data.count(OLD), sum(s.startswith(OLD + b"/") for s in literals(data))
                    if actual != counts:
                        raise ValueError(actual)
                    data = redirect(data)
                dest.writestr(copy.copy(item), data)
        subprocess.run([tools / "zipalign.exe", "-P", "16", "4", archive, output], check=True)
        verify(src, output)
    print(output, counts[1], "URL literals verified")


# 只替换目标地址，保留原有路径、参数、验证和游戏逻辑。签名后仍需从原入口验证实际请求。
def verify(src, output):
    with zipfile.ZipFile(output) as dst:
        def members(z):
            return sorted(k for k in z.namelist() if not SIGNATURE.fullmatch(k))
        if members(src) != members(dst):
            raise ValueError("APK entries changed")
        for key in members(src):
            original = src.read(key)
            actual = dst.read(key)
            if actual != (redirect(original) if key == META else original):
                raise ValueError(f"unexpected change in {key}")
            if any("pazuani.net".encode(enc) in actual.lower() for enc in ("ascii", "utf-16le")):
                raise ValueError(f"old address in {key}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.output, args.tools)
