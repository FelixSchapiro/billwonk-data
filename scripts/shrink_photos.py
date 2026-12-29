"""Shrinks Virginia legislator photos to the size the site shows them, sharp on high-resolution screens.

The largest display is 140 x 175 CSS pixels; photos are kept at up to 480 x 600, over three times that.
Each original is kept first in originals/photos/ in the data branch (not served), so nothing is lost.
Usage: python3 scripts/shrink_photos.py [public/data/photos]
"""
import io, os, shutil, sys
from PIL import Image, ImageOps

ROOT = os.path.join(os.path.dirname(__file__), "..", "public", "data")
MAX = (480, 600)
LIMIT = 150 * 1024  # files above this, or larger than MAX, get shrunk


def shrink(path, keep_dir):
    size = os.path.getsize(path)
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if size <= LIMIT and im.width <= MAX[0] and im.height <= MAX[1]:
            return None
        im = im.convert("RGB")
        im.thumbnail(MAX, Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=86, optimize=True, progressive=True, subsampling="4:4:4")
    data = buf.getvalue()
    if len(data) >= size:
        return None
    os.makedirs(keep_dir, exist_ok=True)
    keep = os.path.join(keep_dir, os.path.basename(path))
    if not os.path.exists(keep):
        shutil.copy2(path, keep)
    with open(path, "wb") as f:
        f.write(data)
    return size, len(data)


def main(argv):
    folder = argv[0] if argv else os.path.join(ROOT, "photos")
    keep_dir = os.path.join(ROOT, "..", "..", "originals", "photos")
    before = after = n = 0
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        try:
            r = shrink(os.path.join(folder, name), keep_dir)
        except Exception as e:
            print(f"photos: skipped {name}: {type(e).__name__}", flush=True)
            continue
        if r:
            n += 1; before += r[0]; after += r[1]
    print(f"photos: shrank {n} photos from {before / 1048576:.1f} MB to {after / 1048576:.1f} MB")


if __name__ == "__main__":
    main(sys.argv[1:])
