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


def noise_level(gray):
    """Rough size of the speckle: spread of the difference between the picture and a lightly smoothed copy."""
    small = gray if max(gray.size) <= 1200 else gray.resize((gray.width * 1200 // max(gray.size), gray.height * 1200 // max(gray.size)))
    a = np.asarray(small, dtype=np.float32)
    b = np.asarray(small.filter(ImageFilter.MedianFilter(3)), dtype=np.float32)
    return float(np.median(np.abs(a - b)) * 1.4826)


def denoise(gray, level):
    """Smooth speckle but keep letter strokes: non-local means when OpenCV is there, otherwise a median + a touch of blur."""
    try:
        import cv2
        h = float(min(30, max(8, level * 2.2)))
        return Image.fromarray(cv2.fastNlMeansDenoising(np.asarray(gray), None, h, 7, 21))
    except ImportError:
        return gray.filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.GaussianBlur(0.7))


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


def find_page_quad(img):
    """The four corners (top-left, top-right, bottom-right, bottom-left) of a page photographed on a table or in a hand,
    or None when the picture is already just the page (a scan) or no clear page outline is found. Needs OpenCV."""
    try:
        import cv2
    except ImportError:
        return None
    gray = np.asarray(img.convert("L"))
    h, w = gray.shape
    k = 800.0 / max(h, w) if max(h, w) > 800 else 1.0
    small = cv2.resize(gray, (max(1, int(w * k)), max(1, int(h * k)))) if k != 1.0 else gray
    blur = cv2.GaussianBlur(small, (7, 7), 0)
    _t, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    th = cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    cnts, _h = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea)
    frac = cv2.contourArea(c) / float(small.shape[0] * small.shape[1])
    if frac < 0.25 or frac > 0.97:
        return None
    approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
    if len(approx) != 4 or not cv2.isContourConvex(approx):
        return None
    pts = approx.reshape(4, 2).astype(np.float32) / k
    s_ = pts.sum(axis=1)
    d_ = np.diff(pts, axis=1).ravel()
    quad = np.array([pts[np.argmin(s_)], pts[np.argmin(d_)], pts[np.argmax(s_)], pts[np.argmax(d_)]], dtype=np.float32)
    corners = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
    if np.abs(quad - corners).max() < 0.03 * max(w, h):          # the picture already is the page
        return None
    return quad


def warp_page(img, quad):
    """-> (the page straightened to a rectangle, 3x3 matrix taking its points back to the original picture)."""
    import cv2
    tl, tr, br, bl = quad
    W = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    H = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    if W < 50 or H < 50:
        return None
    dst = np.array([[0, 0], [W, 0], [W, H], [0, H]], dtype=np.float32)
    m = cv2.getPerspectiveTransform(quad, dst)
    out = cv2.warpPerspective(np.asarray(img.convert("RGB")), m, (W, H), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))
    return Image.fromarray(out), np.linalg.inv(m)


class Transform:
    """Where a point of the prepared picture lies on the original one (the picture was enlarged and/or turned)."""

    def __init__(self, scale=1.0, angle=0.0, pre_size=None, post_size=None, persp_inv=None):
        self.scale, self.angle = scale, angle
        self.persp_inv = persp_inv                                   # page rectangle -> photo, when the page was cropped
        self.warped = None                                           # the straightened page picture (colour), when cropped
        self.pre_size, self.post_size = pre_size, post_size          # size before / after the turn

    def back(self, x, y, to_photo=True):
        if self.angle and self.pre_size and self.post_size:
            th = np.radians(self.angle)
            dx, dy = x - self.post_size[0] / 2.0, y - self.post_size[1] / 2.0
            # inverse of: x' = cos*dx + sin*dy ; y' = -sin*dx + cos*dy  (image rows run downwards)
            ox = np.cos(th) * dx - np.sin(th) * dy
            oy = np.sin(th) * dx + np.cos(th) * dy
            x, y = ox + self.pre_size[0] / 2.0, oy + self.pre_size[1] / 2.0
        x, y = x / self.scale, y / self.scale
        if self.persp_inv is not None and to_photo:
            v = self.persp_inv @ np.array([x, y, 1.0])
            x, y = v[0] / v[2], v[1] / v[2]
        return x, y

    def box_back(self, x0, y0, x1, y1, to_photo=True):
        pts = [self.back(x, y, to_photo) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)


def prepare(img, mode="auto", scale_to=TARGET_LONG_SIDE, crop=True):
    """-> (picture for the recogniser, what was done, Transform back to `img`). `img` is a PIL image of any mode."""
    did = []
    tf = Transform()
    if mode == "none":
        return img.convert("L"), did, tf
    if crop:
        quad = find_page_quad(img)
        warped = warp_page(img, quad) if quad is not None else None
        if warped:
            img, tf.persp_inv = warped[0], warped[1]
            tf.warped = warped[0]
            did.append("cropped to the page")
    gray = ImageOps.grayscale(img.convert("RGB")) if img.mode not in ("L", "1") else img.convert("L")
    long_side = max(gray.size)
    if long_side < scale_to * 0.75:                      # small picture: enlarge so letters are big enough
        f = scale_to / long_side
        size = (max(1, int(gray.width * f)), max(1, int(gray.height * f)))
        tf.scale = size[0] / gray.width
        gray = gray.resize(size, Image.LANCZOS)
        did.append("enlarged")
    sigma = noise_level(gray)
    if sigma > 4.0:                                      # speckled: smooth it first, or evening the light would magnify it
        gray = denoise(gray, sigma)
        did.append("speckle removed")
    flat = flatten_light(gray)
    did.append("even light")
    arr = np.asarray(flat)
    if arr.mean() < 100:                                 # light text on a dark page
        flat = ImageOps.invert(flat)
        did.append("inverted")
    flat = ImageOps.autocontrast(flat, cutoff=0.02)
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
