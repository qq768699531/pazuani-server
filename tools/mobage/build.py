'''Build an unsigned Android 5+ test APK from the decoded 63000 test package.'''

import argparse
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

BRIDGE = "Ltest/MobageBridge;"
ACTIVITY = "Landroid/app/Activity;"
STRING = "Ljava/lang/String;"
METHOD = re.compile(r"^(\.method public static (\w+)\((.*?)\)(\S+))\n.*?^\.end method", re.M | re.S)
PRIVATE_ARGUMENTS = {"Initialize", "AuthorizeToken", "registerForRemoteNotification", "PushSend"}


def redirect(match):
    header, name, params, result = match.groups()
    args = re.findall(r"\[*L[^;]+;|\[*[ZBCSIFJD]", params)
    if "".join(args) != params:
        raise ValueError(header)

    def register(kind):
        index = sum(2 if arg in ("D", "J") else 1 for arg in args[:args.index(kind)])
        return f"p{index}"

    if name in ("setActivity", "initialize"):
        body = [f"invoke-static {{{register(ACTIVITY)}}}, {BRIDGE}->initialize({ACTIVITY})V",
                "return-void"]
    elif name == "getActivity":
        body = [f"invoke-static {{}}, {BRIDGE}->getActivity(){ACTIVITY}",
                "move-result-object v0", "return-object v0"]
    elif result == "V":
        arg = 'const-string v1, ""'
        if name not in PRIVATE_ARGUMENTS and STRING in args:
            arg = f"move-object v1, {register(STRING)}"
        body = [f'const-string v0, "{name}"', arg,
                f"invoke-static {{v0, v1}}, {BRIDGE}->call({STRING}{STRING})V", "return-void"]
    elif result in ("I", "Z"):
        body = ["const/4 v0, 0", "return v0"]
    elif result.startswith("L"):
        body = ['const-string v0, "モバコイン"' if result == STRING else "const/4 v0, 0",
                "return-object v0"]
    else:
        raise ValueError(header)
    return header + "\n    .locals 2\n    " + "\n    ".join(body) + "\n.end method"


def isolate_manifest(path):
    '''Drop Mobage's Android components, including FCM and billing wakeups, from binary XML.'''
    data = path.read_bytes()
    if data[:4] != b"\x03\x00\x08\x00":
        raise ValueError("expected binary AndroidManifest.xml")
    output = bytearray(data[:8])
    pos = 8
    skip = removed = 0
    while pos < len(data):
        kind, header, size = struct.unpack_from("<HHI", data, pos)
        if not 8 <= header <= size <= len(data) - pos:
            raise ValueError("invalid binary XML chunk")
        chunk = data[pos:pos + size]
        pos += size
        if kind == 1:  # 63000 uses a UTF-16 Android string pool.
            count, _, flags, start = struct.unpack_from("<4I", chunk, 8)
            if flags & 0x100:
                raise ValueError("expected UTF-16 manifest")
            strings = []
            for offset in struct.unpack_from(f"<{count}I", chunk, header):
                index = start + offset
                length = struct.unpack_from("<H", chunk, index)[0]
                strings.append(chunk[index+2:index+2+2*length].decode("utf-16le"))
        if skip:
            skip += (kind == 0x102) - (kind == 0x103)
            continue
        if kind == 0x102:
            _, tag, first, stride, count = struct.unpack_from("<IIHHH", chunk, header)
            if strings[tag] in ("activity", "receiver", "service", "provider"):
                for i in range(count):
                    attr = header + first + i * stride
                    key, _, _, _, typ, value = struct.unpack_from("<IIHBBI", chunk, attr + 4)
                    if (strings[key] == "name" and typ == 3
                            and strings[value].startswith(("com.mobage.", "jp.dena.mobage."))):
                        removed += 1
                        skip = 1
                        break
        if not skip:
            output.extend(chunk)
    if skip or removed != 7:
        raise ValueError("unexpected Mobage components in manifest")
    struct.pack_into("<I", output, 4, len(output))
    path.write_bytes(output)


def patch_copy(src):
    isolate_manifest(src / "AndroidManifest.xml")
    sdk = src / "smali/com/mobage/android"
    for proxy in (sdk / "UnityProxy.smali", sdk / "unity3d/UnityProxy.smali"):
        original = proxy.read_text("utf-8")
        updated, count = METHOD.subn(redirect, original)
        if not count or count != original.count(".method public static "):
            raise ValueError(f"unsupported UnityProxy in {proxy}")
        proxy.write_text(updated, encoding="utf-8")
        print(f"Redirected {count} methods in {proxy.relative_to(src)}", flush=True)

    activity = src / "smali/jp/mbga/a12010716/lite/KunitoriActivity.smali"
    text = activity.read_text("utf-8")
    # Keep Unity initialization, the test login callback and subsequent WebView setup.
    start = text.index("\n", text.index("->setActivity(Landroid/app/Activity;)V"))
    stop = text.index("    invoke-static {}, Lcom/mobage/android/unity3d/UnityProxy;->CheckLoginStatus()V", start)
    # The SDK block also defines the boolean used by WebView and ProgressBar.
    enabled = "    const/4 v1, 0x1"
    if text[start:stop].splitlines().count(enabled) != 1:
        raise ValueError("unexpected onCreate boolean initialization")
    end = text.index(".end method", stop)
    ui = text[stop:end]
    for setter in ("WebSettings;->setJavaScriptEnabled", "ProgressBar;->setIndeterminate"):
        if not re.search(r"invoke-virtual \{\w+, v1\}, Landroid/\w+/" + setter + r"\(Z\)V", ui):
            raise ValueError("unexpected onCreate register use: " + setter)
    text = text[:start] + "\n" + enabled + "\n" + text[stop:]
    if re.search(r"invoke-.*Lcom/mobage/(?!android/unity3d/UnityProxy;)", text):
        raise ValueError("unexpected SDK lifecycle call")
    activity.write_text(text, encoding="utf-8")


def run(*args):
    subprocess.run([str(arg) for arg in args], check=True)


def build(args, work):
    src = work / "src"
    shutil.copytree(args.source, src, ignore=lambda directory, _: ["build"] if Path(directory) == args.source else [])
    patch_copy(src)
    tools = args.sdk / "build-tools/36.0.0"
    android = args.sdk / "platforms/android-36/android.jar"
    classes = work / "classes"
    classes.mkdir()
    run("javac", "--release", 8, "-encoding", "UTF-8", "-classpath", android,
        "-d", classes, Path(__file__).with_name("MobageBridge.java"))
    run(tools / "d8.bat", "--min-api", 21, "--lib", android, "--output", work,
        *sorted(classes.rglob("*.class")))
    apk = work / "base.apk"
    run("java", "-jar", args.apktool, "b", src, "-o", apk)
    with zipfile.ZipFile(apk, "a") as archive:
        if "classes2.dex" in archive.namelist():
            raise ValueError("expected single-dex input")
        archive.write(work / "classes.dex", "classes2.dex")
    aligned = work / "aligned.apk"
    run(tools / "zipalign.exe", "-P", 16, 4, apk, aligned)
    run(tools / "zipalign.exe", "-c", "-P", 16, 4, aligned)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as output, aligned.open("rb") as input_file:
        shutil.copyfileobj(input_file, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, default=Path("D:/Android/Sdk"))
    parser.add_argument("--apktool", type=Path,
                        default=Path.home() / "AppData/Local/apk-editor-studio/apktool/apktool_2.11.1.jar")
    args = parser.parse_args()
    args.source = args.source.resolve(strict=True)
    if args.output.exists() or args.output.resolve().is_relative_to(args.source):
        parser.error("choose a new output file outside the source tree")
    with tempfile.TemporaryDirectory() as temp:
        build(args, Path(temp))
    print(f"Unsigned test APK: {args.output}")


if __name__ == "__main__":
    main()
