"""v63000 Event XML. New track defaults are test compatibility choices."""
import re
import xml.etree.ElementTree as ET

TRACKS = {
    "0": ("0", "1", "2", "3", "9", "6", "12", "13"),
    "1": ("0", "1", "2", "3", "18", "19"),
    "2": ("0", "1", "2", "3", "10", "4", "15", "17"),
    "4": ("11",), "5": (), "6": ("8",), "9": ("0", "1", "2"), "11": ("16",),
}
WINDOW = ("10", "4", "15", "17")
EXTRA = {"9": ("SpriteID", "PositionType", "CharaID", "Time", "WaitTime", "Param1"),
         "5": ("Volume",)}
DECIMAL = r"-?[0-9]{1,7}(?:\.[0-9]{1,9})?"
INTEGER = r"-?[0-9]{1,9}"


def read_layers(root):
    result = []
    for element in root.findall("Element"):
        kind = element.get("Type")
        keys = [dict(track=t.get("Type"), frame=int(k.get("Frame")), value=k.findtext("Value"))
                for t in element.findall("KeyFrame") if t.get("Type") not in WINDOW for k in t.findall("Key")]
        result.append(dict(kind=kind, start=int(element.findtext("StartFrame")),
                           end=int(element.findtext("EndFrame")), text=element.findtext("Text"),
                           expanded=element.findtext("Expand") == "true",
                           params={tag: element.findtext(tag) for tag in fields(kind)}, keys=keys))
    return result


def fields(kind):
    return (() if kind in ("6", "11") else ("ID",)) + EXTRA.get(kind, ())


def check(condition, message="剧情轨道格式无效"):
    if not condition:
        raise ValueError(message)


def frame(value):
    check(type(value) is int and 0 <= value <= 100000, "帧号应为 0 到 100000 的整数")
    return value


def string(value, size=200):
    check(isinstance(value, str) and len(value) <= size and not re.search(
        r"[\x00-\x09\x0b-\x1f\x85\u2028\u2029\ud800-\udfff\ufffe\uffff]", value), "剧情文字过长或含非法字符")
    return value


def validate_value(track, value):
    string(value)
    if track == "19":
        return
    if track in ("0", "1", "11", "3"):
        count = {"11": 3, "3": 4}.get(track, 2)
        pattern = r"\(" + r", *".join([DECIMAL] * count) + r"\)"
    else:
        pattern = DECIMAL if track in ("2", "9", "Time", "WaitTime", "Param1", "Volume") else INTEGER
    check(re.fullmatch(pattern, value), f"参数 {track} 格式错误，请检查数值或向量")
    if track in ("9", "Volume"):
        check(0 <= float(value) <= 1, "透明度和音量应在 0 到 1 之间")
    if track in ("ID", "18", "Time", "WaitTime"):
        check(float(value) >= 0, "资源编号或时长不能为负数")


def write_layer(root, layer, total, original):
    check(isinstance(layer, dict) and set(layer) == {"kind", "start", "end", "text", "expanded", "params", "keys"})
    kind = layer["kind"]
    check(isinstance(kind, str) and kind in TRACKS and type(layer["expanded"]) is bool)
    start, end = frame(layer["start"]), frame(layer["end"])
    check(start <= end and (end <= total or (start, end) in original["ranges"]), "轨道起止帧超出范围")
    params = layer["params"]
    check(isinstance(params, dict) and set(params) == set(fields(kind)))
    element = ET.SubElement(root, "Element", Type=kind)
    for tag, value in [("Text", string(layer["text"])), ("Group", "0"), ("Expand", str(layer["expanded"]).lower()),
                       ("StartFrame", str(start)), ("EndFrame", str(end))]:
        ET.SubElement(element, tag).text = value
    for tag in fields(kind):
        validate_value(tag, params[tag])
        ET.SubElement(element, tag).text = params[tag]
    tracks = {t: ET.SubElement(element, "KeyFrame", Type=t) for t in TRACKS[kind]}
    check(isinstance(layer["keys"], list))
    seen = set()
    for key in layer["keys"]:
        check(isinstance(key, dict) and set(key) == {"track", "frame", "value"})
        t, f, value = key["track"], frame(key["frame"]), key["value"]
        check(isinstance(t, str) and t in tracks and t not in WINDOW)
        validate_value(t, value)
        check((t, f) not in seen, f"第 {f} 帧存在重复的关键帧")
        seen.add((t, f))
        check(start <= f <= end or (t, f, value) in original["keys"], f"第 {f} 帧不在轨道范围内")
        add_key(tracks[t], f, value)
    for track in tracks.values():
        track[:] = sorted(track, key=lambda k: int(k.get("Frame")))
    return element


def add_key(track, f, value):
    ET.SubElement(ET.SubElement(track, "Key", Frame=str(f)), "Value").text = str(value)


def compile_script(xml, script):
    check(isinstance(script, dict) and set(script) == {"frames", "layers", "lines"})
    root = ET.fromstring(xml)
    total = frame(script["frames"])
    check(total > 0 and isinstance(script["layers"], list) and len(script["layers"]) <= 512)
    previous = int(root.findtext("TotalFrame"))
    root.find("TotalFrame").text = str(total)
    # Keep authored exceptions (e.g. off-range alpha keys) editable without clamping them.
    old = read_layers(root)
    for element in root.findall("Element"):
        root.remove(element)
    exceptions = {kind: dict(ranges=set(), keys=set()) for kind in TRACKS}
    delta = max(total - previous, 0)
    for item in old:
        start, end = item["start"], item["end"]
        allowed = exceptions[item["kind"]]
        if end > previous:
            allowed["ranges"].update(((start, end), (start, end + delta), (start + delta, end + delta)))
        for key in item["keys"]:
            if not start <= key["frame"] <= end:
                for shift in (0, delta):
                    allowed["keys"].add((key["track"], key["frame"] + shift, key["value"]))
    windows = []
    for layer in script["layers"]:
        check(isinstance(layer, dict) and isinstance(layer.get("kind"), str) and layer["kind"] in TRACKS)
        element = write_layer(root, layer, total, exceptions[layer["kind"]])
        if layer["kind"] == "2":
            windows.append(element)
    check(len(windows) == 1, "必须保留一个对白窗口")
    window, = windows
    tracks = {t.get("Type"): t for t in window.findall("KeyFrame")}
    lines = script["lines"]
    check(isinstance(lines, list) and len(lines) <= 2000)
    texts = {}
    for line in lines:
        check(isinstance(line, dict) and set(line) == {"frame", "speaker", "label", "style", "text"})
        f = frame(line["frame"])
        check(f < total and f not in texts, f"第 {f} 帧对白重复或超出总帧数")
        text = string(line["text"], 2000)
        check(text.strip() and not text.endswith("\n") and "\\n" not in text, "台词不能为空，请使用实际换行并去掉末尾换行")
        check(type(line["speaker"]) is int and -1 <= line["speaker"] <= 999999999, "说话人编号无效")
        check(line["style"] is None or type(line["style"]) is int and -1 <= line["style"] <= 5)
        if line["label"] is not None:
            string(line["label"])
        texts[f] = line
    output = []
    for f, line in sorted(texts.items()):
        for t, value in zip(WINDOW, (line["speaker"], len(output), line["style"], line["label"])):
            if value is not None:
                add_key(tracks[t], f, value)
        output.append(line["text"].replace("\n", "\\n"))
    if texts:
        window.find("StartFrame").text = str(min(int(window.findtext("StartFrame")), min(texts)))
        window.find("EndFrame").text = str(max(int(window.findtext("EndFrame")), max(texts)))
    ET.indent(root, space="\t")
    return dict(xml=ET.tostring(root, encoding="unicode", short_empty_elements=False),
                txt="".join(t + "\r\n" for t in output))
