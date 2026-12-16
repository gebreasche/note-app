import numpy as np
from PIL import Image, ImageDraw, ImageFont

from vidgrab import ocr_clean as oc

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def page(w=1200, h=1600, lines=22):
    im = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype(FONT, 34)
    except OSError:
        f = ImageFont.load_default()
    for i in range(lines):
        d.text((100, 100 + i * 60), "The quick brown fox jumps over the lazy dog again and again", font=f, fill=0)
    return im


def test_skew_is_found_and_undone():
    base = page()
    for tilt in (-4.0, 2.5, 6.0):
        skewed = base.rotate(tilt, resample=Image.BICUBIC, fillcolor=255)
        ang = oc.estimate_skew(skewed)
        assert abs(ang - (-tilt)) <= 0.4, (tilt, ang)


def test_straight_page_is_left_alone():
    assert oc.estimate_skew(page()) == 0.0
    assert oc.estimate_skew(Image.new("L", (800, 800), 255)) == 0.0


def test_shadow_is_flattened_and_inverted_pages_flip():
    im = page()
    arr = np.asarray(im, dtype=np.float32)
    shade = np.linspace(0.35, 1.0, im.width)[None, :]
    shaded = Image.fromarray((arr * shade).astype(np.uint8))
    flat = oc.flatten_light(shaded)
    bg = np.asarray(flat)[:200, 900:1100].mean(), np.asarray(flat)[:200, 20:60].mean()
    assert abs(bg[0] - bg[1]) < 25 and min(bg) > 200
    dark = Image.eval(page(), lambda v: 255 - v)
    out, did, _ = oc.prepare(dark, "auto")
    assert "inverted" in did and np.asarray(out).mean() > 200


def test_small_pictures_are_enlarged_and_boxes_map_back():
    small = page(600, 800, 10)
    out, did, tf = oc.prepare(small, "auto")
    assert "enlarged" in did and max(out.size) >= 2400
    x0, y0, x1, y1 = tf.box_back(0, 0, out.width, out.height)
    assert abs(x1 - 600) < 3 and abs(y1 - 800) < 3


def test_turned_boxes_map_back_to_the_original():
    base = page(1200, 1600, 20)
    skewed = base.rotate(5.0, resample=Image.BICUBIC, fillcolor=255)
    out, did, tf = oc.prepare(skewed, "auto")
    assert any(d.startswith("straightened") for d in did)
    # the straightened page's centre must come back to the skewed page's centre
    cx, cy = tf.back(out.width / 2, out.height / 2)
    assert abs(cx - 600) < 3 and abs(cy - 800) < 3
    # a corner of the original page: where it lands in the prepared picture and back again
    th = np.radians(tf.angle)
    dx, dy = 0 - tf.pre_size[0] / 2, 0 - tf.pre_size[1] / 2          # the corner, in the enlarged picture
    nx = np.cos(th) * dx + np.sin(th) * dy + out.width / 2
    ny = -np.sin(th) * dx + np.cos(th) * dy + out.height / 2
    bx, by = tf.back(nx, ny)
    assert abs(bx) < 3 and abs(by) < 3


def test_modes():
    out, did, _ = oc.prepare(page(), "strong")
    assert set(np.unique(np.asarray(out))) <= {0, 255} and "cleaned and sharpened" in did
    out, did, _ = oc.prepare(page(), "none")
    assert did == []


def test_a_marker_lands_back_where_it_was():
    base = page(1200, 1600, 24)
    d = ImageDraw.Draw(base)
    d.rectangle([900, 1300, 940, 1340], fill=0)                        # a solid block near the bottom right
    skewed = base.rotate(4.0, resample=Image.BICUBIC, fillcolor=255)
    # where the block really is in the skewed picture
    arr = np.asarray(skewed) < 60
    ys, xs = np.where(arr[1250:, 850:])
    # (find the block as the blob with the most ink in a window)
    out, did, tf = oc.prepare(skewed, "auto")
    assert any(x.startswith("straightened") for x in did)
    o = np.asarray(out) < 60
    # the block is the only 40x40 solid square: find it with a box filter
    from PIL import ImageFilter
    ink = Image.fromarray((o * 255).astype(np.uint8)).resize((out.width // 4, out.height // 4), Image.BOX)
    a = np.asarray(ink.filter(ImageFilter.BoxBlur(3)))
    ky, kx = np.unravel_index(np.argmax(a[-(a.shape[0] // 3):, :]), a[-(a.shape[0] // 3):, :].shape)
    ky += a.shape[0] - a.shape[0] // 3
    bx, by = tf.back(kx * 4 + 2, ky * 4 + 2)
    # in the skewed picture the block centre moved with the rotation about the page centre
    th = np.radians(4.0)
    dx, dy = 920 - 600, 1320 - 800
    sx = np.cos(th) * dx + np.sin(th) * dy + 600           # PIL rotates counter-clockwise on screen
    sy = -np.sin(th) * dx + np.cos(th) * dy + 800
    assert abs(bx - sx) < 25 and abs(by - sy) < 25, (bx, by, sx, sy)
