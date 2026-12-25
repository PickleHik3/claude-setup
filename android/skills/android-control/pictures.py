#!/usr/bin/env python3
"""Pictures for `ad`: a contact sheet, and what differs between two runs of the same pictures.

  pictures.py sheet OUT.png PICTURE|FOLDER...
  pictures.py pair OLD NEW            two folders with pictures of the same names"""
import glob
import os
import sys

from PIL import Image, ImageChops, ImageDraw

WIDE, TALL = 1900, 2400         # px of a page: a reader shrinks a bigger one until nothing shows
GREY = "#808080"


def shrunk(im, wide, tall):
    k = min(wide / im.width, tall / im.height, 1)
    return im.convert("RGB").resize((round(im.width * k), round(im.height * k)))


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
    for old in glob.glob(glob.escape(target[:-4]) + "-[2-9].png"):
        os.remove(old)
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
    if not files:
        sys.exit("ad: sheet: no pictures there")
    save([named([shrunk(Image.open(f), 620, 480)], os.path.basename(f)[:-4]) for f in files], target)


def differs(a, b):
    """The share of the screen that differs, in percent, and the box around it in the picture's own pixels."""
    if a.size != b.size:
        return 100.0, (0, 0, *b.size)
    w, h = a.size
    a, b = [i.convert("RGB").resize((w // 4, h // 4), Image.BOX) for i in (a, b)]
    r, g, bl = ImageChops.difference(a, b).split()
    m = ImageChops.lighter(ImageChops.lighter(r, g), bl).point(lambda v: 255 if v > 16 else 0)
    box = m.getbbox()
    return 100 * m.histogram()[255] / (m.width * m.height), box and tuple(4 * v for v in box)


def pair(old, new):
    """A figure and where, not a verdict: a clock, the weather and a battery level differ by themselves."""
    names = lambda d: {os.path.basename(f) for f in glob.glob(glob.escape(d) + "/*.png")
                       if not os.path.basename(f).startswith(("pair", "sheet"))}
    a, b = names(old), names(new)
    for n in sorted(a ^ b):
        print(f"only in {'old' if n in a else 'new'}: {n[:-4]}")
    if not a & b:
        sys.exit("ad: pair: no picture is in both folders")
    same, bar, cells = 0, [], []
    for n in sorted(a & b):
        x, y = Image.open(f"{old}/{n}"), Image.open(f"{new}/{n}")
        share, box = differs(x, y)
        if not box:
            same += 1
            continue
        # The status bar's height: its clock and battery change between any two runs. Said, not hidden.
        if box[3] <= 0.06 * max(y.size):
            bar.append(n[:-4])
            continue
        print(f"{share:6.2f}%  {n[:-4]}  {box[0]},{box[1]} to {box[2]},{box[3]}")
        y = y.convert("RGB")
        ImageDraw.Draw(y).rectangle(box, outline="red", width=5)
        cells.append(named([shrunk(x, 900, 760), shrunk(y, 900, 760)], f"{n[:-4]}   old | new, the difference in the red box"))
    print(f"{same} of {len(a & b)} pictures are the same" + (f"; only the status bar's strip differs in: {' '.join(bar)}" if bar else ""))
    for f in glob.glob(glob.escape(new) + "/pair*.png"):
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
