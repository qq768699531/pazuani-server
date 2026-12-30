"""Build the approved 6.3.0 personal APK variant. Sign separately with the existing key."""

import argparse
import copy
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile


LIB = "lib/arm64-v8a/libil2cpp.so"
LIB_SHA256 = "b2e1d02cbf15316012ac8569f7a034b02e65fec3f8111f676af57b3e98ccb1cb"
INPUTS = {
    "23cbee18f65dfabb0df12dad2a4bc9f49976f23208da675c66e0a52f5b94e522",  # isolated bridge
    "2f05ac053517a49ddc3ccb3a9fc5389b90c8b65c25adf5ad88729d5b0d0d895a",  # personal HTTPS
}
SIGNATURE = re.compile(r"META-INF/(MANIFEST[.]MF|[^/]+[.](?:SF|RSA|DSA|EC))", re.I)


def wait_for_map(code):
    """Resume OneTimeInitMap at the same queue check as the first yield."""
    offset = 0x70BBCC
    if (hashlib.sha256(code).hexdigest() != LIB_SHA256
            or code[offset:offset + 12] != bytes.fromhex("800b0054 1f050071 a0070054")):
        raise ValueError("unknown OneTimeInitMap build")
    # b.eq 0x70BD3C -> b.eq 0x70BCC8. This resets the coroutine state
    # and reloads SystemIO before RequestExist, without submitting a second load.
    return code[:offset] + bytes.fromhex("e0070054") + code[offset + 4:]


def verify(source, output):
    def entries(archive):
        names = [n for n in archive.namelist() if not SIGNATURE.fullmatch(n)]
        if len(set(names)) != len(names) or LIB not in names:
            raise ValueError("unexpected APK entries")
        return sorted(names)

    with zipfile.ZipFile(source) as src, zipfile.ZipFile(output) as dst:
        if entries(src) != entries(dst):
            raise ValueError("APK entries changed")
        for name in entries(src):
            original = src.read(name)
            if dst.read(name) != (wait_for_map(original) if name == LIB else original):
                raise ValueError(f"unexpected change in {name}")


def build(source, output, tools):
    if output.exists():
        raise FileExistsError(output)
    if hashlib.sha256(source.read_bytes()).hexdigest() not in INPUTS:
        raise ValueError("expected the personal or isolated 6.3.0 build")
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(source) as src:
        archive = Path(tmp) / "unsigned.apk"
        with zipfile.ZipFile(archive, "w") as dst:
            for item in src.infolist():
                if not SIGNATURE.fullmatch(item.filename):
                    data = src.read(item)
                    dst.writestr(copy.copy(item), wait_for_map(data) if item.filename == LIB else data)
        subprocess.run([tools / "zipalign.exe", "-P", "16", "4", archive, output], check=True)
    verify(source, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.output, args.tools)
