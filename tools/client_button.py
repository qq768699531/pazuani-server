"""Compare a known button and its surroundings. Never issue device input."""

import argparse

from PIL import Image, ImageChops, ImageStat


# A matching button alone cannot distinguish pages or rule out an overlay.
def matches(current, reference, x, y):
    if current.size != (720, 1280) or current.size != reference.size:
        return False
    for dx, dy, limit in ((54, 22, 9), (90, 56, 14)):
        if not (dx <= x <= current.width - dx and dy <= y <= current.height - dy):
            return False
        box = (x-dx, y-dy, x+dx, y+dy)
        actual = current.crop(box).convert("RGB")
        expected = reference.crop(box).convert("RGB")
        if max(ImageStat.Stat(expected).stddev) < 15:
            return False
        diff = ImageChops.difference(actual, expected)
        if max(ImageStat.Stat(diff).mean) >= limit:
            return False
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current")
    parser.add_argument("reference")
    parser.add_argument("x", type=int)
    parser.add_argument("y", type=int)
    args = parser.parse_args()
    with Image.open(args.current) as current, Image.open(args.reference) as reference:
        same = matches(current, reference, args.x, args.y)
    print("MATCH" if same else "CHECK SCREEN")
    raise SystemExit(0 if same else 1)
