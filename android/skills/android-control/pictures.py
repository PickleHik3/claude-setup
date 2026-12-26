#!/usr/bin/env python3
"""Pictures for `ad`: a contact sheet, and what differs between two runs of the same pictures.

  pictures.py sheet OUT.png PICTURE|FOLDER...
  pictures.py pair OLD NEW            two folders with pictures of the same names"""
import glob
import os
import re
import sys

from PIL import Image, ImageChops, ImageDraw

WIDE, TALL = 1900, 2400         # px of a page: a reader shrinks a bigger one until nothing shows
GREY = "#808080"


def shrunk(im, wide, tall):
    k = min(wide / im.width, tall / im.height, 1)
    return im.convert("RGB").resize((round(im.width * k), round(im.height * k)))


def here(name):
    """Not the token `ad there` sends for a picture of an earlier run (carry.py)."""
    with open(name, "rb") as f:
        return not f.read(9) == b"ad-there:"


def named(ims, name):
    """Pictures of one height in a row, under their name."""
    out = Image.new("RGB", (sum(i.width + 6 for i in ims) - 6, ims[0].height + 18), "white")
    x = 0
    for i in ims:
        out.paste(i, (x, 18))
        x += i.width + 6
    ImageDraw.Draw(out).text((2, 3), name, fill="black")
    return out


def save(cells, target):
    """In rows, as one picture, or as NAME.png, NAME-2.png ... when it would be too tall to read."""
    pages, x, y, row = [[]], 0, 0, 0
    for c in cells:
        if x and x + c.width > WIDE:
            x, y, row = 0, y + row + 14, 0
        if y and y + c.height > TALL:
            pages.append([])
            x = y = row = 0
        pages[-1].append((c, x, y))
        x, row = x + c.width + 14, max(row, c.height)
    for n, page in enumerate(pages, 1):
        out = Image.new("RGB", (max(x + c.width for c, x, _ in page), max(y + c.height for c, _, y in page)), GREY)
        for c, x, y in page:
            out.paste(c, (x, y))
        name = target if n == 1 else f"{target[:-4]}-{n}.png"
        out.save(name)
        print(name)


def sheet(target, names):
    files = [f for n in names for f in (sorted(glob.glob(glob.escape(n) + "/*.png")) if os.path.isdir(n) else [n])]
    files = [f for f in files if os.path.abspath(f) != os.path.abspath(target)]
    files = [f for f in files if here(f)]
    if not files:
        sys.exit("ad: sheet: no pictures there")
    save([named([shrunk(Image.open(f), 620, 480)], os.path.basename(f)[:-4]) for f in files], target)


STEP, CELL, FAINT = 4, 40, 4    # px of the picture: one step of the comparison, and what counts as near; levels of 255
OWN = re.compile(r"(pair|sheet)(-\d+)?\.png")        # what this file writes


def bar_of(w, h):
    """The status bar's strip. Around the camera it is 136 px of 2400; on its side 63 to 74, and the app's own bar starts right below."""
    return 0, 0, w, round((0.06 if h > w else 0.03) * max(w, h))


def differs(a, b):
    """The share of the screen that differs, in percent; a box around each place, the largest first; and whether
    the status bar's strip differs, which is left out of both: its clock and battery change by themselves."""
    if a.size != b.size:
        return 100.0, [(0, 0, *b.size)], False
    w, h = a.size
    a, b = [i.convert("RGB").resize((w // STEP, h // STEP), Image.BOX) for i in (a, b)]
    r, g, bl = ImageChops.difference(a, b).split()
    m = ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v > FAINT else 0)
    strip = bar_of(*m.size)
    bar = m.crop(strip).getbbox() is not None
    m.paste(0, strip)
    n = CELL // STEP
    left = {(x, y) for y in range(-(-m.height // n)) for x in range(-(-m.width // n))
            if m.crop((x * n, y * n, x * n + n, y * n + n)).getbbox()}
    boxes = []
    while left:
        todo, place = [left.pop()], []
        while todo:
            x, y = todo.pop()
            place.append((x, y))
            near = {(x + i, y + k) for i in (-1, 0, 1) for k in (-1, 0, 1)} & left
            left -= near
            todo += near
        x, y = min(p[0] for p in place) * n, min(p[1] for p in place) * n
        box = m.crop((x, y, (max(p[0] for p in place) + 1) * n, (max(p[1] for p in place) + 1) * n)).getbbox()
        boxes.append(tuple(STEP * v for v in (x + box[0], y + box[1], x + box[2], y + box[3])))
    boxes.sort(key=lambda b: (b[0] - b[2]) * (b[3] - b[1]))
    return 100 * m.histogram()[255] / (m.width * m.height), boxes, bar


def pair(old, new):
    """A figure and where, not a verdict: a clock, the weather and a battery level differ by themselves."""
    names = lambda d: {os.path.basename(f) for f in glob.glob(glob.escape(d) + "/*.png")
                       if not OWN.fullmatch(os.path.basename(f)) and here(f)}
    a, b = names(old), names(new)
    for n in sorted(a ^ b):
        print(f"only in {'old' if n in a else 'new'}: {n[:-4]}")
    if not a & b:
        sys.exit("ad: pair: no picture is in both folders")
    same, bar, faint, cells = 0, [], [], []
    for n in sorted(a & b):
        x, y = Image.open(f"{old}/{n}"), Image.open(f"{new}/{n}")
        share, boxes, strip = differs(x, y)
        if not boxes:       # to the last level and pixel: a clock that moved on does not hide a faint change
            d = ImageChops.difference(x.convert("RGB"), y.convert("RGB"))
            if not d.getbbox():
                same += 1
                continue
            d.paste(0, bar_of(*d.size))
            (faint if d.getbbox() else bar).append(n[:-4])
            continue
        more = (f"; {len(boxes) - 5} smaller places" if len(boxes) > 5 else "") + "; and the status bar" * strip
        print(f"{share:6.2f}%  {n[:-4]}  " + "; ".join("%d,%d to %d,%d" % b for b in boxes[:5]) + more)
        y = y.convert("RGB")
        for x0, y0, x1, y1 in boxes:    # around the place, not over its edge
            ImageDraw.Draw(y).rectangle((x0 - 8, y0 - 8, x1 + 8, y1 + 8), outline="red", width=5)
        cells.append(named([shrunk(x, 900, 760), shrunk(y, 900, 760)], f"{n[:-4]}   old | new, what differs in red"))
    print(f"{same} of {len(a & b)} pictures are the same" + (f"; only the status bar's strip differs in: {' '.join(bar)}" if bar else "")
          + (f"; too faint or small to box, look yourself: {' '.join(faint)}" if faint else ""))
    for f in glob.glob(glob.escape(new) + "/pair*.png"):
        if OWN.fullmatch(os.path.basename(f)):
            os.remove(f)
    if cells:
        save(cells, new + "/pair.png")


if __name__ == "__main__":
    if sys.argv[1:2] == ["sheet"] and len(sys.argv) > 3:
        sheet(sys.argv[2], sys.argv[3:])
    elif sys.argv[1:2] == ["pair"] and len(sys.argv) == 4:
        pair(*sys.argv[2:])
    else:
        sys.exit(__doc__)
