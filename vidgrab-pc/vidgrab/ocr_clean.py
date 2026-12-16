"""Getting a page picture ready for text recognition: even out shadows and uneven light, straighten a tilted scan,
flip white-on-black pages, calm speckle, and make small pictures big enough. The picture that is shown (and kept in the
PDF) is never changed - only the copy that goes to the recogniser."""
import numpy as np
from PIL import Image, ImageFilter, ImageOps

MODES = ("none", "auto", "strong")
TARGET_LONG_SIDE = 3300            # about 300 dpi on a letter/A4 page


def _otsu(arr):
    hist = np.bincount(arr.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    if not total:
        return 128
    sum_all = (np.arange(256) * hist).sum()
    wb = sb = 0.0
    best, thr = -1.0, 128
    for t in range(256):
        wb += hist[t]
        if wb == 0:
            continue
        wf = total - wb
        if wf == 0:
            break
        sb += t * hist[t]
        mb, mf = sb / wb, (sum_all - sb) / wf
        between = wb * wf * (mb - mf) ** 2
        if between > best:
            best, thr = between, t
    return thr


def flatten_light(gray):
    """Divide by a blurred copy of the page, which removes shadows, gradients and tinted paper."""
    w, h = gray.size
    k = max(1, max(w, h) // 600)
    small = gray.resize((max(1, w // k), max(1, h // k)), Image.BILINEAR)
    # the blur must be wider than the letters so the text does not leak into the background estimate
    bg = small.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(max(6, small.size[0] // 40)))
    bg = bg.resize((w, h), Image.BILINEAR)
    a = np.asarray(gray, dtype=np.float32)
    b = np.maximum(np.asarray(bg, dtype=np.float32), 1.0)
    out = np.clip(a / b * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "L")


def estimate_skew(gray, limit=10.0):
    """Tilt of the text lines in degrees (positive = text runs uphill, so rotate by this much to straighten); 0.0 when
    the page has too little text to tell."""
    w, h = gray.size
    k = max(w, h) / 900.0
    small = gray.resize((max(1, int(w / k)), max(1, int(h / k)))) if k > 1 else gray
    arr = np.asarray(small)
    ink = arr < _otsu(arr) * 0.9
    if ink.mean() < 0.004:
        return 0.0
    base = Image.fromarray((ink * 255).astype(np.uint8), "L")

    def score(angle):
        rot = np.asarray(base.rotate(angle, resample=Image.NEAREST, expand=False, fillcolor=0)) > 0
        rows = rot.sum(axis=1).astype(np.float64)
        return float(np.sum(np.diff(rows) ** 2))

    coarse = [(score(a), a) for a in np.arange(-limit, limit + 0.01, 0.5)]
    best_a = max(coarse)[1]
    fine = [(score(a), a) for a in np.arange(best_a - 0.5, best_a + 0.51, 0.1)]
    s0 = score(0.0)
    sb, ab = max(fine)
    if abs(ab) < 0.2 or sb < s0 * 1.03:
        return 0.0
    return round(float(ab), 1)


def rotate_keep(img, angle, fill=255):
    return img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=fill)


class Transform:
    """Where a point of the prepared picture lies on the original one (the picture was enlarged and/or turned)."""

    def __init__(self, scale=1.0, angle=0.0, pre_size=None, post_size=None):
        self.scale, self.angle = scale, angle
        self.pre_size, self.post_size = pre_size, post_size          # size before / after the turn

    def back(self, x, y):
        if self.angle and self.pre_size and self.post_size:
            th = np.radians(self.angle)
            dx, dy = x - self.post_size[0] / 2.0, y - self.post_size[1] / 2.0
            # inverse of: x' = cos*dx + sin*dy ; y' = -sin*dx + cos*dy  (image rows run downwards)
            ox = np.cos(th) * dx - np.sin(th) * dy
            oy = np.sin(th) * dx + np.cos(th) * dy
            x, y = ox + self.pre_size[0] / 2.0, oy + self.pre_size[1] / 2.0
        return x / self.scale, y / self.scale

    def box_back(self, x0, y0, x1, y1):
        pts = [self.back(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)


def prepare(img, mode="auto", scale_to=TARGET_LONG_SIDE):
    """-> (picture for the recogniser, what was done, Transform back to `img`). `img` is a PIL image of any mode."""
    did = []
    tf = Transform()
    if mode == "none":
        return img.convert("L"), did, tf
    gray = ImageOps.grayscale(img.convert("RGB")) if img.mode not in ("L", "1") else img.convert("L")
    long_side = max(gray.size)
    if long_side < scale_to * 0.75:                      # small picture: enlarge so letters are big enough
        f = scale_to / long_side
        size = (max(1, int(gray.width * f)), max(1, int(gray.height * f)))
        tf.scale = size[0] / gray.width
        gray = gray.resize(size, Image.LANCZOS)
        did.append("enlarged")
    flat = flatten_light(gray)
    did.append("even light")
    arr = np.asarray(flat)
    if arr.mean() < 100:                                 # light text on a dark page
        flat = ImageOps.invert(flat)
        did.append("inverted")
    flat = ImageOps.autocontrast(flat, cutoff=1)
    angle = estimate_skew(flat)
    if angle:
        tf.angle, tf.pre_size = angle, flat.size
        flat = rotate_keep(flat, angle)
        tf.post_size = flat.size
        did.append(f"straightened {angle:+.1f}°")
    if mode == "strong":
        flat = flat.filter(ImageFilter.MedianFilter(3))
        flat = flat.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=3))
        thr = _otsu(np.asarray(flat))
        flat = flat.point(lambda v, t=thr: 255 if v > t * 0.92 else 0, "L")
        did.append("cleaned and sharpened")
    return flat, did, tf
