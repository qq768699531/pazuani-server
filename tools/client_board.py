"""Read a 720x1280 6.3.0 screenshot. Suggest one move, never touch a device."""

import argparse
from math import dist

from PIL import Image, ImageStat


# Compare two stable frames before acting. A suggested move cannot predict falling pieces.
X = (68, 185, 302, 418, 535, 652)
Y = (644, 762, 879, 995, 1112)
COLORS = dict(R=(209, 70, 47), B=(98, 150, 193), G=(52, 161, 64),
              Y=(207, 200, 83), P=(150, 60, 190), H=(214, 88, 182))


def read(image):
    if image.size != (720, 1280):
        return None
    rows = []
    for y in Y:
        row = ""
        for x in X:
            tile = image.crop((x-26, y-26, x+26, y+26)).convert("RGB")
            rgb = ImageStat.Stat(tile).mean
            error, color = min((dist(rgb, ref), key) for key, ref in COLORS.items())
            if error > 24:
                return None
            row += color
        rows.append(row)
    return tuple(rows)


def moves(rows):
    for vertical in (False, True):
        lines = list(zip(*rows)) if vertical else list(rows)
        for i, line in enumerate(lines):
            n = len(line)
            for shift in range(1, n):
                changed = lines.copy()
                changed[i] = line[-shift:] + line[:-shift]
                start, end = (0, shift) if shift <= n//2 else (n-shift, 0)
                if vertical:
                    yield tuple(map("".join, zip(*changed))), (i, start, i, end)
                else:
                    yield tuple(changed), (start, i, end, i)


def score(rows, target):
    lines = (*rows, *map("".join, zip(*rows)))
    return sum(100 if color == target else 1 for line in lines
               for color in COLORS if color * 4 in line)


def plan(rows, target):
    # A clear changes the board. Only look ahead through non-clearing moves.
    candidates = []
    for changed, move in moves(rows):
        value = score(changed, target)
        if not value and changed != rows:
            value = max(score(nxt, target) for nxt, _ in moves(changed)) * 0.8
        candidates.append((value, move))
    value, move = max(candidates, key=lambda item: item[0])
    if not value:
        # No clear in two moves. Only then search one layer deeper.
        seen = set()
        for first, start in moves(rows):
            for second, _ in moves(first):
                if second in seen:
                    continue
                seen.add(second)
                best = max(score(end, target) for end, _ in moves(second))
                if best * 0.64 > value:
                    value, move = best * 0.64, start
                if best >= 100:
                    return move, value
    return move, value


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png")
    parser.add_argument("--target", choices=COLORS, required=True)
    args = parser.parse_args()
    with Image.open(args.png) as image:
        rows = read(image)
    if not rows:
        raise SystemExit("Unrecognized screen. Check the original frame.")
    print("/".join(rows))
    (a, b, c, d), value = plan(rows, args.target)
    if value:
        print("input swipe", X[a], Y[b], X[c], Y[d], 320)
